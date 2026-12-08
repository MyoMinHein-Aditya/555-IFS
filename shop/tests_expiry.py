"""Unpaid KBZPay orders are cancelled by ordinary site traffic (the host runs no scheduled jobs)."""

import json
from datetime import timedelta
from unittest import mock

from django.utils import timezone

from orders import middleware
from orders.models import Order
from shop.tests import BaseStoreTestCase


class ExpiryOnTrafficTests(BaseStoreTestCase):
    def setUp(self):
        super().setUp()
        headers = self.auth_headers('cust1@example.com')
        self.client.post('/api/v1/cart/items', json.dumps({'variant_id': self.variant.id, 'quantity': 2}),
                         content_type='application/json', **headers)
        resp = self.client.post('/api/v1/checkout/place-order', json.dumps({
            'customer_name': 'Su Su', 'customer_phone': '09444333222', 'payment_method': 'KBZPAY',
            'shipping_address': {'recipient_name': 'Su Su', 'phone': '09444333222', 'township': 'Sanchaung',
                                 'city': 'Yangon', 'address_line1': '10 Main St'},
        }), content_type='application/json', **headers)
        self.order = Order.objects.get(order_number=resp.json()['data']['order']['order_number'])
        middleware.reset_schedule()

    def let_payment_window_pass(self):
        Order.objects.filter(pk=self.order.pk).update(reservation_expires_at=timezone.now() - timedelta(minutes=1))

    def visit(self):
        resp = self.client.get('/api/v1/products')
        self.assertEqual(resp.status_code, 200)
        self.order.refresh_from_db()

    def test_a_visit_cancels_the_overdue_order_and_frees_stock(self):
        self.let_payment_window_pass()
        self.visit()
        self.assertEqual(self.order.order_status, Order.STATUS_CANCELLED)
        self.inventory.refresh_from_db()
        self.assertEqual((self.inventory.available_qty, self.inventory.reserved_qty), (5, 0))

    def test_order_inside_its_window_is_left_alone(self):
        self.visit()
        self.assertEqual(self.order.order_status, Order.STATUS_PENDING_PAYMENT)

    def test_checks_at_most_once_a_minute(self):
        self.visit()
        self.let_payment_window_pass()
        self.visit()
        self.assertEqual(self.order.order_status, Order.STATUS_PENDING_PAYMENT)
        with mock.patch('orders.middleware.time.monotonic', return_value=middleware.time.monotonic() + 61):
            self.visit()
        self.assertEqual(self.order.order_status, Order.STATUS_CANCELLED)

    def test_failed_check_is_logged_and_the_page_still_loads(self):
        with mock.patch('orders.middleware.expire_pending_reservations', side_effect=RuntimeError('boom')), \
                self.assertLogs('orders.middleware', level='ERROR'):
            self.visit()
