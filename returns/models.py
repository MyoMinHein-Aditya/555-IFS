"""Return requests, exchanges, and bounded refund tracking models."""

from decimal import Decimal
from django.conf import settings
from django.db import models

from orders.models import Order, OrderItem
from payments.models import Payment
from shop.models import ProductVariant


class ReturnRequest(models.Model):
    TYPE_RETURN = 'RETURN'
    TYPE_EXCHANGE = 'EXCHANGE'
    REQUEST_TYPES = [
        (TYPE_RETURN, 'Return'),
        (TYPE_EXCHANGE, 'Exchange'),
    ]

    STATUS_REQUESTED = 'REQUESTED'
    STATUS_APPROVED = 'APPROVED'
    STATUS_REJECTED = 'REJECTED'
    STATUS_PICKUP_SCHEDULED = 'PICKUP_SCHEDULED'
    STATUS_RECEIVED = 'RECEIVED'
    STATUS_COMPLETED = 'COMPLETED'
    STATUS_CANCELLED = 'CANCELLED'
    RETURN_STATUSES = [
        (STATUS_REQUESTED, 'Requested'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_REJECTED, 'Rejected'),
        (STATUS_PICKUP_SCHEDULED, 'Pickup Scheduled'),
        (STATUS_RECEIVED, 'Received'),
        (STATUS_COMPLETED, 'Completed'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    return_number = models.CharField(max_length=40, unique=True, db_index=True)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='return_requests')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='return_requests'
    )
    request_type = models.CharField(max_length=16, choices=REQUEST_TYPES, default=TYPE_RETURN)
    status = models.CharField(max_length=24, choices=RETURN_STATUSES, default=STATUS_REQUESTED, db_index=True)
    reason = models.CharField(max_length=150)
    description = models.TextField(blank=True, default='')
    evidence_image = models.ImageField(upload_to='returns/', blank=True, null=True)
    pickup_tracking_id = models.CharField(max_length=80, blank=True, default='')
    received_condition = models.CharField(max_length=120, blank=True, default='')
    restore_stock_on_receive = models.BooleanField(default=True)
    admin_notes = models.TextField(blank=True, default='')
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='reviewed_returns'
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.return_number} ({self.request_type} - {self.status})'


class ReturnItem(models.Model):
    return_request = models.ForeignKey(ReturnRequest, on_delete=models.CASCADE, related_name='items')
    order_item = models.ForeignKey(OrderItem, on_delete=models.CASCADE, related_name='return_items')
    quantity = models.PositiveIntegerField(default=1)
    exchange_variant = models.ForeignKey(
        ProductVariant, on_delete=models.SET_NULL, null=True, blank=True, related_name='exchange_items'
    )
    refund_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))


class Refund(models.Model):
    STATUS_PENDING = 'PENDING'
    STATUS_PROCESSING = 'PROCESSING'
    STATUS_COMPLETED = 'COMPLETED'
    STATUS_FAILED = 'FAILED'
    REFUND_STATUSES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_PROCESSING, 'Processing'),
        (STATUS_COMPLETED, 'Completed'),
        (STATUS_FAILED, 'Failed'),
    ]

    METHOD_KBZPAY = 'KBZPAY_TRANSFER'
    METHOD_COD = 'COD_ADJUSTMENT'
    METHOD_MANUAL = 'MANUAL'
    REFUND_METHODS = [
        (METHOD_KBZPAY, 'KBZPay Transfer'),
        (METHOD_COD, 'COD Adjustment'),
        (METHOD_MANUAL, 'Manual Transfer'),
    ]

    refund_number = models.CharField(max_length=40, unique=True, db_index=True)
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='refunds')
    payment = models.ForeignKey(Payment, on_delete=models.CASCADE, related_name='refunds')
    return_request = models.ForeignKey(
        ReturnRequest, on_delete=models.SET_NULL, null=True, blank=True, related_name='refunds'
    )
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    status = models.CharField(max_length=16, choices=REFUND_STATUSES, default=STATUS_PENDING, db_index=True)
    method = models.CharField(max_length=24, choices=REFUND_METHODS, default=METHOD_KBZPAY)
    transaction_reference = models.CharField(max_length=120, blank=True, default='')
    notes = models.TextField(blank=True, default='')
    initiated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='initiated_refunds'
    )
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='completed_refunds'
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    failure_reason = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
