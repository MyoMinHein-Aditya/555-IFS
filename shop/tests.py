"""Comprehensive automated test suite for 555 Indian Fashion Store."""

from datetime import timedelta
from decimal import Decimal
import hashlib
import hmac
import io
import json
from unittest.mock import patch
from PIL import Image

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from accounts.models import Role, UserRole
from accounts.rbac import seed_rbac
from branches.models import Branch, BranchInventory
from branches.services import seed_official_branches
from core.models import AuditLog, StoreSettings
from notifications.models import CustomerNotification, NotificationLog
from orders.models import Coupon, Order
from orders.services import expire_pending_reservations
from payments.models import Payment
from returns.models import Refund, ReturnRequest
from shipping.models import DeliveryZone, Shipment
from shop.models import Category, Inventory, Product, ProductVariant


def make_test_png(name='proof.png') -> SimpleUploadedFile:
    buf = io.BytesIO()
    img = Image.new('RGB', (40, 40), color=(122, 12, 34))
    img.save(buf, format='PNG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')


class BaseStoreTestCase(TestCase):
    def setUp(self):
        cache.clear()
        seed_rbac()
        self.settings_obj = StoreSettings.get_solo()
        self.settings_obj.free_shipping_threshold = Decimal('100000.00')
        self.settings_obj.default_shipping_fee = Decimal('2000.00')
        self.settings_obj.save()

        DeliveryZone.objects.get_or_create(
            township='Sanchaung',
            city='Yangon',
            defaults={'base_fee': Decimal('2000.00'), 'cod_available': True, 'is_serviceable': True},
        )

        self.cat = Category.objects.create(name='Sarees', slug='sarees', is_active=True)
        self.product = Product.objects.create(
            category=self.cat,
            name='Royal Silk Saree',
            price=Decimal('50000.00'),
            mrp=Decimal('60000.00'),
            status=Product.STATUS_ACTIVE,
        )
        self.variant = ProductVariant.objects.create(
            product=self.product,
            sku='555-SAREE-RED-M',
            size='M',
            color='Red',
            is_active=True,
        )
        self.inventory = Inventory.objects.create(
            variant=self.variant,
            available_qty=5,
            reserved_qty=0,
            sold_qty=0,
            low_stock_threshold=2,
        )
        seed_official_branches()
        self.mdy_branch = Branch.objects.get(code='MDY')
        self.ygn_branch = Branch.objects.get(code='YGN')
        BranchInventory.objects.update_or_create(
            branch=self.mdy_branch, variant=self.variant, defaults={'available_qty': 5, 'low_stock_threshold': 2}
        )
        BranchInventory.objects.update_or_create(
            branch=self.ygn_branch, variant=self.variant, defaults={'available_qty': 0, 'low_stock_threshold': 2}
        )

        self.customer = User.objects.create_user(username='cust1@example.com', email='cust1@example.com', password='StrongPass123!')
        UserRole.objects.create(user=self.customer, role=Role.objects.get(slug='customer'))

        self.customer2 = User.objects.create_user(username='cust2@example.com', email='cust2@example.com', password='StrongPass123!')
        UserRole.objects.create(user=self.customer2, role=Role.objects.get(slug='customer'))

        self.order_manager = User.objects.create_user(username='mgr@example.com', email='mgr@example.com', password='StrongPass123!', is_staff=True)
        UserRole.objects.create(user=self.order_manager, role=Role.objects.get(slug='order_manager'))

        self.inv_manager = User.objects.create_user(username='invmgr@example.com', email='invmgr@example.com', password='StrongPass123!', is_staff=True)
        UserRole.objects.create(user=self.inv_manager, role=Role.objects.get(slug='inventory_manager'))

        self.store_admin = User.objects.create_user(username='admin@example.com', email='admin@example.com', password='StrongPass123!', is_staff=True)
        UserRole.objects.create(user=self.store_admin, role=Role.objects.get(slug='store_admin'))

        self.client = Client()

    def auth_headers(self, email: str, password: str = 'StrongPass123!') -> dict:
        r = self.client.post('/api/v1/auth/login', data=json.dumps({'email': email, 'password': password}), content_type='application/json')
        self.assertEqual(r.status_code, 200)
        token = r.json()['data']['tokens']['access_token']
        return {'HTTP_AUTHORIZATION': f'Bearer {token}'}


