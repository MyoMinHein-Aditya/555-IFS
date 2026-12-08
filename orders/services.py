"""Cart, coupon, checkout, order lifecycle, reservation expiry, and invoice services."""

from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.db.models import F, Prefetch
from django.utils import timezone

from accounts.models import Address
from core.exceptions import BusinessRuleError, ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from core.models import StoreSettings
from core.myanmar import delivery_eta, normalize_mm_phone
from core.services import get_default_tax_config, record_audit_log
from notifications.services import notify_customer, send_viber_manager_notification
from payments.models import Payment, PaymentEvent
from shipping.models import DeliveryZone
from shop.models import InventoryMovement, Product, ProductVariant
from shop.pricing import unit_prices
from shop.services import (
    commit_reserved_stock,
    release_reserved_stock,
    reserve_stock_for_variant,
    restore_sold_stock,
)
from .models import Cart, CartItem, Coupon, CouponUsage, Order, OrderItem, OrderStatusHistory, StockReservation

# The customer's order tabs. Every status belongs to exactly one.
ORDER_BUCKETS = {
    'to_pay': (Order.STATUS_PENDING_PAYMENT,),
    'checking': (Order.STATUS_PAYMENT_SUBMITTED, Order.STATUS_PAYMENT_VERIFICATION),
    'preparing': (Order.STATUS_CONFIRMED, Order.STATUS_PROCESSING, Order.STATUS_PACKED),
    'shipping': (Order.STATUS_SHIPPED, Order.STATUS_OUT_FOR_DELIVERY, Order.STATUS_DELIVERY_FAILED),
    'delivered': (Order.STATUS_DELIVERED,),
    'closed': (
        Order.STATUS_CANCELLED, Order.STATUS_RETURN_REQUESTED, Order.STATUS_RETURNED,
        Order.STATUS_REFUND_PENDING, Order.STATUS_REFUNDED,
    ),
}

ALLOWED_ORDER_TRANSITIONS = {
    Order.STATUS_PENDING_PAYMENT: {
        Order.STATUS_PAYMENT_SUBMITTED,
        Order.STATUS_PAYMENT_VERIFICATION,
        Order.STATUS_CONFIRMED,
        Order.STATUS_CANCELLED,
    },
    Order.STATUS_PAYMENT_SUBMITTED: {
        Order.STATUS_PAYMENT_VERIFICATION,
        Order.STATUS_CONFIRMED,
        Order.STATUS_PENDING_PAYMENT,
        Order.STATUS_CANCELLED,
    },
    Order.STATUS_PAYMENT_VERIFICATION: {
        Order.STATUS_CONFIRMED,
        Order.STATUS_PENDING_PAYMENT,
        Order.STATUS_CANCELLED,
    },
    Order.STATUS_CONFIRMED: {
        Order.STATUS_PROCESSING,
        Order.STATUS_PACKED,
        Order.STATUS_CANCELLED,
    },
    Order.STATUS_PROCESSING: {
        Order.STATUS_PACKED,
        Order.STATUS_CANCELLED,
    },
    Order.STATUS_PACKED: {
        Order.STATUS_SHIPPED,
        Order.STATUS_CANCELLED,
    },
    Order.STATUS_SHIPPED: {
        Order.STATUS_OUT_FOR_DELIVERY,
        Order.STATUS_DELIVERED,
        Order.STATUS_DELIVERY_FAILED,
    },
    Order.STATUS_OUT_FOR_DELIVERY: {
        Order.STATUS_DELIVERED,
        Order.STATUS_DELIVERY_FAILED,
    },
    Order.STATUS_DELIVERED: {
        Order.STATUS_RETURN_REQUESTED,
        Order.STATUS_REFUND_PENDING,
    },
    Order.STATUS_DELIVERY_FAILED: {
        Order.STATUS_SHIPPED,
        Order.STATUS_OUT_FOR_DELIVERY,
        Order.STATUS_DELIVERED,
        Order.STATUS_CANCELLED,
        Order.STATUS_RETURNED,
    },
    Order.STATUS_RETURN_REQUESTED: {
        Order.STATUS_RETURNED,
        Order.STATUS_DELIVERED,
    },
    Order.STATUS_RETURNED: {
        Order.STATUS_REFUND_PENDING,
        Order.STATUS_REFUNDED,
    },
    Order.STATUS_REFUND_PENDING: {
        Order.STATUS_REFUNDED,
    },
    Order.STATUS_REFUNDED: set(),
    Order.STATUS_CANCELLED: set(),
}


def _money(val: Decimal) -> Decimal:
    return Decimal(val).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _ensure_session_key(request) -> str:
    if hasattr(request, 'session'):
        if not request.session.session_key:
            request.session.save()
        return request.session.session_key or ''
    return ''


def get_or_create_cart(request) -> Cart:
    user = getattr(request, 'user', None)
    if user and getattr(user, 'is_authenticated', False):
        cart = Cart.objects.filter(user=user).order_by('-updated_at').first()
        if not cart:
            cart = Cart.objects.create(user=user)
        return cart

    session_key = request.META.get('HTTP_X_CART_SESSION') or _ensure_session_key(request)
    cart = Cart.objects.filter(session_key=session_key, user__isnull=True).order_by('-updated_at').first()
    if not cart:
        cart = Cart.objects.create(session_key=session_key)
    return cart


