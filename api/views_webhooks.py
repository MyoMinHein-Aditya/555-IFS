"""Health check, public settings, and signature-validated Viber webhook."""

from django.db import connection
from django.views.decorators.csrf import csrf_exempt
from core.responses import api_success
from core.services import get_store_settings, serialize_public_store_settings
from notifications.services import process_viber_webhook
from .helpers import require_methods


@require_methods('GET')
def health_check(request):
    with connection.cursor() as cursor:
        cursor.execute('SELECT 1')
        cursor.fetchone()
    return api_success({'status': 'healthy', 'service': '555-indian-fashion-store'})


@require_methods('GET')
def public_settings_api(request):
    cfg = get_store_settings()
    return api_success({'settings': serialize_public_store_settings(cfg)})


@csrf_exempt
@require_methods('POST')
def viber_webhook_api(request):
    sig = request.META.get('HTTP_X_VIBER_CONTENT_SIGNATURE', '')
    result = process_viber_webhook(request.body, sig)
    return api_success(result)
