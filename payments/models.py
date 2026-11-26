"""Manual KBZPay & COD payment models and immutable payment event ledger."""

from decimal import Decimal
from django.conf import settings
from django.db import models

from orders.models import Order


class Payment(models.Model):
    STATUS_UNPAID = 'UNPAID'
    STATUS_PAYMENT_SUBMITTED = 'PAYMENT_SUBMITTED'
    STATUS_VERIFYING = 'VERIFYING'
    STATUS_PAID = 'PAID'
    STATUS_REJECTED = 'REJECTED'
    STATUS_CANCELLED = 'CANCELLED'
    STATUS_REFUND_PENDING = 'REFUND_PENDING'
    STATUS_PARTIALLY_REFUNDED = 'PARTIALLY_REFUNDED'
    STATUS_REFUNDED = 'REFUNDED'

    PAYMENT_STATUSES = [
        (STATUS_UNPAID, 'Unpaid'),
        (STATUS_PAYMENT_SUBMITTED, 'Payment Submitted'),
        (STATUS_VERIFYING, 'Verifying'),
        (STATUS_PAID, 'Paid'),
        (STATUS_REJECTED, 'Rejected'),
        (STATUS_CANCELLED, 'Cancelled'),
        (STATUS_REFUND_PENDING, 'Refund Pending'),
        (STATUS_PARTIALLY_REFUNDED, 'Partially Refunded'),
        (STATUS_REFUNDED, 'Refunded'),
    ]

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='payments')
    method = models.CharField(max_length=16, choices=Order.PAYMENT_METHODS, default=Order.METHOD_KBZPAY)
    status = models.CharField(max_length=32, choices=PAYMENT_STATUSES, default=STATUS_UNPAID, db_index=True)

    expected_amount = models.DecimalField(max_digits=12, decimal_places=2)
    submitted_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    verified_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    refunded_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))

    customer_reference = models.CharField(max_length=120, blank=True, default='')
    transaction_reference = models.CharField(max_length=120, blank=True, default='', db_index=True)
    proof_image = models.ImageField(upload_to='payment_proofs/', blank=True, null=True)

    submitted_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='verified_payments'
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True, default='')
    notes = models.TextField(blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def refundable_amount(self) -> Decimal:
        return max(Decimal('0.00'), self.verified_amount - self.refunded_amount)

    def __str__(self):
        return f'Payment({self.order.order_number}, {self.method}, {self.status})'


class PaymentEvent(models.Model):
    payment = models.ForeignKey(Payment, on_delete=models.CASCADE, related_name='events')
    event_type = models.CharField(max_length=50)
    previous_status = models.CharField(max_length=32, blank=True, default='')
    new_status = models.CharField(max_length=32)
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='payment_events'
    )
    reference = models.CharField(max_length=120, blank=True, default='')
    raw_payload = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']
