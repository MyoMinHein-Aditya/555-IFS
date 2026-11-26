from django.contrib import admin
from .models import CustomerNotification, NotificationLog, ViberWebhookEvent


@admin.register(NotificationLog)
class NotificationLogAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'channel', 'message_type', 'recipient', 'status', 'attempt_count', 'order']
    list_filter = ['channel', 'status', 'message_type']


admin.site.register(ViberWebhookEvent)
admin.site.register(CustomerNotification)
