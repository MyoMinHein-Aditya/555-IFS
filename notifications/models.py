"""Notification delivery logs, Viber webhook idempotency, and in-app customer notifications."""

from django.conf import settings
from django.db import models

from orders.models import Order


class NotificationLog(models.Model):
    CHANNEL_VIBER = 'VIBER'
    CHANNEL_EMAIL = 'EMAIL'
    CHANNEL_SMS = 'SMS'
    CHANNEL_IN_APP = 'IN_APP'
    CHANNELS = [
        (CHANNEL_VIBER, 'Viber'),
        (CHANNEL_EMAIL, 'Email'),
        (CHANNEL_SMS, 'SMS'),
        (CHANNEL_IN_APP, 'In-App'),
    ]

    STATUS_PENDING = 'PENDING'
    STATUS_SENT = 'SENT'
    STATUS_FAILED = 'FAILED'
    STATUS_SKIPPED = 'SKIPPED'
    STATUSES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_SENT, 'Sent'),
        (STATUS_FAILED, 'Failed'),
        (STATUS_SKIPPED, 'Skipped'),
    ]

    order = models.ForeignKey(Order, on_delete=models.SET_NULL, null=True, blank=True, related_name='notification_logs')
    recipient = models.CharField(max_length=254)
    channel = models.CharField(max_length=16, choices=CHANNELS, db_index=True)
    message_type = models.CharField(max_length=60, db_index=True)
    idempotency_key = models.CharField(max_length=120, unique=True, null=True, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    rendered_message = models.TextField(blank=True, default='')
    attempt_count = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=16, choices=STATUSES, default=STATUS_PENDING, db_index=True)
    provider_message_id = models.CharField(max_length=120, blank=True, default='')
    error_message = models.TextField(blank=True, default='')
    next_retry_at = models.DateTimeField(null=True, blank=True, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']


class ViberWebhookEvent(models.Model):
    """Stores processed Viber callback event tokens for replay/duplicate protection."""

    event_id = models.CharField(max_length=120, unique=True)
    event_type = models.CharField(max_length=50)
    sender_id = models.CharField(max_length=120, blank=True, default='')
    payload = models.JSONField(default=dict)
    processed_at = models.DateTimeField(auto_now_add=True)


class CustomerNotification(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, null=True, blank=True, related_name='notifications'
    )
    order = models.ForeignKey(Order, on_delete=models.SET_NULL, null=True, blank=True, related_name='customer_alerts')
    title = models.CharField(max_length=150)
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
