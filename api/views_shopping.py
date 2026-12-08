"""Customer cart, coupons, shipping quote, checkout, orders, KBZPay submission, returns, and notifications."""

from decimal import Decimal
from django.db.models import Count, Prefetch
from accounts.auth import optional_auth, require_auth
from core.myanmar import city_my, delivery_eta, phones_match, township_my
from core.exceptions import BusinessRuleError, NotFoundError, PermissionDeniedError, ValidationError
from core.ratelimit import rate_limit
from core.responses import api_success, paginate_queryset, parse_json_body
from notifications.models import CustomerNotification
from orders.models import Coupon, Order
from orders.services import (
    ORDER_BUCKETS,
    add_to_cart,
    build_cart_summary,
    build_invoice_data,
    calculate_shipping_fee,
    get_or_create_cart,
    merge_guest_cart_into_user,
    place_order_from_cart,
    serialize_order,
    transition_order_status,
    update_cart_item,
    validate_and_compute_coupon,
)
from payments.services import serialize_payment, submit_customer_payment
from returns.models import ReturnRequest
from returns.services import create_return_request, serialize_return_request
from shipping.models import DeliveryZone
from shop.pricing import items_subtotal
from .helpers import parse_request_data, require_methods


@require_methods('GET')
@optional_auth
def cart_detail(request):
    cart = get_or_create_cart(request)
    township = request.GET.get('township', '')
    city = request.GET.get('city', '')
    return api_success({'cart': build_cart_summary(cart, township=township, city=city)})


@require_methods('POST')
@optional_auth
def cart_add_item(request):
    data = parse_json_body(request)
    variant_id = data.get('variant_id')
    if not variant_id and data.get('product_id'):
        from shop.models import ProductVariant
        first_v = ProductVariant.objects.filter(product_id=int(data['product_id']), is_active=True).order_by('id').first()
        variant_id = first_v.id if first_v else None
    if not variant_id:
        raise ValidationError('variant_id is required.')
    qty = int(data.get('quantity', 1))
    cart = get_or_create_cart(request)
    add_to_cart(cart, variant_id=int(variant_id), quantity=qty)
    return api_success({'cart': build_cart_summary(cart)}, message='Item added to bag.', status=201)


MAX_BULK_ROWS = 30


@require_methods('POST')
@optional_auth
def cart_add_bulk(request):
    """Add several options at once. A row that cannot be added does not block the others."""
    rows = parse_json_body(request).get('items')
    if not isinstance(rows, list) or not 0 < len(rows) <= MAX_BULK_ROWS:
        raise ValidationError(f'Choose between 1 and {MAX_BULK_ROWS} options.')
    try:
        wanted = [(int(row['variant_id']), int(row['quantity'])) for row in rows]
    except (TypeError, KeyError, ValueError):
        raise ValidationError('Each option needs a variant_id and a quantity.')
    cart = get_or_create_cart(request)
    added, errors = 0, []
    for variant_id, quantity in wanted:
        try:
            add_to_cart(cart, variant_id=variant_id, quantity=quantity)
            added += quantity
        except (BusinessRuleError, ValidationError) as exc:
            errors.append({'variant_id': variant_id, 'message': exc.message})
    return api_success({'cart': build_cart_summary(cart), 'added': added, 'errors': errors})


@require_methods('PATCH', 'DELETE')
@optional_auth
def cart_item_detail(request, item_id: int):
    cart = get_or_create_cart(request)
    if request.method == 'DELETE':
        update_cart_item(cart, item_id=item_id, quantity=0)
        return api_success({'cart': build_cart_summary(cart)}, message='Item removed from bag.')
    data = parse_json_body(request)
    qty = int(data['quantity']) if 'quantity' in data and data['quantity'] is not None else None
    new_variant_id = int(data['variant_id']) if data.get('variant_id') else None
    update_cart_item(cart, item_id=item_id, quantity=qty, new_variant_id=new_variant_id)
    return api_success({'cart': build_cart_summary(cart)}, message='Shopping bag updated.')


@require_methods('POST', 'DELETE')
@optional_auth
def cart_coupon(request):
    cart = get_or_create_cart(request)
    if request.method == 'DELETE':
        cart.coupon = None
        cart.save(update_fields=['coupon', 'updated_at'])
        return api_success({'cart': build_cart_summary(cart)}, message='Coupon removed.')
    data = parse_json_body(request)
    code = (data.get('code') or '').strip().upper()
    if not code:
        raise ValidationError('Coupon code is required.')
    coupon = Coupon.objects.filter(code=code).first()
    if not coupon:
        raise NotFoundError('Coupon code not found.')
    items = list(cart.items.select_related('variant__product'))
    if not items:
        raise ValidationError('Add items to your bag before applying a coupon.')
    subtotal = items_subtotal(items)
    validate_and_compute_coupon(coupon, subtotal=subtotal, cart_items=items, user=request.user)
    cart.coupon = coupon
    cart.save(update_fields=['coupon', 'updated_at'])
    return api_success({'cart': build_cart_summary(cart)}, message=f'Coupon {coupon.code} applied.')


