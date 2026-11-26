"""Return requests, exchanges, and bounded refund services."""

from decimal import Decimal
from django.db import transaction
from django.utils import timezone

from core.exceptions import BusinessRuleError, NotFoundError, ValidationError
from core.models import StoreSettings
from core.services import record_audit_log
from core.uploads import validate_and_sanitize_image
from notifications.services import notify_customer
from orders.models import Order, OrderItem
from orders.services import transition_order_status
from payments.models import Payment, PaymentEvent
from shop.models import ProductVariant
from shop.services import reserve_stock_for_variant, commit_reserved_stock, restore_sold_stock
from .models import Refund, ReturnItem, ReturnRequest


def serialize_return_request(req: ReturnRequest) -> dict:
    return {
        'id': req.id,
        'return_number': req.return_number,
        'order_number': req.order.order_number,
        'request_type': req.request_type,
        'status': req.status,
        'reason': req.reason,
        'description': req.description,
        'evidence_image_url': req.evidence_image.url if req.evidence_image else None,
        'pickup_tracking_id': req.pickup_tracking_id,
        'received_condition': req.received_condition,
        'restore_stock_on_receive': req.restore_stock_on_receive,
        'admin_notes': req.admin_notes,
        'items': [
            {
                'id': ri.id,
                'order_item_id': ri.order_item_id,
                'product_name': ri.order_item.product_name_snapshot,
                'quantity': ri.quantity,
                'exchange_variant_id': ri.exchange_variant_id,
                'refund_amount': str(ri.refund_amount),
            }
            for ri in req.items.select_related('order_item')
        ],
        'created_at': req.created_at.isoformat(),
    }


def serialize_refund(ref: Refund) -> dict:
    return {
        'id': ref.id,
        'refund_number': ref.refund_number,
        'order_number': ref.order.order_number,
        'payment_id': ref.payment_id,
        'return_number': ref.return_request.return_number if ref.return_request else None,
        'amount': str(ref.amount),
        'status': ref.status,
        'method': ref.method,
        'transaction_reference': ref.transaction_reference,
        'notes': ref.notes,
        'completed_at': ref.completed_at.isoformat() if ref.completed_at else None,
        'created_at': ref.created_at.isoformat(),
    }


