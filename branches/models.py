"""Branch configuration, independent branch inventory, and inter-branch stock transfers."""

from django.conf import settings
from django.db import models
from django.db.models import CheckConstraint, Q


class Branch(models.Model):
    TYPE_PRIMARY = 'PRIMARY'
    TYPE_SECONDARY = 'SECONDARY'
    BRANCH_TYPES = [
        (TYPE_PRIMARY, 'Primary'),
        (TYPE_SECONDARY, 'Secondary'),
    ]

    STATUS_ACTIVE = 'ACTIVE'
    STATUS_PAUSED = 'PAUSED'
    STATUS_CLOSED = 'CLOSED'
    OPERATIONAL_STATUSES = [
        (STATUS_ACTIVE, 'Active'),
        (STATUS_PAUSED, 'Paused'),
        (STATUS_CLOSED, 'Closed'),
    ]

    code = models.CharField(max_length=16, unique=True, db_index=True)
    name = models.CharField(max_length=150)
    address = models.TextField()
    city = models.CharField(max_length=100, db_index=True)
    country = models.CharField(max_length=80, default='Myanmar')
    contact_number = models.CharField(max_length=64, blank=True, default='')
    opening_hours = models.CharField(max_length=150, blank=True, default='')

    branch_type = models.CharField(max_length=16, choices=BRANCH_TYPES, default=TYPE_SECONDARY)
    is_default_fulfillment = models.BooleanField(default=False, db_index=True)
    fulfillment_priority = models.PositiveIntegerField(default=10, db_index=True)
    operational_status = models.CharField(max_length=16, choices=OPERATIONAL_STATUSES, default=STATUS_ACTIVE, db_index=True)

    delivery_enabled = models.BooleanField(default=True)
    delivery_notes = models.TextField(blank=True, default='')
    serviceable_cities = models.JSONField(default=list, blank=True)

    manager = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='managed_branches',
    )
    staff = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name='assigned_branches',
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = 'Branches'
        ordering = ['fulfillment_priority', 'code']

    def __str__(self):
        return f'{self.name} ({self.code})'


class BranchInventory(models.Model):
    """Independent per-branch stock record for each product variant."""

    branch = models.ForeignKey(Branch, on_delete=models.CASCADE, related_name='inventories')
    variant = models.ForeignKey('shop.ProductVariant', on_delete=models.CASCADE, related_name='branch_inventories')
    available_qty = models.IntegerField(default=0)
    reserved_qty = models.IntegerField(default=0)
    sold_qty = models.IntegerField(default=0)
    damaged_qty = models.IntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=3)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = 'Branch Inventories'
        unique_together = [('branch', 'variant')]
        constraints = [
            CheckConstraint(condition=Q(available_qty__gte=0), name='binv_available_non_negative'),
            CheckConstraint(condition=Q(reserved_qty__gte=0), name='binv_reserved_non_negative'),
            CheckConstraint(condition=Q(sold_qty__gte=0), name='binv_sold_non_negative'),
            CheckConstraint(condition=Q(damaged_qty__gte=0), name='binv_damaged_non_negative'),
        ]

    @property
    def is_low_stock(self) -> bool:
        return 0 < self.available_qty <= self.low_stock_threshold

    def __str__(self):
        return f'{self.branch.code} | {self.variant.sku}: avail={self.available_qty}, res={self.reserved_qty}, sold={self.sold_qty}, dmg={self.damaged_qty}'


class BranchStockTransfer(models.Model):
    """Stock transfer ledger between branches (e.g., MDY <-> YGN)."""

    STATUS_COMPLETED = 'COMPLETED'
    STATUS_CANCELLED = 'CANCELLED'
    STATUSES = [
        (STATUS_COMPLETED, 'Completed'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    transfer_number = models.CharField(max_length=40, unique=True, db_index=True)
    from_branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name='outgoing_transfers')
    to_branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name='incoming_transfers')
    variant = models.ForeignKey('shop.ProductVariant', on_delete=models.PROTECT, related_name='branch_transfers')
    quantity = models.PositiveIntegerField()
    status = models.CharField(max_length=16, choices=STATUSES, default=STATUS_COMPLETED)
    notes = models.TextField(blank=True, default='')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='initiated_transfers'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