class AuthAndSecurityTests(BaseStoreTestCase):
    def test_invalid_login_rejected_and_lockout(self):
        for _ in range(5):
            r = self.client.post('/api/v1/auth/login', data=json.dumps({'email': 'cust1@example.com', 'password': 'WrongPassword'}), content_type='application/json')
            self.assertEqual(r.status_code, 401)
        # Locked out even with correct password
        r = self.client.post('/api/v1/auth/login', data=json.dumps({'email': 'cust1@example.com', 'password': 'StrongPass123!'}), content_type='application/json')
        self.assertEqual(r.status_code, 401)

    def test_token_rotation_and_revocation(self):
        r = self.client.post('/api/v1/auth/login', data=json.dumps({'email': 'cust1@example.com', 'password': 'StrongPass123!'}), content_type='application/json')
        tokens = r.json()['data']['tokens']
        headers = {'HTTP_AUTHORIZATION': f"Bearer {tokens['access_token']}"}
        self.assertEqual(self.client.get('/api/v1/auth/me', **headers).status_code, 200)

        # Refresh rotates token
        ref = self.client.post('/api/v1/auth/refresh', data=json.dumps({'refresh_token': tokens['refresh_token']}), content_type='application/json')
        self.assertEqual(ref.status_code, 200)
        new_tokens = ref.json()['data']['tokens']

        # Reusing old refresh token revokes family
        reuse = self.client.post('/api/v1/auth/refresh', data=json.dumps({'refresh_token': tokens['refresh_token']}), content_type='application/json')
        self.assertEqual(reuse.status_code, 401)

        # Logout revokes current access token
        h2 = self.auth_headers('cust2@example.com')
        self.assertEqual(self.client.post('/api/v1/auth/logout', data='{}', content_type='application/json', **h2).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/auth/me', **h2).status_code, 401)

    def test_rbac_customer_and_inventory_manager_restrictions(self):
        cust_headers = self.auth_headers('cust1@example.com')
        inv_headers = self.auth_headers('invmgr@example.com')

        # Customer cannot access admin APIs
        self.assertEqual(self.client.get('/api/v1/admin/orders', **cust_headers).status_code, 403)
        self.assertEqual(self.client.get('/api/v1/analytics/summary', **cust_headers).status_code, 403)

        # Inventory manager can view inventory & adjust stock, but has NO financial/settings permissions
        self.assertEqual(self.client.get('/api/v1/admin/inventory', **inv_headers).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/admin/payments', **inv_headers).status_code, 403)
        self.assertEqual(self.client.get('/api/v1/admin/settings', **inv_headers).status_code, 403)
        self.assertEqual(self.client.get('/api/v1/analytics/summary', **inv_headers).status_code, 403)


class CartCouponAndCheckoutTests(BaseStoreTestCase):
    def test_guest_cart_merge_on_login(self):
        guest_client = Client()
        r = guest_client.post('/api/v1/cart/items', data=json.dumps({'variant_id': self.variant.id, 'quantity': 2}), content_type='application/json', HTTP_X_CART_SESSION='guest-abc-123')
        self.assertEqual(r.status_code, 201)

        login_r = guest_client.post('/api/v1/auth/login', data=json.dumps({'email': 'cust1@example.com', 'password': 'StrongPass123!'}), content_type='application/json', HTTP_X_CART_SESSION='guest-abc-123')
        self.assertEqual(login_r.status_code, 200)
        token = login_r.json()['data']['tokens']['access_token']
        cart_r = guest_client.get('/api/v1/cart', HTTP_AUTHORIZATION=f'Bearer {token}')
        self.assertEqual(cart_r.json()['data']['cart']['item_count'], 2)

    def test_cannot_oversell_or_tamper_price_or_expired_coupon(self):
        headers = self.auth_headers('cust1@example.com')
        # Cannot add more stock than available (available=5)
        r = self.client.post('/api/v1/cart/items', data=json.dumps({'variant_id': self.variant.id, 'quantity': 6}), content_type='application/json', **headers)
        self.assertEqual(r.status_code, 422)

        # Add 2 units (subtotal = 100,000 MMK, shipping = 0)
        r = self.client.post('/api/v1/cart/items', data=json.dumps({'variant_id': self.variant.id, 'quantity': 2}), content_type='application/json', **headers)
        self.assertEqual(r.status_code, 201)

        # Expired coupon rejected
        now = timezone.now()
        Coupon.objects.create(
            code='OLD10', discount_type='PERCENT', value=Decimal('10'),
            start_at=now - timedelta(days=5), end_at=now - timedelta(days=1), is_active=True,
        )
        rc = self.client.post('/api/v1/cart/coupon', data=json.dumps({'code': 'OLD10'}), content_type='application/json', **headers)
        self.assertEqual(rc.status_code, 422)

        # Attempt frontend price/total tampering during checkout -> backend ignores fake totals
        ro = self.client.post('/api/v1/checkout/place-order', data=json.dumps({
            'customer_name': 'Ma Aye',
            'customer_phone': '09111222333',
            'payment_method': 'KBZPAY',
            'grand_total': 1,
            'discount_total': 99999,
            'shipping_address': {'recipient_name': 'Ma Aye', 'phone': '09111222333', 'township': 'Sanchaung', 'city': 'Yangon', 'address_line1': '12 Pyay Rd'},
        }), content_type='application/json', **headers)
        self.assertEqual(ro.status_code, 201)
        order = ro.json()['data']['order']
        self.assertEqual(Decimal(order['grand_total']), Decimal('100000.00'))

        # Customer 2 cannot access Customer 1's order
        headers2 = self.auth_headers('cust2@example.com')
        r_iso = self.client.get(f"/api/v1/orders/{order['order_number']}", **headers2)
        self.assertEqual(r_iso.status_code, 403)

    def test_archived_product_rejected_during_checkout(self):
        headers = self.auth_headers('cust1@example.com')
        self.client.post('/api/v1/cart/items', data=json.dumps({'variant_id': self.variant.id, 'quantity': 1}), content_type='application/json', **headers)
        self.product.status = Product.STATUS_ARCHIVED
        self.product.save()
        ro = self.client.post('/api/v1/checkout/place-order', data=json.dumps({
            'customer_name': 'Ma Aye',
            'customer_phone': '09111222333',
            'payment_method': 'KBZPAY',
            'shipping_address': {'recipient_name': 'Ma Aye', 'phone': '09111222333', 'township': 'Sanchaung', 'city': 'Yangon', 'address_line1': '12 Pyay Rd'},
        }), content_type='application/json', **headers)
        self.assertEqual(ro.status_code, 422)


class MyanmarEndToEndWorkflowTests(BaseStoreTestCase):
    def test_full_kbzpay_viber_delivery_return_refund_workflow(self):
        cust_headers = self.auth_headers('cust1@example.com')
        mgr_headers = self.auth_headers('mgr@example.com')
        admin_headers = self.auth_headers('admin@example.com')

        # 1. Customer adds 1 unit to bag (50,000 MMK + 2,000 shipping = 52,000 MMK)
        self.client.post('/api/v1/cart/items', data=json.dumps({'variant_id': self.variant.id, 'quantity': 1}), content_type='application/json', **cust_headers)

        # 2. Place order even when Viber is unavailable -> checkout succeeds & failure logged
        with self.captureOnCommitCallbacks(execute=True):
            ro = self.client.post('/api/v1/checkout/place-order', data=json.dumps({
                'customer_name': 'Hla Hla',
                'customer_phone': '09555111222',
                'customer_email': 'cust1@example.com',
                'payment_method': 'KBZPAY',
                'shipping_address': {'recipient_name': 'Hla Hla', 'phone': '09555111222', 'township': 'Sanchaung', 'city': 'Yangon', 'address_line1': '45 Baho Rd'},
            }), content_type='application/json', **cust_headers)
        self.assertEqual(ro.status_code, 201)
        order_num = ro.json()['data']['order']['order_number']
        pay_id = ro.json()['data']['order']['payment']['id']

        # Stock reserved: available 5 -> 4, reserved 0 -> 1
        self.inventory.refresh_from_db()
        self.assertEqual(self.inventory.available_qty, 4)
        self.assertEqual(self.inventory.reserved_qty, 1)

        # Viber failure logged without blocking checkout
        vlog = NotificationLog.objects.filter(order__order_number=order_num, channel=NotificationLog.CHANNEL_VIBER).first()
        self.assertIsNotNone(vlog)
        self.assertEqual(vlog.status, NotificationLog.STATUS_FAILED)

        # Invalid image upload rejected
        bad_img = SimpleUploadedFile('evil.exe', b'not-an-image', content_type='application/octet-stream')
        r_bad = self.client.post(
            f'/api/v1/payments/{order_num}/submit',
            data={'customer_reference': 'KBZ-TXN-8899', 'proof_image': bad_img},
            **cust_headers,
        )
        self.assertEqual(r_bad.status_code, 400)

        # 3. Customer submits KBZPay screenshot & reference -> still NOT PAID!
        rs = self.client.post(
            f'/api/v1/payments/{order_num}/submit',
            data={'customer_reference': 'KBZ-TXN-8899', 'submitted_amount': '52000', 'proof_image': make_test_png()},
            **cust_headers,
        )
        self.assertEqual(rs.status_code, 200)
        self.assertEqual(rs.json()['data']['payment']['status'], 'PAYMENT_SUBMITTED')
        order_obj = Order.objects.get(order_number=order_num)
        self.assertEqual(order_obj.order_status, Order.STATUS_PAYMENT_VERIFICATION)

        # 4. Manager cannot confirm order before payment verification, and amount mismatch is blocked
        r_premature = self.client.post(f'/api/v1/admin/orders/{order_num}/status', data=json.dumps({'status': 'CONFIRMED'}), content_type='application/json', **mgr_headers)
        self.assertEqual(r_premature.status_code, 422)

        r_mismatch = self.client.post(f'/api/v1/admin/payments/{pay_id}/verify', data=json.dumps({'received_amount': 10000, 'transaction_reference': 'TX-1'}), content_type='application/json', **mgr_headers)
        self.assertEqual(r_mismatch.status_code, 422)

        # 5. Manager verifies actual payment
        rv = self.client.post(f'/api/v1/admin/payments/{pay_id}/verify', data=json.dumps({'received_amount': 52000, 'transaction_reference': 'KBZ-REAL-001'}), content_type='application/json', **mgr_headers)
        self.assertEqual(rv.status_code, 200)
        self.assertEqual(rv.json()['data']['payment']['status'], 'PAID')

        # Duplicate payment verification blocked
        rv_dup = self.client.post(f'/api/v1/admin/payments/{pay_id}/verify', data=json.dumps({'received_amount': 52000, 'transaction_reference': 'KBZ-REAL-001'}), content_type='application/json', **mgr_headers)
        self.assertEqual(rv_dup.status_code, 409)

        order_obj.refresh_from_db()
        self.assertEqual(order_obj.order_status, Order.STATUS_CONFIRMED)
        self.inventory.refresh_from_db()
        self.assertEqual(self.inventory.reserved_qty, 0)
        self.assertEqual(self.inventory.sold_qty, 1)

        # Historical snapshot invariance: changing product price/name does not alter OrderItem
        self.product.name = 'Modified Product Name'
        self.product.price = Decimal('99999.00')
        self.product.save()
        self.assertEqual(order_obj.items.first().product_name_snapshot, 'Royal Silk Saree')
        self.assertEqual(order_obj.items.first().unit_price, Decimal('50000.00'))

        # 6. Invalid status transition (CONFIRMED -> DELIVERED directly) blocked
        r_bad_trans = self.client.post(f'/api/v1/admin/orders/{order_num}/status', data=json.dumps({'status': 'DELIVERED'}), content_type='application/json', **mgr_headers)
        self.assertEqual(r_bad_trans.status_code, 422)

        # 7. Pack & Local Delivery Shipment creation
        self.assertEqual(self.client.post(f'/api/v1/admin/orders/{order_num}/status', data=json.dumps({'status': 'PACKED'}), content_type='application/json', **mgr_headers).status_code, 200)
        r_ship = self.client.post(
            f'/api/v1/admin/shipping/orders/{order_num}/shipments',
            data=json.dumps({'tracking_id': 'DLV-555-1234', 'delivery_cost': 2000, 'mark_shipped': True}),
            content_type='application/json',
            **mgr_headers,
        )
        self.assertEqual(r_ship.status_code, 201)
        ship_id = r_ship.json()['data']['shipment']['id']

        order_obj.refresh_from_db()
        self.assertEqual(order_obj.order_status, Order.STATUS_SHIPPED)

        # 8. Tracking update -> DELIVERED
        r_trk = self.client.post(f'/api/v1/admin/shipping/shipments/{ship_id}/tracking', data=json.dumps({'status': 'DELIVERED', 'description': 'Signed by customer'}), content_type='application/json', **mgr_headers)
        self.assertEqual(r_trk.status_code, 200)
        order_obj.refresh_from_db()
        self.assertEqual(order_obj.order_status, Order.STATUS_DELIVERED)

        # Customer notification created
        self.assertTrue(CustomerNotification.objects.filter(order=order_obj).exists())

        # 9. Return request -> Approve -> Mark Received -> Bounded Refund
        oi_id = order_obj.items.first().id
        r_ret = self.client.post(
            '/api/v1/returns',
            data=json.dumps({'order_number': order_num, 'request_type': 'RETURN', 'reason': 'Size mismatch', 'items': [{'order_item_id': oi_id, 'quantity': 1}]}),
            content_type='application/json',
            **cust_headers,
        )
        self.assertEqual(r_ret.status_code, 201)
        ret_num = r_ret.json()['data']['return_request']['return_number']

        self.assertEqual(self.client.post(f'/api/v1/admin/returns/{ret_num}/action', data=json.dumps({'action': 'APPROVE'}), content_type='application/json', **mgr_headers).status_code, 200)
        self.assertEqual(self.client.post(f'/api/v1/admin/returns/{ret_num}/action', data=json.dumps({'action': 'MARK_RECEIVED', 'restore_stock': True}), content_type='application/json', **mgr_headers).status_code, 200)

        # Refund exceeding paid amount (52000) is blocked
        r_over = self.client.post('/api/v1/admin/refunds', data=json.dumps({'order_number': order_num, 'return_number': ret_num, 'amount': 60000}), content_type='application/json', **admin_headers)
        self.assertEqual(r_over.status_code, 422)

        # Valid refund initiated & completed
        r_ref = self.client.post('/api/v1/admin/refunds', data=json.dumps({'order_number': order_num, 'return_number': ret_num, 'amount': 50000}), content_type='application/json', **admin_headers)
        self.assertEqual(r_ref.status_code, 201)
        ref_num = r_ref.json()['data']['refund']['refund_number']
        r_ref_done = self.client.post(f'/api/v1/admin/refunds/{ref_num}/complete', data=json.dumps({'transaction_reference': 'KBZ-REF-77'}), content_type='application/json', **admin_headers)
        self.assertEqual(r_ref_done.status_code, 200)
        self.assertEqual(r_ref_done.json()['data']['refund']['status'], 'COMPLETED')

        # Audit logs recorded
        self.assertTrue(AuditLog.objects.filter(action='PAYMENT_VERIFIED').exists())
        self.assertTrue(AuditLog.objects.filter(action='SHIPMENT_CREATED').exists())
        self.assertTrue(AuditLog.objects.filter(action='REFUND_COMPLETED').exists())

    def test_reservation_expiry_and_cancellation_restore_stock(self):
        cust_headers = self.auth_headers('cust1@example.com')
        self.client.post('/api/v1/cart/items', data=json.dumps({'variant_id': self.variant.id, 'quantity': 2}), content_type='application/json', **cust_headers)
        ro = self.client.post('/api/v1/checkout/place-order', data=json.dumps({
            'customer_name': 'Su Su', 'customer_phone': '09444333222', 'payment_method': 'KBZPAY',
            'shipping_address': {'recipient_name': 'Su Su', 'phone': '09444333222', 'township': 'Sanchaung', 'city': 'Yangon', 'address_line1': '10 Main St'},
        }), content_type='application/json', **cust_headers)
        order_num = ro.json()['data']['order']['order_number']
        self.inventory.refresh_from_db()
        self.assertEqual(self.inventory.available_qty, 3)

        # Backdate reservation expiry & run expiry job
        Order.objects.filter(order_number=order_num).update(reservation_expires_at=timezone.now() - timedelta(minutes=5))
        expired_count = expire_pending_reservations()
        self.assertEqual(expired_count, 1)

        self.inventory.refresh_from_db()
        self.assertEqual(self.inventory.available_qty, 5)
        self.assertEqual(self.inventory.reserved_qty, 0)

        # Payment verification on cancelled order is blocked
        pay = Payment.objects.get(order__order_number=order_num)
        mgr_headers = self.auth_headers('mgr@example.com')
        rv = self.client.post(f'/api/v1/admin/payments/{pay.id}/verify', data=json.dumps({'received_amount': 100000, 'transaction_reference': 'TX-LATE'}), content_type='application/json', **mgr_headers)
        self.assertEqual(rv.status_code, 422)

    @override_settings(VIBER_WEBHOOK_SECRET='viber-test-secret', VIBER_MANAGER_PHONE='+959988072590')
    def test_viber_fixed_manager_number_and_webhook_idempotency(self):
        # 1. Viber invalid signature rejected, valid accepted, duplicate ignored
        v_body = json.dumps({'event': 'message', 'message_token': 'v-evt-1', 'sender': {'id': 'u1'}}).encode('utf-8')
        self.assertEqual(self.client.post('/api/v1/webhooks/viber', data=v_body, content_type='application/json', HTTP_X_VIBER_CONTENT_SIGNATURE='bad').status_code, 401)
        v_sig = hmac.new(b'viber-test-secret', v_body, hashlib.sha256).hexdigest()
        r1 = self.client.post('/api/v1/webhooks/viber', data=v_body, content_type='application/json', HTTP_X_VIBER_CONTENT_SIGNATURE=v_sig)
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()['data']['status'], 'processed')
        r2 = self.client.post('/api/v1/webhooks/viber', data=v_body, content_type='application/json', HTTP_X_VIBER_CONTENT_SIGNATURE=v_sig)
        self.assertEqual(r2.json()['data']['status'], 'duplicate_ignored')

        # 2. Every manager Viber notification targets ONLY the fixed manager mobile number
        cust_headers = self.auth_headers('cust1@example.com')
        self.client.post('/api/v1/cart/items', data=json.dumps({'variant_id': self.variant.id, 'quantity': 1}), content_type='application/json', **cust_headers)
        with self.captureOnCommitCallbacks(execute=True):
            ro = self.client.post('/api/v1/checkout/place-order', data=json.dumps({
                'customer_name': 'Ko Ko', 'customer_phone': '09777888999', 'payment_method': 'COD',
                'shipping_address': {'recipient_name': 'Ko Ko', 'phone': '09777888999', 'township': 'Sanchaung', 'city': 'Yangon', 'address_line1': '88 Pyay Rd'},
            }), content_type='application/json', **cust_headers)
        self.assertEqual(ro.status_code, 201)
        order_num = ro.json()['data']['order']['order_number']
        vlogs = NotificationLog.objects.filter(order__order_number=order_num, channel=NotificationLog.CHANNEL_VIBER)
        self.assertEqual(vlogs.count(), 1)
        self.assertEqual(vlogs.first().recipient, '+959988072590')


class StorefrontPagesAndAnalyticsTests(BaseStoreTestCase):
    def test_storefront_pages_render(self):
        for url in ['/', '/account/', '/orders/track/', '/manager/', '/privacy/', '/terms/', '/api/v1/health']:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f'Failed on {url}')

    def test_analytics_excludes_cancelled_orders_from_revenue(self):
        cust_headers = self.auth_headers('cust1@example.com')
        admin_headers = self.auth_headers('admin@example.com')
        self.client.post('/api/v1/cart/items', data=json.dumps({'variant_id': self.variant.id, 'quantity': 1}), content_type='application/json', **cust_headers)
        ro = self.client.post('/api/v1/checkout/place-order', data=json.dumps({
            'customer_name': 'Nilar', 'customer_phone': '09123456789', 'payment_method': 'KBZPAY',
            'shipping_address': {'recipient_name': 'Nilar', 'phone': '09123456789', 'township': 'Sanchaung', 'city': 'Yangon', 'address_line1': '5 Main Rd'},
        }), content_type='application/json', **cust_headers)
        order_num = ro.json()['data']['order']['order_number']
        self.client.post(f'/api/v1/orders/{order_num}/cancel', data=json.dumps({'reason': 'Changed mind'}), content_type='application/json', **cust_headers)

        an = self.client.get('/api/v1/analytics/summary', **admin_headers)
        self.assertEqual(an.status_code, 200)
        kpis = an.json()['data']['kpis']
        self.assertEqual(kpis['cancelled_orders'], 1)
        self.assertEqual(Decimal(kpis['recognized_revenue']), Decimal('0.00'))
        self.assertEqual(Decimal(kpis['gross_sales']), Decimal('0.00'))