@require_methods('POST')
@require_auth
def cart_merge(request):
    data = parse_json_body(request) if request.body else {}
    session_key = data.get('session_key') or request.META.get('HTTP_X_CART_SESSION') or ''
    cart = merge_guest_cart_into_user(request.user, session_key)
    return api_success({'cart': build_cart_summary(cart)}, message='Cart merged.')


@require_methods('POST')
@optional_auth
def coupon_validate_api(request):
    data = parse_json_body(request)
    code = (data.get('code') or '').strip().upper()
    coupon = Coupon.objects.filter(code=code).first()
    if not coupon:
        raise NotFoundError('Coupon code not found.')
    cart = get_or_create_cart(request)
    items = list(cart.items.select_related('variant__product'))
    subtotal = items_subtotal(items) if items else Decimal(str(data.get('subtotal', '0')))
    discount = validate_and_compute_coupon(coupon, subtotal=subtotal, cart_items=items, user=request.user)
    return api_success({'code': coupon.code, 'discount_amount': str(discount)})


@require_methods('GET')
def shipping_zones_api(request):
    zones = DeliveryZone.objects.filter(is_serviceable=True).order_by('city', 'township')
    return api_success({
        'zones': [
            {
                'id': z.id,
                'township': z.township,
                'township_my': township_my(z.township),
                'city': z.city,
                'city_my': city_my(z.city),
                'region': z.region,
                'base_fee': str(z.base_fee),
                'estimated_days': delivery_eta(z.estimated_days_min, z.estimated_days_max),
                'cod_available': z.cod_available,
            }
            for z in zones
        ]
    })


@require_methods('POST')
@optional_auth
def shipping_quote_api(request):
    data = parse_json_body(request)
    cart = get_or_create_cart(request)
    summary = build_cart_summary(cart, township=data.get('township', ''), city=data.get('city', ''))
    subtotal_after_disc = Decimal(summary['subtotal']) - Decimal(summary['discount_total'])
    fee, cod_ok, eta = calculate_shipping_fee(
        max(Decimal('0.00'), subtotal_after_disc),
        township=data.get('township', ''),
        city=data.get('city', ''),
    )
    return api_success({
        'shipping_fee': str(fee),
        'cod_available': cod_ok,
        'estimated_delivery': eta,
        'free_shipping_threshold': summary['free_shipping_threshold'],
    })


@require_methods('POST')
@optional_auth
@rate_limit('checkout', limit=15, window_seconds=60)
def checkout_place_order(request):
    data = parse_json_body(request)
    cart = get_or_create_cart(request)
    idemp_key = request.META.get('HTTP_IDEMPOTENCY_KEY') or data.get('idempotency_key')
    order = place_order_from_cart(cart, data, user=request.user, idempotency_key=idemp_key, request=request)
    return api_success({'order': serialize_order(order)}, message='Order placed successfully.', status=201)


def _get_accessible_order(request, order_number: str) -> Order:
    clean_num = order_number.lstrip('#')
    order = (
        Order.objects.prefetch_related('items', 'payments', 'shipments__tracking_events', 'status_history')
        .filter(order_number=clean_num)
        .first()
    )
    if not order:
        raise NotFoundError('Order not found.')
    user = getattr(request, 'user', None)
    if user and getattr(user, 'is_authenticated', False):
        if order.user_id == user.id:
            return order
        from accounts.rbac import user_has_permission
        if user_has_permission(user, 'orders.view'):
            return order
        raise PermissionDeniedError('You do not have permission to access this order.')
    # Guest lookup requires matching customer_phone query param or header
    phone = (request.GET.get('phone') or request.META.get('HTTP_X_CUSTOMER_PHONE') or '').strip()
    if phone and phones_match(phone, order.customer_phone):
        return order
    raise PermissionDeniedError('Authentication or matching order phone verification required.')


@require_methods('GET')
@require_auth
def customer_order_list(request):
    mine = Order.objects.filter(user=request.user)
    by_status = dict(mine.order_by().values_list('order_status').annotate(n=Count('id')))
    counts = {name: sum(by_status.get(s, 0) for s in statuses) for name, statuses in ORDER_BUCKETS.items()}
    qs = mine.prefetch_related('items', 'payments', 'shipments__tracking_events', 'status_history')
    bucket = request.GET.get('bucket')
    if bucket in ORDER_BUCKETS:
        qs = qs.filter(order_status__in=ORDER_BUCKETS[bucket])
    items, meta = paginate_queryset(qs, request, default_per_page=15)
    return api_success({'orders': [serialize_order(o) for o in items], 'bucket_counts': counts}, meta=meta)


@require_methods('GET')
@optional_auth
def customer_order_detail(request, order_number: str):
    order = _get_accessible_order(request, order_number)
    return api_success({'order': serialize_order(order)})