@transaction.atomic
def create_return_request(order: Order, data: dict, *, user=None, evidence_file=None, request=None) -> ReturnRequest:
    if order.order_status != Order.STATUS_DELIVERED:
        raise BusinessRuleError('Returns or exchanges can only be requested for DELIVERED orders.')

    cfg = StoreSettings.get_solo()
    if order.delivered_at:
        age_days = (timezone.now() - order.delivered_at).days
        if age_days > cfg.return_window_days:
            raise BusinessRuleError(f'Return window of {cfg.return_window_days} days has expired.')

    req_type = (data.get('request_type') or ReturnRequest.TYPE_RETURN).upper()
    if req_type not in (ReturnRequest.TYPE_RETURN, ReturnRequest.TYPE_EXCHANGE):
        raise ValidationError('request_type must be RETURN or EXCHANGE.')
    reason = (data.get('reason') or '').strip()
    if not reason:
        raise ValidationError('reason is required.')

    items_payload = data.get('items') or []
    if not items_payload:
        raise ValidationError('Select at least one order item to return or exchange.')

    sanitized_img = validate_and_sanitize_image(evidence_file, prefix=f'ret_{order.order_number}') if evidence_file else None
    seq = ReturnRequest.objects.count() + 1
    ret_num = f'RET-{timezone.localtime().year}-{seq:04d}'
    while ReturnRequest.objects.filter(return_number=ret_num).exists():
        seq += 1
        ret_num = f'RET-{timezone.localtime().year}-{seq:04d}'

    ret_req = ReturnRequest.objects.create(
        return_number=ret_num,
        order=order,
        user=user if (user and getattr(user, 'is_authenticated', False)) else order.user,
        request_type=req_type,
        status=ReturnRequest.STATUS_REQUESTED,
        reason=reason,
        description=(data.get('description') or '').strip(),
        evidence_image=sanitized_img,
    )

    for entry in items_payload:
        oi = OrderItem.objects.select_related('product').filter(id=entry.get('order_item_id'), order=order).first()
        if not oi:
            raise NotFoundError('Order item not found.')
        if oi.product and not oi.product.is_returnable:
            raise BusinessRuleError(f'{oi.product_name_snapshot} is non-returnable per store policy.')
        qty = int(entry.get('quantity') or 1)
        if qty <= 0 or qty > oi.quantity:
            raise ValidationError(f'Invalid return quantity for {oi.product_name_snapshot}.')

        ex_variant = None
        if req_type == ReturnRequest.TYPE_EXCHANGE:
            ex_id = entry.get('exchange_variant_id')
            ex_variant = ProductVariant.objects.select_related('inventory').filter(id=ex_id, is_active=True).first()
            if not ex_variant:
                raise ValidationError('Valid exchange_variant_id is required for exchange items.')
            inv = getattr(ex_variant, 'inventory', None)
            if not inv or inv.available_qty < qty:
                raise BusinessRuleError('Selected exchange variant does not have enough stock.')

        per_unit_net = (oi.line_total - oi.discount_amount) / oi.quantity
        refund_amt = (per_unit_net * qty).quantize(Decimal('0.01')) if req_type == ReturnRequest.TYPE_RETURN else Decimal('0.00')
        ReturnItem.objects.create(
            return_request=ret_req,
            order_item=oi,
            quantity=qty,
            exchange_variant=ex_variant,
            refund_amount=refund_amt,
        )

    transition_order_status(order, Order.STATUS_RETURN_REQUESTED, actor=user, note=f'{req_type} requested ({ret_num}).', request=request)
    record_audit_log(
        action='RETURN_REQUESTED',
        entity_type='ReturnRequest',
        entity_id=ret_num,
        actor=user,
        new_state={'request_type': req_type, 'order_number': order.order_number},
        request=request,
    )
    return ret_req


