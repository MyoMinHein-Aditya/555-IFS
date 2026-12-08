"""Catalog, search, autocomplete, wishlist, and review API endpoints."""

from django.db.models import Prefetch
from django.utils import timezone
from core.exceptions import ConflictError, NotFoundError, ValidationError
from core.ratelimit import rate_limit
from core.uploads import validate_and_sanitize_image
from core.responses import api_success, paginate_queryset, parse_json_body
from accounts.auth import optional_auth, require_auth
from orders.models import Order
from shop.models import Category, Product, ProductVariant, Review, Wishlist, WishlistItem
from shop.visual_search import fingerprint, similar_products
from shop.services import (
    autocomplete_products,
    search_products,
    serialize_category,
    serialize_product,
    update_product_rating_stats,
)
from .helpers import require_methods


@require_methods('GET')
def category_list(request):
    cats = Category.objects.filter(is_active=True).order_by('sort_order', 'name')
    return api_success({'categories': [serialize_category(c) for c in cats]})


@require_methods('GET')
def product_list_api(request):
    qs = search_products(request.GET.dict(), include_non_active=False)
    items, meta = paginate_queryset(qs, request, default_per_page=20, max_per_page=100)
    return api_success({'products': [serialize_product(p) for p in items]}, meta=meta)


@require_methods('GET')
def product_detail_api(request, slug_or_id: str):
    qs = Product.objects.select_related('category', 'subcategory').prefetch_related(
        'images',
        Prefetch('variants', queryset=ProductVariant.objects.select_related('inventory', 'image').order_by('id')),
    ).filter(status=Product.STATUS_ACTIVE)
    if slug_or_id.isdigit():
        prod = qs.filter(id=int(slug_or_id)).first()
    else:
        prod = qs.filter(slug=slug_or_id).first()
    if not prod:
        raise NotFoundError('Product not found.')
    return api_success({'product': serialize_product(prod, include_details=True)})


@require_methods('GET')
def search_api(request):
    qs = search_products(request.GET.dict(), include_non_active=False)
    items, meta = paginate_queryset(qs, request, default_per_page=20, max_per_page=100)
    return api_success({'products': [serialize_product(p) for p in items]}, meta=meta)


@require_methods('GET')
def search_autocomplete_api(request):
    suggestions = autocomplete_products(request.GET.get('q', ''), limit=8)
    return api_success({'suggestions': suggestions})


@require_methods('POST')
@rate_limit('photo_search', limit=10, window_seconds=60)
def search_photo_api(request):
    """Products in colours like the customer's photo. The photo is not stored."""
    upload = validate_and_sanitize_image(request.FILES.get('photo'), prefix='search')
    wanted = fingerprint(upload)
    if not wanted:
        raise ValidationError('This photo could not be read. · ဓာတ်ပုံကို ဖတ်၍ မရပါ။')
    results = [
        {'id': p.id, 'name': p.name, 'name_my': p.name_my, 'price': str(p.price), 'image_url': p.main_image_url}
        for p in similar_products(wanted)
    ]
    return api_success({'results': results})


@require_methods('GET')
@require_auth
def wishlist_view(request):
    wl, _ = Wishlist.objects.get_or_create(user=request.user)
    items = wl.items.select_related('product__category', 'variant__inventory').prefetch_related('product__images', 'product__variants__inventory')
    data = []
    for wi in items:
        prod = wi.product
        data.append({
            'id': wi.id,
            'product_id': prod.id,
            'product_name': prod.name,
            'product_slug': prod.slug,
            'price': str(prod.price),
            'status': prod.status,
            'is_available': prod.status == Product.STATUS_ACTIVE and prod.stock > 0,
            'main_image_url': prod.main_image_url,
            'variant_id': wi.variant_id,
            'variants': [
                {'id': v.id, 'size': v.size, 'color': v.color, 'available_qty': getattr(getattr(v, 'inventory', None), 'available_qty', 0)}
                for v in prod.variants.filter(is_active=True)
            ],
        })
    return api_success({'items': data})


