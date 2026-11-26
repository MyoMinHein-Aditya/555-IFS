from django.contrib import admin
from .models import Branch, BranchInventory, BranchStockTransfer


@admin.register(Branch)
class BranchAdmin(admin.ModelAdmin):
    list_display = ['code', 'name', 'city', 'branch_type', 'is_default_fulfillment', 'fulfillment_priority', 'operational_status', 'manager']
    list_filter = ['branch_type', 'operational_status', 'is_default_fulfillment']


@admin.register(BranchInventory)
class BranchInventoryAdmin(admin.ModelAdmin):
    list_display = ['branch', 'variant', 'available_qty', 'reserved_qty', 'sold_qty', 'damaged_qty', 'low_stock_threshold']
    list_filter = ['branch']
    search_fields = ['variant__sku', 'variant__product__name']


@admin.register(BranchStockTransfer)
class BranchStockTransferAdmin(admin.ModelAdmin):
    list_display = ['transfer_number', 'from_branch', 'to_branch', 'variant', 'quantity', 'status', 'created_at']
    list_filter = ['from_branch', 'to_branch', 'status']