class MultiBranchAndFulfillmentTests(BaseStoreTestCase):
    def test_official_branches_and_locations_page(self):
        self.assertEqual(self.mdy_branch.name, '555 Indian Fashion Store Mandalay')
        self.assertEqual(self.mdy_branch.address, '239, 28th St., between 81st and 82nd St., Mandalay, Myanmar')
        self.assertEqual(self.mdy_branch.branch_type, Branch.TYPE_PRIMARY)
        self.assertTrue(self.mdy_branch.is_default_fulfillment)
        self.assertEqual(self.mdy_branch.fulfillment_priority, 1)
        self.assertEqual(self.mdy_branch.contact_number, '')
        self.assertEqual(self.mdy_branch.opening_hours, '')

        self.assertEqual(self.ygn_branch.name, '555 Indian Fashion Store Yangon')
        self.assertEqual(self.ygn_branch.address, '98, 27th St, Yangon, Myanmar (Burma)')
        self.assertEqual(self.ygn_branch.branch_type, Branch.TYPE_SECONDARY)
        self.assertFalse(self.ygn_branch.is_default_fulfillment)
        self.assertEqual(self.ygn_branch.fulfillment_priority, 2)
        self.assertEqual(self.ygn_branch.contact_number, '')
        self.assertEqual(self.ygn_branch.opening_hours, '')

        resp = self.client.get('/locations/')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self.assertIn('555 Indian Fashion Store Mandalay', html)
        self.assertIn('555 Indian Fashion Store Yangon', html)
        self.assertIn('239, 28th St., between 81st and 82nd St., Mandalay, Myanmar', html)
        self.assertIn('98, 27th St, Yangon, Myanmar (Burma)', html)

        api_resp = self.client.get('/api/v1/branches')
        self.assertEqual(api_resp.status_code, 200)
        codes = [b['code'] for b in api_resp.json()['data']['branches']]
        self.assertEqual(codes, ['MDY', 'YGN'])

    def test_mandalay_priority_and_yangon_fallback_and_override(self):
        # Independent inventories: MDY=2, YGN=4 (total=6)
        BranchInventory.objects.filter(branch=self.mdy_branch, variant=self.variant).update(available_qty=2)
        BranchInventory.objects.filter(branch=self.ygn_branch, variant=self.variant).update(available_qty=4)
        from branches.services import sync_variant_aggregate_inventory
        sync_variant_aggregate_inventory(self.variant)

        cust_headers = self.auth_headers('cust1@example.com')
        admin_headers = self.auth_headers('admin@example.com')

        # 1. Order qty 2 -> MDY has 2 -> prefers MDY
        self.client.post('/api/v1/cart/items', data=json.dumps({'variant_id': self.variant.id, 'quantity': 2}), content_type='application/json', **cust_headers)
        r1 = self.client.post('/api/v1/checkout/place-order', data=json.dumps({
            'customer_name': 'Aye Aye', 'customer_phone': '09111222333', 'payment_method': 'COD',
            'shipping_address': {'recipient_name': 'Aye Aye', 'phone': '09111222333', 'township': 'Sanchaung', 'city': 'Yangon', 'address_line1': '10 Main St'},
        }), content_type='application/json', **cust_headers)
        self.assertEqual(r1.status_code, 201)
        o1_num = r1.json()['data']['order']['order_number']
        # Internal branch routing is hidden from customer response
        self.assertNotIn('fulfillment_branch', r1.json()['data']['order'])
        self.assertEqual(Order.objects.get(order_number=o1_num).fulfillment_branch.code, 'MDY')
        self.assertEqual(BranchInventory.objects.get(branch=self.mdy_branch, variant=self.variant).available_qty, 0)
        self.assertEqual(BranchInventory.objects.get(branch=self.ygn_branch, variant=self.variant).available_qty, 4)

        # 2. Order qty 3 -> MDY has 0, YGN has 4 -> falls back to YGN
        self.client.post('/api/v1/cart/items', data=json.dumps({'variant_id': self.variant.id, 'quantity': 3}), content_type='application/json', **cust_headers)
        r2 = self.client.post('/api/v1/checkout/place-order', data=json.dumps({
            'customer_name': 'Aye Aye', 'customer_phone': '09111222333', 'payment_method': 'KBZPAY',
            'shipping_address': {'recipient_name': 'Aye Aye', 'phone': '09111222333', 'township': 'Sanchaung', 'city': 'Yangon', 'address_line1': '10 Main St'},
        }), content_type='application/json', **cust_headers)
        self.assertEqual(r2.status_code, 201)
        o2_num = r2.json()['data']['order']['order_number']
        self.assertEqual(Order.objects.get(order_number=o2_num).fulfillment_branch.code, 'YGN')
        self.assertEqual(BranchInventory.objects.get(branch=self.ygn_branch, variant=self.variant).available_qty, 1)

        # 3. Unserviceable address rejected
        self.client.post('/api/v1/cart/items', data=json.dumps({'variant_id': self.variant.id, 'quantity': 1}), content_type='application/json', **cust_headers)
        r_unserv = self.client.post('/api/v1/checkout/place-order', data=json.dumps({
            'customer_name': 'Aye Aye', 'customer_phone': '09111222333', 'payment_method': 'KBZPAY',
            'shipping_address': {'recipient_name': 'Aye Aye', 'phone': '09111222333', 'township': 'UnknownTown', 'city': 'RemoteCity', 'address_line1': '1 Rd'},
        }), content_type='application/json', **cust_headers)
        self.assertEqual(r_unserv.status_code, 422)

        # 4. Transfer 1 unit from YGN -> MDY and manually override o2_num? Wait: restore MDY stock first via admin & test override
        self.client.post(f'/api/v1/admin/branches/MDY/inventory/{self.variant.id}/adjust', data=json.dumps({'set_available_qty': 5, 'notes': 'Restock MDY'}), content_type='application/json', **admin_headers)
        r_ovr = self.client.post(f'/api/v1/admin/orders/{o2_num}/assign-branch', data=json.dumps({'branch_code': 'MDY', 'reason': 'Consolidate dispatch'}), content_type='application/json', **admin_headers)
        self.assertEqual(r_ovr.status_code, 200)
        self.assertEqual(Order.objects.get(order_number=o2_num).fulfillment_branch.code, 'MDY')
        self.assertTrue(AuditLog.objects.filter(action='ORDER_BRANCH_OVERRIDDEN', entity_id=o2_num).exists())

    def test_branch_transfer_damaged_stock_and_branch_manager_permissions(self):
        mdy_mgr = User.objects.create_user(username='mdymgr@example.com', email='mdymgr@example.com', password='StrongPass123!', is_staff=True)
        UserRole.objects.create(user=mdy_mgr, role=Role.objects.get(slug='branch_manager'))
        self.mdy_branch.manager = mdy_mgr
        self.mdy_branch.save(update_fields=['manager'])

        mdy_headers = self.auth_headers('mdymgr@example.com')

        # MDY manager CAN manage MDY inventory, mark damaged, and transfer out of MDY -> YGN
        r_mdy = self.client.get('/api/v1/admin/branches/MDY/inventory', **mdy_headers)
        self.assertEqual(r_mdy.status_code, 200)

        r_dmg = self.client.post(f'/api/v1/admin/branches/MDY/inventory/{self.variant.id}/adjust', data=json.dumps({'damaged_delta': 1, 'notes': 'Water stain'}), content_type='application/json', **mdy_headers)
        self.assertEqual(r_dmg.status_code, 200)
        self.assertEqual(r_dmg.json()['data']['branch_inventory']['available_qty'], 4)
        self.assertEqual(r_dmg.json()['data']['branch_inventory']['damaged_qty'], 1)

        r_trf = self.client.post('/api/v1/admin/branches/transfers', data=json.dumps({'from_branch_code': 'MDY', 'to_branch_code': 'YGN', 'variant_id': self.variant.id, 'quantity': 2, 'notes': 'Rebalance'}), content_type='application/json', **mdy_headers)
        self.assertEqual(r_trf.status_code, 201)
        self.assertEqual(BranchInventory.objects.get(branch=self.mdy_branch, variant=self.variant).available_qty, 2)
        self.assertEqual(BranchInventory.objects.get(branch=self.ygn_branch, variant=self.variant).available_qty, 2)

        # MDY manager CANNOT view/modify YGN branch inventory or details
        self.assertEqual(self.client.get('/api/v1/admin/branches/YGN/inventory', **mdy_headers).status_code, 403)
        self.assertEqual(self.client.patch('/api/v1/admin/branches/YGN', data=json.dumps({'contact_number': '09000'}), content_type='application/json', **mdy_headers).status_code, 403)


