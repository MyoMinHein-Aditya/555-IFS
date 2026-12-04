"""Context shared by every storefront page (header, footer, bottom nav)."""

from accounts.rbac import user_is_admin
from core.models import StoreSettings

from .models import Category

# Bump when storefront CSS/JS change so phones on slow networks don't keep stale cached files.
ASSET_VERSION = '2.6'


def storefront(request):
    is_admin = user_is_admin(getattr(request, 'user', None))
    return {
        'store_settings': StoreSettings.get_solo(),
        'asset_version': ASSET_VERSION,
        'is_admin': is_admin,
        'is_manager': is_admin,
        'nav_categories': Category.objects.filter(is_active=True, parent__isnull=True).order_by('sort_order', 'name'),
    }
