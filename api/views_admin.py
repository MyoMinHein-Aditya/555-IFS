"""RBAC-protected Admin & Manager API endpoints (/api/v1/admin/* and /api/v1/analytics/*)."""

from decimal import Decimal
from django.contrib.auth.models import User
from django.db.models import Q
from django.http import FileResponse
from django.utils import timezone

from accounts.auth import require_permission
from accounts.models import CustomerProfile, Role
from accounts.services import assign_role_to_user, serialize_address, serialize_user
from analytics.services import get_analytics_summary
from core.exceptions import BusinessRuleError, NotFoundError, ValidationError
from core.models import AuditLog, TaxConfiguration
from core.responses import api_success, paginate_queryset, parse_json_body
from core.services import (
    get_store_settings,
    record_audit_log,
    serialize_admin_store_settings,
    update_store_settings,
)
from notifications.models import NotificationLog
from notifications.services import retry_failed_viber_notifications, send_viber_manager_notification
from orders.models import Coupon, Order
from orders.services import serialize_order, transition_order_status
from payments.models import Payment
from payments.services import reject_payment, serialize_payment, verify_payment
from returns.models import Refund, ReturnRequest
from returns.services import complete_refund, initiate_refund, serialize_refund, serialize_return_request, update_return_request
from shipping.models import Shipment
from shipping.services import add_tracking_update, create_shipment_for_order, serialize_shipment
from shop.models import Category, Inventory, InventoryMovement, Product, ProductImage, ProductVariant, Review
from shop.services import (
    add_product_image,
    adjust_variant_inventory,
    create_or_update_category,
    create_or_update_product,
    create_variant,
    get_low_stock_variants,
    search_products,
    serialize_category,
    serialize_product,
    serialize_variant,
    update_product_rating_stats,
)
from .helpers import parse_request_data, require_methods


# --- Products & Categories ---
@require_methods('GET', 'POST')
def admin_products_api(request):
    if request.method == 'GET':
        return _admin_products_list(request)
    return _admin_products_create(request)


@require_permission('catalog.view')
def _admin_products_list(request):
    qs = search_products(request.GET.dict(), include_non_active=True)
    items, meta = paginate_queryset(qs, request, default_per_page=25)
    return api_success({'products': [serialize_product(p, include_details=True) for p in items]}, meta=meta)


@require_permission('catalog.manage')
def _admin_products_create(request):
    data = parse_json_body(request)
    prod = create_or_update_product(data, actor=request.user, request=request)
    return api_success({'product': serialize_product(prod, include_details=True)}, message='Product created.', status=201)


@require_methods('GET', 'PATCH', 'DELETE')
def admin_product_detail_api(request, product_id: int):
    if request.method == 'GET':
        return _admin_product_get(request, product_id)
    if request.method == 'PATCH':
        return _admin_product_patch(request, product_id)
    return _admin_product_delete(request, product_id)


@require_permission('catalog.view')
def _admin_product_get(request, product_id: int):
    prod = Product.objects.select_related('category', 'subcategory').prefetch_related('images', 'variants__inventory').filter(id=product_id).first()
    if not prod:
        raise NotFoundError('Product not found.')
    return api_success({'product': serialize_product(prod, include_details=True)})


@require_permission('catalog.manage')
def _admin_product_patch(request, product_id: int):
    data = parse_json_body(request)
    prod = create_or_update_product(data, product_id=product_id, actor=request.user, request=request)
    return api_success({'product': serialize_product(prod, include_details=True)}, message='Product updated.')


@require_permission('catalog.manage')
def _admin_product_delete(request, product_id: int):
    prod = Product.objects.filter(id=product_id).first()
    if not prod:
        raise NotFoundError('Product not found.')
    if prod.order_items.exists():
        prod.status = Product.STATUS_ARCHIVED
        prod.save(update_fields=['status'])
        record_audit_log(action='PRODUCT_ARCHIVED', entity_type='Product', entity_id=prod.id, actor=request.user, request=request)
        return api_success(message='Product archived (has historical orders).')
    prod.delete()
    record_audit_log(action='PRODUCT_DELETED', entity_type='Product', entity_id=product_id, actor=request.user, request=request)
    return api_success(message='Product deleted.')