class AdminPanelAccessAndWorkflowTests(BaseStoreTestCase):
    def test_admin_panel_strict_admin_only_access(self):
        # Unauthenticated sees sign-in gate
        for path in ['/admin-panel/', '/manager/']:
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, 'Admin Panel Sign In')

        # Customer session is rejected with 403
        self.client.force_login(self.customer)
        resp_cust = self.client.get('/admin-panel/')
        self.assertEqual(resp_cust.status_code, 403)
        self.assertContains(resp_cust, 'Admin Access Only', status_code=403)

        # Non-admin staff roles (order_manager / inventory_manager) are rejected with 403
        for non_admin in [self.order_manager, self.inv_manager]:
            self.client.force_login(non_admin)
            resp_staff = self.client.get('/admin-panel/')
            self.assertEqual(resp_staff.status_code, 403)

        # store_admin & superuser are allowed
        self.client.force_login(self.store_admin)
        resp_admin = self.client.get('/admin-panel/')
        self.assertEqual(resp_admin.status_code, 200)
        self.assertContains(resp_admin, 'Receipts &amp; Payments')
        self.assertContains(resp_admin, 'Deliveries')
        self.assertContains(resp_admin, 'Upload &amp; Delete Items')

        su = User.objects.create_superuser('rootadmin@example.com', 'rootadmin@example.com', 'StrongPass123!')
        self.client.force_login(su)
        self.assertEqual(self.client.get('/admin-panel/').status_code, 200)

    def test_admin_upload_delete_item_receipt_approval_and_delivery_tracking(self):
        admin_headers = self.auth_headers('admin@example.com')
        cust_headers = self.auth_headers('cust1@example.com')

        # 1. Admin uploads a new product + main image, then deletes it
        r_create = self.client.post('/api/v1/admin/products', data=json.dumps({
            'name': 'Banarasi Festive Kurta',
            'category_id': self.cat.id,
            'price': 95000,
            'default_size': 'L',
            'default_color': 'Deep Burgundy',
            'initial_stock': 6,
            'status': 'ACTIVE',
        }), content_type='application/json', **admin_headers)
        self.assertEqual(r_create.status_code, 201)
        new_pid = r_create.json()['data']['product']['id']

        r_img = self.client.post(
            f'/api/v1/admin/products/{new_pid}/images',
            data={'image': make_test_png('kurta.png'), 'is_main': 'true'},
            **admin_headers,
        )
        self.assertEqual(r_img.status_code, 201)

        # Non-admin customer cannot create or delete products
        self.assertEqual(
            self.client.delete(f'/api/v1/admin/products/{new_pid}', **cust_headers).status_code,
            403,
        )
        r_del = self.client.delete(f'/api/v1/admin/products/{new_pid}', **admin_headers)
        self.assertEqual(r_del.status_code, 200)
        self.assertFalse(Product.objects.filter(id=new_pid).exists())

        # 2. Customer checks out and submits a KBZPay receipt
        self.client.post('/api/v1/cart/items', data=json.dumps({'variant_id': self.variant.id, 'quantity': 1}), content_type='application/json', **cust_headers)
        r_order = self.client.post('/api/v1/checkout/place-order', data=json.dumps({
            'customer_name': 'Hnin Wai',
            'customer_phone': '+959777000111',
            'payment_method': 'KBZPAY',
            'shipping_address': {
                'recipient_name': 'Hnin Wai',
                'phone': '+959777000111',
                'township': 'Bahan',
                'city': 'Yangon',
                'address_line1': 'No. 42 Kabar Aye Rd',
            },
        }), content_type='application/json', **cust_headers)
        self.assertEqual(r_order.status_code, 201)
        order_num = r_order.json()['data']['order']['order_number']
        payment_id = r_order.json()['data']['order']['payment']['id']

        r_proof = self.client.post(f'/api/v1/payments/{order_num}/submit', data={
            'proof_image': make_test_png('kbz_receipt.png'),
            'customer_reference': 'KBZ-889900',
            'submitted_amount': '52000',
        }, **cust_headers)
        self.assertEqual(r_proof.status_code, 200)

        # 3. Admin checks payments list & receipt screenshot proof; customer is denied
        self.assertEqual(self.client.get(f'/api/v1/admin/payments/{payment_id}/proof', **cust_headers).status_code, 403)
        r_pay_list = self.client.get('/api/v1/admin/payments?status=PAYMENT_SUBMITTED', **admin_headers)
        self.assertEqual(r_pay_list.status_code, 200)
        self.assertTrue(any(p['id'] == payment_id for p in r_pay_list.json()['data']['payments']))

        r_proof_get = self.client.get(f'/api/v1/admin/payments/{payment_id}/proof', **admin_headers)
        self.assertEqual(r_proof_get.status_code, 200)
        r_proof_get.close()

        # 4. Admin approves payment, dispatches delivery, and tracks to DELIVERED
        r_verify = self.client.post(f'/api/v1/admin/payments/{payment_id}/verify', data=json.dumps({
            'received_amount': 52000,
            'transaction_reference': 'KBZ-889900',
            'notes': 'Verified against KBZPay statement',
        }), content_type='application/json', **admin_headers)
        self.assertEqual(r_verify.status_code, 200)
        self.assertEqual(r_verify.json()['data']['payment']['status'], 'PAID')

        r_ship = self.client.post(f'/api/v1/admin/shipping/orders/{order_num}/shipments', data=json.dumps({
            'tracking_id': 'RYX-2026-001',
            'delivery_cost': 2000,
            'mark_shipped': True,
        }), content_type='application/json', **admin_headers)
        self.assertEqual(r_ship.status_code, 201)
        ship_id = r_ship.json()['data']['shipment']['id']

        for step, loc in [('IN_TRANSIT', 'Yangon Hub'), ('OUT_FOR_DELIVERY', 'Bahan Rider'), ('DELIVERED', 'Customer Doorstep')]:
            r_trk = self.client.post(f'/api/v1/admin/shipping/shipments/{ship_id}/tracking', data=json.dumps({
                'status': step,
                'location': loc,
                'description': f'Step updated to {step}',
            }), content_type='application/json', **admin_headers)
            self.assertEqual(r_trk.status_code, 200)

        final_order = Order.objects.get(order_number=order_num)
        self.assertEqual(final_order.order_status, Order.STATUS_DELIVERED)

        # Verify Viber order notification URL points to /admin-panel/
        from core.services import get_store_settings
        from notifications.services import format_viber_new_order_message
        self.assertIn(f'/admin-panel/?order={order_num}', format_viber_new_order_message(final_order, get_store_settings()))