@transaction.atomic
def merge_guest_cart_into_user(user, session_key: str) -> Cart:
    """Merge guest cart items into authenticated user's cart upon login."""
    user_cart, _ = Cart.objects.get_or_create(user=user)
    if not session_key:
        return user_cart
    guest_cart = Cart.objects.filter(session_key=session_key, user__isnull=True).first()
    if not guest_cart or guest_cart.id == user_cart.id:
        return user_cart

    for g_item in guest_cart.items.select_related('variant__inventory', 'variant__product'):
        inv = getattr(g_item.variant, 'inventory', None)
        max_avail = inv.available_qty if inv else 0
        existing = CartItem.objects.filter(cart=user_cart, variant=g_item.variant).first()
        if existing:
            new_qty = existing.quantity + g_item.quantity
            if max_avail > 0:
                new_qty = min(new_qty, max_avail)
            existing.quantity = max(1, new_qty)
            existing.save(update_fields=['quantity'])
        else:
            qty = min(g_item.quantity, max_avail) if max_avail > 0 else g_item.quantity
            if qty > 0:
                CartItem.objects.create(cart=user_cart, variant=g_item.variant, quantity=qty)

    if guest_cart.coupon and not user_cart.coupon:
        user_cart.coupon = guest_cart.coupon
        user_cart.save(update_fields=['coupon'])
    guest_cart.delete()
    return user_cart


def validate_and_compute_coupon(
    coupon: Coupon,
    *,
    subtotal: Decimal,
    cart_items,
    user=None,
    customer_phone: str = '',
) -> Decimal:
    """Validate coupon rules on the backend and return computed discount amount."""
    now = timezone.now()
    if not coupon.is_active:
        raise BusinessRuleError('This coupon is inactive.')
    if now < coupon.start_at:
        raise BusinessRuleError('This coupon is not active yet.')
    if now > coupon.end_at:
        raise BusinessRuleError('This coupon has expired.')
    if subtotal < coupon.min_order_amount:
        raise BusinessRuleError(f'Minimum order of {int(coupon.min_order_amount):,} MMK required for this coupon.')
    if coupon.usage_limit is not None and coupon.usages.count() >= coupon.usage_limit:
        raise BusinessRuleError('This coupon has reached its maximum usage limit.')

    if user and getattr(user, 'is_authenticated', False):
        cust_uses = coupon.usages.filter(user=user).count()
        if cust_uses >= coupon.per_customer_limit:
            raise BusinessRuleError('You have already reached the usage limit for this coupon.')
        if coupon.first_order_only and Order.objects.filter(user=user).exclude(order_status=Order.STATUS_CANCELLED).exists():
            raise BusinessRuleError('This coupon is valid for first orders only.')
    elif customer_phone:
        cust_uses = coupon.usages.filter(customer_phone=customer_phone).count()
        if cust_uses >= coupon.per_customer_limit:
            raise BusinessRuleError('This phone number has already reached the usage limit for this coupon.')
        if coupon.first_order_only and Order.objects.filter(customer_phone=customer_phone).exclude(order_status=Order.STATUS_CANCELLED).exists():
            raise BusinessRuleError('This coupon is valid for first orders only.')

    # Compute eligible subtotal if restricted to specific categories/products
    cat_ids = set(coupon.applicable_categories.values_list('id', flat=True))
    prod_ids = set(coupon.applicable_products.values_list('id', flat=True))
    if cat_ids or prod_ids:
        eligible_subtotal = Decimal('0.00')
        prices = unit_prices(cart_items)
        for item in cart_items:
            prod = item.variant.product
            if prod.id in prod_ids or prod.category_id in cat_ids or (prod.subcategory_id and prod.subcategory_id in cat_ids):
                eligible_subtotal += prices[item.id] * item.quantity
        if eligible_subtotal <= 0:
            raise BusinessRuleError('Coupon does not apply to the items in your cart.')
    else:
        eligible_subtotal = subtotal

    if coupon.discount_type == Coupon.TYPE_PERCENT:
        discount = _money((eligible_subtotal * coupon.value) / Decimal('100'))
    else:
        discount = _money(coupon.value)

    if coupon.max_discount is not None:
        discount = min(discount, coupon.max_discount)
    return min(discount, eligible_subtotal, subtotal)


def calculate_shipping_fee(
    subtotal_after_discount: Decimal,
    *,
    township: str = '',
    city: str = '',
    settings_obj: StoreSettings | None = None,
    strict_serviceability: bool = False,
) -> tuple[Decimal, bool, str]:
    """Calculate backend shipping fee & COD availability using configured DeliveryZone serviceability."""
    cfg = settings_obj or StoreSettings.get_solo()
    zone = None
    if township and city:
        zone = DeliveryZone.objects.filter(township__iexact=township.strip(), city__iexact=city.strip()).first()
    elif township:
        zone = DeliveryZone.objects.filter(township__iexact=township.strip()).first()

    if zone and not zone.is_serviceable:
        raise BusinessRuleError(f'Delivery is currently unavailable in {zone.township}, {zone.city}.')

    if strict_serviceability and DeliveryZone.objects.filter(is_serviceable=True).exists():
        city_match = DeliveryZone.objects.filter(city__iexact=(city or '').strip(), is_serviceable=True).exists()
        if not zone and not city_match:
            raise BusinessRuleError('Delivery serviceability is not configured for the selected city/township.')

    base_fee = zone.base_fee if zone else cfg.default_shipping_fee
    cod_ok = zone.cod_available if zone else True
    eta = delivery_eta(zone.estimated_days_min, zone.estimated_days_max) if zone else delivery_eta(1, 3)

    if subtotal_after_discount >= cfg.free_shipping_threshold:
        return Decimal('0.00'), cod_ok, eta
    return _money(base_fee), cod_ok, eta


