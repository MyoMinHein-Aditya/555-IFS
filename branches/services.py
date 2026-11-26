"""Multi-branch seeding, branch inventory management, transfers, and fulfillment priority."""

from urllib.parse import quote_plus
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import F, Sum
from django.utils import timezone

from accounts.rbac import user_can_access_branch
from core.exceptions import BusinessRuleError, NotFoundError, PermissionDeniedError, ValidationError
from core.services import record_audit_log
from shop.models import Inventory, InventoryMovement, Product, ProductVariant
from .models import Branch, BranchInventory, BranchStockTransfer

OFFICIAL_BRANCHES = [
    {
        'code': 'MDY',
        'name': '555 Indian Fashion Store Mandalay',
        'address': '239, 28th St., between 81st and 82nd St., Mandalay, Myanmar',
        'city': 'Mandalay',
        'country': 'Myanmar',
        'branch_type': Branch.TYPE_PRIMARY,
        'is_default_fulfillment': True,
        'fulfillment_priority': 1,
    },
    {
        'code': 'YGN',
        'name': '555 Indian Fashion Store Yangon',
        'address': '98, 27th St, Yangon, Myanmar (Burma)',
        'city': 'Yangon',
        'country': 'Myanmar',
        'branch_type': Branch.TYPE_SECONDARY,
        'is_default_fulfillment': False,
        'fulfillment_priority': 2,
    },
]


@transaction.atomic
def seed_official_branches() -> list[Branch]:
    """Idempotently ensure both official branches exist without overwriting configured contact/hours."""
    branches = []
    for cfg in OFFICIAL_BRANCHES:
        branch, created = Branch.objects.get_or_create(
            code=cfg['code'],
            defaults={
                'name': cfg['name'],
                'address': cfg['address'],
                'city': cfg['city'],
                'country': cfg['country'],
                'branch_type': cfg['branch_type'],
                'is_default_fulfillment': cfg['is_default_fulfillment'],
                'fulfillment_priority': cfg['fulfillment_priority'],
                'operational_status': Branch.STATUS_ACTIVE,
                'delivery_enabled': True,
            },
        )
        branches.append(branch)
    return branches


def get_google_maps_directions_url(address: str) -> str:
    return f'https://www.google.com/maps/dir/?api=1&destination={quote_plus(address)}'


def serialize_public_branch(branch: Branch) -> dict:
    """Public branch card data (never invents missing phone/hours/coordinates)."""
    data = {
        'id': branch.id,
        'code': branch.code,
        'name': branch.name,
        'city': branch.city,
        'country': branch.country,
        'address': branch.address,
        'branch_type': branch.branch_type,
        'operational_status': branch.operational_status,
        'directions_url': get_google_maps_directions_url(branch.address),
    }
    if branch.contact_number:
        data['contact_number'] = branch.contact_number
    if branch.opening_hours:
        data['opening_hours'] = branch.opening_hours
    return data


def serialize_admin_branch(branch: Branch) -> dict:
    data = serialize_public_branch(branch)
    data.update({
        'contact_number': branch.contact_number,
        'opening_hours': branch.opening_hours,
        'is_default_fulfillment': branch.is_default_fulfillment,
        'fulfillment_priority': branch.fulfillment_priority,
        'delivery_enabled': branch.delivery_enabled,
        'delivery_notes': branch.delivery_notes,
        'serviceable_cities': branch.serviceable_cities,
        'manager': (
            {'id': branch.manager.id, 'username': branch.manager.username, 'email': branch.manager.email}
            if branch.manager
            else None
        ),
        'staff': [{'id': u.id, 'username': u.username, 'email': u.email} for u in branch.staff.all()],
        'updated_at': branch.updated_at.isoformat(),
    })
    return data


def serialize_branch_inventory(bi: BranchInventory) -> dict:
    return {
        'id': bi.id,
        'branch_id': bi.branch_id,
        'branch_code': bi.branch.code,
        'branch_name': bi.branch.name,
        'variant_id': bi.variant_id,
        'sku': bi.variant.sku,
        'product_id': bi.variant.product_id,
        'product_name': bi.variant.product.name,
        'size': bi.variant.size,
        'color': bi.variant.color,
        'available_qty': bi.available_qty,
        'reserved_qty': bi.reserved_qty,
        'sold_qty': bi.sold_qty,
        'damaged_qty': bi.damaged_qty,
        'low_stock_threshold': bi.low_stock_threshold,
        'is_low_stock': bi.is_low_stock,
        'updated_at': bi.updated_at.isoformat(),
    }


