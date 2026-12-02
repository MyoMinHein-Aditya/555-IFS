"""Authentication, user profile, RBAC assignment, and address services."""

from datetime import timedelta
import secrets
from django.conf import settings
from django.contrib.auth import authenticate, login as django_login, logout as django_logout
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone

from core.exceptions import (
    AuthenticationError,
    BusinessRuleError,
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from core.myanmar import normalize_mm_phone
from core.ratelimit import get_client_ip
from core.services import record_audit_log
from .auth import hash_token
from .models import Address, AuthToken, CustomerProfile, Role, UserRole, VerificationToken
from .rbac import get_user_permissions, get_user_roles, seed_rbac


def _normalize_phone(phone: str) -> str:
    """Validate & canonicalise Myanmar numbers (Burmese digits, +95 prefixes); '' stays ''."""
    return normalize_mm_phone(phone, required=False)


def serialize_user(user: User) -> dict:
    profile, _ = CustomerProfile.objects.get_or_create(user=user)
    return {
        'id': user.id,
        'username': user.username,
        'email': user.email,
        'first_name': user.first_name,
        'last_name': user.last_name,
        'full_name': f'{user.first_name} {user.last_name}'.strip() or user.username,
        'phone': profile.phone,
        'phone_verified': profile.phone_verified,
        'email_verified': profile.email_verified,
        'preferred_language': profile.preferred_language,
        'is_staff': user.is_staff,
        'is_superuser': user.is_superuser,
        'roles': get_user_roles(user),
        'permissions': sorted(get_user_permissions(user)),
        'date_joined': user.date_joined.isoformat(),
    }


def _issue_token_pair(user: User, request=None) -> tuple[dict, AuthToken]:
    now = timezone.now()
    raw_access = secrets.token_urlsafe(36)
    raw_refresh = secrets.token_urlsafe(48)
    family = secrets.token_hex(16)
    access_ttl = getattr(settings, 'AUTH_ACCESS_TOKEN_MINUTES', 60)
    refresh_ttl = getattr(settings, 'AUTH_REFRESH_TOKEN_DAYS', 14)

    token_obj = AuthToken.objects.create(
        user=user,
        token_hash=hash_token(raw_access),
        refresh_token_hash=hash_token(raw_refresh),
        token_family=family,
        expires_at=now + timedelta(minutes=access_ttl),
        refresh_expires_at=now + timedelta(days=refresh_ttl),
        ip_address=get_client_ip(request) if request else None,
        device_info=(request.META.get('HTTP_USER_AGENT', '')[:255]) if request else '',
    )
    return {
        'access_token': raw_access,
        'refresh_token': raw_refresh,
        'token_type': 'Bearer',
        'expires_at': token_obj.expires_at.isoformat(),
        'refresh_expires_at': token_obj.refresh_expires_at.isoformat(),
    }, token_obj


def _create_verification_token(user: User, purpose: str, *, ttl_minutes: int = 60) -> str:
    raw = secrets.token_urlsafe(32)
    VerificationToken.objects.create(
        user=user,
        purpose=purpose,
        token_hash=hash_token(raw),
        expires_at=timezone.now() + timedelta(minutes=ttl_minutes),
    )
    return raw


@transaction.atomic
def register_customer(data: dict, *, request=None) -> dict:
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''
    full_name = (data.get('full_name') or '').strip()
    first_name = (data.get('first_name') or '').strip()
    last_name = (data.get('last_name') or '').strip()
    if full_name and not first_name:
        parts = full_name.split(' ', 1)
        first_name = parts[0]
        last_name = parts[1] if len(parts) > 1 else ''
    phone = _normalize_phone(data.get('phone') or '')
    lang = (data.get('preferred_language') or 'en')[:5]

    if not email or '@' not in email:
        raise ValidationError('A valid email address is required.')
    if not password:
        raise ValidationError('Password is required.')
    if User.objects.filter(email__iexact=email).exists() or User.objects.filter(username__iexact=email).exists():
        raise ConflictError('An account with this email already exists.')

    try:
        validate_password(password)
    except DjangoValidationError as exc:
        raise ValidationError(' '.join(exc.messages)) from exc

    user = User.objects.create_user(
        username=email,
        email=email,
        password=password,
        first_name=first_name,
        last_name=last_name,
    )
    CustomerProfile.objects.create(
        user=user,
        phone=phone,
        preferred_language=lang if lang in ('en', 'my') else 'en',
    )
    seed_rbac()
    customer_role = Role.objects.get(slug='customer')
    UserRole.objects.get_or_create(user=user, role=customer_role)

    verify_token = _create_verification_token(user, VerificationToken.PURPOSE_EMAIL, ttl_minutes=1440)
    tokens, _ = _issue_token_pair(user, request=request)
    if request is not None:
        django_login(request, user, backend='django.contrib.auth.backends.ModelBackend')

    record_audit_log(
        action='CUSTOMER_REGISTERED',
        entity_type='User',
        entity_id=user.id,
        actor=user,
        new_state={'email': email, 'phone': phone},
        request=request,
    )
    result = {
        'user': serialize_user(user),
        'tokens': tokens,
    }
    if settings.DEBUG:
        result['debug_email_verification_token'] = verify_token
    return result


def login_user(data: dict, *, request=None) -> dict:
    identifier = (data.get('email') or data.get('username') or '').strip()
    password = data.get('password') or ''
    if not identifier or not password:
        raise ValidationError('Email/username and password are required.')

    user = User.objects.filter(email__iexact=identifier).first() or User.objects.filter(username__iexact=identifier).first()
    if user:
        profile, _ = CustomerProfile.objects.get_or_create(user=user)
        now = timezone.now()
        if profile.deleted_at is not None or profile.is_blocked or not user.is_active:
            raise AuthenticationError('Invalid credentials or account disabled.')
        if profile.locked_until and profile.locked_until > now:
            raise AuthenticationError('Account temporarily locked due to repeated failed login attempts. Try again later.')

        authed = authenticate(username=user.username, password=password)
        if authed is None:
            profile.failed_login_attempts += 1
            max_attempts = getattr(settings, 'AUTH_MAX_LOGIN_ATTEMPTS', 5)
            if profile.failed_login_attempts >= max_attempts:
                lock_mins = getattr(settings, 'AUTH_LOCKOUT_MINUTES', 15)
                profile.locked_until = now + timedelta(minutes=lock_mins)
            profile.save(update_fields=['failed_login_attempts', 'locked_until', 'updated_at'])
            raise AuthenticationError('Invalid credentials.')

        profile.failed_login_attempts = 0
        profile.locked_until = None
        profile.save(update_fields=['failed_login_attempts', 'locked_until', 'updated_at'])
    else:
        raise AuthenticationError('Invalid credentials.')

    tokens, _ = _issue_token_pair(user, request=request)
    if request is not None:
        django_login(request, user, backend='django.contrib.auth.backends.ModelBackend')

    record_audit_log(action='USER_LOGGED_IN', entity_type='User', entity_id=user.id, actor=user, request=request)
    return {'user': serialize_user(user), 'tokens': tokens}


@transaction.atomic
def refresh_auth_token(raw_refresh_token: str, *, request=None) -> dict:
    if not raw_refresh_token:
        raise ValidationError('refresh_token is required.')
    r_hash = hash_token(raw_refresh_token)
    now = timezone.now()
    existing = AuthToken.objects.select_related('user', 'user__profile').filter(refresh_token_hash=r_hash).first()
    if not existing:
        raise AuthenticationError('Invalid refresh token.')
    if existing.revoked_at is not None:
        # Possible token theft/reuse -> revoke entire token family
        AuthToken.objects.filter(token_family=existing.token_family, revoked_at__isnull=True).update(revoked_at=now)
        raise AuthenticationError('Refresh token has been revoked. Please sign in again.')
    if existing.refresh_expires_at <= now:
        raise AuthenticationError('Refresh token expired.')

    profile = getattr(existing.user, 'profile', None)
    if not existing.user.is_active or (profile and (profile.is_blocked or profile.deleted_at is not None)):
        raise AuthenticationError('Account is disabled.')

    existing.revoked_at = now
    existing.save(update_fields=['revoked_at'])

    raw_access = secrets.token_urlsafe(36)
    raw_refresh = secrets.token_urlsafe(48)
    access_ttl = getattr(settings, 'AUTH_ACCESS_TOKEN_MINUTES', 60)
    refresh_ttl = getattr(settings, 'AUTH_REFRESH_TOKEN_DAYS', 14)

    new_token = AuthToken.objects.create(
        user=existing.user,
        token_hash=hash_token(raw_access),
        refresh_token_hash=hash_token(raw_refresh),
        token_family=existing.token_family,
        expires_at=now + timedelta(minutes=access_ttl),
        refresh_expires_at=now + timedelta(days=refresh_ttl),
        ip_address=get_client_ip(request) if request else None,
        device_info=(request.META.get('HTTP_USER_AGENT', '')[:255]) if request else '',
    )
    return {
        'access_token': raw_access,
        'refresh_token': raw_refresh,
        'token_type': 'Bearer',
        'expires_at': new_token.expires_at.isoformat(),
        'refresh_expires_at': new_token.refresh_expires_at.isoformat(),
    }


def logout_user(request, *, revoke_all: bool = False) -> None:
    now = timezone.now()
    user = getattr(request, 'user', None)
    token_obj = getattr(request, 'auth_token', None)
    if token_obj:
        token_obj.revoked_at = now
        token_obj.save(update_fields=['revoked_at'])
    if revoke_all and user and getattr(user, 'is_authenticated', False):
        AuthToken.objects.filter(user=user, revoked_at__isnull=True).update(revoked_at=now)
    if hasattr(request, 'session'):
        django_logout(request)


def request_password_reset(email: str) -> dict:
    """Always returns generic response to prevent account enumeration."""
    normalized = (email or '').strip().lower()
    user = User.objects.filter(email__iexact=normalized, is_active=True).first()
    debug_token = None
    if user:
        debug_token = _create_verification_token(user, VerificationToken.PURPOSE_RESET, ttl_minutes=30)
    resp = {'message': 'If an account matches that email, password reset instructions have been issued.'}
    if settings.DEBUG and debug_token:
        resp['debug_reset_token'] = debug_token
    return resp


@transaction.atomic
def confirm_password_reset(token_str: str, new_password: str) -> None:
    if not token_str or not new_password:
        raise ValidationError('Reset token and new_password are required.')
    now = timezone.now()
    vt = (
        VerificationToken.objects.select_related('user')
        .filter(
            token_hash=hash_token(token_str),
            purpose=VerificationToken.PURPOSE_RESET,
            used_at__isnull=True,
            expires_at__gt=now,
        )
        .first()
    )
    if not vt:
        raise ValidationError('Invalid or expired password reset token.')
    try:
        validate_password(new_password, user=vt.user)
    except DjangoValidationError as exc:
        raise ValidationError(' '.join(exc.messages)) from exc

    vt.user.set_password(new_password)
    vt.user.save(update_fields=['password'])
    vt.used_at = now
    vt.save(update_fields=['used_at'])
    AuthToken.objects.filter(user=vt.user, revoked_at__isnull=True).update(revoked_at=now)


@transaction.atomic
def verify_email_token(token_str: str) -> User:
    now = timezone.now()
    vt = (
        VerificationToken.objects.select_related('user')
        .filter(
            token_hash=hash_token(token_str),
            purpose=VerificationToken.PURPOSE_EMAIL,
            used_at__isnull=True,
            expires_at__gt=now,
        )
        .first()
    )
    if not vt:
        raise ValidationError('Invalid or expired verification token.')
    profile, _ = CustomerProfile.objects.get_or_create(user=vt.user)
    profile.email_verified = True
    profile.save(update_fields=['email_verified', 'updated_at'])
    vt.used_at = now
    vt.save(update_fields=['used_at'])
    return vt.user


@transaction.atomic
def verify_phone_code(user: User, code: str) -> None:
    now = timezone.now()
    vt = (
        VerificationToken.objects.filter(
            user=user,
            token_hash=hash_token(code),
            purpose=VerificationToken.PURPOSE_PHONE,
            used_at__isnull=True,
            expires_at__gt=now,
        )
        .first()
    )
    if not vt:
        raise ValidationError('Invalid or expired phone verification code.')
    profile, _ = CustomerProfile.objects.get_or_create(user=user)
    profile.phone_verified = True
    profile.save(update_fields=['phone_verified', 'updated_at'])
    vt.used_at = now
    vt.save(update_fields=['used_at'])


def request_phone_verification(user: User) -> dict:
    raw_code = f'{secrets.randbelow(900000) + 100000}'
    VerificationToken.objects.create(
        user=user,
        purpose=VerificationToken.PURPOSE_PHONE,
        token_hash=hash_token(raw_code),
        expires_at=timezone.now() + timedelta(minutes=15),
    )
    resp = {'message': 'Phone verification code generated.'}
    if settings.DEBUG:
        resp['debug_phone_code'] = raw_code
    return resp


def update_profile(user: User, data: dict, *, request=None) -> dict:
    profile, _ = CustomerProfile.objects.get_or_create(user=user)
    if 'first_name' in data:
        user.first_name = (data['first_name'] or '').strip()[:150]
    if 'last_name' in data:
        user.last_name = (data['last_name'] or '').strip()[:150]
    if 'phone' in data:
        new_phone = _normalize_phone(data['phone'])
        if new_phone != profile.phone:
            profile.phone = new_phone
            profile.phone_verified = False
    if 'preferred_language' in data and data['preferred_language'] in ('en', 'my'):
        profile.preferred_language = data['preferred_language']
    user.save()
    profile.save()
    record_audit_log(action='PROFILE_UPDATED', entity_type='User', entity_id=user.id, actor=user, request=request)
    return serialize_user(user)


@transaction.atomic
def delete_customer_account(user: User, password: str, *, request=None) -> None:
    if not user.check_password(password):
        raise AuthenticationError('Password confirmation failed.')
    now = timezone.now()
    profile, _ = CustomerProfile.objects.get_or_create(user=user)
    profile.deleted_at = now
    profile.phone = ''
    profile.save()
    user.is_active = False
    user.email = f'deleted_{user.id}_{int(now.timestamp())}@deleted.local'
    user.username = f'deleted_{user.id}_{int(now.timestamp())}'
    user.first_name = 'Deleted'
    user.last_name = 'Customer'
    user.set_unusable_password()
    user.save()
    AuthToken.objects.filter(user=user, revoked_at__isnull=True).update(revoked_at=now)
    Address.objects.filter(user=user).delete()
    record_audit_log(action='ACCOUNT_DELETED', entity_type='User', entity_id=user.id, actor=user, request=request)


def serialize_address(addr: Address) -> dict:
    return {
        'id': addr.id,
        'label': addr.label,
        'recipient_name': addr.recipient_name,
        'phone': addr.phone,
        'address_line1': addr.address_line1,
        'address_line2': addr.address_line2,
        'township': addr.township,
        'city': addr.city,
        'state_region': addr.state_region,
        'postal_code': addr.postal_code,
        'country': addr.country,
        'is_default': addr.is_default,
        'is_billing_default': addr.is_billing_default,
    }


@transaction.atomic
def create_or_update_address(user: User, data: dict, *, address_id: int | None = None) -> Address:
    required = ['recipient_name', 'phone', 'address_line1', 'city']
    if address_id is None:
        for field in required:
            if not (data.get(field) or '').strip():
                raise ValidationError(f'{field} is required.')
        addr = Address(user=user)
    else:
        addr = Address.objects.filter(id=address_id, user=user).first()
        if not addr:
            raise NotFoundError('Address not found.')

    for field in ['label', 'recipient_name', 'address_line1', 'address_line2', 'township', 'city', 'state_region', 'postal_code', 'country']:
        if field in data:
            setattr(addr, field, (data[field] or '').strip())
    if 'phone' in data:
        addr.phone = _normalize_phone(data['phone'])

    is_default = bool(data.get('is_default', addr.is_default))
    is_billing = bool(data.get('is_billing_default', addr.is_billing_default))
    if not Address.objects.filter(user=user).exists():
        is_default = True
        is_billing = True

    if is_default:
        Address.objects.filter(user=user).exclude(id=addr.id).update(is_default=False)
    if is_billing:
        Address.objects.filter(user=user).exclude(id=addr.id).update(is_billing_default=False)
    addr.is_default = is_default
    addr.is_billing_default = is_billing
    addr.save()
    return addr


@transaction.atomic
def assign_role_to_user(target_user_id: int, role_slug: str, *, actor: User, request=None) -> dict:
    seed_rbac()
    target = User.objects.filter(id=target_user_id).first()
    if not target:
        raise NotFoundError('Target user not found.')
    role = Role.objects.filter(slug=role_slug).first()
    if not role:
        raise NotFoundError('Role not found.')
    if role.slug in ('super_admin', 'store_admin', 'order_manager', 'inventory_manager', 'support_staff') and not target.is_staff:
        target.is_staff = True
        target.save(update_fields=['is_staff'])
    UserRole.objects.get_or_create(user=target, role=role, defaults={'assigned_by': actor})
    record_audit_log(
        action='ROLE_ASSIGNED',
        entity_type='User',
        entity_id=target.id,
        actor=actor,
        new_state={'role': role.slug},
        request=request,
    )
    return serialize_user(target)
