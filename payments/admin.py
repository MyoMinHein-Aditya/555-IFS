from django.contrib import admin
from .models import Payment, PaymentEvent


class PaymentEventInline(admin.TabularInline):
    model = PaymentEvent
    extra = 0
    readonly_fields = ['event_type', 'previous_status', 'new_status', 'amount', 'actor', 'reference', 'created_at']


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    list_display = ['order', 'method', 'status', 'expected_amount', 'submitted_amount', 'verified_amount', 'verified_by', 'verified_at']
    list_filter = ['status', 'method']
    search_fields = ['order__order_number', 'customer_reference', 'transaction_reference']
    inlines = [PaymentEventInline]