@require_methods('POST')
@require_auth
def wishlist_add(request):
    data = parse_json_body(request)
    product_id = data.get('product_id')
    prod = Product.objects.filter(id=product_id, status=Product.STATUS_ACTIVE).first()
    if not prod:
        raise NotFoundError('Active product not found.')
    variant_id = data.get('variant_id')
    variant = ProductVariant.objects.filter(id=variant_id, product=prod, is_active=True).first() if variant_id else None
    wl, _ = Wishlist.objects.get_or_create(user=request.user)
    wi, _ = WishlistItem.objects.update_or_create(wishlist=wl, product=prod, defaults={'variant': variant})
    return api_success({'wishlist_item_id': wi.id}, message='Added to wishlist.', status=201)


@require_methods('DELETE')
@require_auth
def wishlist_remove(request, product_id: int):
    wl, _ = Wishlist.objects.get_or_create(user=request.user)
    deleted, _ = WishlistItem.objects.filter(wishlist=wl, product_id=product_id).delete()
    if not deleted:
        raise NotFoundError('Wishlist item not found.')
    return api_success(message='Removed from wishlist.')


@require_methods('POST')
@require_auth
def wishlist_move_to_cart(request, product_id: int):
    from orders.services import add_to_cart, build_cart_summary, get_or_create_cart
    wl, _ = Wishlist.objects.get_or_create(user=request.user)
    wi = WishlistItem.objects.select_related('product', 'variant').filter(wishlist=wl, product_id=product_id).first()
    if not wi:
        raise NotFoundError('Wishlist item not found.')
    data = parse_json_body(request) if request.body else {}
    variant_id = data.get('variant_id') or wi.variant_id
    if not variant_id:
        default_v = wi.product.variants.filter(is_active=True).first()
        variant_id = default_v.id if default_v else None
    if not variant_id:
        raise ValidationError('No purchasable variant selected.')
    cart = get_or_create_cart(request)
    add_to_cart(cart, variant_id=int(variant_id), quantity=int(data.get('quantity', 1)))
    wi.delete()
    return api_success({'cart': build_cart_summary(cart)}, message='Moved to shopping bag.')


@require_methods('GET', 'POST')
@optional_auth
def product_reviews(request, product_id: int):
    prod = Product.objects.filter(id=product_id).first()
    if not prod:
        raise NotFoundError('Product not found.')
    if request.method == 'GET':
        qs = prod.reviews.filter(status=Review.STATUS_APPROVED).select_related('user')
        items, meta = paginate_queryset(qs, request, default_per_page=10)
        reviews = [
            {
                'id': r.id,
                'user_name': r.user.get_full_name() or r.user.username,
                'rating': r.rating,
                'title': r.title,
                'comment': r.comment,
                'is_verified_purchase': r.is_verified_purchase,
                'created_at': r.created_at.isoformat(),
            }
            for r in items
        ]
        return api_success({'rating_avg': str(prod.rating_avg), 'review_count': prod.review_count, 'reviews': reviews}, meta=meta)

    if not request.user or not request.user.is_authenticated:
        from core.exceptions import AuthenticationError
        raise AuthenticationError('Sign in to leave a review.')
    if Review.objects.filter(product=prod, user=request.user).exists():
        raise ConflictError('You have already reviewed this product.')

    data = parse_json_body(request)
    try:
        rating = int(data.get('rating'))
    except Exception as exc:
        raise ValidationError('Rating between 1 and 5 is required.') from exc
    if rating < 1 or rating > 5:
        raise ValidationError('Rating must be between 1 and 5.')

    # Backend confirms verified purchase strictly from delivered/paid orders
    verified_order = Order.objects.filter(
        user=request.user,
        order_status=Order.STATUS_DELIVERED,
        items__product=prod,
    ).first()
    rev = Review.objects.create(
        product=prod,
        user=request.user,
        order_number=verified_order.order_number if verified_order else '',
        rating=rating,
        title=(data.get('title') or '').strip()[:150],
        comment=(data.get('comment') or '').strip(),
        is_verified_purchase=bool(verified_order),
        status=Review.STATUS_PENDING,
    )
    return api_success(
        {'review_id': rev.id, 'is_verified_purchase': rev.is_verified_purchase, 'status': rev.status},
        message='Review submitted for moderation.',
        status=201,
    )


@require_methods('POST')
@require_auth
def report_review(request, review_id: int):
    rev = Review.objects.filter(id=review_id, status=Review.STATUS_APPROVED).first()
    if not rev:
        raise NotFoundError('Review not found.')
    rev.report_count += 1
    rev.save(update_fields=['report_count'])
    return api_success(message='Review reported to moderation team.')
