"""Role-Based Access Control (RBAC) matrix, seeding, and permission checking."""

from functools import lru_cache
from django.db import transaction

from .models import Permission, Role, RolePermission, UserRole

PERMISSIONS_CATALOG = [
    ('catalog.view', 'View Catalog & Draft Products', 'catalog'),
    ('catalog.manage', 'Create, Edit & Archive Products/Categories', 'catalog'),
    ('inventory.view', 'View Inventory & Stock Movements', 'inventory'),
    ('inventory.adjust', 'Adjust & Bulk Update Stock', 'inventory'),
    ('orders.view', 'View All Store Orders', 'orders'),
    ('orders.manage', 'Process & Transition Orders', 'orders'),
    ('orders.cancel', 'Cancel Store Orders', 'orders'),
    ('payments.view', 'View Payments & Payment Proofs', 'payments'),
    ('payments.verify', 'Verify or Reject Customer Payments', 'payments'),
    ('payments.refund', 'Initiate & Complete Refunds', 'payments'),
    ('shipping.view', 'View Shipments & Tracking', 'shipping'),
    ('shipping.manage', 'Create & Update Shipments', 'shipping'),
    ('returns.view', 'View Return & Exchange Requests', 'returns'),
    ('returns.manage', 'Approve, Reject & Complete Returns/Exchanges', 'returns'),
    ('reviews.moderate', 'Moderate Product Reviews', 'reviews'),
    ('coupons.manage', 'Create & Manage Coupons & Promotions', 'promotions'),
    ('customers.view', 'View Customer Profiles & Order History', 'customers'),
    ('customers.manage', 'Update Customer Status & Support Notes', 'customers'),
    ('analytics.view', 'View Sales & Store Analytics', 'analytics'),
    ('branches.view', 'View Assigned Branches & Branch Inventory', 'branches'),
    ('branches.manage', 'Manage All Branches, Staff & Fulfillment Overrides', 'branches'),
    ('branches.transfer', 'Transfer Stock Between Branches', 'branches'),
    ('settings.manage', 'Manage Store, KBZPay, Tax & Policy Settings', 'settings'),
    ('roles.manage', 'Manage Staff Roles & Permissions', 'rbac'),
    ('audit.view', 'View Security & Operational Audit Logs', 'audit'),
    ('notifications.view', 'View Notification Delivery Logs', 'notifications'),
]

ALL_PERMISSION_CODES = [code for code, _, _ in PERMISSIONS_CATALOG]

ROLE_DEFINITIONS = {
    'customer': {
        'name': 'Customer',
        'description': 'Standard storefront customer with self-service access only.',
        'permissions': [],
    },
    'inventory_manager': {
        'name': 'Inventory Manager',
        'description': 'Manages catalog stock levels and inventory adjustments without financial permissions.',
        'permissions': [
            'catalog.view', 'catalog.manage',
            'inventory.view', 'inventory.adjust',
            'branches.view', 'branches.transfer',
            'orders.view',
        ],
    },
    'branch_manager': {
        'name': 'Branch Manager',
        'description': 'Manages inventory, orders, and operations strictly within assigned branches.',
        'permissions': [
            'catalog.view',
            'inventory.view', 'inventory.adjust',
            'branches.view', 'branches.transfer',
            'orders.view', 'orders.manage', 'orders.cancel',
            'payments.view', 'payments.verify',
            'shipping.view', 'shipping.manage',
            'returns.view', 'returns.manage',
            'customers.view',
        ],
    },
    'order_manager': {
        'name': 'Order Manager',
        'description': 'Manages order processing, KBZPay payment verification, packing, delivery dispatch, and returns.',
        'permissions': [
            'catalog.view', 'inventory.view', 'branches.view',
            'orders.view', 'orders.manage', 'orders.cancel',
            'payments.view', 'payments.verify',
            'shipping.view', 'shipping.manage',
            'returns.view', 'returns.manage',
            'customers.view', 'notifications.view',
        ],
    },
    'support_staff': {
        'name': 'Support Staff',
        'description': 'Read-only order/customer lookup, review moderation, and return intake support.',
        'permissions': [
            'catalog.view', 'orders.view', 'payments.view',
            'shipping.view', 'returns.view', 'reviews.moderate',
            'customers.view', 'notifications.view',
        ],
    },
    'store_admin': {
        'name': 'Store Admin',
        'description': 'Full operational control over store catalog, orders, payments, refunds, analytics, and settings.',
        'permissions': [code for code in ALL_PERMISSION_CODES if code != 'roles.manage'],
    },
    'super_admin': {
        'name': 'Super Admin',
        'description': 'Unrestricted store administrator including role and permission management.',
        'permissions': ALL_PERMISSION_CODES,
    },
}


@transaction.atomic
def seed_rbac() -> None:
    """Idempotently seed all system roles, permissions, and role-permission mappings."""
    perm_map = {}
    for code, name, module in PERMISSIONS_CATALOG:
        perm, _ = Permission.objects.update_or_create(
            code=code,
            defaults={'name': name, 'module': module},
        )
        perm_map[code] = perm

    for slug, cfg in ROLE_DEFINITIONS.items():
        role, _ = Role.objects.update_or_create(
            slug=slug,
            defaults={'name': cfg['name'], 'description': cfg['description'], 'is_system': True},
        )
        desired_codes = set(cfg['permissions'])
        RolePermission.objects.filter(role=role).exclude(permission__code__in=desired_codes).delete()
        existing_codes = set(
            RolePermission.objects.filter(role=role).values_list('permission__code', flat=True)
        )
        for code in desired_codes - existing_codes:
            RolePermission.objects.create(role=role, permission=perm_map[code])


def get_user_roles(user) -> list[str]:
    if not user or not getattr(user, 'is_authenticated', False):
        return []
    return list(UserRole.objects.filter(user=user).values_list('role__slug', flat=True))


def get_user_permissions(user) -> set[str]:
    if not user or not getattr(user, 'is_authenticated', False):
        return set()
    if getattr(user, 'is_superuser', False):
        return set(ALL_PERMISSION_CODES)
    return set(
        RolePermission.objects.filter(role__user_assignments__user=user)
        .values_list('permission__code', flat=True)
    )


def user_has_permission(user, perm_code: str) -> bool:
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'is_superuser', False):
        return True
    return perm_code in get_user_permissions(user)


def user_is_admin(user) -> bool:
    """True only for superusers, super_admin, or store_admin."""
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'is_superuser', False):
        return True
    return bool(set(get_user_roles(user)) & {'super_admin', 'store_admin'})


def user_is_staff_member(user) -> bool:
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if user.is_superuser or user.is_staff:
        return True
    staff_roles = {'super_admin', 'store_admin', 'branch_manager', 'order_manager', 'inventory_manager', 'support_staff'}
    return bool(set(get_user_roles(user)) & staff_roles)


def user_can_access_branch(user, branch) -> bool:
    """Enforce branch-level authorization: global admins see all; branch staff/managers only assigned branches."""
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'is_superuser', False) or user_has_permission(user, 'branches.manage'):
        return True
    if branch is None:
        return False
    if branch.manager_id == user.id:
        return True
    return branch.staff.filter(id=user.id).exists()