def sync_variant_aggregate_inventory(variant: ProductVariant) -> None:
    """Keep aggregate shop.Inventory and Product.stock in sync with active BranchInventory rows."""
    agg = BranchInventory.objects.filter(
        variant=variant,
        branch__operational_status=Branch.STATUS_ACTIVE,
    ).aggregate(
        avail=Sum('available_qty'),
        res=Sum('reserved_qty'),
        sold=Sum('sold_qty'),
    )
    avail = int(agg['avail'] or 0)
    res = int(agg['res'] or 0)
    sold = int(agg['sold'] or 0)
    Inventory.objects.update_or_create(
        variant=variant,
        defaults={'available_qty': avail, 'reserved_qty': res, 'sold_qty': sold},
    )
    prod_agg = BranchInventory.objects.filter(
        variant__product_id=variant.product_id,
        variant__is_active=True,
        branch__operational_status=Branch.STATUS_ACTIVE,
    ).aggregate(total=Sum('available_qty'))
    Product.objects.filter(pk=variant.product_id).update(stock=int(prod_agg['total'] or 0))


def ensure_branch_inventory(branch: Branch, variant: ProductVariant) -> BranchInventory:
    bi, _ = BranchInventory.objects.get_or_create(
        branch=branch,
        variant=variant,
        defaults={'available_qty': 0, 'reserved_qty': 0, 'sold_qty': 0, 'damaged_qty': 0},
    )
    return bi


def branch_can_fulfill_delivery(branch: Branch, *, city: str = '') -> bool:
    if branch.operational_status != Branch.STATUS_ACTIVE or not branch.delivery_enabled:
        return False
    if branch.serviceable_cities and city:
        allowed = {c.strip().lower() for c in branch.serviceable_cities if c and c.strip()}
        if allowed and city.strip().lower() not in allowed:
            return False
    return True


def select_fulfillment_branch(items: list[tuple[ProductVariant, int]], *, city: str = '') -> Branch:
    """
    Fulfillment priority:
    1. Prefer Mandalay (MDY) / lowest fulfillment_priority active branch when it has sufficient stock & can deliver.
    2. Fallback to Yangon (YGN) / secondary branch if Mandalay cannot fulfill.
    3. Raise BusinessRuleError if neither branch can fulfill.
    """
    branches = list(
        Branch.objects.filter(operational_status=Branch.STATUS_ACTIVE, delivery_enabled=True)
        .order_by('-is_default_fulfillment', 'fulfillment_priority', 'code')
    )
    if not branches:
        branches = seed_official_branches()

    for branch in branches:
        if not branch_can_fulfill_delivery(branch, city=city):
            continue
        has_all = True
        for variant, qty in items:
            bi = BranchInventory.objects.filter(branch=branch, variant=variant).first()
            avail = bi.available_qty if bi else 0
            if avail < qty:
                has_all = False
                break
        if has_all:
            return branch

    raise BusinessRuleError(
        'One or more items are currently out of stock for delivery to your address.'
    )


@transaction.atomic
def reserve_branch_stock(branch: Branch, variant_id: int, quantity: int, *, order_number: str, actor=None) -> BranchInventory:
    if quantity <= 0:
        raise ValidationError('Reservation quantity must be positive.')
    variant = ProductVariant.objects.select_related('product').filter(id=variant_id, is_active=True).first()
    if not variant or variant.product.status != Product.STATUS_ACTIVE:
        raise BusinessRuleError('Selected product variant is unavailable.')

    ensure_branch_inventory(branch, variant)
    bi = BranchInventory.objects.select_for_update().select_related('variant__product', 'branch').get(branch=branch, variant=variant)
    if bi.available_qty < quantity:
        raise BusinessRuleError(f'Insufficient stock for {variant.product.name} ({variant.size}/{variant.color}).')

    prev_avail = bi.available_qty
    bi.available_qty -= quantity
    bi.reserved_qty += quantity
    bi.save(update_fields=['available_qty', 'reserved_qty', 'updated_at'])

    InventoryMovement.objects.create(
        branch=branch,
        variant=variant,
        bucket=InventoryMovement.BUCKET_AVAILABLE,
        change_qty=-quantity,
        previous_qty=prev_avail,
        new_qty=bi.available_qty,
        reason=InventoryMovement.REASON_RESERVED,
        reference_type='Order',
        reference_id=order_number,
        actor=actor,
    )
    sync_variant_aggregate_inventory(variant)
    return bi


