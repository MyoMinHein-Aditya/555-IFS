"""Viber Bot Manager Notifications, webhook validation, retry queue, and Customer Notifications."""

from datetime import timedelta
import hashlib
import hmac
import json
import logging
import urllib.error
import urllib.request
from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.exceptions import AuthenticationError, ValidationError
from core.models import StoreSettings
from .models import CustomerNotification, NotificationLog, ViberWebhookEvent

logger = logging.getLogger('store.notifications')


def format_mmk(amount) -> str:
    return f'{int(round(float(amount))):,} MMK'


def format_viber_new_order_message(order, store_settings: StoreSettings) -> str:
    """Format readable Viber notification for the shop manager."""
    addr = order.shipping_address_snapshot or {}
    address_parts = [
        addr.get('address_line1', ''),
        addr.get('address_line2', ''),
        addr.get('township', ''),
        addr.get('city', ''),
        addr.get('state_region', ''),
    ]
    address_text = ', '.join(p for p in address_parts if p) or 'N/A'

    lines = [
        f'{store_settings.store_name.upper()}',
        '',
        'NEW ORDER',
        '',
        f'Order: #{order.order_number}',
        f'Time: {timezone.localtime(order.created_at).strftime("%Y-%m-%d %H:%M")}',
        f'Customer: {order.customer_name}',
        f'Phone: {order.customer_phone}',
        f'Delivery Address: {address_text}',
        '',
        'Items:',
    ]
    for item in order.items.all():
        snap = item.variant_snapshot or {}
        color = snap.get('color', 'Standard')
        size = snap.get('size', 'Free Size')
        lines.append(
            f'- {item.product_name_snapshot} - {color} - {size} - Qty {item.quantity} ({format_mmk(item.line_total)})'
        )

    lines.extend([
        '',
        f'Subtotal: {format_mmk(order.subtotal)}',
    ])
    if order.discount_total and order.discount_total > 0:
        lines.append(f'Discount: -{format_mmk(order.discount_total)}')
    lines.append(f'Delivery: {format_mmk(order.shipping_fee) if order.shipping_fee > 0 else "FREE"}')
    if order.tax_total and order.tax_total > 0:
        lines.append(f'Tax: {format_mmk(order.tax_total)}')
    lines.extend([
        f'Total: {format_mmk(order.grand_total)}',
        f'Payment: {order.get_payment_method_display()} ({order.payment_status})',
        f'Status: {order.get_order_status_display()}',
        '',
        f'Open this order in the Admin Dashboard: {settings.STORE_BASE_URL.rstrip("/")}/admin-panel/?order={order.order_number}',
    ])
    return '\n'.join(lines)


def get_fixed_manager_viber_number(store_settings: StoreSettings | None = None) -> str:
    """Return the single fixed mobile number for all manager Viber notifications."""
    cfg = store_settings or StoreSettings.get_solo()
    return (getattr(settings, 'VIBER_MANAGER_PHONE', '') or cfg.store_viber_number or '').strip()


class ViberProvider:
    """Viber Bot API sender locked exclusively to the manager's fixed Viber recipient."""

    def __init__(self, store_settings: StoreSettings | None = None):
        self.enabled = getattr(settings, 'VIBER_ENABLED', False)
        self.bot_token = getattr(settings, 'VIBER_BOT_TOKEN', '')
        self.manager_phone = get_fixed_manager_viber_number(store_settings)
        self.manager_id = getattr(settings, 'VIBER_MANAGER_USER_ID', '')
        self.sender_name = getattr(settings, 'VIBER_SENDER_NAME', '555 Store Bot')
        self.base_url = getattr(settings, 'VIBER_API_BASE_URL', 'https://chatapi.viber.com/pa').rstrip('/')

    def is_configured(self) -> bool:
        return bool(self.enabled and self.bot_token and self.manager_id and self.manager_phone)

    def send_to_fixed_manager(self, text: str) -> dict:
        if not self.bot_token:
            raise RuntimeError('VIBER_BOT_TOKEN is not configured.')
        if not self.manager_id:
            raise RuntimeError('VIBER_MANAGER_USER_ID is not configured.')
        url = f'{self.base_url}/send_message'
        payload = json.dumps({
            'receiver': self.manager_id,
            'min_api_version': 1,
            'sender': {'name': self.sender_name},
            'type': 'text',
            'text': text,
        }).encode('utf-8')
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                'Content-Type': 'application/json',
                'X-Viber-Auth-Token': self.bot_token,
            },
            method='POST',
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                body = json.loads(resp.read().decode('utf-8'))
        except urllib.error.URLError as exc:
            raise RuntimeError(f'Viber network error: {exc.reason}') from exc
        except Exception as exc:
            raise RuntimeError(f'Viber request failed: {exc}') from exc

        if body.get('status') != 0:
            raise RuntimeError(f"Viber API error {body.get('status')}: {body.get('status_message', 'Unknown error')}")
        return body