def build_cart_summary(cart: Cart, *, township: str = '', city: str = '') -> dict:
    """Recompute all cart prices, availability warnings, discounts, shipping, tax, and grand total server-side."""
    cfg = StoreSettings.get_solo()
    items = list(
        cart.items.select_related('variant__product__category', 'variant__product__tax_config', 'variant__inventory', 'variant__image')
        .prefetch_related('variant__product__price_tiers')
        .order_by('id')
    )
    warnings = []
    serialized_items = []
    subtotal = Decimal('0.00')
    savings_total = Decimal('0.00')
    prices = unit_prices(items)

    for item in items:
        v = item.variant
        prod = v.product
        inv = getattr(v, 'inventory', None)
        avail = inv.available_qty if inv else 0
        is_available = v.is_active and prod.status == Product.STATUS_ACTIVE and avail > 0
        if not v.is_active or prod.status != Product.STATUS_ACTIVE:
            warnings.append(f'{prod.name} ({v.size}/{v.color}) is no longer available. · ယခုပစ္စည်း မရနိုင်တော့ပါ။')
        elif item.quantity > avail:
            warnings.append(f'{prod.name} ({v.size}/{v.color}) only has {avail} left in stock. · {avail} ခုသာ ကျန်ပါသည်။')

        unit_price = prices[item.id]
        line_total = _money(unit_price * item.quantity)
        subtotal += line_total
        savings_total += _money((v.effective_price - unit_price) * item.quantity)

        img_url = (v.image.image.url if v.image and v.image.image else prod.main_image_url)
        serialized_items.append({
            'id': item.id,
            'variant_id': v.id,
            'product_id': prod.id,
            'product_name': prod.name,
            'product_name_my': prod.name_my,
            'product_slug': prod.slug,
            'sku': v.sku,
            'size': v.size,
            'color': v.color,
            'unit_price': str(unit_price),
            'base_price': str(v.effective_price),
            'quantity': item.quantity,
            'available_qty': avail,
            'is_available': is_available,
            'line_total': str(line_total),
            'image_url': img_url,
        })

    discount_total = Decimal('0.00')
    coupon_info = None
    if cart.coupon and items:
        try:
            discount_total = validate_and_compute_coupon(cart.coupon, subtotal=subtotal, cart_items=items, user=cart.user)
            coupon_info = {'code': cart.coupon.code, 'discount_amount': str(discount_total)}
        except BusinessRuleError as exc:
            warnings.append(f'Coupon {cart.coupon.code} removed: {exc.message}')
            cart.coupon = None
            cart.save(update_fields=['coupon'])

    taxable_base = max(Decimal('0.00'), subtotal - discount_total)
    shipping_fee, _, eta = (
        calculate_shipping_fee(taxable_base, township=township, city=city, settings_obj=cfg)
        if items
        else (Decimal('0.00'), True, delivery_eta(1, 3))
    )

    tax_total = Decimal('0.00')
    if cfg.tax_enabled and items:
        default_tax = get_default_tax_config()
        for item in items:
            tax_cfg = item.variant.product.tax_config or default_tax
            if tax_cfg and tax_cfg.rate_percent > 0:
                line = prices[item.id] * item.quantity
                share = (line / subtotal) if subtotal > 0 else Decimal('0')
                discounted_line = max(Decimal('0.00'), line - (discount_total * share))
                if cfg.tax_inclusive_pricing:
                    tax_total += _money(discounted_line - (discounted_line / (Decimal('1') + tax_cfg.rate_percent / Decimal('100'))))
                else:
                    tax_total += _money(discounted_line * (tax_cfg.rate_percent / Decimal('100')))

    grand_total = taxable_base + shipping_fee + (Decimal('0.00') if cfg.tax_inclusive_pricing else tax_total)
    return {
        'cart_id': cart.id,
        'session_key': cart.session_key,
        'items': serialized_items,
        'item_count': sum(i['quantity'] for i in serialized_items),
        'subtotal': str(_money(subtotal)),
        'savings_total': str(_money(savings_total)),
        'discount_total': str(_money(discount_total)),
        'shipping_fee': str(_money(shipping_fee)),
        'tax_total': str(_money(tax_total)),
        'tax_inclusive': cfg.tax_inclusive_pricing,
        'grand_total': str(_money(grand_total)),
        'free_shipping_threshold': str(cfg.free_shipping_threshold),
        'estimated_delivery': eta,
        'coupon': coupon_info,
        'warnings': warnings,
    }


@transaction.atomic
def add_to_cart(cart: Cart, *, variant_id: int, quantity: int = 1) -> Cart:
    if quantity <= 0:
        raise ValidationError('Quantity must be at least 1.')
    variant = ProductVariant.objects.select_related('product', 'inventory').filter(id=variant_id).first()
    if not variant or not variant.is_active or variant.product.status != Product.STATUS_ACTIVE:
        raise BusinessRuleError('Selected product variant is unavailable.')
    inv = getattr(variant, 'inventory', None)
    avail = inv.available_qty if inv else 0

    item = CartItem.objects.filter(cart=cart, variant=variant).first()
    desired_qty = (item.quantity + quantity) if item else quantity
    if desired_qty > avail:
        raise BusinessRuleError(f'Only {avail} unit(s) available for {variant.product.name} ({variant.size}/{variant.color}).')

    if item:
        item.quantity = desired_qty
        item.save(update_fields=['quantity'])
    else:
        CartItem.objects.create(cart=cart, variant=variant, quantity=desired_qty)
    cart.save(update_fields=['updated_at'])
    return cart


