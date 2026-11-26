"""Shopping cart, coupons, orders (with historical snapshots), status history, and stock reservations."""

from decimal import Decimal
from django.conf import settings
from django.db import models

from shop.models import Category, Product, ProductVariant


class Coupon(models.Model):
    TYPE_PERCENT = 'PERCENT'
    TYPE_FIXED = 'FIXED'
    DISCOUNT_TYPES = [
        (TYPE_PERCENT, 'Percentage'),
        (TYPE_FIXED, 'Fixed Amount (MMK)'),
    ]

    code = models.CharField(max_length=40, unique=True, db_index=True)
    description = models.CharField(max_length=255, blank=True, default='')
    discount_type = models.CharField(max_length=16, choices=DISCOUNT_TYPES, default=TYPE_PERCENT)
    value = models.DecimalField(max_digits=12, decimal_places=2)
    min_order_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    max_discount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    usage_limit = models.PositiveIntegerField(null=True, blank=True)
    per_customer_limit = models.PositiveIntegerField(default=1)
    first_order_only = models.BooleanField(default=False)
    is_stackable = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, db_index=True)
    applicable_categories = models.ManyToManyField(Category, blank=True)
    applicable_products = models.ManyToManyField(Product, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        self.code = self.code.strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.code


class Cart(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name='carts'
    )
    session_key = models.CharField(max_length=64, blank=True, default='', db_index=True)
    coupon = models.ForeignKey(Coupon, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=['user', 'updated_at'])]

    def __str__(self):
        return f'Cart(id={self.id}, user={self.user_id})'


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name='items')
    variant = models.ForeignKey(ProductVariant, on_delete=models.CASCADE, related_name='cart_items')
    quantity = models.PositiveIntegerField(default=1)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('cart', 'variant')]

    def __str__(self):
        return f'{self.variant.sku} x {self.quantity}'


class Order(models.Model):
    METHOD_KBZPAY = 'KBZPAY'
    METHOD_COD = 'COD'
    PAYMENT_METHODS = [
        (METHOD_KBZPAY, 'KBZPay (Manual Verification)'),
        (METHOD_COD, 'Cash on Delivery'),
    ]

    STATUS_PENDING_PAYMENT = 'PENDING_PAYMENT'
    STATUS_PAYMENT_SUBMITTED = 'PAYMENT_SUBMITTED'
    STATUS_PAYMENT_VERIFICATION = 'PAYMENT_VERIFICATION'
    STATUS_CONFIRMED = 'CONFIRMED'
    STATUS_PROCESSING = 'PROCESSING'
    STATUS_PACKED = 'PACKED'
    STATUS_SHIPPED = 'SHIPPED'
    STATUS_OUT_FOR_DELIVERY = 'OUT_FOR_DELIVERY'
    STATUS_DELIVERED = 'DELIVERED'
    STATUS_CANCELLED = 'CANCELLED'
    STATUS_DELIVERY_FAILED = 'DELIVERY_FAILED'
    STATUS_RETURN_REQUESTED = 'RETURN_REQUESTED'
    STATUS_RETURNED = 'RETURNED'
    STATUS_REFUND_PENDING = 'REFUND_PENDING'
    STATUS_REFUNDED = 'REFUNDED'

    ORDER_STATUSES = [
        (STATUS_PENDING_PAYMENT, 'Pending Payment'),
        (STATUS_PAYMENT_SUBMITTED, 'Payment Submitted'),
        (STATUS_PAYMENT_VERIFICATION, 'Payment Verification'),
        (STATUS_CONFIRMED, 'Confirmed'),
        (STATUS_PROCESSING, 'Processing'),
        (STATUS_PACKED, 'Packed'),
        (STATUS_SHIPPED, 'Shipped'),
        (STATUS_OUT_FOR_DELIVERY, 'Out for Delivery'),
        (STATUS_DELIVERED, 'Delivered'),
        (STATUS_CANCELLED, 'Cancelled'),
        (STATUS_DELIVERY_FAILED, 'Delivery Failed'),
        (STATUS_RETURN_REQUESTED, 'Return Requested'),
        (STATUS_RETURNED, 'Returned'),
        (STATUS_REFUND_PENDING, 'Refund Pending'),
        (STATUS_REFUNDED, 'Refunded'),
    ]

    order_number = models.CharField(max_length=40, unique=True, db_index=True)
    idempotency_key = models.CharField(max_length=100, unique=True, null=True, blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='orders'
    )
    fulfillment_branch = models.ForeignKey(
        'branches.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='orders'
    )
    branch_override_reason = models.TextField(blank=True, default='')
    branch_overridden_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='branch_overridden_orders'
    )
    customer_name = models.CharField(max_length=150)
    customer_email = models.EmailField(blank=True, default='')
    customer_phone = models.CharField(max_length=32, db_index=True)
    shipping_address_snapshot = models.JSONField(default=dict)
    billing_address_snapshot = models.JSONField(default=dict)

    payment_method = models.CharField(max_length=16, choices=PAYMENT_METHODS, default=METHOD_KBZPAY, db_index=True)
    payment_status = models.CharField(max_length=32, default='UNPAID', db_index=True)
    order_status = models.CharField(max_length=32, choices=ORDER_STATUSES, default=STATUS_PENDING_PAYMENT, db_index=True)

    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    discount_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    shipping_fee = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    tax_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    grand_total = models.DecimalField(max_digits=12, decimal_places=2)

    coupon_code_snapshot = models.CharField(max_length=40, blank=True, default='')
    tax_breakdown = models.JSONField(default=dict, blank=True)
    customer_notes = models.TextField(blank=True, default='')
    internal_notes = models.TextField(blank=True, default='')

    reservation_expires_at = models.DateTimeField(null=True, blank=True, db_index=True)
    stock_deducted = models.BooleanField(default=False)

    invoice_number = models.CharField(max_length=40, unique=True, null=True, blank=True)
    invoice_issued_at = models.DateTimeField(null=True, blank=True)

    confirmed_at = models.DateTimeField(null=True, blank=True)
    packed_at = models.DateTimeField(null=True, blank=True)
    shipped_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancellation_reason = models.TextField(blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['order_status', '-created_at']),
            models.Index(fields=['payment_status', '-created_at']),
            models.Index(fields=['user', '-created_at']),
        ]

    def __str__(self):
        return f'#{self.order_number} ({self.order_status})'