def send_viber_manager_notification(order, *, message_type: str = 'NEW_ORDER', custom_text: str | None = None) -> NotificationLog:
    """Send or safely log a Viber notification exclusively to the manager's fixed mobile number."""
    store_settings = StoreSettings.get_solo()
    idempotency_key = f'viber:{message_type}:{order.order_number}'

    existing = NotificationLog.objects.filter(idempotency_key=idempotency_key).first()
    if existing and existing.status == NotificationLog.STATUS_SENT:
        return existing

    text = custom_text or format_viber_new_order_message(order, store_settings)
    provider = ViberProvider(store_settings)
    fixed_recipient = provider.manager_phone
    if not fixed_recipient:
        raise ValidationError('Fixed manager Viber mobile number is not configured.')

    log = existing or NotificationLog.objects.create(
        order=order,
        recipient=fixed_recipient,
        channel=NotificationLog.CHANNEL_VIBER,
        message_type=message_type,
        idempotency_key=idempotency_key,
        payload={'order_number': order.order_number, 'fixed_manager_phone': fixed_recipient},
        rendered_message=text,
        status=NotificationLog.STATUS_PENDING,
    )
    if existing and existing.recipient != fixed_recipient:
        log.recipient = fixed_recipient
        log.save(update_fields=['recipient'])

    if not store_settings.viber_notify_on_new_order and message_type == 'NEW_ORDER':
        log.status = NotificationLog.STATUS_SKIPPED
        log.error_message = 'Viber new-order notifications are disabled in StoreSettings.'
        log.save(update_fields=['status', 'error_message'])
        return log

    if not provider.is_configured():
        log.attempt_count += 1
        log.status = NotificationLog.STATUS_FAILED
        log.error_message = (
            f'Viber Bot API is not configured for manager number {fixed_recipient} '
            '(VIBER_ENABLED / VIBER_BOT_TOKEN / VIBER_MANAGER_USER_ID missing).'
        )
        log.next_retry_at = timezone.now() + timedelta(minutes=5)
        log.save(update_fields=['attempt_count', 'status', 'error_message', 'next_retry_at'])
        logger.warning('Viber notification skipped/failed for %s -> %s: %s', order.order_number, fixed_recipient, log.error_message)
        return log

    try:
        log.attempt_count += 1
        resp = provider.send_to_fixed_manager(text)
        log.status = NotificationLog.STATUS_SENT
        log.provider_message_id = str(resp.get('message_token', ''))
        log.sent_at = timezone.now()
        log.error_message = ''
        log.next_retry_at = None
        log.save(update_fields=['attempt_count', 'status', 'provider_message_id', 'sent_at', 'error_message', 'next_retry_at'])
    except Exception as exc:
        log.status = NotificationLog.STATUS_FAILED
        log.error_message = str(exc)[:1000]
        backoff_mins = min(60, 2 ** min(log.attempt_count, 5))
        log.next_retry_at = timezone.now() + timedelta(minutes=backoff_mins)
        log.save(update_fields=['attempt_count', 'status', 'error_message', 'next_retry_at'])
        logger.error('Viber delivery failed for %s -> %s: %s', order.order_number, fixed_recipient, exc)
    return log


