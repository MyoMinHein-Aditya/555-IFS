"""Bulk-buy prices, multi-option add, order tabs and photo search."""

import io
import json
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.forms.models import inlineformset_factory
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from orders.models import Cart, Coupon, Order
from shop.admin import PriceTierFormSet
from shop.models import Inventory, PriceTier, Product, ProductImage, ProductVariant
from shop.tests import BaseStoreTestCase


class FeatureTestCase(BaseStoreTestCase):
    def add_variant(self, color, *, qty=20, price_override=None):
        variant = ProductVariant.objects.create(
            product=self.product, sku=f'555-SAREE-{color}', size='M', color=color, price_override=price_override,
        )
        Inventory.objects.create(variant=variant, available_qty=qty)
        return variant

    def post_json(self, url, payload):
        return self.client.post(url, json.dumps(payload), content_type='application/json')

    def add(self, variant, quantity):
        resp = self.post_json('/api/v1/cart/items', {'variant_id': variant.id, 'quantity': quantity})
        self.assertEqual(resp.status_code, 201, resp.content)
        return resp.json()['data']['cart']


class BulkPriceTests(FeatureTestCase):
    def setUp(self):
        super().setUp()
        PriceTier.objects.create(product=self.product, min_quantity=3, unit_price=Decimal('45000'))
        self.blue = self.add_variant('Blue')

    def test_colours_of_one_product_count_together(self):
        cart = self.add(self.variant, 2)
        self.assertEqual(Decimal(cart['subtotal']), Decimal('100000'))
        cart = self.add(self.blue, 1)
        self.assertEqual(Decimal(cart['subtotal']), Decimal('135000'))
        self.assertEqual(Decimal(cart['savings_total']), Decimal('15000'))
        self.assertEqual({Decimal(i['unit_price']) for i in cart['items']}, {Decimal('45000')})
        self.assertEqual({Decimal(i['base_price']) for i in cart['items']}, {Decimal('50000')})

    def test_cheaper_option_price_is_kept(self):
        sale = self.add_variant('Sale', price_override=Decimal('40000'))
        cart = self.add(sale, 3)
        self.assertEqual(Decimal(cart['subtotal']), Decimal('120000'))

    def test_category_coupon_discounts_the_tier_price(self):
        coupon = Coupon.objects.create(
            code='TEN', discount_type=Coupon.TYPE_PERCENT, value=Decimal('10'),
            start_at=timezone.now() - timedelta(days=1), end_at=timezone.now() + timedelta(days=1),
        )
        coupon.applicable_categories.add(self.cat)
        self.add(self.blue, 3)
        resp = self.post_json('/api/v1/cart/coupon', {'code': 'TEN'})
        self.assertEqual(Decimal(resp.json()['data']['cart']['discount_total']), Decimal('13500'))

    def test_placed_order_stores_tier_price(self):
        from branches.services import ensure_branch_inventory
        from branches.models import Branch
        for branch in Branch.objects.all():
            bi = ensure_branch_inventory(branch, self.blue)
            bi.available_qty = 10
            bi.save()
        self.add(self.blue, 3)
        resp = self.post_json('/api/v1/checkout/place-order', {
            'customer_name': 'Daw Mya', 'customer_phone': '09123456789', 'address_line1': 'No 1',
            'township': 'Sanchaung', 'city': 'Yangon', 'payment_method': 'KBZPAY',
        })
        self.assertEqual(resp.status_code, 201, resp.content)
        order = Order.objects.get()
        self.assertEqual(order.subtotal, Decimal('135000'))
        self.assertEqual(order.items.get().unit_price, Decimal('45000'))

    def test_product_api_lists_tiers(self):
        data = self.client.get(f'/api/v1/products/{self.product.id}').json()['data']['product']
        self.assertEqual(data['price_tiers'], [{'min_quantity': 3, 'unit_price': '45000.00'}])

    def test_admin_rejects_bad_tiers(self):
        FormSet = inlineformset_factory(Product, PriceTier, formset=PriceTierFormSet, fields=['min_quantity', 'unit_price'])

        def valid(*rows):
            data = {'price_tiers-TOTAL_FORMS': str(len(rows)), 'price_tiers-INITIAL_FORMS': '0'}
            for n, (qty, price) in enumerate(rows):
                data[f'price_tiers-{n}-min_quantity'] = str(qty)
                data[f'price_tiers-{n}-unit_price'] = str(price)
            PriceTier.objects.all().delete()
            return FormSet(data, instance=self.product).is_valid()

        self.assertTrue(valid((3, 45000), (10, 40000)))
        self.assertFalse(valid((1, 45000)))
        self.assertFalse(valid((3, 50000)))
        self.assertFalse(valid((3, 40000), (10, 45000)))


