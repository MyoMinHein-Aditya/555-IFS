"""Storefront, customer account, order tracking, policy, and manager dashboard views."""

from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import ensure_csrf_cookie

from accounts.rbac import user_is_admin, user_is_staff_member
from core.models import StoreSettings
from .models import Category, Product, ProductVariant


@ensure_csrf_cookie
def product_list(request, category_slug=None):
    category = None
    categories = Category.objects.filter(is_active=True).order_by('sort_order', 'name')
    products = (
        Product.objects.filter(status=Product.STATUS_ACTIVE)
        .select_related('category', 'subcategory')
        .prefetch_related(
            'images',
            Prefetch('variants', queryset=ProductVariant.objects.select_related('inventory').filter(is_active=True).order_by('id')),
        )
    )

    if category_slug:
        category = get_object_or_404(Category, slug=category_slug, is_active=True)
        products = products.filter(Q(category=category) | Q(subcategory=category))

    query = (request.GET.get('q') or '').strip()
    if query:
        products = products.filter(
            Q(name__icontains=query)
            | Q(description__icontains=query)
            | Q(short_description__icontains=query)
            | Q(sku__icontains=query)
            | Q(brand__icontains=query)
            | Q(fabric__icontains=query)
        )

    size_filter = (request.GET.get('size') or '').strip()
    if size_filter:
        products = products.filter(variants__size__iexact=size_filter, variants__is_active=True)
    color_filter = (request.GET.get('color') or '').strip()
    if color_filter:
        products = products.filter(variants__color__iexact=color_filter, variants__is_active=True)

    products = products.distinct()

    sort_by = request.GET.get('sort') or 'newest'
    if sort_by == 'price_low':
        products = products.order_by('price', '-created_at')
    elif sort_by == 'price_high':
        products = products.order_by('-price', '-created_at')
    elif sort_by == 'rating':
        products = products.order_by('-rating_avg', '-review_count')
    else:
        products = products.order_by('-created_at')

    store_settings = StoreSettings.get_solo()
    available_sizes = list(
        ProductVariant.objects.filter(is_active=True, product__status=Product.STATUS_ACTIVE)
        .values_list('size', flat=True)
        .distinct()
    )
    return render(request, 'shop/product_list.html', {
        'category': category,
        'categories': categories,
        'products': products,
        'current_sort': sort_by,
        'search_query': query,
        'size_filter': size_filter,
        'available_sizes': sorted(set(available_sizes)),
        'store_settings': store_settings,
        'is_manager': user_is_admin(request.user),
        'is_admin': user_is_admin(request.user),
    })


@ensure_csrf_cookie
def account_page(request):
    return render(request, 'shop/account.html', {
        'store_settings': StoreSettings.get_solo(),
        'is_manager': user_is_admin(request.user),
        'is_admin': user_is_admin(request.user),
    })


@ensure_csrf_cookie
def order_track_page(request):
    return render(request, 'shop/order_track.html', {
        'store_settings': StoreSettings.get_solo(),
        'initial_order': (request.GET.get('order') or '').lstrip('#'),
        'is_manager': user_is_admin(request.user),
        'is_admin': user_is_admin(request.user),
    })


@ensure_csrf_cookie
def manager_dashboard_page(request):
    is_admin = user_is_admin(request.user)
    access_denied = bool(request.user.is_authenticated and not is_admin)
    return render(request, 'shop/manager_dashboard.html', {
        'store_settings': StoreSettings.get_solo(),
        'is_manager': is_admin,
        'is_admin': is_admin,
        'access_denied': access_denied,
        'initial_order': (request.GET.get('order') or '').lstrip('#'),
    }, status=403 if access_denied else 200)


def policy_page(request, policy_type: str):
    return render(request, 'shop/policy.html', {
        'policy_type': policy_type,
        'store_settings': StoreSettings.get_solo(),
    })


@ensure_csrf_cookie
def locations_page(request):
    from branches.models import Branch
    from branches.services import seed_official_branches, serialize_public_branch
    seed_official_branches()
    branches = [serialize_public_branch(b) for b in Branch.objects.all().order_by('fulfillment_priority', 'code')]
    return render(request, 'shop/locations.html', {
        'branches': branches,
        'store_settings': StoreSettings.get_solo(),
        'is_manager': user_is_admin(request.user),
        'is_admin': user_is_admin(request.user),
    })
