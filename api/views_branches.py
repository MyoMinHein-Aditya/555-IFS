"""Public Store Locations API and RBAC-protected Branch & Branch Inventory APIs."""

from django.db.models import Count, Q, Sum
from accounts.auth import require_auth
from accounts.rbac import user_can_access_branch, user_has_permission
from branches.models import Branch, BranchInventory, BranchStockTransfer
from branches.services import (
    adjust_branch_inventory,
    seed_official_branches,
    serialize_admin_branch,
    serialize_branch_inventory,
    serialize_public_branch,
    transfer_branch_stock,
    update_branch_details,
)
from core.exceptions import NotFoundError, PermissionDeniedError, ValidationError
from core.responses import api_success, paginate_queryset, parse_json_body
from orders.models import Order
from orders.services import override_order_branch, serialize_order
from payments.models import Payment
from .helpers import require_methods


@require_methods('GET')
def public_branches_api(request):
    seed_official_branches()
    branches = Branch.objects.all().order_by('fulfillment_priority', 'code')
    return api_success({'branches': [serialize_public_branch(b) for b in branches]})


@require_methods('GET')
@require_auth
def admin_branches_list_api(request):
    if not (user_has_permission(request.user, 'branches.view') or user_has_permission(request.user, 'branches.manage')):
        raise PermissionDeniedError('Missing branch view permission.')
    seed_official_branches()
    qs = Branch.objects.select_related('manager').prefetch_related('staff').order_by('fulfillment_priority', 'code')
    if not (request.user.is_superuser or user_has_permission(request.user, 'branches.manage')):
        qs = qs.filter(Q(manager=request.user) | Q(staff=request.user)).distinct()
    return api_success({'branches': [serialize_admin_branch(b) for b in qs]})


@require_methods('GET', 'PATCH')
@require_auth
def admin_branch_detail_api(request, branch_code: str):
    branch = Branch.objects.select_related('manager').prefetch_related('staff').filter(code=branch_code.upper()).first()
    if not branch:
        raise NotFoundError('Branch not found.')
    if not user_can_access_branch(request.user, branch):
        raise PermissionDeniedError(f'You are not authorized to access branch {branch.code}.')

    if request.method == 'GET':
        orders_qs = Order.objects.filter(fulfillment_branch=branch).exclude(order_status=Order.STATUS_CANCELLED)
        paid_qs = orders_qs.filter(payment_status__in=[Payment.STATUS_PAID, Payment.STATUS_PARTIALLY_REFUNDED])
        inv_qs = BranchInventory.objects.filter(branch=branch)
        perf = {
            'total_orders': orders_qs.count(),
            'paid_orders': paid_qs.count(),
            'revenue': str(paid_qs.aggregate(val=Sum('grand_total'))['val'] or 0),
            'total_available_units': int(inv_qs.aggregate(val=Sum('available_qty'))['val'] or 0),
            'total_damaged_units': int(inv_qs.aggregate(val=Sum('damaged_qty'))['val'] or 0),
        }
        return api_success({'branch': serialize_admin_branch(branch), 'performance': perf})

    if not (user_has_permission(request.user, 'branches.manage') or branch.manager_id == request.user.id):
        raise PermissionDeniedError('Branch manager or admin privileges required to edit branch details.')
    data = parse_json_body(request)
    updated = update_branch_details(branch, data, actor=request.user, request=request)
    return api_success({'branch': serialize_admin_branch(updated)}, message='Branch updated.')


@require_methods('GET')
@require_auth
def admin_branch_inventory_api(request, branch_code: str):
    if not (user_has_permission(request.user, 'inventory.view') or user_has_permission(request.user, 'branches.view')):
        raise PermissionDeniedError('Missing inventory/branch view permission.')
    branch = Branch.objects.filter(code=branch_code.upper()).first()
    if not branch:
        raise NotFoundError('Branch not found.')
    if not user_can_access_branch(request.user, branch):
        raise PermissionDeniedError(f'You are not authorized to view inventory for branch {branch.code}.')

    qs = BranchInventory.objects.select_related('branch', 'variant__product').filter(branch=branch).order_by('available_qty', 'variant__product__name')
    if str(request.GET.get('low_stock', '')).lower() in ('1', 'true', 'yes'):
        from django.db.models import F
        qs = qs.filter(available_qty__lte=F('low_stock_threshold'))
    items, meta = paginate_queryset(qs, request, default_per_page=30)
    return api_success({'branch': serialize_public_branch(branch), 'inventory': [serialize_branch_inventory(bi) for bi in items]}, meta=meta)