@transaction.atomic
def update_cart_item(cart: Cart, *, item_id: int, quantity: int | None = None, new_variant_id: int | None = None) -> Cart:
    item = CartItem.objects.select_related('variant__inventory', 'variant__product').filter(id=item_id, cart=cart).first()
    if not item:
        raise NotFoundError('Cart item not found.')

    if new_variant_id is not None and new_variant_id != item.variant_id:
        new_variant = ProductVariant.objects.select_related('product', 'inventory').filter(id=new_variant_id).first()
        if not new_variant or not new_variant.is_active or new_variant.product.status != Product.STATUS_ACTIVE:
            raise BusinessRuleError('Selected replacement variant is unavailable.')
        target_qty = quantity if quantity is not None else item.quantity
        inv = getattr(new_variant, 'inventory', None)
        avail = inv.available_qty if inv else 0
        if target_qty > avail:
            raise BusinessRuleError(f'Only {avail} unit(s) available for the selected variant.')
        existing = CartItem.objects.filter(cart=cart, variant=new_variant).first()
        if existing:
            if existing.quantity + target_qty > avail:
                raise BusinessRuleError(f'Only {avail} unit(s) available for the selected variant.')
            existing.quantity += target_qty
            existing.save(update_fields=['quantity'])
            item.delete()
        else:
            item.variant = new_variant
            item.quantity = target_qty
            item.save(update_fields=['variant', 'quantity'])
        return cart

    if quantity is not None:
        if quantity <= 0:
            item.delete()
            return cart
        inv = getattr(item.variant, 'inventory', None)
        avail = inv.available_qty if inv else 0
        if quantity > avail:
            raise BusinessRuleError(f'Only {avail} unit(s) available.')
        item.quantity = quantity
        item.save(update_fields=['quantity'])
    return cart


def _generate_order_number() -> str:
    year = timezone.localtime().year
    last_order = Order.objects.order_by('-id').first()
    seq = (last_order.id + 1) if last_order else 1
    candidate = f'555-{year}-{seq:04d}'
    while Order.objects.filter(order_number=candidate).exists():
        seq += 1
        candidate = f'555-{year}-{seq:04d}'
    return candidate