@transaction.atomic
def commit_branch_stock(branch: Branch, variant_id: int, quantity: int, *, order_number: str, actor=None) -> BranchInventory:
    bi = BranchInventory.objects.select_for_update().select_related('variant__product').filter(branch=branch, variant_id=variant_id).first()
    if not bi:
        raise NotFoundError('Branch inventory record not found.')
    if bi.reserved_qty < quantity:
        raise BusinessRuleError(f'Cannot commit {quantity}; only {bi.reserved_qty} reserved in {branch.code}.')

    prev_sold = bi.sold_qty
    bi.reserved_qty -= quantity
    bi.sold_qty += quantity
    bi.save(update_fields=['reserved_qty', 'sold_qty', 'updated_at'])

    InventoryMovement.objects.create(
        branch=branch,
        variant=bi.variant,
        bucket=InventoryMovement.BUCKET_SOLD,
        change_qty=quantity,
        previous_qty=prev_sold,
        new_qty=bi.sold_qty,
        reason=InventoryMovement.REASON_COMMITTED,
        reference_type='Order',
        reference_id=order_number,
        actor=actor,
    )
    sync_variant_aggregate_inventory(bi.variant)
    return bi


@transaction.atomic
def release_branch_stock(
    branch: Branch,
    variant_id: int,
    quantity: int,
    *,
    order_number: str,
    reason: str = InventoryMovement.REASON_RELEASED,
    actor=None,
) -> BranchInventory | None:
    bi = BranchInventory.objects.select_for_update().select_related('variant__product').filter(branch=branch, variant_id=variant_id).first()
    if not bi:
        return None
    release_qty = min(quantity, bi.reserved_qty)
    if release_qty <= 0:
        return bi

    prev_avail = bi.available_qty
    bi.reserved_qty -= release_qty
    bi.available_qty += release_qty
    bi.save(update_fields=['available_qty', 'reserved_qty', 'updated_at'])

    InventoryMovement.objects.create(
        branch=branch,
        variant=bi.variant,
        bucket=InventoryMovement.BUCKET_AVAILABLE,
        change_qty=release_qty,
        previous_qty=prev_avail,
        new_qty=bi.available_qty,
        reason=reason,
        reference_type='Order',
        reference_id=order_number,
        actor=actor,
    )
    sync_variant_aggregate_inventory(bi.variant)
    return bi


@transaction.atomic
def restore_branch_sold_stock(branch: Branch, variant_id: int, quantity: int, *, reference_id: str, actor=None, notes: str = '') -> BranchInventory:
    variant = ProductVariant.objects.get(id=variant_id)
    ensure_branch_inventory(branch, variant)
    bi = BranchInventory.objects.select_for_update().select_related('variant__product').get(branch=branch, variant=variant)
    prev_avail = bi.available_qty
    bi.available_qty += quantity
    bi.sold_qty = max(0, bi.sold_qty - quantity)
    bi.save(update_fields=['available_qty', 'sold_qty', 'updated_at'])

    InventoryMovement.objects.create(
        branch=branch,
        variant=variant,
        bucket=InventoryMovement.BUCKET_AVAILABLE,
        change_qty=quantity,
        previous_qty=prev_avail,
        new_qty=bi.available_qty,
        reason=InventoryMovement.REASON_RETURN_RESTOCK,
        reference_type='OrderOrReturn',
        reference_id=reference_id,
        actor=actor,
        notes=notes,
    )
    sync_variant_aggregate_inventory(variant)
    return bi


