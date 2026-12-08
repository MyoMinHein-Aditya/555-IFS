"""Catalog, variant, image, inventory, search, wishlist, and review business services."""

from decimal import Decimal
from django.db import transaction
from django.db.models import Avg, Count, F, Prefetch, Q, Sum
from django.utils import timezone
from django.utils.text import slugify

from core.exceptions import BusinessRuleError, ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from core.services import record_audit_log
from core.uploads import validate_and_sanitize_image
from .models import (
    Category,
    Inventory,
    InventoryMovement,
    Product,
    ProductImage,
    ProductVariant,
    Review,
    Wishlist,
    WishlistItem,
)


def serialize_category(cat: Category) -> dict:
    return {
        'id': cat.id,
        'name': cat.name,
        'name_my': cat.name_my,
        'slug': cat.slug,
        'parent_id': cat.parent_id,
        'description': cat.description,
        'image_url': cat.image.url if cat.image else None,
        'is_active': cat.is_active,
        'sort_order': cat.sort_order,
    }


def serialize_variant(variant: ProductVariant) -> dict:
    inv = getattr(variant, 'inventory', None)
    available = inv.available_qty if inv else 0
    reserved = inv.reserved_qty if inv else 0
    sold = inv.sold_qty if inv else 0
    threshold = inv.low_stock_threshold if inv else 3
    return {
        'id': variant.id,
        'product_id': variant.product_id,
        'sku': variant.sku,
        'size': variant.size,
        'color': variant.color,
        'color_hex': variant.color_hex,
        'price': str(variant.effective_price),
        'price_override': str(variant.price_override) if variant.price_override is not None else None,
        'barcode': variant.barcode,
        'image_url': variant.image.image.url if variant.image and variant.image.image else None,
        'is_active': variant.is_active,
        'available_qty': available,
        'reserved_qty': reserved,
        'sold_qty': sold,
        'low_stock_threshold': threshold,
        'in_stock': variant.is_active and available > 0,
        'is_low_stock': variant.is_active and 0 < available <= threshold,
    }


def serialize_product(product: Product, *, include_details: bool = False) -> dict:
    images = [
        {
            'id': img.id,
            'url': img.image.url if img.image else None,
            'alt_text': img.alt_text,
            'is_main': img.is_main,
            'sort_order': img.sort_order,
        }
        for img in product.images.all()
    ]
    variants = [serialize_variant(v) for v in product.variants.all()]
    total_available = sum(v['available_qty'] for v in variants if v['is_active']) if variants else max(0, product.stock)
    data = {
        'id': product.id,
        'name': product.name,
        'name_my': product.name_my,
        'slug': product.slug,
        'sku': product.sku,
        'category': {
            'id': product.category.id,
            'name': product.category.name,
            'name_my': product.category.name_my,
            'slug': product.category.slug,
        },
        'subcategory': (
            {'id': product.subcategory.id, 'name': product.subcategory.name, 'slug': product.subcategory.slug}
            if product.subcategory
            else None
        ),
        'short_description': product.short_description,
        'brand': product.brand,
        'price': str(product.price),
        'mrp': str(product.mrp) if product.mrp is not None else str(product.price),
        'discount_percent': product.discount_percent,
        'stock': total_available,
        'fabric': product.fabric,
        'occasion': product.occasion,
        'gender': product.gender,
        'tags': product.tags,
        'status': product.status,
        'is_featured': product.is_featured,
        'is_best_seller': product.is_best_seller,
        'is_new_arrival': product.is_new_arrival,
        'is_returnable': product.is_returnable,
        'rating_avg': str(product.rating_avg),
        'review_count': product.review_count,
        'main_image_url': product.main_image_url,
        'images': images,
        'variants': variants,
        'price_tiers': [
            {'min_quantity': t.min_quantity, 'unit_price': f'{t.unit_price:.2f}'} for t in product.price_tiers.all()
        ],
        'created_at': product.created_at.isoformat(),
    }
    if include_details:
        data.update({
            'description': product.description,
            'description_my': product.description_my,
            'weight_grams': product.weight_grams,
            'dimensions_cm': product.dimensions_cm,
            'hsn_code': product.hsn_code,
            'seo_title': product.seo_title,
            'seo_description': product.seo_description,
            'related_product_ids': list(product.related_products.values_list('id', flat=True)),
        })
    return data