@require_methods('POST')
@require_permission('catalog.manage')
def admin_product_variants_api(request, product_id: int):
    prod = Product.objects.filter(id=product_id).first()
    if not prod:
        raise NotFoundError('Product not found.')
    data = parse_json_body(request)
    variant = create_variant(prod, data, actor=request.user, request=request)
    return api_success({'variant': serialize_variant(variant)}, message='Variant created.', status=201)


@require_methods('POST')
@require_permission('catalog.manage')
def admin_product_images_api(request, product_id: int):
    prod = Product.objects.filter(id=product_id).first()
    if not prod:
        raise NotFoundError('Product not found.')
    uploaded = request.FILES.get('image')
    data = parse_request_data(request)
    img = add_product_image(
        prod,
        uploaded,
        alt_text=data.get('alt_text', ''),
        is_main=str(data.get('is_main', '')).lower() in ('1', 'true', 'yes'),
        sort_order=int(data.get('sort_order', 0) or 0),
    )
    return api_success({'image': {'id': img.id, 'url': img.image.url, 'is_main': img.is_main}}, message='Image uploaded.', status=201)


@require_methods('PATCH', 'DELETE')
@require_permission('catalog.manage')
def admin_product_image_detail_api(request, product_id: int, image_id: int):
    img = ProductImage.objects.filter(id=image_id, product_id=product_id).first()
    if not img:
        raise NotFoundError('Product image not found.')
    if request.method == 'DELETE':
        img.delete()
        return api_success(message='Image deleted.')
    data = parse_json_body(request)
    if data.get('is_main'):
        ProductImage.objects.filter(product_id=product_id, is_main=True).update(is_main=False)
        img.is_main = True
        img.product.image = img.image
        img.product.save(update_fields=['image'])
    if 'sort_order' in data:
        img.sort_order = int(data['sort_order'])
    if 'alt_text' in data:
        img.alt_text = data['alt_text']
    img.save()
    return api_success({'image': {'id': img.id, 'url': img.image.url, 'is_main': img.is_main, 'sort_order': img.sort_order}})


@require_methods('GET', 'POST')
def admin_categories_api(request):
    if request.method == 'GET':
        return _admin_categories_list(request)
    return _admin_categories_create(request)


@require_permission('catalog.view')
def _admin_categories_list(request):
    return api_success({'categories': [serialize_category(c) for c in Category.objects.all().order_by('sort_order', 'name')]})


@require_permission('catalog.manage')
def _admin_categories_create(request):
    data = parse_json_body(request)
    cat = create_or_update_category(data, actor=request.user, request=request)
    return api_success({'category': serialize_category(cat)}, status=201)


@require_methods('PATCH')
@require_permission('catalog.manage')
def admin_category_detail_api(request, category_id: int):
    data = parse_json_body(request)
    cat = create_or_update_category(data, category_id=category_id, actor=request.user, request=request)
    return api_success({'category': serialize_category(cat)})


# --- Inventory ---
@require_methods('GET')
@require_permission('inventory.view')
def admin_inventory_list_api(request):
    qs = Inventory.objects.select_related('variant__product').order_by('available_qty', 'variant__product__name')
    items, meta = paginate_queryset(qs, request, default_per_page=30)
    return api_success({'inventory': [serialize_variant(inv.variant) for inv in items]}, meta=meta)


@require_methods('GET')
@require_permission('inventory.view')
def admin_inventory_low_stock_api(request):
    low = get_low_stock_variants()
    return api_success({'low_stock_variants': [serialize_variant(inv.variant) for inv in low]})


@require_methods('GET')
@require_permission('inventory.view')
def admin_inventory_movements_api(request):
    qs = InventoryMovement.objects.select_related('variant__product', 'actor')
    if request.GET.get('variant_id'):
        qs = qs.filter(variant_id=int(request.GET['variant_id']))
    items, meta = paginate_queryset(qs, request, default_per_page=30)
    return api_success({
        'movements': [
            {
                'id': m.id,
                'variant_sku': m.variant.sku,
                'product_name': m.variant.product.name,
                'bucket': m.bucket,
                'change_qty': m.change_qty,
                'previous_qty': m.previous_qty,
                'new_qty': m.new_qty,
                'reason': m.reason,
                'reference_id': m.reference_id,
                'actor': m.actor.username if m.actor else None,
                'notes': m.notes,
                'created_at': m.created_at.isoformat(),
            }
            for m in items
        ]
    }, meta=meta)