@transaction.atomic
def place_order_from_cart(cart: Cart, data: dict, *, user=None, idempotency_key: str | None = None, request=None) -> Order:
    """Create a real order inside a DB transaction, reserving inventory and notifying the manager via Viber."""
    if idempotency_key:
        existing = Order.objects.filter(idempotency_key=idempotency_key).first()
        if existing:
            return existing

    cfg = StoreSettings.get_solo()
    is_authed = bool(user and getattr(user, 'is_authenticated', False))
    if not is_authed and not cfg.allow_guest_checkout:
        raise PermissionDeniedError('Please sign in to place an order.')

    cart_items = list(
        cart.items.select_related('variant__product__category', 'variant__product__tax_config', 'variant__inventory', 'variant__image')
        .order_by('variant_id')
    )
    if not cart_items:
        raise ValidationError('Your shopping bag is empty.')

    # Resolve shipping & billing address
    address_id = data.get('address_id')
    if address_id and is_authed:
        addr = Address.objects.filter(id=address_id, user=user).first()
        if not addr:
            raise NotFoundError('Selected address not found.')
        shipping_snap = addr.to_snapshot()
        customer_name = (data.get('customer_name') or addr.recipient_name).strip()
        customer_phone = normalize_mm_phone(data.get('customer_phone') or addr.phone)
    else:
        raw_addr = data.get('shipping_address') or {}
        customer_name = (data.get('customer_name') or raw_addr.get('recipient_name') or '').strip()
        customer_phone = (data.get('customer_phone') or raw_addr.get('phone') or '').strip()
        addr_line1 = (raw_addr.get('address_line1') or data.get('address_line1') or '').strip()
        city = (raw_addr.get('city') or data.get('city') or 'Yangon').strip()
        township = (raw_addr.get('township') or data.get('township') or '').strip()
        if not customer_name or not customer_phone or not addr_line1:
            raise ValidationError(
                'Please fill in your name, phone number and address. '
                '· အမည်၊ ဖုန်းနံပါတ်နှင့် လိပ်စာ ဖြည့်ပေးပါ။'
            )
        customer_phone = normalize_mm_phone(customer_phone)
        shipping_snap = {
            'recipient_name': customer_name,
            'phone': customer_phone,
            'address_line1': addr_line1,
            'address_line2': (raw_addr.get('address_line2') or data.get('address_line2') or '').strip(),
            'township': township,
            'city': city,
            'state_region': (raw_addr.get('state_region') or data.get('state_region') or city).strip(),
            'postal_code': (raw_addr.get('postal_code') or data.get('postal_code') or '').strip(),
            'country': 'Myanmar',
        }

    billing_snap = data.get('billing_address') or shipping_snap
    customer_email = (data.get('customer_email') or (user.email if is_authed else '') or '').strip()

    payment_method = (data.get('payment_method') or Order.METHOD_KBZPAY).upper()
    if payment_method not in (Order.METHOD_KBZPAY, Order.METHOD_COD):
        raise ValidationError('Unsupported payment_method. Allowed: KBZPAY, COD.')
    if payment_method == Order.METHOD_KBZPAY and not cfg.kbzpay_enabled:
        raise BusinessRuleError('KBZPay is currently disabled.')

    # Compute subtotal from authoritative DB prices
    subtotal = Decimal('0.00')
    prices = unit_prices(cart_items)
    for ci in cart_items:
        if not ci.variant.is_active or ci.variant.product.status != Product.STATUS_ACTIVE:
            raise BusinessRuleError(f'{ci.variant.product.name} is no longer available.')
        subtotal += _money(prices[ci.id] * ci.quantity)

    # Validate coupon (explicit code overrides cart coupon)
    coupon = cart.coupon
    coupon_code = (data.get('coupon_code') or '').strip().upper()
    if coupon_code:
        coupon = Coupon.objects.filter(code=coupon_code).first()
        if not coupon:
            raise ValidationError('Invalid coupon code.')
    discount_total = Decimal('0.00')
    if coupon:
        discount_total = validate_and_compute_coupon(
            coupon, subtotal=subtotal, cart_items=cart_items, user=user if is_authed else None, customer_phone=customer_phone
        )

    taxable_base = max(Decimal('0.00'), subtotal - discount_total)
    township = shipping_snap.get('township', '')
    city = shipping_snap.get('city', '')
    shipping_fee, cod_zone_ok, _ = calculate_shipping_fee(
        taxable_base, township=township, city=city, settings_obj=cfg, strict_serviceability=True
    )

    from branches.services import commit_branch_stock, reserve_branch_stock, select_fulfillment_branch
    fulfillment_branch = select_fulfillment_branch(
        [(ci.variant, ci.quantity) for ci in cart_items],
        city=city,
    )

    # Enforce COD rules
    if payment_method == Order.METHOD_COD:
        if not cfg.cod_enabled:
            raise BusinessRuleError('Cash on Delivery is currently disabled.')
        if not cod_zone_ok or (township and township.lower() in [t.lower() for t in (cfg.cod_excluded_townships or [])]):
            raise BusinessRuleError('Cash on Delivery is not available for this delivery township.')
        if taxable_base < cfg.cod_min_order_amount or taxable_base > cfg.cod_max_order_amount:
            raise BusinessRuleError(
                f'COD is allowed for orders between {int(cfg.cod_min_order_amount):,} and {int(cfg.cod_max_order_amount):,} MMK.'
            )

    # Compute tax
    tax_total = Decimal('0.00')
    tax_breakdown = {}
    default_tax = get_default_tax_config()
    item_taxes = []
    for ci in cart_items:
        unit_price = prices[ci.id]
        line_raw = _money(unit_price * ci.quantity)
        share = (line_raw / subtotal) if subtotal > 0 else Decimal('0')
        item_disc = _money(discount_total * share)
        discounted_line = max(Decimal('0.00'), line_raw - item_disc)
        tax_cfg = ci.variant.product.tax_config or default_tax
        tax_rate = tax_cfg.rate_percent if (cfg.tax_enabled and tax_cfg) else Decimal('0.00')
        if cfg.tax_enabled and tax_rate > 0:
            if cfg.tax_inclusive_pricing:
                item_tax = _money(discounted_line - (discounted_line / (Decimal('1') + tax_rate / Decimal('100'))))
            else:
                item_tax = _money(discounted_line * (tax_rate / Decimal('100')))
        else:
            item_tax = Decimal('0.00')
        tax_total += item_tax
        if tax_rate > 0:
            key = f'{tax_cfg.code} ({tax_rate}%)'
            tax_breakdown[key] = str(_money(Decimal(tax_breakdown.get(key, '0.00')) + item_tax))
        item_taxes.append((ci, unit_price, item_disc, tax_rate, item_tax, line_raw))

    grand_total = _money(taxable_base + shipping_fee + (Decimal('0.00') if cfg.tax_inclusive_pricing else tax_total))
    now = timezone.now()
    order_number = _generate_order_number()

    initial_order_status = Order.STATUS_CONFIRMED if payment_method == Order.METHOD_COD else Order.STATUS_PENDING_PAYMENT
    reservation_expiry = now + timedelta(minutes=cfg.reservation_expiry_minutes) if payment_method == Order.METHOD_KBZPAY else None

    order = Order.objects.create(
        order_number=order_number,
        idempotency_key=idempotency_key or None,
        user=user if is_authed else None,
        fulfillment_branch=fulfillment_branch,
        customer_name=customer_name,
        customer_email=customer_email,
        customer_phone=customer_phone,
        shipping_address_snapshot=shipping_snap,
        billing_address_snapshot=billing_snap,
        payment_method=payment_method,
        payment_status=Payment.STATUS_UNPAID,
        order_status=initial_order_status,
        subtotal=subtotal,
        discount_total=discount_total,
        shipping_fee=shipping_fee,
        tax_total=tax_total,
        grand_total=grand_total,
        coupon_code_snapshot=coupon.code if coupon else '',
        tax_breakdown=tax_breakdown,
        customer_notes=(data.get('customer_notes') or '').strip(),
        reservation_expires_at=reservation_expiry,
        confirmed_at=now if payment_method == Order.METHOD_COD else None,
    )

    # Reserve stock atomically on the selected fulfillment branch (MDY priority -> YGN fallback)
    for ci, unit_price, item_disc, tax_rate, item_tax, line_raw in item_taxes:
        reserve_branch_stock(fulfillment_branch, ci.variant_id, ci.quantity, order_number=order.order_number, actor=user if is_authed else None)
        if payment_method == Order.METHOD_COD:
            commit_branch_stock(fulfillment_branch, ci.variant_id, ci.quantity, order_number=order.order_number, actor=user if is_authed else None)
            StockReservation.objects.create(
                order=order,
                branch=fulfillment_branch,
                variant=ci.variant,
                quantity=ci.quantity,
                status=StockReservation.STATUS_COMMITTED,
                expires_at=now,
            )
        else:
            StockReservation.objects.create(
                order=order,
                branch=fulfillment_branch,
                variant=ci.variant,
                quantity=ci.quantity,
                status=StockReservation.STATUS_ACTIVE,
                expires_at=reservation_expiry,
            )

        OrderItem.objects.create(
            order=order,
            product=ci.variant.product,
            variant=ci.variant,
            product_name_snapshot=ci.variant.product.name,
            sku_snapshot=ci.variant.sku,
            variant_snapshot={
                'size': ci.variant.size,
                'color': ci.variant.color,
                'image_url': ci.variant.image.image.url if ci.variant.image and ci.variant.image.image else ci.variant.product.main_image_url,
            },
            quantity=ci.quantity,
            unit_price=unit_price,
            mrp_snapshot=ci.variant.product.mrp or unit_price,
            discount_amount=item_disc,
            tax_rate=tax_rate,
            tax_amount=item_tax,
            hsn_code=ci.variant.product.hsn_code,
            line_total=line_raw,
        )

    if payment_method == Order.METHOD_COD:
        order.stock_deducted = True
        order.invoice_number = f"{cfg.invoice_prefix or 'INV-555'}-{now.year}-{order.id:05d}"
        order.invoice_issued_at = now
        order.save(update_fields=['stock_deducted', 'invoice_number', 'invoice_issued_at'])

    if coupon:
        CouponUsage.objects.create(
            coupon=coupon,
            user=user if is_authed else None,
            customer_phone=customer_phone,
            order=order,
            discount_amount=discount_total,
        )

    OrderStatusHistory.objects.create(
        order=order,
        from_status='',
        to_status=order.order_status,
        changed_by=user if is_authed else None,
        note='Order placed via storefront checkout.',
    )

    payment = Payment.objects.create(
        order=order,
        method=payment_method,
        status=Payment.STATUS_UNPAID,
        expected_amount=grand_total,
    )
    PaymentEvent.objects.create(
        payment=payment,
        event_type='PAYMENT_INITIALIZED',
        previous_status='',
        new_status=Payment.STATUS_UNPAID,
        amount=grand_total,
        actor=user if is_authed else None,
        notes=f'Initialized {payment_method} payment.',
    )

    # Clear cart
    cart.items.all().delete()
    cart.coupon = None
    cart.save(update_fields=['coupon', 'updated_at'])

    record_audit_log(
        action='ORDER_CREATED',
        entity_type='Order',
        entity_id=order.order_number,
        actor=user if is_authed else None,
        new_state={'order_status': order.order_status, 'grand_total': str(grand_total), 'payment_method': payment_method},
        request=request,
    )

    # Send notifications after DB commit
    def _post_commit_notify():
        send_viber_manager_notification(order, message_type='NEW_ORDER')
        notify_customer(
            order,
            event_type='ORDER_RECEIVED',
            title='Order Received',
            message=f'Mingalabar {order.customer_name}! Your Order #{order.order_number} ({int(order.grand_total):,} MMK) has been received.',
        )

    transaction.on_commit(_post_commit_notify)
    return order


