"""Core configuration, tax classification, and immutable audit log models."""

from decimal import Decimal
from django.conf import settings
from django.db import models


class StoreSettings(models.Model):
    """Singleton store configuration for 555 Indian Fashion Store."""

    NINJAVAN_MODE_MANUAL = 'MANUAL'
    NINJAVAN_MODE_API = 'API'
    NINJAVAN_MODES = [
        (NINJAVAN_MODE_MANUAL, 'Manual Booking'),
        (NINJAVAN_MODE_API, 'Ninja Van API'),
    ]

    store_name = models.CharField(max_length=150, default='555 Indian Fashion Store')
    store_phone = models.CharField(max_length=32, default='+9595108541')
    store_email = models.EmailField(blank=True, default='support@555fashionstore.mm')
    store_viber_number = models.CharField(max_length=32, default='+9595108541')
    store_address = models.TextField(default='98 27th St, Yangon, Myanmar (Burma)')
    support_hours = models.CharField(max_length=100, default='9:00 AM - 7:00 PM')
    currency_code = models.CharField(max_length=10, default='MMK')

    # Shipping & COD Policy
    free_shipping_threshold = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('100000.00'))
    default_shipping_fee = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('2000.00'))
    cod_enabled = models.BooleanField(default=True)
    cod_min_order_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    cod_max_order_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('500000.00'))
    cod_excluded_townships = models.JSONField(default=list, blank=True)

    # Inventory & Returns Policy
    reservation_expiry_minutes = models.PositiveIntegerField(default=60)
    return_window_days = models.PositiveIntegerField(default=7)
    allow_guest_checkout = models.BooleanField(default=True)

    # KBZPay Manual Payment Configuration
    kbzpay_enabled = models.BooleanField(default=True)
    kbzpay_account_name = models.CharField(max_length=120, default='555 Indian Fashion Store')
    kbzpay_account_number = models.CharField(max_length=50, default='095108541')
    kbzpay_qr_image = models.ImageField(upload_to='store_qr/', blank=True, null=True)
    kbzpay_instructions = models.TextField(
        default='Transfer the exact total to our KBZPay account, include your Order Number in the note, and upload your screenshot or transaction reference.'
    )
    kbzpay_payment_expiry_minutes = models.PositiveIntegerField(default=120)

    # Ninja Van Myanmar Config
    ninjavan_mode = models.CharField(max_length=16, choices=NINJAVAN_MODES, default=NINJAVAN_MODE_MANUAL)

    # Tax / GST & Invoice Config
    tax_enabled = models.BooleanField(default=False)
    tax_inclusive_pricing = models.BooleanField(default=True)
    invoice_prefix = models.CharField(max_length=20, default='INV-555')
    business_registration_no = models.CharField(max_length=100, blank=True, default='')

    # Notification Flags
    viber_notify_on_new_order = models.BooleanField(default=True)
    email_notify_customer = models.BooleanField(default=True)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Store Settings'
        verbose_name_plural = 'Store Settings'

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls) -> 'StoreSettings':
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def __str__(self):
        return self.store_name


class TaxConfiguration(models.Model):
    """Configurable tax/GST classification with optional HSN code."""

    name = models.CharField(max_length=100)
    code = models.CharField(max_length=32, unique=True)
    hsn_code = models.CharField(max_length=32, blank=True, default='')
    rate_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'))
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-is_default', 'name']

    def __str__(self):
        return f'{self.name} ({self.rate_percent}%)'


class AuditLog(models.Model):
    """Immutable audit trail for privileged operations, payments, inventory, and orders."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='audit_logs',
    )
    actor_email = models.CharField(max_length=254, blank=True, default='')
    action = models.CharField(max_length=100, db_index=True)
    entity_type = models.CharField(max_length=80, db_index=True)
    entity_id = models.CharField(max_length=80, db_index=True)
    previous_state = models.JSONField(default=dict, blank=True)
    new_state = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=512, blank=True, default='')
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['entity_type', 'entity_id', '-created_at']),
            models.Index(fields=['action', '-created_at']),
        ]

    def __str__(self):
        return f'{self.action} on {self.entity_type}:{self.entity_id}'
