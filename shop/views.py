"""Storefront, customer account, order tracking, policy, locations and manager dashboard views.

Shared context (store settings, admin flag, nav categories) comes from
``shop.context_processors.storefront``.
"""

from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import ensure_csrf_cookie

from accounts.rbac import user_is_admin
from .models import Category, Product, ProductVariant, Review

SORT_ORDERING = {
    'newest': ('-created_at',),
    'price_low': ('price', '-created_at'),
    'price_high': ('-price', '-created_at'),
    'rating': ('-rating_avg', '-review_count'),
}


def _order_number_param(request) -> str:
    return (request.GET.get('order') or '').lstrip('#')


def _collection_cards() -> list[dict]:
    """One card per top-level category, using its own image or its newest featured product's photo."""
    cards = []
    for category in Category.objects.filter(is_active=True, parent__isnull=True).order_by('sort_order', 'name'):
        image_url = category.image.url if category.image else None
        if not image_url:
            product = (
                Product.objects.filter(status=Product.STATUS_ACTIVE)
                .filter(Q(category=category) | Q(subcategory=category))
                .prefetch_related('images')
                .order_by('-is_featured', '-is_best_seller', '-created_at')
                .first()
            )
            image_url = product.main_image_url if product else None
        cards.append({'category': category, 'image_url': image_url})
    return cards


def _homepage_reviews() -> list[Review]:
    """Only real, moderated reviews: the testimonial band is hidden until customers leave some."""
    return list(
        Review.objects.filter(status=Review.STATUS_APPROVED, rating__gte=4)
        .exclude(comment='')
        .select_related('user', 'product')
        .order_by('-created_at')[:3]
    )


@ensure_csrf_cookie
def product_list(request, category_slug=None):
    category = None
    products = (
        Product.objects.filter(status=Product.STATUS_ACTIVE)
        .select_related('category', 'subcategory')
        .prefetch_related(
            'images',
            Prefetch(
                'variants',
                queryset=ProductVariant.objects.select_related('inventory').filter(is_active=True).order_by('id'),
            ),
        )
    )

    if category_slug:
        category = get_object_or_404(Category, slug=category_slug, is_active=True)
        products = products.filter(Q(category=category) | Q(subcategory=category))

    query = (request.GET.get('q') or '').strip()
    if query:
        products = products.filter(
            Q(name__icontains=query)
            | Q(name_my__icontains=query)
            | Q(description__icontains=query)
            | Q(description_my__icontains=query)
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

    sort_by = request.GET.get('sort') or 'newest'
    if sort_by not in SORT_ORDERING:
        sort_by = 'newest'
    products = products.distinct().order_by(*SORT_ORDERING[sort_by])

    available_sizes = sorted(set(
        ProductVariant.objects.filter(is_active=True, product__status=Product.STATUS_ACTIVE)
        .exclude(size='')
        .values_list('size', flat=True)
    ))
    is_landing = not (category or query or size_filter or color_filter)
    return render(request, 'shop/product_list.html', {
        'is_landing': is_landing,
        'collections': _collection_cards() if is_landing else [],
        'reviews': _homepage_reviews() if is_landing else [],
        'category': category,
        'products': products,
        'current_sort': sort_by,
        'search_query': query,
        'size_filter': size_filter,
        'available_sizes': available_sizes,
        'page_id': 'home',
    })


@ensure_csrf_cookie
def account_page(request):
    return render(request, 'shop/account.html', {'page_id': 'account'})


@ensure_csrf_cookie
def order_track_page(request):
    return render(request, 'shop/order_track.html', {
        'initial_order': _order_number_param(request),
        'page_id': 'track',
    })


@ensure_csrf_cookie
def manager_dashboard_page(request):
    is_admin = user_is_admin(request.user)
    access_denied = bool(request.user.is_authenticated and not is_admin)
    return render(request, 'shop/manager_dashboard.html', {
        'access_denied': access_denied,
        'initial_order': _order_number_param(request),
    }, status=403 if access_denied else 200)


def policy_page(request, policy_type: str):
    return render(request, 'shop/policy.html', {'policy_type': policy_type, 'page_id': 'policy'})


@ensure_csrf_cookie
def locations_page(request):
    from branches.models import Branch
    from branches.services import seed_official_branches, serialize_public_branch

    seed_official_branches()
    branches = [serialize_public_branch(b) for b in Branch.objects.all().order_by('fulfillment_priority', 'code')]
    return render(request, 'shop/locations.html', {'branches': branches, 'page_id': 'locations'})
