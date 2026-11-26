"""Security headers, CORS, CSRF exemption for Bearer/webhooks, and API exception handling."""

import logging
import uuid
from django.conf import settings
from django.http import HttpResponse

from .exceptions import AppError
from .responses import api_error

logger = logging.getLogger('store.api')


class ApiExceptionAndSecurityMiddleware:
    """Handle Bearer CSRF bypass, CORS preflight, AppError mapping, and security headers."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.request_id = uuid.uuid4().hex[:12]

        # Bearer token clients and signed webhooks do not rely on ambient cookies
        auth_header = request.META.get('HTTP_AUTHORIZATION', '')
        if request.path.startswith('/api/') and (
            auth_header.startswith('Bearer ')
            or request.path.startswith('/api/v1/webhooks/')
        ):
            request._dont_enforce_csrf_checks = True

        origin = request.META.get('HTTP_ORIGIN', '')
        allowed_origins = getattr(settings, 'CORS_ALLOWED_ORIGINS', [])
        if request.method == 'OPTIONS' and origin and origin in allowed_origins:
            response = HttpResponse(status=204)
            self._apply_cors(response, origin)
            self._apply_security_headers(response)
            return response

        try:
            response = self.get_response(request)
        except AppError as exc:
            if request.path.startswith('/api/'):
                response = api_error(exc.message, code=exc.code, status=exc.status_code, details=exc.details)
            else:
                raise
        except Exception:
            if request.path.startswith('/api/'):
                logger.exception('Unhandled API exception [request_id=%s path=%s]', request.request_id, request.path)
                response = api_error('An unexpected server error occurred.', code='internal_error', status=500)
            else:
                raise

        if origin and origin in allowed_origins:
            self._apply_cors(response, origin)
        self._apply_security_headers(response)
        response['X-Request-ID'] = request.request_id
        return response

    def process_exception(self, request, exception):
        if isinstance(exception, AppError) and request.path.startswith('/api/'):
            return api_error(exception.message, code=exception.code, status=exception.status_code, details=exception.details)
        return None

    @staticmethod
    def _apply_security_headers(response):
        response.setdefault('X-Content-Type-Options', 'nosniff')
        response.setdefault('X-Frame-Options', 'DENY')
        response.setdefault('Referrer-Policy', 'same-origin')
        response.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')

    @staticmethod
    def _apply_cors(response, origin: str):
        response['Access-Control-Allow-Origin'] = origin
        response['Access-Control-Allow-Credentials'] = 'true'
        response['Access-Control-Allow-Headers'] = 'Authorization, Content-Type, X-CSRFToken, Idempotency-Key, X-Cart-Session'
        response['Access-Control-Allow-Methods'] = 'GET, POST, PUT, PATCH, DELETE, OPTIONS'