@transaction.atomic
def update_return_request(ret_req: ReturnRequest, *, action: str, admin_notes: str = '', restore_stock: bool = True, pickup_tracking_id: str = '', received_condition: str = '', manager, request=None) -> ReturnRequest:
    ret_req = ReturnRequest.objects.select_for_update().select_related('order').get(pk=ret_req.pk)
    action = action.upper()
    now = timezone.now()

    if action == 'APPROVE':
        if ret_req.status != ReturnRequest.STATUS_REQUESTED:
            raise BusinessRuleError('Only REQUESTED returns can be approved.')
        ret_req.status = ReturnRequest.STATUS_APPROVED
        ret_req.reviewed_by = manager
        ret_req.reviewed_at = now
        ret_req.admin_notes = admin_notes
        ret_req.save()
        notify_customer(
            ret_req.order,
            event_type='RETURN_APPROVED',
            title='Return / Exchange Approved',
            message=f'Your {ret_req.request_type.lower()} request {ret_req.return_number} for Order #{ret_req.order.order_number} has been approved.',
        )
    elif action == 'REJECT':
        if ret_req.status != ReturnRequest.STATUS_REQUESTED:
            raise BusinessRuleError('Only REQUESTED returns can be rejected.')
        ret_req.status = ReturnRequest.STATUS_REJECTED
        ret_req.reviewed_by = manager
        ret_req.reviewed_at = now
        ret_req.admin_notes = admin_notes
        ret_req.save()
        transition_order_status(ret_req.order, Order.STATUS_DELIVERED, actor=manager, note=f'Return {ret_req.return_number} rejected: {admin_notes}', request=request)
    elif action == 'MARK_RECEIVED':
        if ret_req.status not in (ReturnRequest.STATUS_APPROVED, ReturnRequest.STATUS_PICKUP_SCHEDULED):
            raise BusinessRuleError('Return must be approved before marking received.')
        ret_req.status = ReturnRequest.STATUS_RECEIVED
        ret_req.received_condition = received_condition or 'Good'
        ret_req.restore_stock_on_receive = restore_stock
        if pickup_tracking_id:
            ret_req.pickup_tracking_id = pickup_tracking_id
        ret_req.save()
        if restore_stock:
            from branches.services import restore_branch_sold_stock
            for item in ret_req.items.select_related('order_item'):
                if item.order_item.variant_id:
                    if ret_req.order.fulfillment_branch:
                        restore_branch_sold_stock(
                            ret_req.order.fulfillment_branch,
                            item.order_item.variant_id,
                            item.quantity,
                            reference_id=ret_req.return_number,
                            actor=manager,
                            notes=f'Restored from {ret_req.return_number}',
                        )
                    else:
                        restore_sold_stock(
                            item.order_item.variant_id,
                            item.quantity,
                            reference_id=ret_req.return_number,
                            actor=manager,
                            notes=f'Restored from {ret_req.return_number}',
                        )
        transition_order_status(ret_req.order, Order.STATUS_RETURNED, actor=manager, note=f'Returned parcel received ({ret_req.return_number}).', request=request)
    elif action == 'COMPLETE':
        if ret_req.status != ReturnRequest.STATUS_RECEIVED:
            raise BusinessRuleError('Return/exchange must be RECEIVED before completion.')
        if ret_req.request_type == ReturnRequest.TYPE_EXCHANGE:
            from branches.services import commit_branch_stock, reserve_branch_stock
            for item in ret_req.items.all():
                if item.exchange_variant_id:
                    if ret_req.order.fulfillment_branch:
                        reserve_branch_stock(ret_req.order.fulfillment_branch, item.exchange_variant_id, item.quantity, order_number=ret_req.order.order_number, actor=manager)
                        commit_branch_stock(ret_req.order.fulfillment_branch, item.exchange_variant_id, item.quantity, order_number=ret_req.order.order_number, actor=manager)
                    else:
                        reserve_stock_for_variant(item.exchange_variant_id, item.quantity, order_number=ret_req.order.order_number, actor=manager)
                        commit_reserved_stock(item.exchange_variant_id, item.quantity, order_number=ret_req.order.order_number, actor=manager)
        ret_req.status = ReturnRequest.STATUS_COMPLETED
        ret_req.save()
    else:
        raise ValidationError('Unsupported return action. Use APPROVE, REJECT, MARK_RECEIVED, or COMPLETE.')

    record_audit_log(
        action=f'RETURN_{action}',
        entity_type='ReturnRequest',
        entity_id=ret_req.return_number,
        actor=manager,
        new_state={'status': ret_req.status},
        notes=admin_notes,
        request=request,
    )
    return ret_req


@transaction.atomic
def initiate_refund(
    order: Order,
    *,
    amount,
    method: str = Refund.METHOD_KBZPAY,
    return_request: ReturnRequest | None = None,
    notes: str = '',
    manager,
    request=None,
) -> Refund:
    """Create a refund strictly bounded by payment.refundable_amount and return policy."""
    payment = Payment.objects.select_for_update().filter(order=order).order_by('-created_at').first()
    if not payment or payment.status not in (
        Payment.STATUS_PAID,
        Payment.STATUS_PARTIALLY_REFUNDED,
        Payment.STATUS_REFUND_PENDING,
    ):
        raise BusinessRuleError('Order does not have a paid payment eligible for refund.')

    if order.order_status == Order.STATUS_DELIVERED and return_request is None:
        raise BusinessRuleError('Delivered orders require an approved/received ReturnRequest before refunding.')
    if return_request and return_request.status not in (ReturnRequest.STATUS_RECEIVED, ReturnRequest.STATUS_COMPLETED):
        raise BusinessRuleError('Returned items must be received before issuing a refund.')

    try:
        refund_amt = Decimal(str(amount))
    except Exception as exc:
        raise ValidationError('Valid refund amount is required.') from exc
    if refund_amt <= 0:
        raise ValidationError('Refund amount must be positive.')

    pending_total = sum(
        r.amount for r in Refund.objects.filter(payment=payment, status__in=[Refund.STATUS_PENDING, Refund.STATUS_PROCESSING])
    )
    available_to_refund = payment.refundable_amount - pending_total
    if refund_amt > available_to_refund:
        raise BusinessRuleError(
            f'Refund amount ({refund_amt} MMK) exceeds remaining refundable amount ({available_to_refund} MMK).'
        )

    seq = Refund.objects.count() + 1
    ref_num = f'RFD-{timezone.localtime().year}-{seq:04d}'
    while Refund.objects.filter(refund_number=ref_num).exists():
        seq += 1
        ref_num = f'RFD-{timezone.localtime().year}-{seq:04d}'

    refund = Refund.objects.create(
        refund_number=ref_num,
        order=order,
        payment=payment,
        return_request=return_request,
        amount=refund_amt,
        status=Refund.STATUS_PENDING,
        method=method,
        notes=notes,
        initiated_by=manager,
    )
    payment.status = Payment.STATUS_REFUND_PENDING
    payment.save(update_fields=['status', 'updated_at'])
    order.payment_status = Payment.STATUS_REFUND_PENDING
    if order.order_status in (Order.STATUS_DELIVERED, Order.STATUS_RETURNED):
        transition_order_status(order, Order.STATUS_REFUND_PENDING, actor=manager, note=f'Refund {ref_num} initiated.', request=request)
    else:
        order.save(update_fields=['payment_status', 'updated_at'])

    notify_customer(
        order,
        event_type='REFUND_INITIATED',
        title='Refund Initiated',
        message=f'Refund {ref_num} of {int(refund_amt):,} MMK for Order #{order.order_number} has been initiated.',
    )
    record_audit_log(
        action='REFUND_INITIATED',
        entity_type='Refund',
        entity_id=ref_num,
        actor=manager,
        new_state={'amount': str(refund_amt), 'order_number': order.order_number},
        request=request,
    )
    return refund


@transaction.atomic
def complete_refund(refund: Refund, *, transaction_reference: str, notes: str = '', manager, request=None) -> Refund:
    refund = Refund.objects.select_for_update().select_related('payment', 'order').get(pk=refund.pk)
    if refund.status == Refund.STATUS_COMPLETED:
        raise BusinessRuleError('Refund is already completed.')
    if not (transaction_reference or '').strip():
        raise ValidationError('transaction_reference is required to complete a refund.')

    payment = Payment.objects.select_for_update().get(pk=refund.payment_id)
    if refund.amount > payment.refundable_amount:
        raise BusinessRuleError('Refund exceeds remaining refundable amount.')

    now = timezone.now()
    refund.status = Refund.STATUS_COMPLETED
    refund.transaction_reference = transaction_reference.strip()
    refund.completed_by = manager
    refund.completed_at = now
    if notes:
        refund.notes = notes
    refund.save()

    payment.refunded_amount += refund.amount
    prev_pay_status = payment.status
    if payment.refunded_amount >= payment.verified_amount:
        payment.status = Payment.STATUS_REFUNDED
    else:
        payment.status = Payment.STATUS_PARTIALLY_REFUNDED
    payment.save(update_fields=['refunded_amount', 'status', 'updated_at'])

    PaymentEvent.objects.create(
        payment=payment,
        event_type='REFUND_COMPLETED',
        previous_status=prev_pay_status,
        new_status=payment.status,
        amount=refund.amount,
        actor=manager,
        reference=refund.transaction_reference,
        notes=notes,
    )

    order = refund.order
    order.payment_status = payment.status
    order.save(update_fields=['payment_status', 'updated_at'])
    if payment.status == Payment.STATUS_REFUNDED and order.order_status == Order.STATUS_REFUND_PENDING:
        transition_order_status(order, Order.STATUS_REFUNDED, actor=manager, note=f'Refund {refund.refund_number} completed.', request=request)

    notify_customer(
        order,
        event_type='REFUND_COMPLETED',
        title='Refund Completed',
        message=f'Refund {refund.refund_number} of {int(refund.amount):,} MMK has been transferred (Ref: {refund.transaction_reference}).',
    )
    record_audit_log(
        action='REFUND_COMPLETED',
        entity_type='Refund',
        entity_id=refund.refund_number,
        actor=manager,
        new_state={'amount': str(refund.amount), 'payment_status': payment.status},
        request=request,
    )
    return refund