@transaction.atomic
def transition_order_status(order: Order, new_status: str, *, actor=None, note: str = '', request=None) -> Order:
    """Enforce controlled order status transitions and maintain history + inventory safety."""
    order = Order.objects.select_for_update().get(pk=order.pk)
    if new_status == order.order_status:
        return order
    if new_status not in ALLOWED_ORDER_TRANSITIONS.get(order.order_status, set()):
        raise BusinessRuleError(f'Invalid order transition: {order.order_status} -> {new_status}.')

    if new_status == Order.STATUS_CONFIRMED and order.payment_method == Order.METHOD_KBZPAY and order.payment_status != Payment.STATUS_PAID:
        raise BusinessRuleError('KBZPay order cannot be confirmed until payment is verified as PAID.')

    prev = order.order_status
    now = timezone.now()
    order.order_status = new_status
    if new_status == Order.STATUS_CONFIRMED and not order.confirmed_at:
        order.confirmed_at = now
    elif new_status == Order.STATUS_PACKED and not order.packed_at:
        order.packed_at = now
    elif new_status == Order.STATUS_SHIPPED and not order.shipped_at:
        order.shipped_at = now
    elif new_status == Order.STATUS_DELIVERED and not order.delivered_at:
        order.delivered_at = now
        # COD payment collected upon delivery confirmation
        if order.payment_method == Order.METHOD_COD and order.payment_status == Payment.STATUS_UNPAID:
            payment = order.payments.order_by('-created_at').first()
            if payment:
                payment.status = Payment.STATUS_PAID
                payment.verified_amount = payment.expected_amount
                payment.verified_by = actor if (actor and getattr(actor, 'is_authenticated', False)) else None
                payment.verified_at = now
                payment.save()
                PaymentEvent.objects.create(
                    payment=payment,
                    event_type='COD_DELIVERED_PAID',
                    previous_status=Payment.STATUS_UNPAID,
                    new_status=Payment.STATUS_PAID,
                    amount=payment.expected_amount,
                    actor=actor if (actor and getattr(actor, 'is_authenticated', False)) else None,
                    notes='COD collected on delivery.',
                )
            order.payment_status = Payment.STATUS_PAID
    elif new_status == Order.STATUS_CANCELLED:
        order.cancelled_at = now
        order.cancellation_reason = note
        _release_or_restore_order_inventory(order, reason=InventoryMovement.REASON_RELEASED, actor=actor)
        payment = order.payments.order_by('-created_at').first()
        if payment and payment.status in (Payment.STATUS_UNPAID, Payment.STATUS_PAYMENT_SUBMITTED, Payment.STATUS_VERIFYING, Payment.STATUS_REJECTED):
            prev_pay = payment.status
            payment.status = Payment.STATUS_CANCELLED
            payment.save(update_fields=['status', 'updated_at'])
            PaymentEvent.objects.create(
                payment=payment,
                event_type='ORDER_CANCELLED',
                previous_status=prev_pay,
                new_status=Payment.STATUS_CANCELLED,
                actor=actor if (actor and getattr(actor, 'is_authenticated', False)) else None,
                notes=note,
            )
            order.payment_status = Payment.STATUS_CANCELLED

    order.save()
    OrderStatusHistory.objects.create(
        order=order,
        from_status=prev,
        to_status=new_status,
        changed_by=actor if (actor and getattr(actor, 'is_authenticated', False)) else None,
        note=note,
    )
    record_audit_log(
        action='ORDER_STATUS_CHANGED',
        entity_type='Order',
        entity_id=order.order_number,
        actor=actor,
        previous_state={'order_status': prev},
        new_state={'order_status': new_status},
        notes=note,
        request=request,
    )
    notify_customer(
        order,
        event_type=f'ORDER_{new_status}',
        title=f'Order {order.get_order_status_display()}',
        message=f'Update on Order #{order.order_number}: status is now {order.get_order_status_display()}.',
    )
    return order