@require_methods('POST')
@require_permission('inventory.adjust')
def admin_inventory_adjust_api(request, variant_id: int):
    data = parse_json_body(request)
    inv = adjust_variant_inventory(
        variant_id,
        delta_qty=data.get('delta_qty'),
        set_available_qty=data.get('set_available_qty'),
        notes=data.get('notes', ''),
        actor=request.user,
        request=request,
    )
    return api_success({'variant': serialize_variant(inv.variant)}, message='Inventory updated.')


@require_methods('POST')
@require_permission('inventory.adjust')
def admin_inventory_bulk_api(request):
    data = parse_json_body(request)
    updates = data.get('updates') or []
    if not isinstance(updates, list) or not updates:
        raise ValidationError('Provide a non-empty updates list.')
    results = []
    for entry in updates:
        inv = adjust_variant_inventory(
            int(entry['variant_id']),
            delta_qty=entry.get('delta_qty'),
            set_available_qty=entry.get('set_available_qty'),
            reason=InventoryMovement.REASON_BULK_UPDATE,
            notes=entry.get('notes', 'Bulk inventory update'),
            actor=request.user,
            request=request,
        )
        results.append(serialize_variant(inv.variant))
    return api_success({'updated': results}, message=f'Updated {len(results)} variant(s).')


# --- Orders ---
@require_methods('GET')
@require_permission('orders.view')
def admin_orders_list_api(request):
    from accounts.rbac import user_has_permission
    qs = Order.objects.select_related('fulfillment_branch').prefetch_related('items', 'payments', 'shipments__tracking_events', 'status_history', 'notification_logs')
    if not (request.user.is_superuser or user_has_permission(request.user, 'branches.manage')):
        # Branch managers/staff only see orders for their assigned branches (if assigned to any branch)
        from branches.models import Branch
        assigned = Branch.objects.filter(Q(manager=request.user) | Q(staff=request.user))
        if assigned.exists():
            qs = qs.filter(fulfillment_branch__in=assigned)
    if request.GET.get('branch'):
        qs = qs.filter(fulfillment_branch__code=request.GET['branch'].upper())
    tab = (request.GET.get('tab') or '').lower()
    if tab == 'new':
        qs = qs.filter(order_status__in=[Order.STATUS_PENDING_PAYMENT, Order.STATUS_CONFIRMED])
    elif tab == 'awaiting_payment':
        qs = qs.filter(order_status=Order.STATUS_PENDING_PAYMENT)
    elif tab == 'payment_verification':
        qs = qs.filter(order_status__in=[Order.STATUS_PAYMENT_SUBMITTED, Order.STATUS_PAYMENT_VERIFICATION])
    elif tab == 'paid':
        qs = qs.filter(payment_status=Payment.STATUS_PAID)
    elif tab == 'processing':
        qs = qs.filter(order_status=Order.STATUS_PROCESSING)
    elif tab == 'ready_to_pack':
        qs = qs.filter(order_status__in=[Order.STATUS_CONFIRMED, Order.STATUS_PROCESSING])
    elif tab == 'packed':
        qs = qs.filter(order_status=Order.STATUS_PACKED)
    elif tab == 'shipped':
        qs = qs.filter(order_status__in=[Order.STATUS_SHIPPED, Order.STATUS_OUT_FOR_DELIVERY])
    elif tab == 'delivered':
        qs = qs.filter(order_status=Order.STATUS_DELIVERED)
    elif tab == 'cancelled':
        qs = qs.filter(order_status=Order.STATUS_CANCELLED)
    elif tab == 'returns':
        qs = qs.filter(order_status__in=[Order.STATUS_RETURN_REQUESTED, Order.STATUS_RETURNED, Order.STATUS_REFUND_PENDING, Order.STATUS_REFUNDED])

    if request.GET.get('status'):
        qs = qs.filter(order_status=request.GET['status'].upper())
    if request.GET.get('payment_status'):
        qs = qs.filter(payment_status=request.GET['payment_status'].upper())
    if request.GET.get('q'):
        q = request.GET['q'].strip()
        qs = qs.filter(
            Q(order_number__icontains=q)
            | Q(customer_name__icontains=q)
            | Q(customer_phone__icontains=q)
            | Q(customer_email__icontains=q)
        )

    items, meta = paginate_queryset(qs, request, default_per_page=20)
    return api_success({'orders': [serialize_order(o, include_internal=True) for o in items]}, meta=meta)


