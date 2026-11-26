from django.contrib import admin
from .models import DeliveryZone, Shipment, ShipmentTrackingEvent


@admin.register(DeliveryZone)
class DeliveryZoneAdmin(admin.ModelAdmin):
    list_display = ['township', 'city', 'region', 'base_fee', 'cod_available', 'is_serviceable']
    list_filter = ['city', 'cod_available', 'is_serviceable']


@admin.register(Shipment)
class ShipmentAdmin(admin.ModelAdmin):
    list_display = ['order', 'provider', 'booking_mode', 'tracking_id', 'status', 'delivery_cost', 'created_at']
    list_filter = ['booking_mode', 'status']
    search_fields = ['order__order_number', 'tracking_id', 'awb_number']


admin.site.register(ShipmentTrackingEvent)