def sync_product_stock_summary(product: Product) -> int:
    """Keep legacy Product.stock synced with sum of active variants' available_qty."""
    agg = (
        Inventory.objects.filter(variant__product=product, variant__is_active=True)
        .aggregate(total=Sum('available_qty'))
    )
    total = int(agg['total'] or 0)
    Product.objects.filter(pk=product.pk).update(stock=total)
    return total


def search_products(params: dict, *, include_non_active: bool = False):
    """Database-backed search and faceted product filtering without loading catalog into memory."""
    qs = Product.objects.select_related('category', 'subcategory').prefetch_related(
        'images',
        'price_tiers',
        Prefetch('variants', queryset=ProductVariant.objects.select_related('inventory', 'image__product').order_by('id')),
    )
    if not include_non_active:
        qs = qs.filter(status=Product.STATUS_ACTIVE)
    elif params.get('status'):
        qs = qs.filter(status=params['status'].upper())

    q = (params.get('q') or '').strip()
    if q:
        qs = qs.filter(
            Q(name__icontains=q)
            | Q(name_my__icontains=q)
            | Q(category__name_my__icontains=q)
            | Q(sku__icontains=q)
            | Q(variants__sku__icontains=q)
            | Q(description__icontains=q)
            | Q(short_description__icontains=q)
            | Q(brand__icontains=q)
            | Q(category__name__icontains=q)
            | Q(fabric__icontains=q)
            | Q(occasion__icontains=q)
        )

    if params.get('category'):
        cat_val = params['category'].strip()
        qs = qs.filter(Q(category__slug=cat_val) | Q(subcategory__slug=cat_val))
    if params.get('subcategory'):
        qs = qs.filter(subcategory__slug=params['subcategory'].strip())
    if params.get('size'):
        qs = qs.filter(variants__size__iexact=params['size'].strip(), variants__is_active=True)
    if params.get('color'):
        qs = qs.filter(variants__color__iexact=params['color'].strip(), variants__is_active=True)
    if params.get('fabric'):
        qs = qs.filter(fabric__icontains=params['fabric'].strip())
    if params.get('occasion'):
        qs = qs.filter(occasion__icontains=params['occasion'].strip())
    if params.get('gender'):
        qs = qs.filter(gender=params['gender'].strip().upper())
    if params.get('min_price'):
        try:
            qs = qs.filter(price__gte=Decimal(str(params['min_price'])))
        except Exception as exc:
            raise ValidationError('Invalid min_price.') from exc
    if params.get('max_price'):
        try:
            qs = qs.filter(price__lte=Decimal(str(params['max_price'])))
        except Exception as exc:
            raise ValidationError('Invalid max_price.') from exc
    if params.get('min_rating'):
        try:
            qs = qs.filter(rating_avg__gte=Decimal(str(params['min_rating'])))
        except Exception as exc:
            raise ValidationError('Invalid min_rating.') from exc
    if str(params.get('in_stock', '')).lower() in ('1', 'true', 'yes'):
        qs = qs.filter(variants__is_active=True, variants__inventory__available_qty__gt=0)
    if str(params.get('featured', '')).lower() in ('1', 'true', 'yes'):
        qs = qs.filter(is_featured=True)
    if str(params.get('best_seller', '')).lower() in ('1', 'true', 'yes'):
        qs = qs.filter(is_best_seller=True)
    if str(params.get('new_arrival', '')).lower() in ('1', 'true', 'yes'):
        qs = qs.filter(is_new_arrival=True)
    if str(params.get('on_sale', '')).lower() in ('1', 'true', 'yes'):
        qs = qs.filter(mrp__gt=F('price'))

    qs = qs.distinct()

    sort = (params.get('sort') or 'newest').strip()
    if sort == 'price_low':
        qs = qs.order_by('price', '-created_at')
    elif sort == 'price_high':
        qs = qs.order_by('-price', '-created_at')
    elif sort == 'rating':
        qs = qs.order_by('-rating_avg', '-review_count')
    elif sort == 'popular':
        qs = qs.order_by('-is_best_seller', '-review_count', '-created_at')
    else:
        qs = qs.order_by('-created_at')
    return qs


