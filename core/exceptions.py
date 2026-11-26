"""Domain and API exception hierarchy."""


class AppError(Exception):
    """Base application exception mapped to structured JSON API responses."""

    status_code: int = 400
    code: str = 'bad_request'

    def __init__(self, message: str, *, code: str | None = None, status_code: int | None = None, details: dict | None = None):
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details or {}


class ValidationError(AppError):
    status_code = 400
    code = 'validation_error'


class AuthenticationError(AppError):
    status_code = 401
    code = 'authentication_required'


class PermissionDeniedError(AppError):
    status_code = 403
    code = 'permission_denied'


class NotFoundError(AppError):
    status_code = 404
    code = 'not_found'


class ConflictError(AppError):
    status_code = 409
    code = 'conflict'


class RateLimitError(AppError):
    status_code = 429
    code = 'rate_limit_exceeded'


class BusinessRuleError(AppError):
    status_code = 422
    code = 'business_rule_violation'
