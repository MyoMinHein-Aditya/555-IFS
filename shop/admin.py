# Register your models here.
from django.contrib import admin
from django.urls import reverse
from django.utils.html import format_html
from .models import Category, Product

@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug', 'delete_link']
    prepopulated_fields = {'slug': ('name',)} # Auto-generates the slug from the name

    def delete_link(self, obj):
        delete_url = reverse('admin:shop_category_delete', args=[obj.pk])
        return format_html('<a href="{}" style="color: #ba2121; font-weight: bold; text-decoration: none;">❌ Delete</a>', delete_url)
    
    delete_link.short_description = 'Actions'

@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'price', 'stock', 'created_at', 'delete_link']
    list_filter = ['category', 'created_at'] 
    list_editable = ['price', 'stock'] # Lets you update stock and price without clicking into the item

    def delete_link(self, obj):
        delete_url = reverse('admin:shop_product_delete', args=[obj.pk])
        return format_html('<a href="{}" style="color: #ba2121; font-weight: bold; text-decoration: none;">❌ Delete</a>', delete_url)
    
    delete_link.short_description = 'Actions'