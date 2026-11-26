"""Data migration to create official MDY and YGN branches and backfill BranchInventory."""

from django.db import migrations


def seed_branches_and_inventory(apps, schema_editor):
    Branch = apps.get_model('branches', 'Branch')
    BranchInventory = apps.get_model('branches', 'BranchInventory')
    ProductVariant = apps.get_model('shop', 'ProductVariant')
    Inventory = apps.get_model('shop', 'Inventory')

    mdy, _ = Branch.objects.get_or_create(
        code='MDY',
        defaults={
            'name': '555 Indian Fashion Store Mandalay',
            'address': '239, 28th St., between 81st and 82nd St., Mandalay, Myanmar',
            'city': 'Mandalay',
            'country': 'Myanmar',
            'branch_type': 'PRIMARY',
            'is_default_fulfillment': True,
            'fulfillment_priority': 1,
            'operational_status': 'ACTIVE',
            'delivery_enabled': True,
        },
    )
    ygn, _ = Branch.objects.get_or_create(
        code='YGN',
        defaults={
            'name': '555 Indian Fashion Store Yangon',
            'address': '98, 27th St, Yangon, Myanmar (Burma)',
            'city': 'Yangon',
            'country': 'Myanmar',
            'branch_type': 'SECONDARY',
            'is_default_fulfillment': False,
            'fulfillment_priority': 2,
            'operational_status': 'ACTIVE',
            'delivery_enabled': True,
        },
    )

    for variant in ProductVariant.objects.all():
        inv = Inventory.objects.filter(variant=variant).first()
        avail = inv.available_qty if inv else 0
        res = inv.reserved_qty if inv else 0
        sold = inv.sold_qty if inv else 0
        BranchInventory.objects.get_or_create(
            branch=mdy,
            variant=variant,
            defaults={'available_qty': avail, 'reserved_qty': res, 'sold_qty': sold, 'damaged_qty': 0},
        )
        BranchInventory.objects.get_or_create(
            branch=ygn,
            variant=variant,
            defaults={'available_qty': 0, 'reserved_qty': 0, 'sold_qty': 0, 'damaged_qty': 0},
        )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('branches', '0001_initial'),
        ('shop', '0004_inventorymovement_branch'),
    ]

    operations = [
        migrations.RunPython(seed_branches_and_inventory, reverse_code=noop_reverse),
    ]
