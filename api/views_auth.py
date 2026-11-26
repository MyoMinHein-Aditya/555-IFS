"""Auth, User Profile, and Address API endpoints (/api/v1/auth, /api/v1/users, /api/v1/addresses)."""

from django.views.decorators.csrf import csrf_exempt
from accounts.auth import optional_auth, require_auth
from accounts.models import Address
from accounts.services import (
    confirm_password_reset,
    create_or_update_address,
    delete_customer_account,
    login_user,
    logout_user,
    refresh_auth_token,
    register_customer,
    request_password_reset,
    request_phone_verification,
    serialize_address,
    serialize_user,
    update_profile,
    verify_email_token,
    verify_phone_code,
)
from core.exceptions import NotFoundError
from core.ratelimit import rate_limit
from core.responses import api_success, parse_json_body
from orders.services import merge_guest_cart_into_user
from .helpers import require_methods


@csrf_exempt
@require_methods('POST')
@rate_limit('auth_register', limit=10, window_seconds=60)
def auth_register(request):
    guest_session = request.META.get('HTTP_X_CART_SESSION') or (request.session.session_key if hasattr(request, 'session') else '')
    data = parse_json_body(request)
    result = register_customer(data, request=request)
    if guest_session:
        from django.contrib.auth.models import User
        user = User.objects.get(id=result['user']['id'])
        merge_guest_cart_into_user(user, guest_session)
    return api_success(result, message='Registration successful.', status=201)


@csrf_exempt
@require_methods('POST')
@rate_limit('auth_login', limit=10, window_seconds=60)
def auth_login(request):
    guest_session = request.META.get('HTTP_X_CART_SESSION') or (request.session.session_key if hasattr(request, 'session') else '')
    data = parse_json_body(request)
    result = login_user(data, request=request)
    if guest_session:
        from django.contrib.auth.models import User
        user = User.objects.get(id=result['user']['id'])
        merge_guest_cart_into_user(user, guest_session)
    return api_success(result, message='Login successful.')


@csrf_exempt
@require_methods('POST')
@optional_auth
def auth_logout(request):
    data = parse_json_body(request) if request.body else {}
    logout_user(request, revoke_all=bool(data.get('revoke_all', False)))
    return api_success(message='Logged out successfully.')


@csrf_exempt
@require_methods('POST')
@rate_limit('auth_refresh', limit=20, window_seconds=60)
def auth_refresh(request):
    data = parse_json_body(request)
    tokens = refresh_auth_token(data.get('refresh_token', ''), request=request)
    return api_success({'tokens': tokens}, message='Token refreshed.')


@csrf_exempt
@require_methods('POST')
@rate_limit('auth_reset', limit=5, window_seconds=60)
def auth_password_reset_request(request):
    data = parse_json_body(request)
    resp = request_password_reset(data.get('email', ''))
    return api_success(resp, message=resp['message'])


@csrf_exempt
@require_methods('POST')
@rate_limit('auth_reset_confirm', limit=10, window_seconds=60)
def auth_password_reset_confirm(request):
    data = parse_json_body(request)
    confirm_password_reset(data.get('token', ''), data.get('new_password', ''))
    return api_success(message='Password has been reset successfully.')


@csrf_exempt
@require_methods('POST')
def auth_verify_email(request):
    data = parse_json_body(request)
    user = verify_email_token(data.get('token', ''))
    return api_success({'user': serialize_user(user)}, message='Email verified successfully.')


@require_methods('POST')
@require_auth
def auth_request_phone_verify(request):
    resp = request_phone_verification(request.user)
    return api_success(resp, message=resp['message'])


@require_methods('POST')
@require_auth
def auth_confirm_phone_verify(request):
    data = parse_json_body(request)
    verify_phone_code(request.user, data.get('code', ''))
    return api_success({'user': serialize_user(request.user)}, message='Phone verified successfully.')


@require_methods('GET')
@require_auth
def auth_me(request):
    return api_success({'user': serialize_user(request.user)})


@require_methods('GET', 'PATCH')
@require_auth
def user_profile(request):
    if request.method == 'GET':
        return api_success({'user': serialize_user(request.user)})
    data = parse_json_body(request)
    return api_success({'user': update_profile(request.user, data, request=request)}, message='Profile updated.')


@require_methods('POST')
@require_auth
def user_delete_account(request):
    data = parse_json_body(request)
    delete_customer_account(request.user, data.get('password', ''), request=request)
    return api_success(message='Account deleted and personal data anonymized.')


@require_methods('GET', 'POST')
@require_auth
def address_list_create(request):
    if request.method == 'GET':
        addrs = [serialize_address(a) for a in Address.objects.filter(user=request.user)]
        return api_success({'addresses': addrs})
    data = parse_json_body(request)
    addr = create_or_update_address(request.user, data)
    return api_success({'address': serialize_address(addr)}, message='Address saved.', status=201)


@require_methods('PATCH', 'DELETE')
@require_auth
def address_detail(request, address_id: int):
    if request.method == 'DELETE':
        deleted, _ = Address.objects.filter(id=address_id, user=request.user).delete()
        if not deleted:
            raise NotFoundError('Address not found.')
        return api_success(message='Address deleted.')
    data = parse_json_body(request)
    addr = create_or_update_address(request.user, data, address_id=address_id)
    return api_success({'address': serialize_address(addr)}, message='Address updated.')
