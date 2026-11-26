"""Data migration to backfill slugs, SKUs, ProductImages, ProductVariants, and Inventory for existing products."""

from django.db import migrations
from django.utils.text import slugify


def backfill_catalog(apps, schema_editor):
    Product = apps.get_model('shop', 'Product')
    ProductImage = apps.get_model('shop', 'ProductImage')
    ProductVariant = apps.get_model('shop', 'ProductVariant')
    Inventory = apps.get_model('shop', 'Inventory')
    InventoryMovement = apps.get_model('shop', 'InventoryMovement')

    for prod in Product.objects.all().order_by('id'):
        changed_fields = []
        if not prod.slug:
            base = slugify(prod.name)[:180] or f'product-{prod.id}'
            candidate = base
            counter = 1
            while Product.objects.filter(slug=candidate).exclude(pk=prod.pk).exists():
                candidate = f'{base}-{counter}'
                counter += 1
            prod.slug = candidate
            changed_fields.append('slug')
        if not prod.sku:
            prod.sku = f'555-PRD-{prod.id:05d}'
            changed_fields.append('sku')
        if prod.mrp is None:
            prod.mrp = prod.price
            changed_fields.append('mrp')
        if not prod.status:
            prod.status = 'ACTIVE'
            changed_fields.append('status')
        if changed_fields:
            prod.save(update_fields=changed_fields)

        main_img = None
        if prod.image and not ProductImage.objects.filter(product=prod).exists():
            main_img = ProductImage.objects.create(
                product=prod,
                image=prod.image,
                alt_text=prod.name,
                is_main=True,
                sort_order=0,
            )
        else:
            main_img = ProductImage.objects.filter(product=prod).first()

        if not ProductVariant.objects.filter(product=prod).exists():
            qty = max(0, int(prod.stock or 0))
            variant = ProductVariant.objects.create(
                product=prod,
                sku=f'{prod.sku}-DEF',
                size='Free Size',
                color='Standard',
                image=main_img,
                is_active=True,
            )
            Inventory.objects.create(
                variant=variant,
                available_qty=qty,
                reserved_qty=0,
                sold_qty=0,
                low_stock_threshold=3,
            )
            if qty > 0:
                InventoryMovement.objects.create(
                    variant=variant,
                    bucket='AVAILABLE',
                    change_qty=qty,
                    previous_qty=0,
                    new_qty=qty,
                    reason='INITIAL_STOCK',
                    reference_type='MIGRATION',
                    reference_id=str(prod.id),
                    notes='Backfilled from legacy Product.stock',
                )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('shop', '0002_inventory_inventorymovement_productimage_and_more'),
    ]

    operations = [
        migrations.RunPython(backfill_catalog, reverse_code=noop_reverse),
    ]
