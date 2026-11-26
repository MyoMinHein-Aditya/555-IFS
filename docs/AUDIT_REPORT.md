# 555 Indian Fashion Store — Phase 1 Backend & Architecture Audit Report

**Audit Date:** 2026-11-27  
**Project Root:** `d:\Workspace\Projects\555_fashion_store`  
**Target Market:** Yangon / Myanmar (Primary currency: MMK; Primary payment: Manual KBZPay + COD; Primary courier: Ninja Van Myanmar)

---

## 1. Current Architecture

- **Framework & Runtime:** Django `6.0.5` on Python `3.14.6` (`venv/`).
- **Installed Python Packages:** `Django==6.0.5`, `pillow==12.2.0`, `asgiref==3.11.1`, `sqlparse==0.5.5`, `tzdata==2026.2`.
- **Project Layout:**
  - `store_backend/` — Django project configuration (`settings.py`, `urls.py`, `wsgi.py`, `asgi.py`).
  - `shop/` — Single Django app containing `models.py`, `views.py`, `urls.py`, `admin.py`, `migrations/0001_initial.py`, `tests.py` (empty), `templates/shop/product_list.html`, and `static/shop/` (`css/style.css`, `js/cart.js`).
  - `add_sample_products.py` — Standalone seeding script that populates 4 categories and 11 products (totaling 5 categories and 14 products currently in `db.sqlite3`).
  - `media/products/` — Local product images served when `DEBUG = True`.
- **Frontend Architecture:**
  - Server-rendered single template (`shop/templates/shop/product_list.html`) styled with a bespoke Royal Maroon (`#7A0C22`), Champagne Gold (`#C5A059`), and Warm Cream (`#FAF7F2`) palette (`Playfair Display` + `Montserrat`).
  - Client-side JavaScript (`shop/static/shop/js/cart.js`) providing a slide-out cart drawer persisted in `localStorage` (`555_shop_cart`), a product quick-view modal, and a bilingual English / Burmese (`EN | မြန်မာ`) switcher persisted in `localStorage` (`555_language`).
- **Source Control:** Not yet initialized as a Git repository (no `.git` directory prior to this audit).

---

## 2. Existing Backend Functionality

- **Storefront View (`shop/views.py` -> `product_list`):**
  - Renders `shop/product_list.html` for `/` and `/<slug:category_slug>/`.
  - Supports basic `q` search (`Q(name__icontains=query) | Q(description__icontains=query)`).
  - Supports sorting via `?sort=newest | price_low | price_high`.
- **Django Admin (`shop/admin.py`):**
  - Basic `CategoryAdmin` (with `prepopulated_fields` for `slug` and inline delete link) and `ProductAdmin` (with `list_editable = ['price', 'stock']`).
- **Authentication:** Default Django admin auth only (`1` user in `db.sqlite3`); zero customer auth or API auth.

---

## 3. Existing Database Structure

Database engine is SQLite (`db.sqlite3`) with two tables in `shop/migrations/0001_initial.py`:

| Model | Fields | Constraints / Notes |
| --- | --- | --- |
| `shop.Category` | `id`, `name` (CharField 100), `slug` (SlugField unique) | No hierarchy, no active/status flag, no ordering |
| `shop.Product` | `id`, `category` (FK -> Category CASCADE), `name` (CharField 200), `description` (TextField), `price` (DecimalField 10,2), `stock` (IntegerField), `image` (ImageField), `created_at` (DateTimeField) | No `slug`, no `sku`, no `status` (Draft/Active/Archived), no variants (size/color), no MRP/discount, no HSN/tax metadata, no multiple images |

**Observed Existing Records in `db.sqlite3`:**
- 5 Categories (`mhendi`, `Kurti`, `puja-essentials`, `sarees-traditional-wear`, `traditional-jewelry`).
- 14 Products (prices from `4,500.00` to `96,705.00` MMK; stock from `2` to `20`).
- 1 User (admin).

---

## 4. Missing Backend Functionality

Nearly all e-commerce backend capabilities are missing:

1. **API Layer (`/api/v1/...`):** No REST/JSON APIs exist.
2. **Product Variants & Multi-Image Gallery:** Products lack sizes, colors, per-variant SKUs, per-variant stock, MRP/discount, tags, fabric/occasion, status, SEO fields, and multi-image galleries.
3. **Inventory Management & Stock Reservation:** No available/reserved/sold split, no concurrency-safe (`select_for_update`) stock updates, no reservation expiry job, and no `InventoryMovement` audit trail.
4. **Customer Accounts, Auth & RBAC:** No customer registration/login/logout, email/phone verification, password reset, token/session revocation, saved addresses, or role-based permissions (`Customer`, `Super Admin`, `Store Admin`, `Order Manager`, `Inventory Manager`, `Support Staff`).
5. **Server-Side Cart & Wishlist:** Cart exists only in browser `localStorage`; no server cart, no guest-to-customer merge, no stock/price revalidation, and no wishlist.
6. **Checkout & Order Management:** Clicking "Checkout via Viber" clears `localStorage`, copies text to clipboard, and redirects to `viber://chat?number=%2B9595108541`. **No order is ever saved in the database.**
7. **KBZPay Manual Payment Workflow:** No store KBZPay QR/instructions config, no payment submission/reference/proof upload, no manual manager verification/rejection, no payment states (`UNPAID`, `PAYMENT_SUBMITTED`, `VERIFYING`, `PAID`, `REJECTED`, `CANCELLED`, `REFUND_PENDING`, `PARTIALLY_REFUNDED`, `REFUNDED`).
8. **Viber Manager Notifications:** No automated Viber Bot/webhook notification service, retry queue, or `NotificationLog`.
9. **Ninja Van Myanmar Delivery:** No shipment records, manual booking/AWB/tracking entry, Ninja Van API provider abstraction, tracking event timeline, or webhook verification.
10. **Returns, Exchanges & Refunds:** No return window/eligibility validation, exchange requests, or bounded refund workflow.
11. **Coupons, Promotions, Reviews & GST/Invoices:** No coupon validation, verified-purchase reviews, or configurable tax/invoice generation.
12. **Manager Mobile Dashboard, Analytics & Audit Logs:** No mobile-friendly manager order/payment/shipment console, no real sales analytics, and no immutable `AuditLog`.
13. **Automated Tests:** `shop/tests.py` has 0 tests.

---

## 5. Security Vulnerabilities & Risks

1. **Hardcoded `SECRET_KEY` & `DEBUG = True` (`store_backend/settings.py:23,26`):** `SECRET_KEY` is hardcoded in source and `DEBUG = True` with `ALLOWED_HOSTS = []`.
2. **Plaintext Credentials File (`555 Credentials.txt`):** Present in project root; must be excluded from Git immediately and never committed.
3. **Client-Side Price & Cart Trust (`shop/static/shop/js/cart.js:283-451`):** Prices, delivery thresholds (`100,000 MMK`), delivery fee (`2,000 MMK`), and product names are passed in DOM `onclick` attributes and stored in `localStorage`. Any user can tamper with prices/totals before checkout.
4. **No Inventory Concurrency Protection or Order Persistence:** Because no order is created in DB, stock is never reserved or decremented, risking overselling and unrecorded sales.
5. **Template XSS / Injection Risk in Inline `onclick`:** `product_list.html:114,137,155,160` interpolates `{{ product.name|escapejs }}` inside single-quoted JS string literals in HTML attributes; safe data attributes or API payloads are much safer.
6. **Missing Security Headers, Rate Limiting & Upload Validation:** No brute-force/rate limiting on auth or checkout endpoints, no file upload validation (magic bytes/MIME/size) for payment proofs or QR images, and no RBAC checks.

---

## 6. Broken / Incomplete Integrations

1. **Viber Checkout (`cart.js:409-451`):** Client-only `viber://chat` deep link with clipboard copy. Silently drops the cart even if the user never sends the message, does not create a backend order, and does not notify the manager server-side.
2. **Delivery Messaging vs. Business Policy (`product_list.html:280`):** Footer mentions "Royal Express", whereas the business requirement specifies **Ninja Van Myanmar** as the primary courier.
3. **Footer Links (`product_list.html:257,288,289`):** Facebook link, Privacy Policy, and Terms of Service point to `#` (nonfunctional).
4. **WhatsApp Link (`product_list.html:255`):** Static `wa.me/9595108541` link only.
5. **Zero External Credentials Present:** No Viber Bot Token, Ninja Van API Client ID/Secret, or SMTP credentials exist in environment variables yet. Clean provider abstractions + env configuration + test/manual modes must be implemented and documented honestly.

---

## 7. Frontend Features Currently Using Hardcoded / Client-Only Data

