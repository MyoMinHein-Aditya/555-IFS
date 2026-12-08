"""Cancel overdue unpaid orders as part of normal site traffic.

The live host runs no scheduled jobs, so the first request in each interval does
what `manage.py expire_reservations` would do. Stock stays reserved only until
somebody next uses the site.
"""

import logging
import time

from orders.services import expire_pending_reservations

logger = logging.getLogger(__name__)

CHECK_INTERVAL_SECONDS = 60
_next_check = 0.0


def reset_schedule():
    """Make the next request check again."""
    global _next_check
    _next_check = 0.0


class ExpireUnpaidOrdersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        global _next_check
        now = time.monotonic()
        if now >= _next_check:
            _next_check = now + CHECK_INTERVAL_SECONDS
            try:
                expire_pending_reservations()
            except Exception:
                # Housekeeping must not take the shop down; the error is reported in the logs.
                logger.exception('Could not cancel overdue unpaid orders.')
        return self.get_response(request)
