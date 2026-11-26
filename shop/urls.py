from django.urls import path
from . import views

app_name = 'shop'

urlpatterns = [
    # Homepage: Shows all items
    path('', views.product_list, name='product_list'),
    # Category page: Filters by item type (e.g., /puja-essentials/)
    path('<slug:category_slug>/', views.product_list, name='product_list_by_category'),
]