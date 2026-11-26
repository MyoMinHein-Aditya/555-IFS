# 555 Indian Fashion Store — API Reference (`/api/v1`)

All JSON responses follow a consistent envelope:
- Success: `{"success": true, "message": "...", "data": {...}, "meta": {...}}`
- Error: `{"success": false, "error": {"code": "...", "message": "..."}}`

## 1. Health & Public Settings
- `GET /api/v1/health` — Database connectivity check.
- `GET /api/v1/settings` — Public store details, shipping threshold, COD policy, and KBZPay QR/instructions.

## 2. Authentication, Users & Addresses
- `POST /api/v1/auth/register` — Register customer (merges guest cart if `X-Cart-Session` present).
- `POST /api/v1/auth/login` — Login with brute-force lockout protection, returning Bearer access + refresh tokens.
- `POST /api/v1/auth/logout` — Revoke token (`{"revoke_all": true}` optional) and clear session.
- `POST /api/v1/auth/refresh` — Refresh token rotation (reuse revokes entire token family).
- `POST /api/v1/auth/password-reset` & `/confirm` — Non-enumerating password reset flow.
- `POST /api/v1/auth/verify-email`, `/verify-phone/request`, `/verify-phone/confirm`
- `GET /api/v1/auth/me`
- `GET/PATCH /api/v1/users/profile`, `POST /api/v1/users/delete`
- `GET/POST /api/v1/addresses`, `PATCH/DELETE /api/v1/addresses/<id>`

## 3. Catalog, Search, Wishlist & Reviews
- `GET /api/v1/categories`
- `GET /api/v1/products` — Supports `q`, `category`, `subcategory`, `size`, `color`, `fabric`, `occasion`, `gender`, `min_price`, `max_price`, `min_rating`, `in_stock`, `featured`, `best_seller`, `new_arrival`, `on_sale`, `sort`, `page`, `per_page`.
- `GET /api/v1/products/<slug_or_id>`
- `GET /api/v1/search` & `GET /api/v1/search/autocomplete?q=...`
- `GET /api/v1/wishlist`, `POST /api/v1/wishlist/items`, `DELETE /api/v1/wishlist/items/<product_id>`, `POST /api/v1/wishlist/items/<product_id>/move-to-cart`
- `GET/POST /api/v1/products/<product_id>/reviews`, `POST /api/v1/reviews/<review_id>/report`

## 4. Cart, Checkout, Orders, Payments & Returns
- `GET /api/v1/cart`, `POST /api/v1/cart/items`, `PATCH/DELETE /api/v1/cart/items/<item_id>`, `POST/DELETE /api/v1/cart/coupon`, `POST /api/v1/cart/merge`
- `POST /api/v1/coupons/validate`
- `GET /api/v1/shipping/zones`, `POST /api/v1/shipping/quote`
- `POST /api/v1/checkout/place-order` (supports `Idempotency-Key` header)
- `GET /api/v1/orders`, `GET /api/v1/orders/<order_number>` (supports guest `?phone=`), `POST /api/v1/orders/<order_number>/cancel`, `GET /api/v1/orders/<order_number>/invoice`
- `POST /api/v1/payments/<order_number>/submit` — Multipart or JSON KBZPay reference + optional screenshot upload.
- `GET/POST /api/v1/returns`, `POST /api/v1/exchanges`
- `GET /api/v1/notifications`, `POST /api/v1/notifications/<id>/read`

## 5. Signed Webhooks
- `POST /api/v1/webhooks/viber` — Validated via `X-Viber-Content-Signature` HMAC-SHA256.
- `POST /api/v1/webhooks/ninjavan` — Validated via `X-NinjaVan-Hmac-SHA256` HMAC-SHA256.

## 6. RBAC-Protected Admin & Manager APIs
- Products & Categories: `/api/v1/admin/products*`, `/api/v1/admin/categories*` (`catalog.view`, `catalog.manage`)
- Inventory: `/api/v1/admin/inventory*` (`inventory.view`, `inventory.adjust`)
- Orders: `/api/v1/admin/orders*` (`orders.view`, `orders.manage`, `orders.cancel`)
- Payments: `/api/v1/admin/payments`, `.../verify`, `.../reject`, `.../proof` (`payments.view`, `payments.verify`)
- Shipping: `/api/v1/admin/shipping/orders/<order_number>/shipments`, `.../tracking` (`shipping.manage`)
- Returns & Refunds: `/api/v1/admin/returns*`, `/api/v1/admin/refunds*` (`returns.view`, `returns.manage`, `payments.refund`)
- Coupons, Reviews, Customers, Roles, Notifications, Audit Logs, Settings, Analytics: `/api/v1/admin/coupons`, `/api/v1/admin/reviews*`, `/api/v1/admin/customers*`, `/api/v1/admin/roles*`, `/api/v1/admin/notifications*`, `/api/v1/admin/audit-logs`, `/api/v1/admin/settings`, `/api/v1/analytics/summary`.
