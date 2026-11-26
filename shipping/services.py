"""Local store & courier delivery dispatch, tracking updates, and order sync."""

from datetime import date
from decimal import Decimal
from django.db import IntegrityError, transaction
from django.utils import timezone

from core.exceptions import BusinessRuleError, ValidationError
from core.services import record_audit_log
from notifications.services import notify_customer, send_viber_manager_notification
from orders.models import Order
from orders.services import transition_order_status
from .models import Shipment, ShipmentTrackingEvent

SHIPMENT_TO_ORDER_STATUS = {
    Shipment.STATUS_PENDING_PICKUP: None,
    Shipment.STATUS_PICKED_UP: Order.STATUS_SHIPPED,
    Shipment.STATUS_IN_TRANSIT: Order.STATUS_SHIPPED,
    Shipment.STATUS_OUT_FOR_DELIVERY: Order.STATUS_OUT_FOR_DELIVERY,
    Shipment.STATUS_DELIVERED: Order.STATUS_DELIVERED,
    Shipment.STATUS_DELIVERY_FAILED: Order.STATUS_DELIVERY_FAILED,
    Shipment.STATUS_RETURN_TO_ORIGIN: Order.STATUS_RETURNED,
}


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
    """Create a delivery dispatch record for a confirmed/packed order."""
    if order.order_status not in (Order.STATUS_CONFIRMED, Order.STATUS_PROCESSING, Order.STATUS_PACKED):
        raise BusinessRuleError(
            f'Order #{order.order_number} must be CONFIRMED, PROCESSING, or PACKED before creating a shipment (current: {order.order_status}).'
        )
    if order.payment_method == Order.METHOD_KBZPAY and order.payment_status != 'PAID':
        raise BusinessRuleError('Cannot dispatch an unpaid KBZPay order.')

    tracking_id = (data.get('tracking_id') or '').strip()
    if not tracking_id or len(tracking_id) < 4:
        raise ValidationError('A valid tracking_id / dispatch reference (at least 4 characters) is required.')

    provider_name = (data.get('provider') or Shipment.PROVIDER_LOCAL).strip()[:32]
    weight_grams = int(data.get('parcel_weight_grams') or sum(i.quantity * 300 for i in order.items.all()) or 500)
    dimensions_cm = (data.get('dimensions_cm') or '').strip()
    delivery_cost = Decimal(str(data.get('delivery_cost') if data.get('delivery_cost') is not None else order.shipping_fee))
    notes = (data.get('shipping_notes') or '').strip()
    booking_date_val = data.get('booking_date') or date.today()
    awb_number = (data.get('awb_number') or tracking_id).strip()
    tracking_url = (data.get('tracking_url') or '').strip()

    shipment = Shipment.objects.create(
        order=order,
        provider=provider_name,
        booking_mode=Shipment.MODE_MANUAL,
        tracking_id=tracking_id,
        awb_number=awb_number,
        tracking_url=tracking_url,
        status=Shipment.STATUS_CREATED,
        parcel_weight_grams=weight_grams,
        dimensions_cm=dimensions_cm,
        delivery_cost=delivery_cost,
        booking_date=booking_date_val,
        shipping_notes=notes,
        raw_response={'mode': 'MANUAL'},
        created_by=actor,
    )
    ShipmentTrackingEvent.objects.create(
        shipment=shipment,
        status=Shipment.STATUS_CREATED,
        description=f'Delivery dispatched ({provider_name}) with reference: {tracking_id}.',
        location='Yangon Store Dispatch',
        event_time=timezone.now(),
    )

    if order.order_status in (Order.STATUS_CONFIRMED, Order.STATUS_PROCESSING):
        transition_order_status(order, Order.STATUS_PACKED, actor=actor, note='Auto-marked packed for dispatch.', request=request)
    if bool(data.get('mark_shipped', True)):
        transition_order_status(
            order,
            Order.STATUS_SHIPPED,
            actor=actor,
            note=f'Dispatched ({provider_name}). Tracking ID: {tracking_id}',
            request=request,
        )

    record_audit_log(
        action='SHIPMENT_CREATED',
        entity_type='Shipment',
        entity_id=shipment.id,
        actor=actor,
        new_state={'order_number': order.order_number, 'provider': provider_name, 'tracking_id': tracking_id},
        request=request,
    )
    notify_customer(
        order,
        event_type='TRACKING_AVAILABLE',
        title='Your Order Has Shipped!',
        message=f'Order #{order.order_number} has been dispatched. Tracking / Dispatch ID: {tracking_id}.',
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
                note=f'Delivery update ({status}): {description}',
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
