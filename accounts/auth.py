"""Authentication resolution and RBAC decorators for API and manager views."""

from functools import wraps
import hashlib
from django.http import HttpRequest
from django.utils import timezone

from core.exceptions import AuthenticationError, PermissionDeniedError
from .models import AuthToken
from .rbac import user_has_permission, user_is_staff_member


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode('utf-8')).hexdigest()


def authenticate_request(request: HttpRequest):
    """Resolve authenticated user from Bearer token or Django session."""
    auth_header = request.META.get('HTTP_AUTHORIZATION', '')
    if auth_header.startswith('Bearer '):
        raw_token = auth_header[7:].strip()
        if not raw_token:
            raise AuthenticationError('Empty bearer token.')
        token_hash = hash_token(raw_token)
        now = timezone.now()
        token_obj = (
            AuthToken.objects.select_related('user', 'user__profile')
            .filter(token_hash=token_hash, revoked_at__isnull=True, expires_at__gt=now)
            .first()
        )
        if not token_obj:
            raise AuthenticationError('Invalid, expired, or revoked access token.')
        user = token_obj.user
        profile = getattr(user, 'profile', None)
        if not user.is_active or (profile and (profile.is_blocked or profile.deleted_at is not None)):
            raise AuthenticationError('Account is inactive or disabled.')
        request.user = user
        request.auth_token = token_obj
        return user

    user = getattr(request, 'user', None)
    if user and getattr(user, 'is_authenticated', False):
        profile = getattr(user, 'profile', None)
        if not user.is_active or (profile and (profile.is_blocked or profile.deleted_at is not None)):
            raise AuthenticationError('Account is inactive or disabled.')
        return user
    return None


def require_auth(view_func):
    """Require an authenticated user (Bearer token or session)."""
    @wraps(view_func)
    def wrapped(request: HttpRequest, *args, **kwargs):
        user = authenticate_request(request)
        if not user:
            raise AuthenticationError('Authentication credentials were not provided.')
        return view_func(request, *args, **kwargs)
    return wrapped


def optional_auth(view_func):
    """Attempt authentication if Bearer header is present, otherwise allow guest access."""
    @wraps(view_func)
    def wrapped(request: HttpRequest, *args, **kwargs):
        authenticate_request(request)
        return view_func(request, *args, **kwargs)
    return wrapped


def require_permission(perm_code: str):
    """Require authenticated user with a specific RBAC permission."""
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request: HttpRequest, *args, **kwargs):
            user = authenticate_request(request)
            if not user:
                raise AuthenticationError('Authentication credentials were not provided.')
            if not user_has_permission(user, perm_code):
                raise PermissionDeniedError(f'Missing required permission: {perm_code}')
            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator


def require_staff(view_func):
    """Require authenticated staff/manager user."""
    @wraps(view_func)
    def wrapped(request: HttpRequest, *args, **kwargs):
        user = authenticate_request(request)
        if not user:
            raise AuthenticationError('Authentication credentials were not provided.')
        if not user_is_staff_member(user):
            raise PermissionDeniedError('Staff or manager privileges required.')
        return view_func(request, *args, **kwargs)
    return wrapped