@require_methods('GET')
@require_permission('orders.view')
def admin_order_detail_api(request, order_number: str):
    clean_num = order_number.lstrip('#')
    order = Order.objects.prefetch_related('items', 'payments', 'shipments__tracking_events', 'status_history', 'notification_logs').filter(order_number=clean_num).first()
    if not order:
        raise NotFoundError('Order not found.')
    return api_success({'order': serialize_order(order, include_internal=True)})


@require_methods('POST')
@require_permission('orders.manage')
def admin_order_status_api(request, order_number: str):
    clean_num = order_number.lstrip('#')
    order = Order.objects.filter(order_number=clean_num).first()
    if not order:
        raise NotFoundError('Order not found.')
    data = parse_json_body(request)
    new_status = (data.get('status') or '').strip().upper()
    if not new_status:
        raise ValidationError('status is required.')
    if new_status == Order.STATUS_CANCELLED:
        from accounts.rbac import user_has_permission
        if not user_has_permission(request.user, 'orders.cancel'):
            from core.exceptions import PermissionDeniedError
            raise PermissionDeniedError('Missing required permission: orders.cancel')
    updated = transition_order_status(order, new_status, actor=request.user, note=data.get('note', ''), request=request)
    return api_success({'order': serialize_order(updated, include_internal=True)}, message=f'Order updated to {new_status}.')


@require_methods('POST')
@require_permission('orders.manage')
def admin_order_notes_api(request, order_number: str):
    clean_num = order_number.lstrip('#')
    order = Order.objects.filter(order_number=clean_num).first()
    if not order:
        raise NotFoundError('Order not found.')
    data = parse_json_body(request)
    order.internal_notes = (data.get('internal_notes') or '').strip()
    order.save(update_fields=['internal_notes', 'updated_at'])
    record_audit_log(action='ORDER_NOTE_UPDATED', entity_type='Order', entity_id=order.order_number, actor=request.user, request=request)
    return api_success({'order': serialize_order(order, include_internal=True)}, message='Internal notes updated.')


# --- Payments (Manual KBZPay) ---
@require_methods('GET')
@require_permission('payments.view')
def admin_payments_list_api(request):
    qs = Payment.objects.select_related('order', 'verified_by').order_by('-created_at')
    if request.GET.get('status'):
        qs = qs.filter(status=request.GET['status'].upper())
    items, meta = paginate_queryset(qs, request, default_per_page=25)
    return api_success({'payments': [serialize_payment(p) for p in items]}, meta=meta)


@require_methods('POST')
@require_permission('payments.verify')
def admin_payment_verify_api(request, payment_id: int):
    data = parse_json_body(request)
    payment = verify_payment(
        payment_id,
        received_amount=data.get('received_amount'),
        transaction_reference=data.get('transaction_reference', ''),
        notes=data.get('notes', ''),
        allow_partial=bool(data.get('allow_partial', False)),
        manager=request.user,
        request=request,
    )
    return api_success({'payment': serialize_payment(payment)}, message='Payment verified and order confirmed.')


@require_methods('POST')
@require_permission('payments.verify')
def admin_payment_reject_api(request, payment_id: int):
    data = parse_json_body(request)
    payment = reject_payment(
        payment_id,
        reason=data.get('reason', ''),
        notes=data.get('notes', ''),
        manager=request.user,
        request=request,
    )
    return api_success({'payment': serialize_payment(payment)}, message='Payment rejected.')


@require_methods('GET')
@require_permission('payments.view')
def admin_payment_proof_api(request, payment_id: int):
    payment = Payment.objects.filter(id=payment_id).first()
    if not payment or not payment.proof_image:
        raise NotFoundError('Payment proof image not found.')
    return FileResponse(payment.proof_image.open('rb'))


# --- Shipping (Delivery Dispatch) ---
@require_methods('POST')
@require_permission('shipping.manage')
def admin_create_shipment_api(request, order_number: str):
    clean_num = order_number.lstrip('#')
    order = Order.objects.prefetch_related('items').filter(order_number=clean_num).first()
    if not order:
        raise NotFoundError('Order not found.')
    data = parse_json_body(request)
    shipment = create_shipment_for_order(order, data, actor=request.user, request=request)
    return api_success({'shipment': serialize_shipment(shipment)}, message='Shipment created.', status=201)