class BulkAddTests(FeatureTestCase):
    def test_one_failing_row_does_not_block_the_others(self):
        few = self.add_variant('Few', qty=1)
        resp = self.post_json('/api/v1/cart/items/bulk', {'items': [
            {'variant_id': self.variant.id, 'quantity': 2}, {'variant_id': few.id, 'quantity': 5},
        ]})
        self.assertEqual(resp.status_code, 200, resp.content)
        data = resp.json()['data']
        self.assertEqual(data['added'], 2)
        self.assertEqual([e['variant_id'] for e in data['errors']], [few.id])
        self.assertEqual(data['cart']['item_count'], 2)

    def test_empty_oversize_and_garbage_requests_rejected(self):
        row = {'variant_id': self.variant.id, 'quantity': 1}
        for items in ([], [row] * 31, ['x'], [{'variant_id': 'a', 'quantity': 1}], 'nope'):
            resp = self.post_json('/api/v1/cart/items/bulk', {'items': items})
            self.assertIn(resp.status_code, (400, 422), (items, resp.content))
        self.assertFalse(Cart.objects.filter(items__isnull=False).exists())


class OrderTabTests(FeatureTestCase):
    def setUp(self):
        super().setUp()
        self.headers = self.auth_headers('cust1@example.com')

    def make_orders(self, status, count, user=None):
        for _ in range(count):
            n = Order.objects.count() + 1
            Order.objects.create(
                order_number=f'T-{n}', user=user or self.customer, order_status=status,
                subtotal=Decimal('1000'), grand_total=Decimal('1000'),
            )

    def orders(self, query=''):
        resp = self.client.get(f'/api/v1/orders{query}', **self.headers)
        self.assertEqual(resp.status_code, 200, resp.content)
        return resp.json()

    def test_counts_cover_all_orders_not_just_one_page(self):
        self.make_orders(Order.STATUS_PENDING_PAYMENT, 17)
        self.make_orders(Order.STATUS_SHIPPED, 1)
        self.make_orders(Order.STATUS_DELIVERY_FAILED, 1)
        self.make_orders(Order.STATUS_REFUNDED, 1)
        body = self.orders()
        self.assertEqual(len(body['data']['orders']), 15)
        self.assertEqual(body['data']['bucket_counts'], {
            'to_pay': 17, 'checking': 0, 'preparing': 0, 'shipping': 2, 'delivered': 0, 'closed': 1,
        })

    def test_bucket_filters_and_pages(self):
        self.make_orders(Order.STATUS_PENDING_PAYMENT, 17)
        self.make_orders(Order.STATUS_SHIPPED, 1)
        self.assertEqual([o['order_status'] for o in self.orders('?bucket=shipping')['data']['orders']], ['SHIPPED'])
        second = self.orders('?bucket=to_pay&page=2')
        self.assertEqual(len(second['data']['orders']), 2)
        self.assertFalse(second['meta']['has_next'])

    def test_every_status_belongs_to_exactly_one_bucket(self):
        from orders.services import ORDER_BUCKETS
        listed = [status for statuses in ORDER_BUCKETS.values() for status in statuses]
        self.assertEqual(sorted(listed), sorted(value for value, _ in Order._meta.get_field('order_status').choices))


def photo(colour, name='photo.jpg'):
    buffer = io.BytesIO()
    Image.new('RGB', (80, 100), colour).save(buffer, format='JPEG')
    return SimpleUploadedFile(name, buffer.getvalue(), content_type='image/jpeg')


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.InMemoryStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class PhotoSearchTests(FeatureTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.blue = Product.objects.create(
            name='Blue Kurti', category=self.cat, price=Decimal('20000'), status=Product.STATUS_ACTIVE,
        )
        ProductImage.objects.create(product=self.product, image=photo((200, 20, 30)))
        ProductImage.objects.create(product=self.blue, image=photo((20, 40, 200)))

    def search(self, upload):
        return self.client.post('/api/v1/search/photo', {'photo': upload})

    def test_same_colour_ranks_first(self):
        resp = self.search(photo((30, 50, 190)))
        self.assertEqual(resp.status_code, 200, resp.content)
        self.assertEqual([r['id'] for r in resp.json()['data']['results']], [self.blue.id, self.product.id])

    def test_hidden_products_are_not_returned(self):
        Product.objects.filter(id=self.blue.id).update(status=Product.STATUS_DRAFT)
        results = self.search(photo((30, 50, 190))).json()['data']['results']
        self.assertEqual([r['id'] for r in results], [self.product.id])

    def test_unreadable_photo_saves_and_does_not_break_search(self):
        broken = ProductImage.objects.create(
            product=self.product, image=SimpleUploadedFile('broken.jpg', b'not an image'),
        )
        self.assertEqual(broken.fingerprint, '')
        self.assertEqual(self.search(photo((200, 20, 30))).status_code, 200)

    def test_existing_photos_can_be_prepared(self):
        ProductImage.objects.update(fingerprint='')
        call_command('fingerprint_photos', stdout=io.StringIO())
        self.assertFalse(ProductImage.objects.filter(fingerprint='').exists())

    def test_bad_uploads_rejected(self):
        self.assertEqual(self.client.post('/api/v1/search/photo').status_code, 400)
        self.assertEqual(self.search(SimpleUploadedFile('x.jpg', b'junk')).status_code, 400)


class AdminPageTests(FeatureTestCase):
    def test_product_page_offers_bulk_prices(self):
        owner = User.objects.create_superuser('owner-test', 'owner@example.test', None)
        self.client.force_login(owner)
        resp = self.client.get(reverse('admin:shop_product_change', args=[self.product.id]))
        self.assertContains(resp, 'Bulk-buy prices')