def retry_failed_viber_notifications(*, limit: int = 25) -> dict:
    """Retry failed Viber notifications whose retry window has arrived."""
    now = timezone.now()
    pending = NotificationLog.objects.select_related('order').filter(
        channel=NotificationLog.CHANNEL_VIBER,
        status=NotificationLog.STATUS_FAILED,
        attempt_count__lt=5,
        next_retry_at__lte=now,
    )[:limit]
    retried = 0
    succeeded = 0
    for log in pending:
        if not log.order:
            continue
        retried += 1
        updated = send_viber_manager_notification(
            log.order,
            message_type=log.message_type,
            custom_text=log.rendered_message,
        )
        if updated.status == NotificationLog.STATUS_SENT:
            succeeded += 1
    return {'retried': retried, 'succeeded': succeeded}


def verify_viber_webhook_signature(raw_body: bytes, signature_header: str) -> bool:
    """Validate X-Viber-Content-Signature HMAC-SHA256 using configured secret/bot token."""
    secret = getattr(settings, 'VIBER_WEBHOOK_SECRET', '') or getattr(settings, 'VIBER_BOT_TOKEN', '')
    if not secret or not signature_header:
        return False
    expected = hmac.new(secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.lower(), signature_header.strip().lower())


def process_viber_webhook(raw_body: bytes, signature_header: str) -> dict:
    """Safely process Viber webhook callbacks with signature validation and deduplication."""
    if not verify_viber_webhook_signature(raw_body, signature_header):
        raise AuthenticationError('Invalid Viber webhook signature.')
    try:
        payload = json.loads(raw_body.decode('utf-8'))
    except Exception as exc:
        raise ValidationError('Invalid Viber webhook JSON payload.') from exc

    event_type = str(payload.get('event', 'unknown'))
    event_id = str(payload.get('message_token') or f"{event_type}:{payload.get('timestamp', '')}")
    sender_id = str((payload.get('sender') or {}).get('id', '') or payload.get('user_id', ''))

    try:
        with transaction.atomic():
            ViberWebhookEvent.objects.create(
                event_id=event_id,
                event_type=event_type,
                sender_id=sender_id,
                payload=payload,
            )
    except IntegrityError:
        return {'status': 'duplicate_ignored', 'event_id': event_id}

    # Never allow arbitrary Viber messages to mutate payment or order statuses.
    return {'status': 'processed', 'event_id': event_id, 'event_type': event_type}


def notify_customer(order, *, event_type: str, title: str, message: str) -> None:
    """Create in-app notification for registered customers and attempt email if configured."""
    store_settings = StoreSettings.get_solo()
    if order.user_id:
        CustomerNotification.objects.create(
            user=order.user,
            order=order,
            title=title,
            message=message,
        )

    if store_settings.email_notify_customer and order.customer_email:
        idemp_key = f'email:{event_type}:{order.order_number}:{int(timezone.now().timestamp())}'
        log = NotificationLog.objects.create(
            order=order,
            recipient=order.customer_email,
            channel=NotificationLog.CHANNEL_EMAIL,
            message_type=event_type,
            idempotency_key=idemp_key,
            rendered_message=message,
            status=NotificationLog.STATUS_PENDING,
        )
        try:
            log.attempt_count += 1
            sent_count = send_mail(
                subject=f'[{store_settings.store_name}] {title} (#{order.order_number})',
                message=message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[order.customer_email],
                fail_silently=False,
            )
            if sent_count > 0:
                log.status = NotificationLog.STATUS_SENT
                log.sent_at = timezone.now()
            else:
                log.status = NotificationLog.STATUS_FAILED
                log.error_message = 'Email backend returned 0 sent messages.'
            log.save(update_fields=['attempt_count', 'status', 'sent_at', 'error_message'])
        except Exception as exc:
            log.status = NotificationLog.STATUS_FAILED
            log.error_message = str(exc)[:1000]
            log.save(update_fields=['attempt_count', 'status', 'error_message'])