def _release_or_restore_order_inventory(order: Order, *, reason: str, actor=None) -> None:
    from branches.services import release_branch_stock, restore_branch_sold_stock
    now = timezone.now()
    active_res = StockReservation.objects.select_for_update().select_related('branch').filter(order=order, status=StockReservation.STATUS_ACTIVE)
    for res in active_res:
        if res.branch:
            release_branch_stock(res.branch, res.variant_id, res.quantity, order_number=order.order_number, reason=reason, actor=actor)
        else:
            release_reserved_stock(res.variant_id, res.quantity, order_number=order.order_number, reason=reason, actor=actor)
        res.status = StockReservation.STATUS_EXPIRED if reason == InventoryMovement.REASON_EXPIRED else StockReservation.STATUS_RELEASED
        res.released_at = now
        res.save(update_fields=['status', 'released_at'])

    if order.stock_deducted:
        for item in order.items.all():
            if item.variant_id:
                if order.fulfillment_branch:
                    restore_branch_sold_stock(order.fulfillment_branch, item.variant_id, item.quantity, reference_id=order.order_number, actor=actor, notes=reason)
                else:
                    restore_sold_stock(item.variant_id, item.quantity, reference_id=order.order_number, actor=actor, notes=reason)
        order.stock_deducted = False
        order.save(update_fields=['stock_deducted'])


@transaction.atomic
def expire_pending_reservations(*, now=None) -> int:
    """Release expired unpaid stock reservations and cancel timed-out unpaid orders."""
    from branches.services import release_branch_stock
    now = now or timezone.now()
    expired_orders = Order.objects.select_for_update().filter(
        order_status=Order.STATUS_PENDING_PAYMENT,
        payment_status=Payment.STATUS_UNPAID,
        reservation_expires_at__isnull=False,
        reservation_expires_at__lt=now,
    )
    count = 0
    for order in expired_orders:
        active_res = StockReservation.objects.select_for_update().select_related('branch').filter(order=order, status=StockReservation.STATUS_ACTIVE)
        for res in active_res:
            if res.branch:
                release_branch_stock(
                    res.branch, res.variant_id, res.quantity, order_number=order.order_number, reason=InventoryMovement.REASON_EXPIRED
                )
            else:
                release_reserved_stock(
                    res.variant_id, res.quantity, order_number=order.order_number, reason=InventoryMovement.REASON_EXPIRED
                )
            res.status = StockReservation.STATUS_EXPIRED
            res.released_at = now
            res.save(update_fields=['status', 'released_at'])
        prev = order.order_status
        order.order_status = Order.STATUS_CANCELLED
        order.payment_status = Payment.STATUS_CANCELLED
        order.cancelled_at = now
        order.cancellation_reason = 'Payment window expired automatically.'
        order.save(update_fields=['order_status', 'payment_status', 'cancelled_at', 'cancellation_reason', 'updated_at'])
        OrderStatusHistory.objects.create(
            order=order,
            from_status=prev,
            to_status=Order.STATUS_CANCELLED,
            note='Stock reservation expired before payment.',
        )
        count += 1
    return count


def serialize_order(order: Order, *, include_internal: bool = False) -> dict:
    payment = order.payments.order_by('-created_at').first()
    shipment = order.shipments.order_by('-created_at').first()
    data = {
        'id': order.id,
        'order_number': order.order_number,
        'customer_name': order.customer_name,
        'customer_email': order.customer_email,
        'customer_phone': order.customer_phone,
        'shipping_address': order.shipping_address_snapshot,
        'billing_address': order.billing_address_snapshot,
        'payment_method': order.payment_method,
        'payment_status': order.payment_status,
        'order_status': order.order_status,
        'subtotal': str(order.subtotal),
        'discount_total': str(order.discount_total),
        'shipping_fee': str(order.shipping_fee),
        'tax_total': str(order.tax_total),
        'grand_total': str(order.grand_total),
        'coupon_code': order.coupon_code_snapshot,
        'tax_breakdown': order.tax_breakdown,
        'customer_notes': order.customer_notes,
        'invoice_number': order.invoice_number,
        'reservation_expires_at': order.reservation_expires_at.isoformat() if order.reservation_expires_at else None,
        'created_at': order.created_at.isoformat(),
        'items': [
            {
                'id': item.id,
                'product_id': item.product_id,
                'variant_id': item.variant_id,
                'product_name': item.product_name_snapshot,
                'sku': item.sku_snapshot,
                'variant': item.variant_snapshot,
                'quantity': item.quantity,
                'unit_price': str(item.unit_price),
                'discount_amount': str(item.discount_amount),
                'tax_rate': str(item.tax_rate),
                'tax_amount': str(item.tax_amount),
                'hsn_code': item.hsn_code,
                'line_total': str(item.line_total),
            }
            for item in order.items.all()
        ],
        'payment': {
            'id': payment.id,
            'status': payment.status,
            'expected_amount': str(payment.expected_amount),
            'submitted_amount': str(payment.submitted_amount) if payment.submitted_amount is not None else None,
            'verified_amount': str(payment.verified_amount),
            'refunded_amount': str(payment.refunded_amount),
            'customer_reference': payment.customer_reference,
            'transaction_reference': payment.transaction_reference,
            'proof_image_url': payment.proof_image.url if payment.proof_image else None,
            'rejection_reason': payment.rejection_reason,
        } if payment else None,
        'shipment': {
            'id': shipment.id,
            'provider': shipment.provider,
            'booking_mode': shipment.booking_mode,
            'tracking_id': shipment.tracking_id,
            'awb_number': shipment.awb_number,
            'tracking_url': shipment.tracking_url,
            'status': shipment.status,
            'delivery_cost': str(shipment.delivery_cost),
            'booking_date': shipment.booking_date.isoformat() if shipment.booking_date else None,
            'events': [
                {
                    'status': ev.status,
                    'description': ev.description,
                    'location': ev.location,
                    'event_time': ev.event_time.isoformat(),
                }
                for ev in shipment.tracking_events.all()
            ],
        } if shipment else None,
        'status_history': [
            {
                'from_status': h.from_status,
                'to_status': h.to_status,
                'note': h.note,
                'created_at': h.created_at.isoformat(),
            }
            for h in order.status_history.all()
        ],
    }
    if include_internal:
        data['internal_notes'] = order.internal_notes
        data['stock_deducted'] = order.stock_deducted
        data['fulfillment_branch'] = (
            {'id': order.fulfillment_branch.id, 'code': order.fulfillment_branch.code, 'name': order.fulfillment_branch.name}
            if order.fulfillment_branch
            else None
        )
        data['branch_override_reason'] = order.branch_override_reason
        data['notification_logs'] = [
            {
                'channel': n.channel,
                'message_type': n.message_type,
                'status': n.status,
                'attempt_count': n.attempt_count,
                'error_message': n.error_message,
                'created_at': n.created_at.isoformat(),
            }
            for n in order.notification_logs.all()[:10]
        ]
    return data


