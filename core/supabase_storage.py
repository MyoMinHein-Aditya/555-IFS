"""Django file storage backed by Supabase Storage (REST API).

Vercel's filesystem is read-only, so uploaded files (product photos, KBZPay QR,
payment screenshots, return evidence) are kept in Supabase Storage instead.

* Product / category / store-QR images go to a **public** bucket and are served
  straight from Supabase's CDN URL.
* Payment proofs and return evidence go to a **private** bucket; ``url()`` hands
  out short-lived signed links so customers' receipts are never publicly guessable.

Only the standard library is used (no extra dependency to install on Vercel).
"""

from __future__ import annotations

import json
import mimetypes
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, SuspiciousFileOperation
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.utils.deconstruct import deconstructible

REQUEST_TIMEOUT = 15


@deconstructible
class SupabaseStorage(Storage):
    def __init__(self):
        self.base_url = (getattr(settings, 'SUPABASE_URL', '') or '').rstrip('/')
        self.service_key = getattr(settings, 'SUPABASE_SERVICE_ROLE_KEY', '') or ''
        self.public_bucket = getattr(settings, 'SUPABASE_PUBLIC_BUCKET', 'public-media')
        self.private_bucket = getattr(settings, 'SUPABASE_PRIVATE_BUCKET', 'private-media')
        self.private_prefixes = tuple(getattr(settings, 'SUPABASE_PRIVATE_PREFIXES', ('payment_proofs/', 'returns/')))
        self.signed_url_seconds = int(getattr(settings, 'SUPABASE_SIGNED_URL_SECONDS', 3600))
        if not self.base_url or not self.service_key:
            raise ImproperlyConfigured('SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required for SupabaseStorage.')

    # --- helpers ---------------------------------------------------------------
    def _bucket(self, name: str) -> str:
        return self.private_bucket if name.startswith(self.private_prefixes) else self.public_bucket

    @staticmethod
    def _clean(name: str) -> str:
        name = name.replace('\\', '/').lstrip('/')
        if '..' in name.split('/'):
            raise SuspiciousFileOperation(f'Unsafe storage path: {name!r}')
        return name

    def _object_url(self, bucket: str, name: str, kind: str = '') -> str:
        prefix = f'{self.base_url}/storage/v1/object/'
        if kind:
            prefix += f'{kind}/'
        return f'{prefix}{bucket}/{urllib.parse.quote(name)}'

    def _call(self, method: str, url: str, body: bytes | None = None, headers: dict | None = None):
        req = urllib.request.Request(url, data=body, method=method)
        req.add_header('Authorization', f'Bearer {self.service_key}')
        req.add_header('apikey', self.service_key)
        for key, value in (headers or {}).items():
            req.add_header(key, value)
        return urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT)  # noqa: S310 - URL is built from settings

    # --- Storage API -----------------------------------------------------------
    def _save(self, name, content):
        name = self._clean(name)
        content.seek(0)
        data = content.read()
        content_type = mimetypes.guess_type(name)[0] or 'application/octet-stream'
        try:
            self._call(
                'POST', self._object_url(self._bucket(name), name), data,
                {'Content-Type': content_type, 'x-upsert': 'false', 'Cache-Control': 'max-age=31536000'},
            ).close()
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode('utf-8', 'replace')[:300]
            raise OSError(f'Supabase upload failed ({exc.code}): {detail}') from exc
        return name

    def _open(self, name, mode='rb'):
        name = self._clean(name)
        with self._call('GET', self._object_url(self._bucket(name), name, 'authenticated')) as resp:
            return ContentFile(resp.read(), name=name)

    def exists(self, name):
        # Upload names already carry a random suffix (see core.uploads); a clash surfaces as a 409 on save.
        return False

    def delete(self, name):
        name = self._clean(name)
        try:
            self._call('DELETE', self._object_url(self._bucket(name), name)).close()
        except urllib.error.HTTPError as exc:
            if exc.code not in (400, 404):
                raise

    def size(self, name):
        return len(self._open(name).read())

    def url(self, name):
        name = self._clean(name)
        bucket = self._bucket(name)
        if bucket == self.public_bucket:
            return self._object_url(bucket, name, 'public')
        payload = json.dumps({'expiresIn': self.signed_url_seconds}).encode()
        with self._call('POST', self._object_url(bucket, name, 'sign'), payload,
                        {'Content-Type': 'application/json'}) as resp:
            signed = json.loads(resp.read().decode())['signedURL']
        return f'{self.base_url}/storage/v1{signed}'
