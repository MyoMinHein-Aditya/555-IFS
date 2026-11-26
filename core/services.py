"""Core services for audit logging and store configuration management."""

from decimal import Decimal
from typing import Any
from django.http import HttpRequest

from .models import AuditLog, StoreSettings, TaxConfiguration
from .ratelimit import get_client_ip
from .uploads import validate_and_sanitize_image


def _json_safe(value: Any):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def record_audit_log(
    *,
    action: str,
    entity_type: str,
    entity_id: Any,
    actor=None,
    previous_state: dict | None = None,
    new_state: dict | None = None,
    notes: str = '',
    request: HttpRequest | None = None,
) -> AuditLog:
    """Create an immutable AuditLog entry."""
    ip_address = get_client_ip(request) if request else None
    user_agent = (request.META.get('HTTP_USER_AGENT', '')[:512]) if request else ''
    actor_obj = actor if (actor and getattr(actor, 'is_authenticated', False)) else None
    actor_email = actor_obj.email or actor_obj.username if actor_obj else ''
    return AuditLog.objects.create(
        actor=actor_obj,
        actor_email=actor_email,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        previous_state=_json_safe(previous_state or {}),
        new_state=_json_safe(new_state or {}),
        ip_address=ip_address,
        user_agent=user_agent,
        notes=notes,
    )


def get_store_settings() -> StoreSettings:
    return StoreSettings.get_solo()


def serialize_public_store_settings(settings_obj: StoreSettings) -> dict:
    """Publicly safe store configuration (never exposes private secrets)."""
    return {
        'store_name': settings_obj.store_name,
        'store_phone': settings_obj.store_phone,
        'store_email': settings_obj.store_email,
        'store_viber_number': settings_obj.store_viber_number,
        'store_address': settings_obj.store_address,
        'support_hours': settings_obj.support_hours,
        'currency_code': settings_obj.currency_code,
        'free_shipping_threshold': str(settings_obj.free_shipping_threshold),
        'default_shipping_fee': str(settings_obj.default_shipping_fee),
        'cod_enabled': settings_obj.cod_enabled,
        'cod_min_order_amount': str(settings_obj.cod_min_order_amount),
        'cod_max_order_amount': str(settings_obj.cod_max_order_amount),
        'allow_guest_checkout': settings_obj.allow_guest_checkout,
        'return_window_days': settings_obj.return_window_days,
        'kbzpay_enabled': settings_obj.kbzpay_enabled,
        'kbzpay_account_name': settings_obj.kbzpay_account_name,
        'kbzpay_account_number': settings_obj.kbzpay_account_number,
        'kbzpay_qr_image_url': settings_obj.kbzpay_qr_image.url if settings_obj.kbzpay_qr_image else None,
        'kbzpay_instructions': settings_obj.kbzpay_instructions,
        'kbzpay_payment_expiry_minutes': settings_obj.kbzpay_payment_expiry_minutes,
        'tax_enabled': settings_obj.tax_enabled,
        'tax_inclusive_pricing': settings_obj.tax_inclusive_pricing,
    }


def serialize_admin_store_settings(settings_obj: StoreSettings) -> dict:
    data = serialize_public_store_settings(settings_obj)
    data.update({
        'cod_excluded_townships': settings_obj.cod_excluded_townships,
        'reservation_expiry_minutes': settings_obj.reservation_expiry_minutes,
        'ninjavan_mode': settings_obj.ninjavan_mode,
        'invoice_prefix': settings_obj.invoice_prefix,
        'business_registration_no': settings_obj.business_registration_no,
        'viber_notify_on_new_order': settings_obj.viber_notify_on_new_order,
        'email_notify_customer': settings_obj.email_notify_customer,
        'updated_at': settings_obj.updated_at.isoformat() if settings_obj.updated_at else None,
    })
    return data


def update_store_settings(data: dict, *, qr_file=None, actor=None, request: HttpRequest | None = None) -> StoreSettings:
    """Update StoreSettings from validated admin input and log changes."""
    settings_obj = StoreSettings.get_solo()
    prev = serialize_admin_store_settings(settings_obj)

    editable_fields = {
        'store_name', 'store_phone', 'store_email', 'store_viber_number', 'store_address',
        'support_hours', 'free_shipping_threshold', 'default_shipping_fee', 'cod_enabled',
        'cod_min_order_amount', 'cod_max_order_amount', 'cod_excluded_townships',
        'reservation_expiry_minutes', 'return_window_days', 'allow_guest_checkout',
        'kbzpay_enabled', 'kbzpay_account_name', 'kbzpay_account_number', 'kbzpay_instructions',
        'kbzpay_payment_expiry_minutes', 'ninjavan_mode', 'tax_enabled', 'tax_inclusive_pricing',
        'invoice_prefix', 'business_registration_no', 'viber_notify_on_new_order',
        'email_notify_customer',
    }
    for field in editable_fields:
        if field in data:
            setattr(settings_obj, field, data[field])

    if qr_file is not None:
        sanitized = validate_and_sanitize_image(qr_file, prefix='kbzpay_qr')
        settings_obj.kbzpay_qr_image = sanitized

    settings_obj.save()
    new_state = serialize_admin_store_settings(settings_obj)
    record_audit_log(
        action='STORE_SETTINGS_UPDATED',
        entity_type='StoreSettings',
        entity_id=settings_obj.pk,
        actor=actor,
        previous_state=prev,
        new_state=new_state,
        request=request,
    )
    return settings_obj


def get_default_tax_config() -> TaxConfiguration | None:
    return TaxConfiguration.objects.filter(is_active=True, is_default=True).first()