@transaction.atomic
def adjust_branch_inventory(
    branch: Branch,
    variant_id: int,
    *,
    delta_qty: int | None = None,
    set_available_qty: int | None = None,
    damaged_delta: int | None = None,
    notes: str = '',
    actor=None,
    request=None,
) -> BranchInventory:
    if actor and not user_can_access_branch(actor, branch):
        raise PermissionDeniedError(f'You are not authorized to manage inventory for branch {branch.code}.')

    variant = ProductVariant.objects.select_related('product').filter(id=variant_id).first()
    if not variant:
        raise NotFoundError('Product variant not found.')
    ensure_branch_inventory(branch, variant)
    bi = BranchInventory.objects.select_for_update().select_related('variant__product', 'branch').get(branch=branch, variant=variant)

    prev_avail = bi.available_qty
    prev_dmg = bi.damaged_qty

    if damaged_delta is not None:
        dmg = int(damaged_delta)
        if dmg <= 0:
            raise ValidationError('damaged_delta must be positive.')
        if bi.available_qty < dmg:
            raise BusinessRuleError(f'Not enough available stock in {branch.code} to mark {dmg} damaged.')
        bi.available_qty -= dmg
        bi.damaged_qty += dmg
        bi.save(update_fields=['available_qty', 'damaged_qty', 'updated_at'])
        InventoryMovement.objects.create(
            branch=branch,
            variant=variant,
            bucket=InventoryMovement.BUCKET_DAMAGED,
            change_qty=dmg,
            previous_qty=prev_dmg,
            new_qty=bi.damaged_qty,
            reason=InventoryMovement.REASON_DAMAGED,
            reference_type='BranchDamage',
            reference_id=branch.code,
            actor=actor,
            notes=notes,
        )
    else:
        if set_available_qty is not None:
            new_qty = int(set_available_qty)
            change = new_qty - prev_avail
        elif delta_qty is not None:
            change = int(delta_qty)
            new_qty = prev_avail + change
        else:
            raise ValidationError('Provide set_available_qty, delta_qty, or damaged_delta.')
        if new_qty < 0:
            raise BusinessRuleError(f'Branch stock cannot become negative (current={prev_avail}, requested={new_qty}).')
        bi.available_qty = new_qty
        bi.save(update_fields=['available_qty', 'updated_at'])
        InventoryMovement.objects.create(
            branch=branch,
            variant=variant,
            bucket=InventoryMovement.BUCKET_AVAILABLE,
            change_qty=change,
            previous_qty=prev_avail,
            new_qty=new_qty,
            reason=InventoryMovement.REASON_ADJUSTMENT,
            reference_type='BranchAdjustment',
            reference_id=branch.code,
            actor=actor,
            notes=notes,
        )

    sync_variant_aggregate_inventory(variant)
    record_audit_log(
        action='BRANCH_INVENTORY_ADJUSTED',
        entity_type='BranchInventory',
        entity_id=f'{branch.code}:{variant.id}',
        actor=actor,
        previous_state={'available_qty': prev_avail, 'damaged_qty': prev_dmg},
        new_state={'available_qty': bi.available_qty, 'damaged_qty': bi.damaged_qty},
        notes=notes,
        request=request,
    )
    return bi


