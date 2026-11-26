"""Ninja Van Myanmar shipping provider abstraction, manual/API booking, tracking, and webhooks."""

from datetime import date
import hashlib
import hmac
import json
import urllib.error
import urllib.request
from decimal import Decimal
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.exceptions import AuthenticationError, BusinessRuleError, NotFoundError, ValidationError
from core.models import StoreSettings
from core.services import record_audit_log
from notifications.services import notify_customer, send_viber_manager_notification
from orders.models import Order
from orders.services import transition_order_status
from .models import DeliveryZone, Shipment, ShipmentTrackingEvent

SHIPMENT_TO_ORDER_STATUS = {
    Shipment.STATUS_PENDING_PICKUP: None,
    Shipment.STATUS_PICKED_UP: Order.STATUS_SHIPPED,
    Shipment.STATUS_IN_TRANSIT: Order.STATUS_SHIPPED,
    Shipment.STATUS_OUT_FOR_DELIVERY: Order.STATUS_OUT_FOR_DELIVERY,
    Shipment.STATUS_DELIVERED: Order.STATUS_DELIVERED,
    Shipment.STATUS_DELIVERY_FAILED: Order.STATUS_DELIVERY_FAILED,
    Shipment.STATUS_RETURN_TO_ORIGIN: Order.STATUS_RETURNED,
}


class NinjaVanProvider:
    """Provider abstraction for Ninja Van Myanmar (supports Manual Mode and Official API Mode)."""

    def __init__(self):
        self.base_url = getattr(settings, 'NINJAVAN_BASE_URL', 'https://api.ninjavan.co/mm').rstrip('/')
        self.client_id = getattr(settings, 'NINJAVAN_CLIENT_ID', '')
        self.client_secret = getattr(settings, 'NINJAVAN_CLIENT_SECRET', '')

    def is_api_configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    def _get_oauth_token(self) -> str:
        if not self.is_api_configured():
            raise BusinessRuleError('Ninja Van API credentials (NINJAVAN_CLIENT_ID / NINJAVAN_CLIENT_SECRET) are not configured.')
        url = f'{self.base_url}/2.0/oauth/access_token'
        payload = json.dumps({
            'client_id': self.client_id,
            'client_secret': self.client_secret,
            'grant_type': 'client_credentials',
        }).encode('utf-8')
        req = urllib.request.Request(url, data=payload, headers={'Content-Type': 'application/json'}, method='POST')
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = json.loads(resp.read().decode('utf-8'))
            return data['access_token']
        except Exception as exc:
            raise BusinessRuleError(f'Ninja Van OAuth failed: {exc}') from exc

    def create_api_order(self, order: Order, *, weight_grams: int, dimensions_cm: str = '') -> dict:
        token = self._get_oauth_token()
        addr = order.shipping_address_snapshot or {}
        url = f'{self.base_url}/4.1/orders'
        payload_dict = {
            'service_type': 'Parcel',
            'service_level': 'Standard',
            'requested_tracking_number': order.order_number,
            'reference': {'merchant_order_number': order.order_number},
            'to': {
                'name': order.customer_name,
                'phone_number': order.customer_phone,
                'email': order.customer_email or None,
                'address': {
                    'address1': addr.get('address_line1', ''),
                    'address2': addr.get('address_line2', ''),
                    'area': addr.get('township', ''),
                    'city': addr.get('city', 'Yangon'),
                    'country': 'MM',
                    'postcode': addr.get('postal_code', '11181'),
                },
            },
            'parcel_job': {
                'is_pickup_required': True,
                'cash_on_delivery': float(order.grand_total) if order.payment_method == Order.METHOD_COD else 0,
                'dimensions': {'weight': round(max(0.1, weight_grams / 1000.0), 2)},
            },
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload_dict).encode('utf-8'),
            headers={'Content-Type': 'application/json', 'Authorization': f'Bearer {token}'},
            method='POST',
        )
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                return json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode('utf-8', errors='ignore')
            raise BusinessRuleError(f'Ninja Van API error {exc.code}: {body}') from exc
        except Exception as exc:
            raise BusinessRuleError(f'Ninja Van API connection failed: {exc}') from exc