def autocomplete_products(query: str, *, limit: int = 8) -> list[dict]:
    q = (query or '').strip()
    if not q:
        return []
    matches = (
        Product.objects.filter(status=Product.STATUS_ACTIVE)
        .filter(
            Q(name__icontains=q)
            | Q(name_my__icontains=q)
            | Q(sku__icontains=q)
            | Q(brand__icontains=q)
            | Q(category__name__icontains=q)
            | Q(category__name_my__icontains=q)
        )
        .select_related('category')
        .order_by('-is_featured', '-created_at')[:limit]
    )
    return [
        {
            'id': p.id,
            'name': p.name,
            'name_my': p.name_my,
            'slug': p.slug,
            'price': str(p.price),
            'category': p.category.name,
            'category_my': p.category.name_my,
            'image_url': p.main_image_url,
        }
        for p in matches
    ]


@transaction.atomic
def create_or_update_category(data: dict, *, category_id: int | None = None, actor=None, request=None) -> Category:
    if category_id is None:
        name = (data.get('name') or '').strip()
        if not name:
            raise ValidationError('Category name is required.')
        slug = slugify(data.get('slug') or name)[:120]
        if Category.objects.filter(slug=slug).exists():
            raise ConflictError('Category slug already exists.')
        cat = Category(name=name, slug=slug)
    else:
        cat = Category.objects.filter(id=category_id).first()
        if not cat:
            raise NotFoundError('Category not found.')
        if 'name' in data and (data['name'] or '').strip():
            cat.name = data['name'].strip()
        if 'slug' in data and (data['slug'] or '').strip():
            new_slug = slugify(data['slug'])[:120]
            if Category.objects.filter(slug=new_slug).exclude(pk=cat.pk).exists():
                raise ConflictError('Category slug already exists.')
            cat.slug = new_slug

    if 'parent_id' in data:
        cat.parent_id = data['parent_id']
    if 'description' in data:
        cat.description = data['description'] or ''
    if 'name_my' in data:
        cat.name_my = (data['name_my'] or '').strip()[:150]
    if 'is_active' in data:
        cat.is_active = bool(data['is_active'])
    if 'sort_order' in data:
        cat.sort_order = int(data['sort_order'] or 0)
    cat.save()
    record_audit_log(
        action='CATEGORY_SAVED',
        entity_type='Category',
        entity_id=cat.id,
        actor=actor,
        new_state=serialize_category(cat),
        request=request,
    )
    return cat