@transaction.atomic
def transfer_branch_stock(
    *,
    from_branch_id: int,
    to_branch_id: int,
    variant_id: int,
    quantity: int,
    notes: str = '',
    actor,
    request=None,
) -> BranchStockTransfer:
    if from_branch_id == to_branch_id:
        raise ValidationError('Source and destination branches must be different.')
    if quantity <= 0:
        raise ValidationError('Transfer quantity must be positive.')

    from_b = Branch.objects.filter(id=from_branch_id).first()
    to_b = Branch.objects.filter(id=to_branch_id).first()
    if not from_b or not to_b:
        raise NotFoundError('Branch not found.')
    if not user_can_access_branch(actor, from_b):
        raise PermissionDeniedError(f'Not authorized to transfer stock out of {from_b.code}.')

    variant = ProductVariant.objects.select_related('product').filter(id=variant_id).first()
    if not variant:
        raise NotFoundError('Variant not found.')

    ensure_branch_inventory(from_b, variant)
    ensure_branch_inventory(to_b, variant)
    # Lock in consistent branch_id order to prevent deadlocks
    first_b, second_b = (from_b, to_b) if from_b.id < to_b.id else (to_b, from_b)
    BranchInventory.objects.select_for_update().get(branch=first_b, variant=variant)
    BranchInventory.objects.select_for_update().get(branch=second_b, variant=variant)

    src_inv = BranchInventory.objects.get(branch=from_b, variant=variant)
    dst_inv = BranchInventory.objects.get(branch=to_b, variant=variant)
    if src_inv.available_qty < quantity:
        raise BusinessRuleError(f'Insufficient stock in {from_b.code} (available: {src_inv.available_qty}).')

    prev_src = src_inv.available_qty
    prev_dst = dst_inv.available_qty
    src_inv.available_qty -= quantity
    dst_inv.available_qty += quantity
    src_inv.save(update_fields=['available_qty', 'updated_at'])
    dst_inv.save(update_fields=['available_qty', 'updated_at'])

    seq = BranchStockTransfer.objects.count() + 1
    trf_num = f'TRF-{timezone.localtime().year}-{seq:04d}'
    while BranchStockTransfer.objects.filter(transfer_number=trf_num).exists():
        seq += 1
        trf_num = f'TRF-{timezone.localtime().year}-{seq:04d}'

    trf = BranchStockTransfer.objects.create(
        transfer_number=trf_num,
        from_branch=from_b,
        to_branch=to_b,
        variant=variant,
        quantity=quantity,
        notes=notes,
        created_by=actor,
    )
    InventoryMovement.objects.create(
        branch=from_b,
        variant=variant,
        bucket=InventoryMovement.BUCKET_AVAILABLE,
        change_qty=-quantity,
        previous_qty=prev_src,
        new_qty=src_inv.available_qty,
        reason=InventoryMovement.REASON_TRANSFER_OUT,
        reference_type='StockTransfer',
        reference_id=trf_num,
        actor=actor,
        notes=f'Transferred to {to_b.code}. {notes}',
    )
    InventoryMovement.objects.create(
        branch=to_b,
        variant=variant,
        bucket=InventoryMovement.BUCKET_AVAILABLE,
        change_qty=quantity,
        previous_qty=prev_dst,
        new_qty=dst_inv.available_qty,
        reason=InventoryMovement.REASON_TRANSFER_IN,
        reference_type='StockTransfer',
        reference_id=trf_num,
        actor=actor,
        notes=f'Received from {from_b.code}. {notes}',
    )
    sync_variant_aggregate_inventory(variant)
    record_audit_log(
        action='BRANCH_STOCK_TRANSFERRED',
        entity_type='BranchStockTransfer',
        entity_id=trf_num,
        actor=actor,
        new_state={'from': from_b.code, 'to': to_b.code, 'variant_id': variant.id, 'quantity': quantity},
        notes=notes,
        request=request,
    )
    return trf


@transaction.atomic
def update_branch_details(branch: Branch, data: dict, *, actor, request=None) -> Branch:
    if not user_can_access_branch(actor, branch):
        raise PermissionDeniedError(f'Not authorized to update branch {branch.code}.')

    prev = serialize_admin_branch(branch)
    for field in ['name', 'address', 'city', 'country', 'contact_number', 'opening_hours', 'delivery_notes']:
        if field in data:
            setattr(branch, field, (data[field] or '').strip())
    if 'operational_status' in data:
        st = data['operational_status'].upper()
        if st not in {Branch.STATUS_ACTIVE, Branch.STATUS_PAUSED, Branch.STATUS_CLOSED}:
            raise ValidationError('Invalid operational_status.')
        branch.operational_status = st
    if 'delivery_enabled' in data:
        branch.delivery_enabled = bool(data['delivery_enabled'])
    if 'serviceable_cities' in data and isinstance(data['serviceable_cities'], list):
        branch.serviceable_cities = data['serviceable_cities']
    if 'fulfillment_priority' in data:
        branch.fulfillment_priority = max(1, int(data['fulfillment_priority']))
    if 'is_default_fulfillment' in data:
        is_def = bool(data['is_default_fulfillment'])
        if is_def:
            Branch.objects.exclude(pk=branch.pk).update(is_default_fulfillment=False)
        branch.is_default_fulfillment = is_def

    if 'manager_id' in data:
        mgr_id = data['manager_id']
        branch.manager = User.objects.filter(id=mgr_id).first() if mgr_id else None
    if 'staff_ids' in data and isinstance(data['staff_ids'], list):
        branch.staff.set(User.objects.filter(id__in=data['staff_ids']))

    branch.save()
    record_audit_log(
        action='BRANCH_UPDATED',
        entity_type='Branch',
        entity_id=branch.code,
        actor=actor,
        previous_state=prev,
        new_state=serialize_admin_branch(branch),
        request=request,
    )
    return branch