def serialize_shipment(shipment: Shipment) -> dict:
    return {
        'id': shipment.id,
        'order_number': shipment.order.order_number,
        'provider': shipment.provider,
        'booking_mode': shipment.booking_mode,
        'tracking_id': shipment.tracking_id,
        'awb_number': shipment.awb_number,
        'tracking_url': shipment.tracking_url,
        'label_url': shipment.label_url,
        'status': shipment.status,
        'parcel_weight_grams': shipment.parcel_weight_grams,
        'dimensions_cm': shipment.dimensions_cm,
        'delivery_cost': str(shipment.delivery_cost),
        'booking_date': shipment.booking_date.isoformat() if shipment.booking_date else None,
        'pickup_date': shipment.pickup_date.isoformat() if shipment.pickup_date else None,
        'shipping_notes': shipment.shipping_notes,
        'events': [
            {
                'id': ev.id,
                'status': ev.status,
                'description': ev.description,
                'location': ev.location,
                'event_time': ev.event_time.isoformat(),
            }
            for ev in shipment.tracking_events.all()
        ],
        'created_at': shipment.created_at.isoformat(),
    }


@transaction.atomic
def create_shipment_for_order(order: Order, data: dict, *, actor, request=None) -> Shipment:
    """Create a Ninja Van Myanmar shipment in MANUAL mode (default) or API mode."""
    if order.order_status not in (Order.STATUS_CONFIRMED, Order.STATUS_PROCESSING, Order.STATUS_PACKED):
        raise BusinessRuleError(
            f'Order #{order.order_number} must be CONFIRMED, PROCESSING, or PACKED before creating a shipment (current: {order.order_status}).'
        )
    if order.payment_method == Order.METHOD_KBZPAY and order.payment_status != 'PAID':
        raise BusinessRuleError('Cannot create shipment for an unpaid KBZPay order.')

    cfg = StoreSettings.get_solo()
    mode = (data.get('booking_mode') or cfg.ninjavan_mode or Shipment.MODE_MANUAL).upper()
    if mode not in (Shipment.MODE_MANUAL, Shipment.MODE_API):
        raise ValidationError('booking_mode must be MANUAL or API.')

    weight_grams = int(data.get('parcel_weight_grams') or sum(i.quantity * 300 for i in order.items.all()) or 500)
    dimensions_cm = (data.get('dimensions_cm') or '').strip()
    delivery_cost = Decimal(str(data.get('delivery_cost') if data.get('delivery_cost') is not None else order.shipping_fee))
    notes = (data.get('shipping_notes') or '').strip()
    booking_date_val = data.get('booking_date') or date.today()

    if mode == Shipment.MODE_MANUAL:
        tracking_id = (data.get('tracking_id') or '').strip()
        if not tracking_id:
            raise ValidationError('tracking_id is required for manual Ninja Van shipment booking.')
        if len(tracking_id) < 4:
            raise ValidationError('tracking_id looks invalid (too short).')
        awb_number = (data.get('awb_number') or tracking_id).strip()
        tracking_url = (data.get('tracking_url') or f'https://www.ninjavan.co/en-mm/tracking?id={tracking_id}').strip()
        raw_response = {'mode': 'MANUAL', 'note': 'Manually entered by shop manager'}
    else:
        provider = NinjaVanProvider()
        api_resp = provider.create_api_order(order, weight_grams=weight_grams, dimensions_cm=dimensions_cm)
        tracking_id = str(api_resp.get('tracking_number') or '')
        if not tracking_id:
            raise BusinessRuleError('Ninja Van API did not return a tracking number.')
        awb_number = tracking_id
        tracking_url = f'https://www.ninjavan.co/en-mm/tracking?id={tracking_id}'
        raw_response = api_resp

    shipment = Shipment.objects.create(
        order=order,
        provider=Shipment.PROVIDER_NINJAVAN,
        booking_mode=mode,
        tracking_id=tracking_id,
        awb_number=awb_number,
        tracking_url=tracking_url,
        status=Shipment.STATUS_CREATED,
        parcel_weight_grams=weight_grams,
        dimensions_cm=dimensions_cm,
        delivery_cost=delivery_cost,
        booking_date=booking_date_val,
        shipping_notes=notes,
        raw_response=raw_response,
        created_by=actor,
    )
    ShipmentTrackingEvent.objects.create(
        shipment=shipment,
        status=Shipment.STATUS_CREATED,
        description=f'Shipment created ({mode} mode) with Ninja Van Tracking ID: {tracking_id}.',
        location='Yangon Dispatch',
        event_time=timezone.now(),
    )

    # Advance order to PACKED -> SHIPPED if mark_shipped requested
    if order.order_status in (Order.STATUS_CONFIRMED, Order.STATUS_PROCESSING):
        transition_order_status(order, Order.STATUS_PACKED, actor=actor, note='Auto-marked packed for shipment.', request=request)
    if bool(data.get('mark_shipped', True)):
        transition_order_status(
            order,
            Order.STATUS_SHIPPED,
            actor=actor,
            note=f'Shipped via Ninja Van Myanmar ({mode}). Tracking ID: {tracking_id}',
            request=request,
        )

    record_audit_log(
        action='SHIPMENT_CREATED',
        entity_type='Shipment',
        entity_id=shipment.id,
        actor=actor,
        new_state={'order_number': order.order_number, 'booking_mode': mode, 'tracking_id': tracking_id},
        request=request,
    )
    notify_customer(
        order,
        event_type='TRACKING_AVAILABLE',
        title='Your Order Has Shipped!',
        message=f'Order #{order.order_number} has been dispatched via Ninja Van Myanmar. Tracking ID: {tracking_id} ({tracking_url})',
    )
    return shipment


