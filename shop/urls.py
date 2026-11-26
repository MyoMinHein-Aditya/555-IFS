from django.urls import path
from . import views

app_name = 'shop'

urlpatterns = [
    path('', views.product_list, name='product_list'),
    path('locations/', views.locations_page, name='locations'),
    path('account/', views.account_page, name='account'),
    path('orders/track/', views.order_track_page, name='order_track'),
    path('admin-panel/', views.manager_dashboard_page, name='admin_panel'),
    path('manager/', views.manager_dashboard_page, name='manager_dashboard'),
    path('privacy/', views.policy_page, {'policy_type': 'privacy'}, name='privacy_policy'),
    path('terms/', views.policy_page, {'policy_type': 'terms'}, name='terms_of_service'),
    path('<slug:category_slug>/', views.product_list, name='product_list_by_category'),
]