@transaction.atomic
def create_or_update_product(data: dict, *, product_id: int | None = None, actor=None, request=None) -> Product:
    if product_id is None:
        name = (data.get('name') or '').strip()
        if not name:
            raise ValidationError('Product name is required.')
        category_id = data.get('category_id')
        category = Category.objects.filter(id=category_id).first()
        if not category:
            raise ValidationError('Valid category_id is required.')
        try:
            price = Decimal(str(data.get('price')))
        except Exception as exc:
            raise ValidationError('Valid price is required.') from exc
        if price < 0:
            raise ValidationError('Price cannot be negative.')
        prod = Product(name=name, category=category, price=price)
    else:
        prod = Product.objects.filter(id=product_id).first()
        if not prod:
            raise NotFoundError('Product not found.')
        if 'category_id' in data:
            category = Category.objects.filter(id=data['category_id']).first()
            if not category:
                raise ValidationError('Invalid category_id.')
            prod.category = category
        if 'name' in data and (data['name'] or '').strip():
            prod.name = data['name'].strip()
        if 'price' in data:
            price = Decimal(str(data['price']))
            if price < 0:
                raise ValidationError('Price cannot be negative.')
            prod.price = price

    for field in [
        'name_my', 'short_description', 'description', 'description_my', 'brand', 'fabric', 'occasion',
        'gender', 'dimensions_cm', 'hsn_code', 'seo_title', 'seo_description', 'status',
    ]:
        if field in data:
            setattr(prod, field, data[field])

    if 'subcategory_id' in data:
        prod.subcategory_id = data['subcategory_id']
    if 'mrp' in data and data['mrp'] is not None:
        prod.mrp = Decimal(str(data['mrp']))
    if 'weight_grams' in data:
        prod.weight_grams = max(1, int(data['weight_grams']))
    if 'tags' in data and isinstance(data['tags'], list):
        prod.tags = data['tags']
    for bool_field in ['is_featured', 'is_best_seller', 'is_new_arrival', 'is_returnable']:
        if bool_field in data:
            setattr(prod, bool_field, bool(data[bool_field]))
    if 'slug' in data and (data['slug'] or '').strip():
        cand = slugify(data['slug'])[:220]
        if Product.objects.filter(slug=cand).exclude(pk=prod.pk).exists():
            raise ConflictError('Product slug already exists.')
        prod.slug = cand
    if 'sku' in data and (data['sku'] or '').strip():
        cand_sku = data['sku'].strip()
        if Product.objects.filter(sku=cand_sku).exclude(pk=prod.pk).exists():
            raise ConflictError('Product SKU already exists.')
        prod.sku = cand_sku

    prod.save()

    # Create default variant if none exists on new product
    if product_id is None and not prod.variants.exists():
        initial_stock = max(0, int(data.get('initial_stock', 0)))
        variant = create_variant(
            prod,
            {
                'size': data.get('default_size', 'Free Size'),
                'color': data.get('default_color', 'Standard'),
                'initial_stock': initial_stock,
            },
            actor=actor,
            request=request,
        )
        prod.stock = initial_stock
        prod.save(update_fields=['stock'])

    record_audit_log(
        action='PRODUCT_SAVED',
        entity_type='Product',
        entity_id=prod.id,
        actor=actor,
        new_state={'name': prod.name, 'price': str(prod.price), 'status': prod.status},
        request=request,
    )
    return prod


@transaction.atomic
def create_variant(product: Product, data: dict, *, actor=None, request=None) -> ProductVariant:
    size = (data.get('size') or 'Free Size').strip()
    color = (data.get('color') or 'Standard').strip()
    if ProductVariant.objects.filter(product=product, size=size, color=color).exists():
        raise ConflictError(f'Variant {size}/{color} already exists for this product.')

    sku = (data.get('sku') or '').strip()
    if not sku:
        base_sku = product.sku or f'555-PRD-{product.id:05d}'
        suffix = slugify(f'{size}-{color}').upper()[:24] or 'VAR'
        sku = f'{base_sku}-{suffix}'
        counter = 1
        while ProductVariant.objects.filter(sku=sku).exists():
            sku = f'{base_sku}-{suffix}-{counter}'
            counter += 1
    elif ProductVariant.objects.filter(sku=sku).exists():
        raise ConflictError('Variant SKU already exists.')

    price_override = Decimal(str(data['price_override'])) if data.get('price_override') is not None else None
    variant = ProductVariant.objects.create(
        product=product,
        sku=sku,
        size=size,
        color=color,
        color_hex=(data.get('color_hex') or '').strip(),
        price_override=price_override,
        barcode=(data.get('barcode') or '').strip(),
        is_active=bool(data.get('is_active', True)),
    )
    initial_stock = max(0, int(data.get('initial_stock', 0)))
    threshold = max(0, int(data.get('low_stock_threshold', 3)))
    Inventory.objects.create(
        variant=variant,
        available_qty=initial_stock,
        reserved_qty=0,
        sold_qty=0,
        low_stock_threshold=threshold,
    )
    from branches.models import Branch, BranchInventory
    for br in Branch.objects.all():
        qty_for_br = initial_stock if br.is_default_fulfillment else 0
        BranchInventory.objects.get_or_create(
            branch=br,
            variant=variant,
            defaults={'available_qty': qty_for_br, 'low_stock_threshold': threshold},
        )
    if initial_stock > 0:
        InventoryMovement.objects.create(
            variant=variant,
            bucket=InventoryMovement.BUCKET_AVAILABLE,
            change_qty=initial_stock,
            previous_qty=0,
            new_qty=initial_stock,
            reason=InventoryMovement.REASON_INITIAL,
            reference_type='Variant',
            reference_id=str(variant.id),
            actor=actor,
        )
    sync_product_stock_summary(product)
    return variant