@transaction.atomic
def override_order_branch(order: Order, *, target_branch_code: str, reason: str, actor, request=None) -> Order:
    """Allow authorized managers to manually override fulfillment branch and record audit log."""
    from branches.models import Branch
    from branches.services import (
        commit_branch_stock,
        release_branch_stock,
        reserve_branch_stock,
        restore_branch_sold_stock,
    )

    if not (reason or '').strip():
        raise ValidationError('Override reason is required.')

    order = Order.objects.select_for_update().select_related('fulfillment_branch').get(pk=order.pk)
    if order.order_status in (Order.STATUS_SHIPPED, Order.STATUS_OUT_FOR_DELIVERY, Order.STATUS_DELIVERED, Order.STATUS_CANCELLED):
        raise BusinessRuleError(f'Cannot override branch once order is {order.order_status}.')

    target = Branch.objects.filter(code=target_branch_code.strip().upper(), operational_status=Branch.STATUS_ACTIVE).first()
    if not target:
        raise NotFoundError('Active target branch not found.')

    prev_branch = order.fulfillment_branch
    if prev_branch and prev_branch.id == target.id:
        return order

    # Move reservations or sold stock cleanly from previous branch to target branch
    if order.stock_deducted:
        for item in order.items.all():
            if item.variant_id:
                reserve_branch_stock(target, item.variant_id, item.quantity, order_number=order.order_number, actor=actor)
                commit_branch_stock(target, item.variant_id, item.quantity, order_number=order.order_number, actor=actor)
                if prev_branch:
                    restore_branch_sold_stock(prev_branch, item.variant_id, item.quantity, reference_id=order.order_number, actor=actor, notes=f'Branch override to {target.code}')
    else:
        active_res = StockReservation.objects.select_for_update().filter(order=order, status=StockReservation.STATUS_ACTIVE)
        for res in active_res:
            reserve_branch_stock(target, res.variant_id, res.quantity, order_number=order.order_number, actor=actor)
            if res.branch:
                release_branch_stock(res.branch, res.variant_id, res.quantity, order_number=order.order_number, actor=actor)
            res.branch = target
            res.save(update_fields=['branch'])

    order.fulfillment_branch = target
    order.branch_override_reason = reason.strip()
    order.branch_overridden_by = actor
    order.save(update_fields=['fulfillment_branch', 'branch_override_reason', 'branch_overridden_by', 'updated_at'])

    OrderStatusHistory.objects.create(
        order=order,
        from_status=order.order_status,
        to_status=order.order_status,
        changed_by=actor,
        note=f'Fulfillment branch overridden: {prev_branch.code if prev_branch else "NONE"} -> {target.code}. Reason: {reason}',
    )
    record_audit_log(
        action='ORDER_BRANCH_OVERRIDDEN',
        entity_type='Order',
        entity_id=order.order_number,
        actor=actor,
        previous_state={'branch': prev_branch.code if prev_branch else None},
        new_state={'branch': target.code},
        notes=reason,
        request=request,
    )
    return order


def build_invoice_data(order: Order) -> dict:
    """Build structured GST/commercial invoice data for an order."""
    cfg = StoreSettings.get_solo()
    return {
        'invoice_number': order.invoice_number or f'PROFORMA-{order.order_number}',
        'issued_at': (order.invoice_issued_at or order.created_at).isoformat(),
        'seller': {
            'name': cfg.store_name,
            'address': cfg.store_address,
            'phone': cfg.store_phone,
            'email': cfg.store_email,
            'business_registration_no': cfg.business_registration_no,
        },
        'buyer': {
            'name': order.customer_name,
            'phone': order.customer_phone,
            'email': order.customer_email,
            'billing_address': order.billing_address_snapshot,
            'shipping_address': order.shipping_address_snapshot,
        },
        'order_number': order.order_number,
        'payment_method': order.payment_method,
        'payment_status': order.payment_status,
        'currency': cfg.currency_code,
        'items': [
            {
                'name': i.product_name_snapshot,
                'sku': i.sku_snapshot,
                'variant': i.variant_snapshot,
                'hsn_code': i.hsn_code,
                'quantity': i.quantity,
                'unit_price': str(i.unit_price),
                'tax_rate': str(i.tax_rate),
                'tax_amount': str(i.tax_amount),
                'line_total': str(i.line_total),
            }
            for i in order.items.all()
        ],
        'subtotal': str(order.subtotal),
        'discount_total': str(order.discount_total),
        'shipping_fee': str(order.shipping_fee),
        'tax_total': str(order.tax_total),
        'tax_breakdown': order.tax_breakdown,
        'grand_total': str(order.grand_total),
    }
