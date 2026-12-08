from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet
from django.urls import reverse
from django.utils.html import format_html
from .models import (
    Category,
    Inventory,
    InventoryMovement,
    PriceTier,
    Product,
    ProductImage,
    ProductVariant,
    Review,
    Wishlist,
    WishlistItem,
)


class ProductImageInline(admin.TabularInline):
    model = ProductImage
    extra = 1


class ProductVariantInline(admin.TabularInline):
    model = ProductVariant
    extra = 0


class PriceTierFormSet(BaseInlineFormSet):
    """More pieces must always be cheaper, and every tier below the normal price."""

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        tiers = sorted(
            (f.cleaned_data['min_quantity'], f.cleaned_data['unit_price'])
            for f in self.forms
            if f.cleaned_data.get('min_quantity') is not None and not f.cleaned_data.get('DELETE')
        )
        previous = self.instance.price
        for quantity, price in tiers:
            if quantity < 2:
                raise ValidationError('A bulk price needs at least 2 pieces.')
            if previous is None or price <= 0 or price >= previous:
                raise ValidationError(
                    'Each bulk price must be below the product price, and cheaper than the tier before it.'
                )
            previous = price


class PriceTierInline(admin.TabularInline):
    model = PriceTier
    formset = PriceTierFormSet
    extra = 0
    verbose_name_plural = 'Bulk-buy prices'


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'name_my', 'slug', 'parent', 'is_active', 'sort_order', 'delete_link']
    list_filter = ['is_active']
    prepopulated_fields = {'slug': ('name',)}

    def delete_link(self, obj):
        delete_url = reverse('admin:shop_category_delete', args=[obj.pk])
        return format_html('<a href="{}" style="color: #ba2121; font-weight: bold; text-decoration: none;">Delete</a>', delete_url)

    delete_link.short_description = 'Actions'


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ['name', 'name_my', 'sku', 'category', 'price', 'stock', 'status', 'created_at', 'delete_link']
    list_filter = ['status', 'category', 'is_featured', 'is_best_seller', 'created_at']
    search_fields = ['name', 'name_my', 'sku', 'brand']
    list_editable = ['price', 'status']
    inlines = [ProductImageInline, ProductVariantInline, PriceTierInline]

    def delete_link(self, obj):
        delete_url = reverse('admin:shop_product_delete', args=[obj.pk])
        return format_html('<a href="{}" style="color: #ba2121; font-weight: bold; text-decoration: none;">Delete</a>', delete_url)

    delete_link.short_description = 'Actions'


@admin.register(Inventory)
class InventoryAdmin(admin.ModelAdmin):
    list_display = ['variant', 'available_qty', 'reserved_qty', 'sold_qty', 'low_stock_threshold', 'updated_at']
    search_fields = ['variant__sku', 'variant__product__name']


@admin.register(InventoryMovement)
class InventoryMovementAdmin(admin.ModelAdmin):
    list_display = ['created_at', 'variant', 'bucket', 'change_qty', 'previous_qty', 'new_qty', 'reason', 'reference_id']
    list_filter = ['reason', 'bucket']
    readonly_fields = [f.name for f in InventoryMovement._meta.fields]


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ['product', 'user', 'rating', 'is_verified_purchase', 'status', 'created_at']
    list_filter = ['status', 'is_verified_purchase', 'rating']


admin.site.register(Wishlist)
admin.site.register(WishlistItem)