@transaction.atomic
def add_product_image(product: Product, uploaded_file, *, alt_text: str = '', is_main: bool = False, sort_order: int = 0) -> ProductImage:
    sanitized = validate_and_sanitize_image(uploaded_file, prefix=f'prd_{product.id}')
    if is_main or not product.images.exists():
        ProductImage.objects.filter(product=product, is_main=True).update(is_main=False)
        is_main = True
    img = ProductImage.objects.create(
        product=product,
        image=sanitized,
        alt_text=alt_text or product.name,
        is_main=is_main,
        sort_order=sort_order,
    )
    if is_main:
        product.image = img.image
        product.save(update_fields=['image'])
    return img


@transaction.atomic
def adjust_variant_inventory(
    variant_id: int,
    *,
    delta_qty: int | None = None,
    set_available_qty: int | None = None,
    reason: str = InventoryMovement.REASON_ADJUSTMENT,
    notes: str = '',
    actor=None,
    request=None,
) -> Inventory:
    """Concurrency-safe inventory adjustment using select_for_update()."""
    inv = Inventory.objects.select_for_update().select_related('variant__product').filter(variant_id=variant_id).first()
    if not inv:
        raise NotFoundError('Variant inventory record not found.')

    prev_qty = inv.available_qty
    if set_available_qty is not None:
        new_qty = int(set_available_qty)
        change = new_qty - prev_qty
    elif delta_qty is not None:
        change = int(delta_qty)
        new_qty = prev_qty + change
    else:
        raise ValidationError('Provide either delta_qty or set_available_qty.')

    if new_qty < 0:
        raise BusinessRuleError(f'Stock cannot become negative (current={prev_qty}, requested={new_qty}).')

    inv.available_qty = new_qty
    inv.save(update_fields=['available_qty', 'updated_at'])

    InventoryMovement.objects.create(
        variant=inv.variant,
        bucket=InventoryMovement.BUCKET_AVAILABLE,
        change_qty=change,
        previous_qty=prev_qty,
        new_qty=new_qty,
        reason=reason,
        reference_type='ManualAdjustment',
        reference_id=str(inv.variant_id),
        actor=actor,
        notes=notes,
    )
    sync_product_stock_summary(inv.variant.product)
    record_audit_log(
        action='INVENTORY_ADJUSTED',
        entity_type='Inventory',
        entity_id=inv.variant_id,
        actor=actor,
        previous_state={'available_qty': prev_qty},
        new_state={'available_qty': new_qty},
        notes=notes,
        request=request,
    )
    return inv


@transaction.atomic
def reserve_stock_for_variant(variant_id: int, quantity: int, *, order_number: str, actor=None) -> Inventory:
    """Atomically move stock from available_qty -> reserved_qty, preventing overselling."""
    if quantity <= 0:
        raise ValidationError('Reservation quantity must be positive.')
    inv = Inventory.objects.select_for_update().select_related('variant__product').filter(variant_id=variant_id).first()
    if not inv or not inv.variant.is_active or inv.variant.product.status != Product.STATUS_ACTIVE:
        raise BusinessRuleError('Selected product variant is unavailable.')
    if inv.available_qty < quantity:
        raise BusinessRuleError(
            f'Insufficient stock for {inv.variant.product.name} ({inv.variant.size}/{inv.variant.color}). Available: {inv.available_qty}.'
        )

    prev_avail = inv.available_qty
    inv.available_qty -= quantity
    inv.reserved_qty += quantity
    inv.save(update_fields=['available_qty', 'reserved_qty', 'updated_at'])

    InventoryMovement.objects.create(
        variant=inv.variant,
        bucket=InventoryMovement.BUCKET_AVAILABLE,
        change_qty=-quantity,
        previous_qty=prev_avail,
        new_qty=inv.available_qty,
        reason=InventoryMovement.REASON_RESERVED,
        reference_type='Order',
        reference_id=order_number,
        actor=actor,
    )
    sync_product_stock_summary(inv.variant.product)
    return inv


