"""Shared helpers and method dispatch decorators for /api/v1/ views."""

from functools import wraps
from django.http import HttpRequest

from core.exceptions import AppError, ValidationError
from core.responses import api_error


def require_methods(*methods: str):
    allowed = {m.upper() for m in methods}

    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request: HttpRequest, *args, **kwargs):
            if request.method.upper() not in allowed:
                return api_error(
                    f'Method {request.method} not allowed. Allowed: {", ".join(sorted(allowed))}',
                    code='method_not_allowed',
                    status=405,
                )
            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator


def parse_request_data(request: HttpRequest) -> dict:
    """Support both JSON bodies and multipart/form-data POST fields."""
    content_type = (request.META.get('CONTENT_TYPE') or '').lower()
    if 'multipart/form-data' in content_type or 'application/x-www-form-urlencoded' in content_type:
        return request.POST.dict()
    from core.responses import parse_json_body
    return parse_json_body(request)
