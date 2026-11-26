# 555 Indian Fashion Store — Production E-Commerce Platform (Myanmar)

A modular, production-grade Django 6.0.5 e-commerce backend and integrated storefront for **555 Indian Fashion Store** (Yangon, Myanmar), tailored for **manual KBZPay payment verification**, **Viber shop-manager order notifications**, and **Ninja Van Myanmar delivery** (manual booking & API-ready abstraction).

---

## Key Features

- **Catalog, Variants & Concurrency-Safe Inventory:** Multi-variant products (size, color, per-variant SKU, price override, image gallery) with `available`, `reserved`, and `sold` stock buckets protected by DB `CheckConstraint`s and `select_for_update()` transactions.
- **Shopping Cart, Wishlist & Reviews:** Server-persisted customer & guest carts with automatic guest-to-customer merge on login, wishlist, and backend-verified purchase reviews.
- **Checkout & Manual KBZPay Workflow:** Server-side price, coupon, shipping, and tax computation; idempotent order creation; configurable KBZPay QR & instructions; validated payment screenshot upload (Pillow verification); manual manager payment verification & rejection (screenshots never auto-verify payment).
- **Viber Manager Notifications:** Non-blocking new-order alerts to the shop manager with idempotency, retry queue (`manage.py retry_notifications`), failure logging, and HMAC-validated webhook receiver.
- **Ninja Van Myanmar Shipping:** Manual tracking ID & parcel booking workflow out of the box plus `NinjaVanProvider` API integration and HMAC-SHA256 webhook processing with duplicate event protection.
- **Returns, Exchanges & Bounded Refunds:** Configurable return window, item eligibility, exchange variant validation, restock handling, and refunds strictly capped by remaining refundable amount.
- **RBAC & Security:** Role-based permissions (`customer`, `super_admin`, `store_admin`, `order_manager`, `inventory_manager`, `support_staff`), PBKDF2 password hashing, SHA-256 hashed Bearer tokens with refresh rotation & family revocation, rate limiting, brute-force lockout, and immutable `AuditLog`.
- **Storefront & Mobile Manager Dashboard:** Preserves the Royal Maroon & Champagne Gold storefront while adding Account (`/account/`), Order Tracking (`/orders/track/`), and a smartphone-friendly Manager Operations Dashboard (`/manager/`).

---

## Local Setup & Development

1. **Activate virtual environment & install dependencies:**
   ```powershell
   .\venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
2. **Configure environment variables:**
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` to set `DJANGO_SECRET_KEY` and any optional credentials (never commit `.env`).
3. **Run database migrations & seed store configuration:**
   ```powershell
   python manage.py migrate
   python manage.py seed_store
   ```
4. **Create a superuser / manager account:**
   ```powershell
   python manage.py createsuperuser
   ```
5. **Run the development server:**
   ```powershell
   python manage.py runserver
   ```
   - Storefront: `http://127.0.0.1:8000/`
   - Customer Account: `http://127.0.0.1:8000/account/`
   - Order Tracking: `http://127.0.0.1:8000/orders/track/`
   - Mobile Manager Dashboard: `http://127.0.0.1:8000/manager/`
   - Django Admin: `http://127.0.0.1:8000/admin/`

---

## Scheduled Jobs & Testing

- **Expire timed-out unpaid stock reservations:** `python manage.py expire_reservations`
- **Retry failed Viber manager notifications:** `python manage.py retry_notifications`
- **Run full automated test suite:** `python manage.py test -v 2`

---

## Documentation Index

- [Audit Report](docs/AUDIT_REPORT.md)
- [System Architecture](docs/ARCHITECTURE.md)
- [Database Schema](docs/DATABASE_SCHEMA.md)
- [API Reference](docs/API_REFERENCE.md)
- [Operations, Integrations & Deployment Guide](docs/OPERATIONS_AND_DEPLOYMENT.md)