@transaction.atomic
def commit_reserved_stock(variant_id: int, quantity: int, *, order_number: str, actor=None) -> Inventory:
    """Commit reserved stock to sold_qty when payment is verified / order confirmed."""
    inv = Inventory.objects.select_for_update().select_related('variant__product').filter(variant_id=variant_id).first()
    if not inv:
        raise NotFoundError('Inventory record not found.')
    if inv.reserved_qty < quantity:
        raise BusinessRuleError(f'Cannot commit {quantity}; only {inv.reserved_qty} reserved.')

    prev_sold = inv.sold_qty
    inv.reserved_qty -= quantity
    inv.sold_qty += quantity
    inv.save(update_fields=['reserved_qty', 'sold_qty', 'updated_at'])

    InventoryMovement.objects.create(
        variant=inv.variant,
        bucket=InventoryMovement.BUCKET_SOLD,
        change_qty=quantity,
        previous_qty=prev_sold,
        new_qty=inv.sold_qty,
        reason=InventoryMovement.REASON_COMMITTED,
        reference_type='Order',
        reference_id=order_number,
        actor=actor,
    )
    return inv


@transaction.atomic
def release_reserved_stock(
    variant_id: int,
    quantity: int,
    *,
    order_number: str,
    reason: str = InventoryMovement.REASON_RELEASED,
    actor=None,
) -> Inventory:
    """Release reserved stock back to available_qty (on cancellation or reservation expiry)."""
    inv = Inventory.objects.select_for_update().select_related('variant__product').filter(variant_id=variant_id).first()
    if not inv:
        raise NotFoundError('Inventory record not found.')
    release_qty = min(quantity, inv.reserved_qty)
    if release_qty <= 0:
        return inv

    prev_avail = inv.available_qty
    inv.reserved_qty -= release_qty
    inv.available_qty += release_qty
    inv.save(update_fields=['available_qty', 'reserved_qty', 'updated_at'])

    InventoryMovement.objects.create(
        variant=inv.variant,
        bucket=InventoryMovement.BUCKET_AVAILABLE,
        change_qty=release_qty,
        previous_qty=prev_avail,
        new_qty=inv.available_qty,
        reason=reason,
        reference_type='Order',
        reference_id=order_number,
        actor=actor,
    )
    sync_product_stock_summary(inv.variant.product)
    return inv


@transaction.atomic
def restore_sold_stock(variant_id: int, quantity: int, *, reference_id: str, actor=None, notes: str = '') -> Inventory:
    """Restore sold stock to available_qty when a confirmed order is cancelled or return item is restocked."""
    inv = Inventory.objects.select_for_update().select_related('variant__product').filter(variant_id=variant_id).first()
    if not inv:
        raise NotFoundError('Inventory record not found.')
    prev_avail = inv.available_qty
    inv.available_qty += quantity
    inv.sold_qty = max(0, inv.sold_qty - quantity)
    inv.save(update_fields=['available_qty', 'sold_qty', 'updated_at'])

    InventoryMovement.objects.create(
        variant=inv.variant,
        bucket=InventoryMovement.BUCKET_AVAILABLE,
        change_qty=quantity,
        previous_qty=prev_avail,
        new_qty=inv.available_qty,
        reason=InventoryMovement.REASON_RETURN_RESTOCK,
        reference_type='OrderOrReturn',
        reference_id=reference_id,
        actor=actor,
        notes=notes,
    )
    sync_product_stock_summary(inv.variant.product)
    return inv


def get_low_stock_variants():
    return (
        Inventory.objects.select_related('variant__product')
        .filter(variant__is_active=True, variant__product__status=Product.STATUS_ACTIVE, available_qty__lte=F('low_stock_threshold'))
        .order_by('available_qty', 'variant__product__name')
    )


def update_product_rating_stats(product: Product) -> None:
    agg = product.reviews.filter(status=Review.STATUS_APPROVED).aggregate(avg=Avg('rating'), cnt=Count('id'))
    product.rating_avg = Decimal(str(round(agg['avg'] or 0, 2)))
    product.review_count = int(agg['cnt'] or 0)
    product.save(update_fields=['rating_avg', 'review_count'])