@transaction.atomic
def add_tracking_update(
    shipment: Shipment,
    *,
    status: str,
    description: str = '',
    location: str = '',
    external_event_id: str | None = None,
    raw_payload: dict | None = None,
    actor=None,
    request=None,
) -> ShipmentTrackingEvent | None:
    valid_statuses = {c[0] for c in Shipment.SHIPMENT_STATUSES}
    if status not in valid_statuses:
        raise ValidationError(f'Invalid shipment status: {status}.')

    if external_event_id:
        if ShipmentTrackingEvent.objects.filter(shipment=shipment, external_event_id=external_event_id).exists():
            return None

    try:
        with transaction.atomic():
            ev = ShipmentTrackingEvent.objects.create(
                shipment=shipment,
                external_event_id=external_event_id,
                status=status,
                description=description or status.replace('_', ' ').title(),
                location=location,
                event_time=timezone.now(),
                raw_payload=raw_payload or {},
            )
    except IntegrityError:
        return None

    prev_status = shipment.status
    shipment.status = status
    shipment.save(update_fields=['status', 'updated_at'])

    mapped_order_status = SHIPMENT_TO_ORDER_STATUS.get(status)
    if mapped_order_status and shipment.order.order_status != mapped_order_status:
        try:
            transition_order_status(
                shipment.order,
                mapped_order_status,
                actor=actor,
                note=f'Ninja Van update ({status}): {description}',
                request=request,
            )
        except BusinessRuleError:
            pass

    if status in (Shipment.STATUS_DELIVERY_FAILED, Shipment.STATUS_RETURN_TO_ORIGIN):
        send_viber_manager_notification(
            shipment.order,
            message_type=f'DELIVERY_{status}',
            custom_text=f'555 DELIVERY ALERT\nOrder #{shipment.order.order_number} (Tracking: {shipment.tracking_id}) status: {status}. {description}',
        )

    record_audit_log(
        action='SHIPMENT_STATUS_UPDATED',
        entity_type='Shipment',
        entity_id=shipment.id,
        actor=actor,
        previous_state={'status': prev_status},
        new_state={'status': status, 'location': location},
        request=request,
    )
    return ev


