from django.contrib import admin
from .models import AuditLog, StoreSettings, TaxConfiguration


@admin.register(StoreSettings)
class StoreSettingsAdmin(admin.ModelAdmin):
    list_display = ['store_name', 'store_phone', 'store_viber_number', 'currency_code', 'cod_enabled', 'updated_at']


@admin.register(TaxConfiguration)
class TaxConfigurationAdmin(admin.ModelAdmin):
    list_display = ['name', 'code', 'hsn_code', 'rate_percent', 'is_default', 'is_active']
    list_filter = ['is_active', 'is_default']


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'action', 'entity_type', 'entity_id', 'actor_email', 'ip_address']
    list_filter = ['action', 'entity_type']
    search_fields = ['entity_id', 'actor_email', 'notes']
    readonly_fields = [f.name for f in AuditLog._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