class OrderItem(models.Model):
    """Immutable historical snapshot of a purchased product variant."""

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name='order_items')
    variant = models.ForeignKey(ProductVariant, on_delete=models.SET_NULL, null=True, blank=True, related_name='order_items')

    product_name_snapshot = models.CharField(max_length=200)
    sku_snapshot = models.CharField(max_length=80)
    variant_snapshot = models.JSONField(default=dict)  # {'size': ..., 'color': ..., 'image_url': ...}
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    mrp_snapshot = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'))
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    hsn_code = models.CharField(max_length=32, blank=True, default='')
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f'{self.product_name_snapshot} x {self.quantity}'


class OrderStatusHistory(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='status_history')
    from_status = models.CharField(max_length=32, blank=True, default='')
    to_status = models.CharField(max_length=32)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='order_status_changes'
    )
    note = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at']


class CouponUsage(models.Model):
    coupon = models.ForeignKey(Coupon, on_delete=models.CASCADE, related_name='usages')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    customer_phone = models.CharField(max_length=32, blank=True, default='')
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='coupon_usages')
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2)
    used_at = models.DateTimeField(auto_now_add=True)


class StockReservation(models.Model):
    STATUS_ACTIVE = 'ACTIVE'
    STATUS_COMMITTED = 'COMMITTED'
    STATUS_RELEASED = 'RELEASED'
    STATUS_EXPIRED = 'EXPIRED'
    STATUS_CHOICES = [
        (STATUS_ACTIVE, 'Active'),
        (STATUS_COMMITTED, 'Committed'),
        (STATUS_RELEASED, 'Released'),
        (STATUS_EXPIRED, 'Expired'),
    ]

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='stock_reservations')
    branch = models.ForeignKey(
        'branches.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='stock_reservations'
    )
    variant = models.ForeignKey(ProductVariant, on_delete=models.CASCADE, related_name='stock_reservations')
    quantity = models.PositiveIntegerField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_ACTIVE, db_index=True)
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=['status', 'expires_at'])]