def verify_ninjavan_webhook_signature(raw_body: bytes, signature_header: str) -> bool:
    """Verify Ninja Van X-NinjaVan-Hmac-SHA256 signature (base64 or hex)."""
    secret = getattr(settings, 'NINJAVAN_WEBHOOK_SECRET', '')
    if not secret or not signature_header:
        return False
    import base64
    digest = hmac.new(secret.encode('utf-8'), raw_body, hashlib.sha256).digest()
    b64_expected = base64.b64encode(digest).decode('utf-8')
    hex_expected = digest.hex()
    sig = signature_header.strip()
    return hmac.compare_digest(b64_expected, sig) or hmac.compare_digest(hex_expected.lower(), sig.lower())


def process_ninjavan_webhook(raw_body: bytes, signature_header: str) -> dict:
    if not verify_ninjavan_webhook_signature(raw_body, signature_header):
        raise AuthenticationError('Invalid Ninja Van webhook signature.')
    try:
        payload = json.loads(raw_body.decode('utf-8'))
    except Exception as exc:
        raise ValidationError('Invalid Ninja Van webhook JSON.') from exc

    tracking_id = (payload.get('tracking_id') or payload.get('tracking_number') or '').strip()
    if not tracking_id:
        raise ValidationError('tracking_id missing in webhook payload.')
    shipment = Shipment.objects.select_related('order').filter(tracking_id=tracking_id).first()
    if not shipment:
        raise NotFoundError('Shipment not found for tracking_id.')

    nv_status = str(payload.get('status', '')).upper().replace(' ', '_')
    status_map = {
        'PENDING_PICKUP': Shipment.STATUS_PENDING_PICKUP,
        'PICKED_UP': Shipment.STATUS_PICKED_UP,
        'EN_ROUTE_TO_SORTING_HUB': Shipment.STATUS_IN_TRANSIT,
        'ARRIVED_AT_SORTING_HUB': Shipment.STATUS_IN_TRANSIT,
        'IN_TRANSIT': Shipment.STATUS_IN_TRANSIT,
        'ON_VEHICLE_FOR_DELIVERY': Shipment.STATUS_OUT_FOR_DELIVERY,
        'OUT_FOR_DELIVERY': Shipment.STATUS_OUT_FOR_DELIVERY,
        'COMPLETED': Shipment.STATUS_DELIVERED,
        'DELIVERED': Shipment.STATUS_DELIVERED,
        'CANCELLED': Shipment.STATUS_CANCELLED,
        'RETURNED_TO_SENDER': Shipment.STATUS_RETURN_TO_ORIGIN,
        'RETURN_TO_ORIGIN': Shipment.STATUS_RETURN_TO_ORIGIN,
        'DELIVERY_FAILED': Shipment.STATUS_DELIVERY_FAILED,
        'FIRST_ATTEMPT_DELIVERY_FAILED': Shipment.STATUS_DELIVERY_FAILED,
    }
    mapped_status = status_map.get(nv_status, Shipment.STATUS_IN_TRANSIT)
    event_id = str(payload.get('event_id') or f"{tracking_id}:{nv_status}:{payload.get('timestamp', '')}")

    ev = add_tracking_update(
        shipment,
        status=mapped_status,
        description=str(payload.get('comments') or payload.get('status') or mapped_status),
        location=str(payload.get('location') or ''),
        external_event_id=event_id,
        raw_payload=payload,
    )
    if ev is None:
        return {'status': 'duplicate_ignored', 'event_id': event_id}
    return {'status': 'processed', 'event_id': event_id, 'shipment_status': mapped_status}
