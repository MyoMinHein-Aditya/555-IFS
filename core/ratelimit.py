"""Cache-backed sliding-window rate limiting and client IP utilities."""

from functools import wraps
import time
from django.core.cache import cache
from django.http import HttpRequest

from .exceptions import RateLimitError


def get_client_ip(request: HttpRequest) -> str:
    """Return client IP safely (only trusting X-Forwarded-For if explicitly present)."""
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR')
    if forwarded:
        return forwarded.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR', '127.0.0.1')


def check_rate_limit(scope: str, identifier: str, *, limit: int, window_seconds: int) -> None:
    """Enforce rate limit in Django cache; raises RateLimitError when exceeded."""
    now = time.time()
    cache_key = f'rl:{scope}:{identifier}'
    timestamps = cache.get(cache_key) or []
    cutoff = now - window_seconds
    timestamps = [ts for ts in timestamps if ts > cutoff]
    if len(timestamps) >= limit:
        raise RateLimitError('Too many requests. Please wait and try again.')
    timestamps.append(now)
    cache.set(cache_key, timestamps, timeout=window_seconds)


def rate_limit(scope: str, *, limit: int = 10, window_seconds: int = 60):
    """Decorator for rate-limiting API endpoints by client IP."""
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request: HttpRequest, *args, **kwargs):
            check_rate_limit(scope, get_client_ip(request), limit=limit, window_seconds=window_seconds)
            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator
