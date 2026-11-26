"""Manual KBZPay & COD payment submission, verification, rejection, and audit services."""

from decimal import Decimal
from django.db import transaction
from django.utils import timezone

from core.exceptions import BusinessRuleError, ConflictError, NotFoundError, ValidationError
from core.services import record_audit_log
from core.uploads import validate_and_sanitize_image
from notifications.services import notify_customer, send_viber_manager_notification
from orders.models import Order, OrderStatusHistory, StockReservation
from shop.services import commit_reserved_stock
from .models import Payment, PaymentEvent

ALLOWED_PAYMENT_TRANSITIONS = {
    Payment.STATUS_UNPAID: {Payment.STATUS_PAYMENT_SUBMITTED, Payment.STATUS_VERIFYING, Payment.STATUS_PAID, Payment.STATUS_CANCELLED},
    Payment.STATUS_PAYMENT_SUBMITTED: {Payment.STATUS_VERIFYING, Payment.STATUS_PAID, Payment.STATUS_REJECTED, Payment.STATUS_CANCELLED},
    Payment.STATUS_VERIFYING: {Payment.STATUS_PAID, Payment.STATUS_REJECTED, Payment.STATUS_CANCELLED},
    Payment.STATUS_REJECTED: {Payment.STATUS_PAYMENT_SUBMITTED, Payment.STATUS_VERIFYING, Payment.STATUS_PAID, Payment.STATUS_CANCELLED},
    Payment.STATUS_PAID: {Payment.STATUS_REFUND_PENDING, Payment.STATUS_PARTIALLY_REFUNDED, Payment.STATUS_REFUNDED},
    Payment.STATUS_REFUND_PENDING: {Payment.STATUS_PARTIALLY_REFUNDED, Payment.STATUS_REFUNDED, Payment.STATUS_PAID},
    Payment.STATUS_PARTIALLY_REFUNDED: {Payment.STATUS_REFUND_PENDING, Payment.STATUS_REFUNDED},
    Payment.STATUS_REFUNDED: set(),
    Payment.STATUS_CANCELLED: set(),
}


def serialize_payment(payment: Payment) -> dict:
    return {
        'id': payment.id,
        'order_number': payment.order.order_number,
        'method': payment.method,
        'status': payment.status,
        'expected_amount': str(payment.expected_amount),
        'submitted_amount': str(payment.submitted_amount) if payment.submitted_amount is not None else None,
        'verified_amount': str(payment.verified_amount),
        'refunded_amount': str(payment.refunded_amount),
        'refundable_amount': str(payment.refundable_amount),
        'customer_reference': payment.customer_reference,
        'transaction_reference': payment.transaction_reference,
        'proof_image_url': payment.proof_image.url if payment.proof_image else None,
        'submitted_at': payment.submitted_at.isoformat() if payment.submitted_at else None,
        'verified_by': payment.verified_by.username if payment.verified_by else None,
        'verified_at': payment.verified_at.isoformat() if payment.verified_at else None,
        'rejection_reason': payment.rejection_reason,
        'notes': payment.notes,
        'created_at': payment.created_at.isoformat(),
    }


def _assert_payment_transition(current_status: str, new_status: str) -> None:
    if new_status not in ALLOWED_PAYMENT_TRANSITIONS.get(current_status, set()):
        raise BusinessRuleError(f'Invalid payment status transition: {current_status} -> {new_status}.')


@transaction.atomic
def submit_customer_payment(
    order: Order,
    *,
    customer_reference: str = '',
    submitted_amount=None,
    proof_file=None,
    notes: str = '',
    actor=None,
    request=None,
) -> Payment:
    """Customer submits KBZPay transfer details/screenshot. Never marks payment as PAID."""
    if order.order_status == Order.STATUS_CANCELLED:
        raise BusinessRuleError('Cannot submit payment for a cancelled order.')
    if order.payment_method != Order.METHOD_KBZPAY:
        raise BusinessRuleError('Payment proof submission is only applicable for KBZPay orders.')

    payment = Payment.objects.select_for_update().filter(order=order).order_by('-created_at').first()
    if not payment:
        raise NotFoundError('Payment record not found for this order.')
    if payment.status == Payment.STATUS_PAID:
        raise ConflictError('This order has already been paid.')

    _assert_payment_transition(payment.status, Payment.STATUS_PAYMENT_SUBMITTED)

    if not (customer_reference or '').strip() and proof_file is None:
        raise ValidationError('Please provide a KBZPay transaction reference or upload a payment screenshot.')

    parsed_amount = payment.expected_amount
    if submitted_amount is not None and str(submitted_amount).strip() != '':
        try:
            parsed_amount = Decimal(str(submitted_amount))
        except Exception as exc:
            raise ValidationError('Invalid submitted_amount.') from exc
        if parsed_amount <= 0:
            raise ValidationError('submitted_amount must be positive.')

    if proof_file is not None:
        payment.proof_image = validate_and_sanitize_image(proof_file, prefix=f'proof_{order.order_number}')

    prev_status = payment.status
    payment.status = Payment.STATUS_PAYMENT_SUBMITTED
    payment.customer_reference = (customer_reference or '').strip()[:120]
    payment.submitted_amount = parsed_amount
    payment.submitted_at = timezone.now()
    if notes:
        payment.notes = notes
    payment.save()

    prev_order_status = order.order_status
    order.payment_status = Payment.STATUS_PAYMENT_SUBMITTED
    if order.order_status == Order.STATUS_PENDING_PAYMENT:
        order.order_status = Order.STATUS_PAYMENT_VERIFICATION
        OrderStatusHistory.objects.create(
            order=order,
            from_status=prev_order_status,
            to_status=order.order_status,
            changed_by=actor if (actor and getattr(actor, 'is_authenticated', False)) else None,
            note='Customer submitted KBZPay payment proof/reference. Awaiting manager verification.',
        )
    order.save(update_fields=['payment_status', 'order_status', 'updated_at'])

    PaymentEvent.objects.create(
        payment=payment,
        event_type='CUSTOMER_SUBMITTED',
        previous_status=prev_status,
        new_status=payment.status,
        amount=parsed_amount,
        actor=actor if (actor and getattr(actor, 'is_authenticated', False)) else None,
        reference=payment.customer_reference,
        notes=notes or 'Customer submitted payment proof; manual verification required.',
    )

    record_audit_log(
        action='PAYMENT_SUBMITTED',
        entity_type='Payment',
        entity_id=payment.id,
        actor=actor,
        previous_state={'status': prev_status},
        new_state={'status': payment.status, 'customer_reference': payment.customer_reference},
        request=request,
    )
    notify_customer(
        order,
        event_type='PAYMENT_SUBMITTED',
        title='Payment Submission Received',
        message=f'Thank you! We received your KBZPay payment submission for Order #{order.order_number}. Our shop manager will verify receipt shortly.',
    )
    return payment


@transaction.atomic
def verify_payment(
    payment_id: int,
    *,
    received_amount,
    transaction_reference: str,
    notes: str = '',
    allow_partial: bool = False,
    manager,
    request=None,
) -> Payment:
    """Manual verification by an authorized shop manager after confirming real money receipt."""
    payment = Payment.objects.select_for_update().select_related('order').filter(id=payment_id).first()
    if not payment:
        raise NotFoundError('Payment not found.')

    order = Order.objects.select_for_update().get(pk=payment.order_id)
    if order.order_status == Order.STATUS_CANCELLED:
        raise BusinessRuleError('Cannot verify payment on a cancelled order.')
    if payment.status == Payment.STATUS_PAID:
        raise ConflictError('Payment has already been verified and marked as PAID.')

    _assert_payment_transition(payment.status, Payment.STATUS_PAID)

    try:
        actual_amount = Decimal(str(received_amount))
    except Exception as exc:
        raise ValidationError('Valid received_amount is required.') from exc
    if actual_amount <= 0:
        raise ValidationError('received_amount must be greater than 0.')

    tx_ref = (transaction_reference or '').strip()
    if not tx_ref:
        raise ValidationError('transaction_reference is required to verify payment.')

    if actual_amount != payment.expected_amount and not allow_partial:
        raise BusinessRuleError(
            f'Received amount ({actual_amount} MMK) does not match expected amount ({payment.expected_amount} MMK).'
        )

    prev_status = payment.status
    now = timezone.now()
    payment.status = Payment.STATUS_PAID
    payment.verified_amount = actual_amount
    payment.transaction_reference = tx_ref
    payment.verified_by = manager
    payment.verified_at = now
    payment.rejection_reason = ''
    if notes:
        payment.notes = notes
    payment.save()

    # Commit active stock reservations to sold_qty if not already deducted
    if not order.stock_deducted:
        from branches.services import commit_branch_stock, reserve_branch_stock, select_fulfillment_branch
        reservations = StockReservation.objects.select_for_update().select_related('branch').filter(order=order, status=StockReservation.STATUS_ACTIVE)
        if reservations.exists():
            for res in reservations:
                if res.branch:
                    commit_branch_stock(res.branch, res.variant_id, res.quantity, order_number=order.order_number, actor=manager)
                else:
                    commit_reserved_stock(res.variant_id, res.quantity, order_number=order.order_number, actor=manager)
                res.status = StockReservation.STATUS_COMMITTED
                res.save(update_fields=['status'])
        else:
            branch = order.fulfillment_branch or select_fulfillment_branch(
                [(item.variant, item.quantity) for item in order.items.select_related('variant') if item.variant_id],
                city=(order.shipping_address_snapshot or {}).get('city', ''),
            )
            for item in order.items.all():
                if item.variant_id:
                    reserve_branch_stock(branch, item.variant_id, item.quantity, order_number=order.order_number, actor=manager)
                    commit_branch_stock(branch, item.variant_id, item.quantity, order_number=order.order_number, actor=manager)
        order.stock_deducted = True

    prev_order_status = order.order_status
    order.payment_status = Payment.STATUS_PAID
    if order.order_status in (Order.STATUS_PENDING_PAYMENT, Order.STATUS_PAYMENT_SUBMITTED, Order.STATUS_PAYMENT_VERIFICATION):
        order.order_status = Order.STATUS_CONFIRMED
        order.confirmed_at = now
        OrderStatusHistory.objects.create(
            order=order,
            from_status=prev_order_status,
            to_status=Order.STATUS_CONFIRMED,
            changed_by=manager,
            note=f'Payment verified by {manager.username} (Ref: {tx_ref}, Amount: {actual_amount} MMK).',
        )
    if not order.invoice_number:
        from core.models import StoreSettings
        prefix = StoreSettings.get_solo().invoice_prefix or 'INV-555'
        order.invoice_number = f'{prefix}-{now.year}-{order.id:05d}'
        order.invoice_issued_at = now
    order.save()

    PaymentEvent.objects.create(
        payment=payment,
        event_type='MANAGER_VERIFIED',
        previous_status=prev_status,
        new_status=Payment.STATUS_PAID,
        amount=actual_amount,
        actor=manager,
        reference=tx_ref,
        notes=notes,
    )

    record_audit_log(
        action='PAYMENT_VERIFIED',
        entity_type='Payment',
        entity_id=payment.id,
        actor=manager,
        previous_state={'status': prev_status, 'order_status': prev_order_status},
        new_state={'status': payment.status, 'verified_amount': str(actual_amount), 'order_status': order.order_status},
        notes=notes,
        request=request,
    )

    notify_customer(
        order,
        event_type='PAYMENT_VERIFIED',
        title='Payment Verified & Order Confirmed',
        message=f'Your payment of {int(actual_amount):,} MMK for Order #{order.order_number} has been verified! Your order is now confirmed and being prepared.',
    )
    send_viber_manager_notification(
        order,
        message_type='PAYMENT_VERIFIED',
        custom_text=f'555 STORE UPDATE\nOrder #{order.order_number} marked PAID ({int(actual_amount):,} MMK, Ref: {tx_ref}) by {manager.username}. Status: CONFIRMED.',
    )
    return payment


@transaction.atomic
def reject_payment(
    payment_id: int,
    *,
    reason: str,
    notes: str = '',
    manager,
    request=None,
) -> Payment:
    if not (reason or '').strip():
        raise ValidationError('Rejection reason is required.')
    payment = Payment.objects.select_for_update().select_related('order').filter(id=payment_id).first()
    if not payment:
        raise NotFoundError('Payment not found.')
    if payment.status == Payment.STATUS_PAID:
        raise BusinessRuleError('Cannot reject an already PAID payment.')

    _assert_payment_transition(payment.status, Payment.STATUS_REJECTED)
    prev_status = payment.status
    payment.status = Payment.STATUS_REJECTED
    payment.rejection_reason = reason.strip()
    if notes:
        payment.notes = notes
    payment.save()

    order = payment.order
    prev_order_status = order.order_status
    order.payment_status = Payment.STATUS_REJECTED
    if order.order_status in (Order.STATUS_PAYMENT_SUBMITTED, Order.STATUS_PAYMENT_VERIFICATION):
        order.order_status = Order.STATUS_PENDING_PAYMENT
        OrderStatusHistory.objects.create(
            order=order,
            from_status=prev_order_status,
            to_status=Order.STATUS_PENDING_PAYMENT,
            changed_by=manager,
            note=f'Payment rejected: {reason}',
        )
    order.save(update_fields=['payment_status', 'order_status', 'updated_at'])

    PaymentEvent.objects.create(
        payment=payment,
        event_type='MANAGER_REJECTED',
        previous_status=prev_status,
        new_status=Payment.STATUS_REJECTED,
        actor=manager,
        notes=reason,
    )
    record_audit_log(
        action='PAYMENT_REJECTED',
        entity_type='Payment',
        entity_id=payment.id,
        actor=manager,
        previous_state={'status': prev_status},
        new_state={'status': Payment.STATUS_REJECTED, 'reason': reason},
        notes=notes,
        request=request,
    )
    notify_customer(
        order,
        event_type='PAYMENT_REJECTED',
        title='Payment Verification Failed',
        message=f'We could not verify the payment for Order #{order.order_number}. Reason: {reason}. Please check and submit again.',
    )
    return payment