1. **Shopping Cart (`cart.js:17`):** Entirely `localStorage` (`555_shop_cart`); no backend sync, no stock revalidation, no variant support.
2. **Delivery Fee & Free-Shipping Threshold (`cart.js:373-374`):** Hardcoded `DELIVERY_FREE_THRESHOLD = 100000` and `STANDARD_DELIVERY_FEE = 2000` in JS instead of backend `StoreSettings` / shipping service.
3. **Viber Phone Number (`cart.js:445`, `product_list.html:255-256`):** Hardcoded `+9595108541` in frontend HTML/JS.
4. **Product Cards Badge (`product_list.html:123`):** Hardcodes `"Popular"` for every item with `stock > 3` instead of real featured/bestseller/new-arrival flags.
5. **No Variant Selectors, Checkout Form, Customer Account, Order Tracking, Payment Proof Upload, or Manager Dashboard UI.**

---

## 8. Implementation Plan

We will extend the existing Django 6.0.5 project using a clean modular service-repository-API architecture without breaking the existing visual design system (`#7A0C22` / `#C5A059` / `#FAF7F2`):

- **Modular Django Apps / Packages:**
  - `accounts` — Custom/profiled Users, RBAC Roles & Permissions, Auth tokens/sessions, Refresh rotation & revocation, Rate limiting, Customer Addresses.
  - `catalog` (extending/migrating `shop` cleanly without losing existing 5 categories & 14 products) — Rich Products, Categories, Subcategories, Variants (size/color/SKU/price/stock), Multi-Images, Search & Faceted Filtering.
  - `inventory` — Variant Stock (`available`, `reserved`, `sold`), `InventoryMovement` history, Concurrency-safe reservations (`transaction.atomic` + `select_for_update`), Expiration release command.
  - `orders` — Server Cart + Guest Merge, Wishlist, Coupons, Checkout, Orders with immutable item/tax/price snapshots, Controlled Order Status Transitions & History.
  - `payments` — Store KBZPay QR & instructions config, Manual Payment Submission + validated screenshot upload, Manager Verification/Rejection, Partial/Full Refund tracking, Payment Audit History.
  - `shipping` — Ninja Van Myanmar provider abstraction (Manual mode + API-ready mode), Pincode/Township serviceability & shipping rules, Shipment records, Tracking events, Signed Webhook handler.
  - `returns` — Configurable Return Window & Policies, Return Requests, Size/Color/Variant Exchanges, Bounded Refunds.
  - `notifications` — Viber Manager Notification service (with retry, idempotency, failure logging, fallback), Customer Notification service (Email / in-app / configurable channels), `NotificationLog`.
  - `analytics` & `audit` — Real DB-backed financial & operational analytics (excluding cancelled orders from revenue), Immutable `AuditLog`, Tax/GST & Invoice generation.
  - `api` (`/api/v1/...`) — Clean versioned JSON APIs with centralized validation, pagination, RBAC decorators, and error handling.
  - **Frontend Integration & Manager Dashboard:** Connect existing `product_list.html` + `cart.js` to `/api/v1/` (preserving design, adding variant selection, checkout modal/page, KBZPay QR + proof upload, customer order tracking, account/wishlist, and a mobile-friendly Manager Dashboard at `/manager/`).

---

## 9. Priority of Implementation

1. **Phase 1:** Audit existing project & initialize Git repository (this document).
2. **Phase 2:** Modular architecture & relational database schema design (`docs/ARCHITECTURE.md`, `docs/DATABASE_SCHEMA.md`).
3. **Phase 3:** Foundation — env-driven settings, security headers, rate limiter, custom logging, auth, RBAC roles/permissions, `StoreSettings`, `TaxConfiguration`, `AuditLog`.
4. **Phase 4:** Catalog & Inventory — extended Category/Product, Variants, ProductImages, Inventory & Movements, Search & Filters (preserving & migrating existing 5 categories & 14 products).
5. **Phase 5:** Customer Shopping — Accounts, Addresses, Server Cart + Guest Merge, Wishlist, Verified Reviews.
6. **Phase 6:** Checkout, Stock Reservation & Manual KBZPay Payments.
7. **Phase 7:** Order Lifecycle, Ninja Van Myanmar Shipping (Manual + API-ready + Webhooks), Returns, Exchanges & Refunds, GST Invoices.
8. **Phase 8:** Viber Manager Notifications, Customer Notifications & Real Analytics.
9. **Phase 9:** Frontend Storefront Integration & Mobile-Friendly Manager Dashboard.
10. **Phase 10:** Comprehensive Automated Test Suite, Security Audit & Production Deployment Documentation.