@require_methods('POST')
@require_permission('shipping.manage')
def admin_shipment_tracking_api(request, shipment_id: int):
    shipment = Shipment.objects.select_related('order').filter(id=shipment_id).first()
    if not shipment:
        raise NotFoundError('Shipment not found.')
    data = parse_json_body(request)
    ev = add_tracking_update(
        shipment,
        status=(data.get('status') or '').upper(),
        description=data.get('description', ''),
        location=data.get('location', ''),
        actor=request.user,
        request=request,
    )
    return api_success({'shipment': serialize_shipment(shipment), 'event_added': bool(ev)}, message='Tracking updated.')


# --- Returns & Refunds ---
@require_methods('GET')
@require_permission('returns.view')
def admin_returns_list_api(request):
    qs = ReturnRequest.objects.select_related('order').prefetch_related('items__order_item')
    if request.GET.get('status'):
        qs = qs.filter(status=request.GET['status'].upper())
    items, meta = paginate_queryset(qs, request, default_per_page=20)
    return api_success({'returns': [serialize_return_request(r) for r in items]}, meta=meta)


@require_methods('POST')
@require_permission('returns.manage')
def admin_return_action_api(request, return_number: str):
    ret = ReturnRequest.objects.filter(return_number=return_number).first()
    if not ret:
        raise NotFoundError('Return request not found.')
    data = parse_json_body(request)
    updated = update_return_request(
        ret,
        action=data.get('action', ''),
        admin_notes=data.get('admin_notes', ''),
        restore_stock=bool(data.get('restore_stock', True)),
        pickup_tracking_id=data.get('pickup_tracking_id', ''),
        received_condition=data.get('received_condition', ''),
        manager=request.user,
        request=request,
    )
    return api_success({'return_request': serialize_return_request(updated)}, message='Return request updated.')


@require_methods('GET', 'POST')
def admin_refunds_api(request):
    if request.method == 'GET':
        return _admin_refunds_list(request)
    return _admin_refunds_create(request)


@require_permission('payments.view')
def _admin_refunds_list(request):
    qs = Refund.objects.select_related('order', 'payment', 'return_request')
    items, meta = paginate_queryset(qs, request, default_per_page=20)
    return api_success({'refunds': [serialize_refund(r) for r in items]}, meta=meta)


@require_permission('payments.refund')
def _admin_refunds_create(request):
    data = parse_json_body(request)
    order_number = (data.get('order_number') or '').lstrip('#')
    order = Order.objects.filter(order_number=order_number).first()
    if not order:
        raise NotFoundError('Order not found.')
    ret = None
    if data.get('return_number'):
        ret = ReturnRequest.objects.filter(return_number=data['return_number'], order=order).first()
        if not ret:
            raise NotFoundError('Return request not found for this order.')
    refund = initiate_refund(
        order,
        amount=data.get('amount'),
        method=(data.get('method') or Refund.METHOD_KBZPAY).upper(),
        return_request=ret,
        notes=data.get('notes', ''),
        manager=request.user,
        request=request,
    )
    return api_success({'refund': serialize_refund(refund)}, message='Refund initiated.', status=201)


@require_methods('POST')
@require_permission('payments.refund')
def admin_refund_complete_api(request, refund_number: str):
    refund = Refund.objects.filter(refund_number=refund_number).first()
    if not refund:
        raise NotFoundError('Refund not found.')
    data = parse_json_body(request)
    updated = complete_refund(
        refund,
        transaction_reference=data.get('transaction_reference', ''),
        notes=data.get('notes', ''),
        manager=request.user,
        request=request,
    )
    return api_success({'refund': serialize_refund(updated)}, message='Refund completed.')


