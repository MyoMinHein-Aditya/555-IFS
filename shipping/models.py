"""Delivery zones, Ninja Van Myanmar shipments (manual & API), and tracking event history."""

from decimal import Decimal
from django.conf import settings
from django.db import models
from django.db.models import Q, UniqueConstraint

from orders.models import Order


class DeliveryZone(models.Model):
    """Myanmar township/city delivery fee & COD serviceability configuration."""

    township = models.CharField(max_length=100, db_index=True)
    city = models.CharField(max_length=100, default='Yangon', db_index=True)
    region = models.CharField(max_length=100, default='Yangon Region')
    postal_code = models.CharField(max_length=20, blank=True, default='')
    base_fee = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('2000.00'))
    estimated_days_min = models.PositiveSmallIntegerField(default=1)
    estimated_days_max = models.PositiveSmallIntegerField(default=3)
    cod_available = models.BooleanField(default=True)
    is_serviceable = models.BooleanField(default=True)

    class Meta:
        unique_together = [('township', 'city')]
        ordering = ['city', 'township']

    def __str__(self):
        return f'{self.township}, {self.city}'


class Shipment(models.Model):
    PROVIDER_NINJAVAN = 'NINJAVAN_MYANMAR'

    MODE_MANUAL = 'MANUAL'
    MODE_API = 'API'
    BOOKING_MODES = [
        (MODE_MANUAL, 'Manual Booking'),
        (MODE_API, 'API Booking'),
    ]

    STATUS_CREATED = 'SHIPMENT_CREATED'
    STATUS_PENDING_PICKUP = 'PENDING_PICKUP'
    STATUS_PICKED_UP = 'PICKED_UP'
    STATUS_IN_TRANSIT = 'IN_TRANSIT'
    STATUS_OUT_FOR_DELIVERY = 'OUT_FOR_DELIVERY'
    STATUS_DELIVERED = 'DELIVERED'
    STATUS_DELIVERY_FAILED = 'DELIVERY_FAILED'
    STATUS_RETURN_TO_ORIGIN = 'RETURN_TO_ORIGIN'
    STATUS_CANCELLED = 'CANCELLED'

    SHIPMENT_STATUSES = [
        (STATUS_CREATED, 'Shipment Created'),
        (STATUS_PENDING_PICKUP, 'Pending Pickup'),
        (STATUS_PICKED_UP, 'Picked Up'),
        (STATUS_IN_TRANSIT, 'In Transit'),
        (STATUS_OUT_FOR_DELIVERY, 'Out for Delivery'),
        (STATUS_DELIVERED, 'Delivered'),
        (STATUS_DELIVERY_FAILED, 'Delivery Failed'),
        (STATUS_RETURN_TO_ORIGIN, 'Return to Origin'),
        (STATUS_CANCELLED, 'Cancelled'),
    ]

    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='shipments')
    provider = models.CharField(max_length=32, default=PROVIDER_NINJAVAN)
    booking_mode = models.CharField(max_length=16, choices=BOOKING_MODES, default=MODE_MANUAL)

    tracking_id = models.CharField(max_length=80, blank=True, default='', db_index=True)
    awb_number = models.CharField(max_length=80, blank=True, default='')
    tracking_url = models.URLField(blank=True, default='')
    label_url = models.URLField(blank=True, default='')

    status = models.CharField(max_length=32, choices=SHIPMENT_STATUSES, default=STATUS_CREATED, db_index=True)
    parcel_weight_grams = models.PositiveIntegerField(default=500)
    dimensions_cm = models.CharField(max_length=64, blank=True, default='')
    delivery_cost = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    booking_date = models.DateField(null=True, blank=True)
    pickup_date = models.DateField(null=True, blank=True)
    shipping_notes = models.TextField(blank=True, default='')
    raw_response = models.JSONField(default=dict, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='created_shipments'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Shipment({self.order.order_number}, {self.booking_mode}, {self.tracking_id or "NO_TRACKING"})'


class ShipmentTrackingEvent(models.Model):
    shipment = models.ForeignKey(Shipment, on_delete=models.CASCADE, related_name='tracking_events')
    external_event_id = models.CharField(max_length=120, null=True, blank=True)
    status = models.CharField(max_length=32)
    description = models.TextField(blank=True, default='')
    location = models.CharField(max_length=150, blank=True, default='')
    event_time = models.DateTimeField()
    raw_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['event_time', 'id']
        constraints = [
            UniqueConstraint(
                fields=['shipment', 'external_event_id'],
                condition=Q(external_event_id__isnull=False),
                name='uniq_shipment_external_event',
            )
        ]
