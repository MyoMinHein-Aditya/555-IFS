from django.contrib import admin
from .models import Cart, CartItem, Coupon, CouponUsage, Order, OrderItem, OrderStatusHistory, StockReservation


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ['product_name_snapshot', 'sku_snapshot', 'quantity', 'unit_price', 'line_total']


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ['order_number', 'customer_name', 'customer_phone', 'payment_method', 'payment_status', 'order_status', 'grand_total', 'created_at']
    list_filter = ['order_status', 'payment_status', 'payment_method', 'created_at']
    search_fields = ['order_number', 'customer_name', 'customer_phone', 'customer_email']
    inlines = [OrderItemInline]


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = ['code', 'discount_type', 'value', 'min_order_amount', 'is_active', 'start_at', 'end_at']
    list_filter = ['discount_type', 'is_active']


admin.site.register(Cart)
admin.site.register(CartItem)
admin.site.register(CouponUsage)
admin.site.register(OrderStatusHistory)
admin.site.register(StockReservation)
