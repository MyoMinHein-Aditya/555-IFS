from django.contrib import admin
from .models import Refund, ReturnItem, ReturnRequest


@admin.register(ReturnRequest)
class ReturnRequestAdmin(admin.ModelAdmin):
    list_display = ['return_number', 'order', 'request_type', 'status', 'reason', 'created_at']
    list_filter = ['request_type', 'status']


@admin.register(Refund)
class RefundAdmin(admin.ModelAdmin):
    list_display = ['refund_number', 'order', 'amount', 'status', 'method', 'transaction_reference', 'created_at']
    list_filter = ['status', 'method']


admin.site.register(ReturnItem)