@require_methods('POST')
@require_auth
def admin_branch_inventory_adjust_api(request, branch_code: str, variant_id: int):
    if not (user_has_permission(request.user, 'inventory.adjust') or user_has_permission(request.user, 'branches.manage')):
        raise PermissionDeniedError('Missing inventory.adjust permission.')
    branch = Branch.objects.filter(code=branch_code.upper()).first()
    if not branch:
        raise NotFoundError('Branch not found.')
    data = parse_json_body(request)
    bi = adjust_branch_inventory(
        branch,
        variant_id,
        delta_qty=data.get('delta_qty'),
        set_available_qty=data.get('set_available_qty'),
        damaged_delta=data.get('damaged_delta'),
        notes=data.get('notes', ''),
        actor=request.user,
        request=request,
    )
    return api_success({'branch_inventory': serialize_branch_inventory(bi)}, message='Branch inventory updated.')


@require_methods('GET', 'POST')
@require_auth
def admin_branch_transfers_api(request):
    if request.method == 'GET':
        if not (user_has_permission(request.user, 'branches.view') or user_has_permission(request.user, 'inventory.view')):
            raise PermissionDeniedError('Missing branch view permission.')
        qs = BranchStockTransfer.objects.select_related('from_branch', 'to_branch', 'variant__product', 'created_by')
        items, meta = paginate_queryset(qs, request, default_per_page=25)
        return api_success({
            'transfers': [
                {
                    'transfer_number': t.transfer_number,
                    'from_branch': t.from_branch.code,
                    'to_branch': t.to_branch.code,
                    'variant_sku': t.variant.sku,
                    'product_name': t.variant.product.name,
                    'quantity': t.quantity,
                    'status': t.status,
                    'notes': t.notes,
                    'created_by': t.created_by.username if t.created_by else None,
                    'created_at': t.created_at.isoformat(),
                }
                for t in items
            ]
        }, meta=meta)

    if not (user_has_permission(request.user, 'branches.transfer') or user_has_permission(request.user, 'branches.manage')):
        raise PermissionDeniedError('Missing branches.transfer permission.')
    data = parse_json_body(request)
    from_code = (data.get('from_branch_code') or '').strip().upper()
    to_code = (data.get('to_branch_code') or '').strip().upper()
    from_b = Branch.objects.filter(code=from_code).first()
    to_b = Branch.objects.filter(code=to_code).first()
    if not from_b or not to_b:
        raise ValidationError('Valid from_branch_code and to_branch_code are required.')
    trf = transfer_branch_stock(
        from_branch_id=from_b.id,
        to_branch_id=to_b.id,
        variant_id=int(data['variant_id']),
        quantity=int(data['quantity']),
        notes=data.get('notes', ''),
        actor=request.user,
        request=request,
    )
    return api_success({'transfer_number': trf.transfer_number}, message='Stock transferred between branches.', status=201)


@require_methods('POST')
@require_auth
def admin_order_override_branch_api(request, order_number: str):
    if not (user_has_permission(request.user, 'branches.manage') or user_has_permission(request.user, 'orders.manage')):
        raise PermissionDeniedError('Missing permission to override fulfillment branch.')
    clean_num = order_number.lstrip('#')
    order = Order.objects.filter(order_number=clean_num).first()
    if not order:
        raise NotFoundError('Order not found.')
    data = parse_json_body(request)
    updated = override_order_branch(
        order,
        target_branch_code=data.get('branch_code', ''),
        reason=data.get('reason', ''),
        actor=request.user,
        request=request,
    )
    return api_success({'order': serialize_order(updated, include_internal=True)}, message='Fulfillment branch updated.')