# --- Coupons, Reviews, Customers, Roles, Notifications, Audit, Settings, Analytics ---
@require_methods('GET', 'POST')
@require_permission('coupons.manage')
def admin_coupons_api(request):
    if request.method == 'GET':
        coupons = Coupon.objects.all().order_by('-created_at')
        return api_success({
            'coupons': [
                {
                    'id': c.id,
                    'code': c.code,
                    'discount_type': c.discount_type,
                    'value': str(c.value),
                    'min_order_amount': str(c.min_order_amount),
                    'max_discount': str(c.max_discount) if c.max_discount else None,
                    'start_at': c.start_at.isoformat(),
                    'end_at': c.end_at.isoformat(),
                    'is_active': c.is_active,
                    'usage_count': c.usages.count(),
                }
                for c in coupons
            ]
        })
    data = parse_json_body(request)
    c = Coupon.objects.create(
        code=data['code'],
        description=data.get('description', ''),
        discount_type=(data.get('discount_type') or Coupon.TYPE_PERCENT).upper(),
        value=Decimal(str(data['value'])),
        min_order_amount=Decimal(str(data.get('min_order_amount', '0'))),
        max_discount=Decimal(str(data['max_discount'])) if data.get('max_discount') is not None else None,
        start_at=data.get('start_at') or timezone.now(),
        end_at=data['end_at'],
        usage_limit=data.get('usage_limit'),
        per_customer_limit=int(data.get('per_customer_limit', 1)),
        first_order_only=bool(data.get('first_order_only', False)),
        is_active=bool(data.get('is_active', True)),
    )
    record_audit_log(action='COUPON_CREATED', entity_type='Coupon', entity_id=c.code, actor=request.user, request=request)
    return api_success({'coupon': {'id': c.id, 'code': c.code}}, status=201)


@require_methods('GET')
@require_permission('reviews.moderate')
def admin_reviews_api(request):
    qs = Review.objects.select_related('product', 'user').order_by('-created_at')
    if request.GET.get('status'):
        qs = qs.filter(status=request.GET['status'].upper())
    items, meta = paginate_queryset(qs, request, default_per_page=25)
    return api_success({
        'reviews': [
            {
                'id': r.id,
                'product_name': r.product.name,
                'user_email': r.user.email,
                'rating': r.rating,
                'title': r.title,
                'comment': r.comment,
                'is_verified_purchase': r.is_verified_purchase,
                'status': r.status,
                'report_count': r.report_count,
                'created_at': r.created_at.isoformat(),
            }
            for r in items
        ]
    }, meta=meta)


@require_methods('POST')
@require_permission('reviews.moderate')
def admin_review_moderate_api(request, review_id: int):
    rev = Review.objects.select_related('product').filter(id=review_id).first()
    if not rev:
        raise NotFoundError('Review not found.')
    data = parse_json_body(request)
    status_val = (data.get('status') or '').upper()
    if status_val not in (Review.STATUS_APPROVED, Review.STATUS_REJECTED):
        raise ValidationError('status must be APPROVED or REJECTED.')
    rev.status = status_val
    rev.moderated_by = request.user
    rev.moderated_at = timezone.now()
    rev.save(update_fields=['status', 'moderated_by', 'moderated_at', 'updated_at'])
    update_product_rating_stats(rev.product)
    return api_success({'review_id': rev.id, 'status': rev.status}, message='Review moderated.')


@require_methods('GET')
@require_permission('customers.view')
def admin_customers_api(request):
    qs = User.objects.select_related('profile').filter(is_staff=False).order_by('-date_joined')
    if request.GET.get('q'):
        q = request.GET['q'].strip()
        qs = qs.filter(Q(email__icontains=q) | Q(first_name__icontains=q) | Q(profile__phone__icontains=q))
    items, meta = paginate_queryset(qs, request, default_per_page=25)
    return api_success({'customers': [serialize_user(u) for u in items]}, meta=meta)


@require_methods('GET', 'PATCH')
def admin_customer_detail_api(request, user_id: int):
    if request.method == 'GET':
        return _admin_customer_get(request, user_id)
    return _admin_customer_patch(request, user_id)


@require_permission('customers.view')
def _admin_customer_get(request, user_id: int):
    u = User.objects.select_related('profile').filter(id=user_id).first()
    if not u:
        raise NotFoundError('Customer not found.')
    orders = Order.objects.filter(user=u).order_by('-created_at')[:20]
    return api_success({
        'customer': serialize_user(u),
        'support_notes': u.profile.support_notes if hasattr(u, 'profile') else '',
        'is_blocked': u.profile.is_blocked if hasattr(u, 'profile') else False,
        'addresses': [serialize_address(a) for a in u.addresses.all()],
        'orders': [{'order_number': o.order_number, 'status': o.order_status, 'grand_total': str(o.grand_total)} for o in orders],
    })