class MyanmarCustomerExperienceTests(BaseStoreTestCase):
    """Guest checkout & tracking must accept the phone formats Myanmar customers actually type."""

    def _guest_checkout(self, client, phone):
        client.post('/api/v1/cart/items', data=json.dumps({'variant_id': self.variant.id, 'quantity': 1}), content_type='application/json')
        return client.post('/api/v1/checkout/place-order', data=json.dumps({
            'customer_name': 'Daw Khin', 'customer_phone': phone, 'payment_method': 'COD',
            'shipping_address': {'recipient_name': 'Daw Khin', 'phone': phone, 'township': 'Sanchaung', 'city': 'Yangon', 'address_line1': '7 Baho Rd'},
        }), content_type='application/json')

    def test_burmese_digit_phone_is_normalised_and_tracking_accepts_any_format(self):
        guest = Client()
        r = self._guest_checkout(guest, '၀၉ ၇၇၇ ၁၂၃ ၄၅၆')
        self.assertEqual(r.status_code, 201, r.content)
        order = r.json()['data']['order']
        self.assertEqual(order['customer_phone'], '09777123456')

        other = Client()
        ok = other.get(f"/api/v1/orders/{order['order_number']}?phone=%2B959777123456")
        self.assertEqual(ok.status_code, 200)
        # A different number sharing the last 6 digits must no longer unlock the order
        denied = other.get(f"/api/v1/orders/{order['order_number']}?phone=09888123456")
        self.assertEqual(denied.status_code, 403)

    def test_invalid_phone_rejected_with_bilingual_message(self):
        r = self._guest_checkout(Client(), '12345')
        self.assertEqual(r.status_code, 400)
        self.assertIn('ဖုန်းနံပါတ်', r.json()['error']['message'])

    def test_storefront_shows_bilingual_labels_and_burmese_category_names(self):
        self.cat.name_my = 'ဆာရီ'
        self.cat.save()
        html = self.client.get('/').content.decode('utf-8')
        self.assertIn('lang="my"', html)
        self.assertIn('ဆာရီ', html)
        self.assertIn('Royal Silk Saree', html)
        zones = self.client.get('/api/v1/shipping/zones').json()['data']['zones']
        self.assertEqual(zones[0]['township_my'], 'စမ်းချောင်း')
