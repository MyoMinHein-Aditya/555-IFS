"""Supabase storage backend + deployment settings (no network: urlopen is mocked)."""

import io
import json
from unittest import mock

from django.core.exceptions import SuspiciousFileOperation
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, override_settings

from core.supabase_storage import SupabaseStorage

SUPA = {
    'SUPABASE_URL': 'https://abc.supabase.co',
    'SUPABASE_SERVICE_ROLE_KEY': 'secret-key',
}


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


@override_settings(**SUPA)
class SupabaseStorageTests(SimpleTestCase):
    def test_public_url_for_product_images(self):
        url = SupabaseStorage().url('products/prd_1_ab.png')
        self.assertEqual(url, 'https://abc.supabase.co/storage/v1/object/public/public-media/products/prd_1_ab.png')

    def test_payment_proofs_use_private_bucket_and_signed_url(self):
        sent = {}

        def fake_urlopen(req, timeout=None):
            sent['url'], sent['auth'], sent['body'] = req.full_url, req.get_header('Authorization'), req.data
            return FakeResponse(json.dumps({'signedURL': '/object/sign/private-media/payment_proofs/x.png?token=T'}).encode())

        with mock.patch('urllib.request.urlopen', fake_urlopen):
            url = SupabaseStorage().url('payment_proofs/x.png')
        self.assertIn('/object/sign/private-media/payment_proofs/x.png', sent['url'])
        self.assertEqual(sent['auth'], 'Bearer secret-key')
        self.assertEqual(url, 'https://abc.supabase.co/storage/v1/object/sign/private-media/payment_proofs/x.png?token=T')

    def test_save_uploads_to_the_right_bucket(self):
        calls = []

        def fake_urlopen(req, timeout=None):
            calls.append((req.get_method(), req.full_url, req.data, req.get_header('Content-type')))
            return FakeResponse(b'{}')

        with mock.patch('urllib.request.urlopen', fake_urlopen):
            name = SupabaseStorage().save('returns/evidence.png', ContentFile(b'PNGDATA'))
        self.assertEqual(name, 'returns/evidence.png')
        method, url, body, ctype = calls[0]
        self.assertEqual(method, 'POST')
        self.assertTrue(url.endswith('/storage/v1/object/private-media/returns/evidence.png'))
        self.assertEqual((body, ctype), (b'PNGDATA', 'image/png'))

    def test_path_traversal_rejected(self):
        with self.assertRaises(SuspiciousFileOperation):
            SupabaseStorage().url('products/../../secret')

    def test_missing_credentials_fail_loudly(self):
        from django.core.exceptions import ImproperlyConfigured
        with override_settings(SUPABASE_SERVICE_ROLE_KEY=''):
            with self.assertRaises(ImproperlyConfigured):
                SupabaseStorage()