@require_permission('customers.manage')
def _admin_customer_patch(request, user_id: int):
    u = User.objects.filter(id=user_id).first()
    if not u:
        raise NotFoundError('Customer not found.')
    profile, _ = CustomerProfile.objects.get_or_create(user=u)
    data = parse_json_body(request)
    if 'support_notes' in data:
        profile.support_notes = data['support_notes']
    if 'is_blocked' in data:
        profile.is_blocked = bool(data['is_blocked'])
    profile.save()
    record_audit_log(action='CUSTOMER_UPDATED', entity_type='User', entity_id=u.id, actor=request.user, request=request)
    return api_success({'customer': serialize_user(u)}, message='Customer updated.')


@require_methods('GET')
@require_permission('roles.manage')
def admin_roles_list_api(request):
    roles = Role.objects.prefetch_related('role_permissions__permission')
    return api_success({
        'roles': [
            {
                'slug': r.slug,
                'name': r.name,
                'description': r.description,
                'permissions': [rp.permission.code for rp in r.role_permissions.all()],
            }
            for r in roles
        ]
    })


@require_methods('POST')
@require_permission('roles.manage')
def admin_role_assign_api(request):
    data = parse_json_body(request)
    user_data = assign_role_to_user(int(data['user_id']), data['role_slug'], actor=request.user, request=request)
    return api_success({'user': user_data}, message='Role assigned.')


@require_methods('GET')
@require_permission('notifications.view')
def admin_notifications_api(request):
    qs = NotificationLog.objects.select_related('order')
    if request.GET.get('status'):
        qs = qs.filter(status=request.GET['status'].upper())
    items, meta = paginate_queryset(qs, request, default_per_page=25)
    return api_success({
        'logs': [
            {
                'id': n.id,
                'order_number': n.order.order_number if n.order else None,
                'channel': n.channel,
                'message_type': n.message_type,
                'recipient': n.recipient,
                'status': n.status,
                'attempt_count': n.attempt_count,
                'error_message': n.error_message,
                'created_at': n.created_at.isoformat(),
            }
            for n in items
        ]
    }, meta=meta)


@require_methods('POST')
@require_permission('orders.manage')
def admin_resend_viber_api(request, order_number: str):
    clean_num = order_number.lstrip('#')
    order = Order.objects.prefetch_related('items').filter(order_number=clean_num).first()
    if not order:
        raise NotFoundError('Order not found.')
    log = send_viber_manager_notification(order, message_type='NEW_ORDER')
    return api_success({'status': log.status, 'error_message': log.error_message})


@require_methods('POST')
@require_permission('orders.manage')
def admin_retry_viber_api(request):
    res = retry_failed_viber_notifications()
    return api_success(res)


@require_methods('GET')
@require_permission('audit.view')
def admin_audit_logs_api(request):
    qs = AuditLog.objects.all()
    if request.GET.get('entity_type'):
        qs = qs.filter(entity_type=request.GET['entity_type'])
    if request.GET.get('action'):
        qs = qs.filter(action=request.GET['action'])
    items, meta = paginate_queryset(qs, request, default_per_page=30)
    return api_success({
        'audit_logs': [
            {
                'id': a.id,
                'actor_email': a.actor_email,
                'action': a.action,
                'entity_type': a.entity_type,
                'entity_id': a.entity_id,
                'previous_state': a.previous_state,
                'new_state': a.new_state,
                'ip_address': a.ip_address,
                'notes': a.notes,
                'created_at': a.created_at.isoformat(),
            }
            for a in items
        ]
    }, meta=meta)


@require_methods('GET', 'POST', 'PATCH')
@require_permission('settings.manage')
def admin_settings_api(request):
    if request.method == 'GET':
        cfg = get_store_settings()
        taxes = TaxConfiguration.objects.all()
        return api_success({
            'settings': serialize_admin_store_settings(cfg),
            'tax_configurations': [
                {'id': t.id, 'name': t.name, 'code': t.code, 'hsn_code': t.hsn_code, 'rate_percent': str(t.rate_percent), 'is_default': t.is_default, 'is_active': t.is_active}
                for t in taxes
            ],
        })
    data = parse_request_data(request)
    qr_file = request.FILES.get('kbzpay_qr_image')
    cfg = update_store_settings(data, qr_file=qr_file, actor=request.user, request=request)
    return api_success({'settings': serialize_admin_store_settings(cfg)}, message='Store settings updated.')


@require_methods('GET')
@require_permission('analytics.view')
def admin_analytics_summary_api(request):
    return api_success(get_analytics_summary(request.GET.dict()))
