"""Standardized JSON response helpers, request parsing, and pagination."""

import json
from decimal import Decimal
from django.core.paginator import Paginator
from django.http import HttpRequest, JsonResponse

from .exceptions import ValidationError


def json_default(value):
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f'Object of type {type(value).__name__} is not JSON serializable')


def api_success(data=None, *, message: str | None = None, status: int = 200, meta: dict | None = None) -> JsonResponse:
    payload = {'success': True}
    if message:
        payload['message'] = message
    if data is not None:
        payload['data'] = data
    if meta:
        payload['meta'] = meta
    return JsonResponse(payload, status=status, json_dumps_params={'default': json_default})


def api_error(message: str, *, code: str = 'error', status: int = 400, details: dict | None = None) -> JsonResponse:
    payload = {
        'success': False,
        'error': {
            'code': code,
            'message': message,
        },
    }
    if details:
        payload['error']['details'] = details
    return JsonResponse(payload, status=status, json_dumps_params={'default': json_default})


def parse_json_body(request: HttpRequest) -> dict:
    """Parse JSON request body safely, raising ValidationError on malformed input."""
    if not request.body:
        return {}
    try:
        data = json.loads(request.body.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValidationError('Invalid JSON payload.') from exc
    if not isinstance(data, dict):
        raise ValidationError('JSON payload must be an object.')
    return data


def paginate_queryset(queryset, request: HttpRequest, *, default_per_page: int = 20, max_per_page: int = 100):
    """Paginate a queryset from ?page= and ?per_page= query parameters."""
    try:
        page_num = max(1, int(request.GET.get('page', 1)))
    except (TypeError, ValueError):
        page_num = 1
    try:
        per_page = int(request.GET.get('per_page', default_per_page))
    except (TypeError, ValueError):
        per_page = default_per_page
    per_page = max(1, min(per_page, max_per_page))

    paginator = Paginator(queryset, per_page)
    page_obj = paginator.get_page(page_num)
    meta = {
        'page': page_obj.number,
        'per_page': per_page,
        'total_items': paginator.count,
        'total_pages': paginator.num_pages,
        'has_next': page_obj.has_next(),
        'has_previous': page_obj.has_previous(),
    }
    return page_obj.object_list, meta