@require_methods('POST')
@optional_auth
def customer_order_cancel(request, order_number: str):
    order = _get_accessible_order(request, order_number)
    if order.order_status not in (
        Order.STATUS_PENDING_PAYMENT,
        Order.STATUS_PAYMENT_SUBMITTED,
        Order.STATUS_PAYMENT_VERIFICATION,
        Order.STATUS_CONFIRMED,
    ):
        raise BusinessRuleError('This order can no longer be cancelled by customer.')
    data = parse_json_body(request) if request.body else {}
    reason = (data.get('reason') or 'Cancelled by customer').strip()
    updated = transition_order_status(order, Order.STATUS_CANCELLED, actor=request.user, note=reason, request=request)
    return api_success({'order': serialize_order(updated)}, message='Order cancelled.')


@require_methods('GET')
@optional_auth
def customer_order_invoice(request, order_number: str):
    order = _get_accessible_order(request, order_number)
    return api_success({'invoice': build_invoice_data(order)})


@require_methods('POST')
@optional_auth
@rate_limit('payment_submit', limit=15, window_seconds=60)
def payment_submit_api(request, order_number: str):
    clean_num = order_number.lstrip('#')
    order = Order.objects.filter(order_number=clean_num).first()
    if not order:
        raise NotFoundError('Order not found.')
    # Verify customer owns order or matches phone
    user = getattr(request, 'user', None)
    data = parse_request_data(request)
    if order.user_id:
        if not (user and user.is_authenticated and order.user_id == user.id):
            phone = (data.get('customer_phone') or request.GET.get('phone') or '').strip()
            if not phones_match(phone, order.customer_phone):
                raise PermissionDeniedError('You do not have permission to submit payment for this order.')
    else:
        phone = (data.get('customer_phone') or request.GET.get('phone') or '').strip()
        if not phones_match(phone, order.customer_phone):
            raise PermissionDeniedError('Matching customer_phone is required to submit payment for a guest order.')

    proof_file = request.FILES.get('proof_image')
    payment = submit_customer_payment(
        order,
        customer_reference=data.get('customer_reference', ''),
        submitted_amount=data.get('submitted_amount'),
        proof_file=proof_file,
        notes=data.get('notes', ''),
        actor=user,
        request=request,
    )
    return api_success({'payment': serialize_payment(payment)}, message='Payment proof submitted for verification.')


@require_methods('GET', 'POST')
@require_auth
def customer_returns_api(request):
    if request.method == 'GET':
        qs = ReturnRequest.objects.filter(user=request.user).select_related('order').prefetch_related('items__order_item')
        items, meta = paginate_queryset(qs, request, default_per_page=15)
        return api_success({'returns': [serialize_return_request(r) for r in items]}, meta=meta)

    data = parse_request_data(request)
    # If multipart, parse items JSON if string
    if isinstance(data.get('items'), str):
        import json
        try:
            data['items'] = json.loads(data['items'])
        except Exception as exc:
            raise ValidationError('items must be valid JSON array.') from exc
    order_number = (data.get('order_number') or '').lstrip('#')
    order = Order.objects.filter(order_number=order_number, user=request.user).first()
    if not order:
        raise NotFoundError('Order not found.')
    ret = create_return_request(
        order,
        data,
        user=request.user,
        evidence_file=request.FILES.get('evidence_image'),
        request=request,
    )
    return api_success({'return_request': serialize_return_request(ret)}, message='Return/Exchange request submitted.', status=201)


@require_methods('POST')
@require_auth
def customer_exchange_api(request):
    data = parse_request_data(request)
    if isinstance(data.get('items'), str):
        import json
        try:
            data['items'] = json.loads(data['items'])
        except Exception as exc:
            raise ValidationError('items must be valid JSON array.') from exc
    data['request_type'] = ReturnRequest.TYPE_EXCHANGE
    order_number = (data.get('order_number') or '').lstrip('#')
    order = Order.objects.filter(order_number=order_number, user=request.user).first()
    if not order:
        raise NotFoundError('Order not found.')
    ret = create_return_request(order, data, user=request.user, evidence_file=request.FILES.get('evidence_image'), request=request)
    return api_success({'return_request': serialize_return_request(ret)}, message='Exchange request submitted.', status=201)


@require_methods('GET')
@require_auth
def customer_notifications_api(request):
    qs = CustomerNotification.objects.filter(user=request.user)
    items, meta = paginate_queryset(qs, request, default_per_page=20)
    return api_success({
        'notifications': [
            {
                'id': n.id,
                'order_number': n.order.order_number if n.order else None,
                'title': n.title,
                'message': n.message,
                'is_read': n.is_read,
                'created_at': n.created_at.isoformat(),
            }
            for n in items
        ]
    }, meta=meta)


@require_methods('POST')
@require_auth
def customer_notification_read(request, notif_id: int):
    updated = CustomerNotification.objects.filter(id=notif_id, user=request.user).update(is_read=True)
    if not updated:
        raise NotFoundError('Notification not found.')
    return api_success(message='Notification marked as read.')
