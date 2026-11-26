# 555 Indian Fashion Store — System Architecture

## 1. Architectural Overview

555 Indian Fashion Store is built on **Django 6.0.5 (Python 3.14)** using a **modular monolith** architecture with strict separation between:

1. **HTTP / API Controllers (`api/views/*.py`, `shop/views.py`)**: Parse and validate requests, enforce authentication & RBAC permissions, invoke domain services, and format consistent JSON/HTML responses.
2. **Service Layer (`<app>/services.py`)**: Encapsulates all business rules, state machine transitions, concurrency-safe DB transactions (`transaction.atomic`, `select_for_update`), stock reservations, financial calculations, and audit logging.
3. **Domain Models & Constraints (`<app>/models.py`)**: Normalized relational schema with foreign keys, unique constraints, database `CheckConstraint`s, and indexes.
4. **Provider Integrations (`notifications/providers/`, `shipping/providers/`)**: Pluggable provider interfaces for **Viber Bot API** and **Ninja Van Myanmar** (supporting Manual Mode immediately and API Mode when production credentials are supplied).
5. **Presentation Layer (`shop/templates/`, `shop/static/`)**: Server-rendered Django templates + vanilla JS/CSS preserving the store's Royal Maroon & Champagne Gold aesthetic, enhanced with mobile-friendly Manager Dashboard views (`/manager/`) and Customer Account / Checkout / Order Tracking flows.

---

## 2. Django Apps & Responsibilities

| App | Responsibility |
| --- | --- |
| `core` | Env config, `StoreSettings`, `TaxConfiguration`, `AuditLog`, RBAC helpers, rate limiting, upload validation, standardized API JSON responses & exceptions |
| `accounts` | Users, `CustomerProfile`, `Role`, `Permission`, `RolePermission`, `UserRole`, `AuthToken` (hashed + rotation/revocation), `VerificationToken`, `Address` |
| `shop` | `Category` (hierarchical), `Product`, `ProductVariant`, `ProductImage`, `Inventory`, `InventoryMovement`, `Wishlist`, `WishlistItem`, `Review`, storefront & manager templates |
| `orders` | `Cart`, `CartItem`, `Coupon`, `CouponUsage`, `Order`, `OrderItem` (immutable historical snapshots), `OrderStatusHistory`, `StockReservation` |
| `payments` | Manual KBZPay & COD `Payment`, `PaymentEvent`, validated payment proof upload, manager verification/rejection workflows |
| `shipping` | `DeliveryZone` (Myanmar townships/cities), `Shipment` (`MANUAL` / `API`), `ShipmentTrackingEvent`, Ninja Van Myanmar provider & signed webhook handler |
| `returns` | `ReturnRequest`, `ReturnItem`, Exchanges, `Refund` (bounded by refundable amount), policy enforcement |
| `notifications` | `NotificationLog`, `ViberWebhookEvent`, `CustomerNotification`, Viber Manager Notification service with retry queue & failure isolation |
| `analytics` | Real DB-backed sales, revenue (excluding cancelled), AOV, payment split, stock alerts, product/category/coupon performance |
| `api` | Versioned `/api/v1/` router connecting all modules |

---

## 3. Core Business Workflows

### 3.1 Order, Stock Reservation & Manual KBZPay Payment Flow
1. Customer adds product variants to Cart (server-persisted or guest session cart, merged on login).
2. Customer submits Checkout (`/api/v1/checkout/place-order`) with delivery address, payment method (`KBZPAY` or `COD`), optional coupon, and `Idempotency-Key`.
3. Backend validates cart, variant availability, COD rules, coupon eligibility, shipping fee, and tax inside `transaction.atomic()`.
4. Backend creates `Order` (`PENDING_PAYMENT` for KBZPay, or `CONFIRMED` / `PENDING_PAYMENT` per COD rules), immutable `OrderItem` snapshots, `StockReservation` (`ACTIVE` with configurable expiry), and `Payment` (`UNPAID`).
5. Backend enqueues & attempts **Viber Manager Notification** (non-blocking: if Viber fails/unavailable, the order still succeeds and failure is logged in `NotificationLog` + surfaced to admins).
6. Customer views store KBZPay QR + instructions and submits payment reference & optional screenshot (`/api/v1/payments/<order_number>/submit`) -> `Payment` moves to `PAYMENT_SUBMITTED`, `Order` moves to `PAYMENT_VERIFICATION`. Screenshot upload **never** marks an order `PAID`.
7. Authorized Manager opens `/manager/` (mobile-friendly) or `/api/v1/admin/payments/<id>/verify`, checks actual money receipt, enters verified amount & transaction ref -> `Payment` moves to `PAID`, `Order` moves to `CONFIRMED`, `StockReservation` commits to `sold_qty`, `AuditLog` & customer notification are recorded.

### 3.2 Ninja Van Myanmar Delivery Flow
1. Once an order is `CONFIRMED`, manager marks `PROCESSING` -> `PACKED`.
2. Manager opens shipment panel:
   - **Manual Mode (Default):** Manager books parcel in Ninja Van Myanmar, enters Ninja Van Tracking ID, booking date, parcel weight, delivery cost -> `Shipment` created with `booking_mode='MANUAL'`.
   - **API Mode (When credentials configured):** Calls Ninja Van Myanmar API via `NinjaVanApiProvider` -> `Shipment` created with `booking_mode='API'`.
3. Tracking events update `Shipment` and valid `Order` transitions (`SHIPPED` -> `OUT_FOR_DELIVERY` -> `DELIVERED` / `DELIVERY_FAILED`), notifying the customer.

---

## 4. Security & Reliability Design

- **Zero Trust on Frontend Inputs:** Prices, discounts, delivery fees, taxes, and totals are always recomputed server-side from database records.
- **Concurrency-Safe Inventory:** `Inventory` rows are locked via `select_for_update()` inside `transaction.atomic()`, guarded by database `CheckConstraint`s (`available_qty >= 0`, `reserved_qty >= 0`, `sold_qty >= 0`).
- **RBAC Enforcement:** Every private/admin API enforces backend role/permission checks (`customer`, `super_admin`, `store_admin`, `order_manager`, `inventory_manager`, `support_staff`).
- **Token & Session Security:** Passwords use Django's PBKDF2/Argon2 hashers; API bearer tokens are cryptographically random, stored as SHA-256 hashes, support refresh rotation and revocation; auth endpoints are rate-limited and brute-force protected.
- **Upload Security:** Payment proof screenshots and store QR images are validated via Pillow (`Image.verify()`), restricted by size and extension/MIME (`png`, `jpg`, `jpeg`, `webp`), and served behind authorized endpoints for sensitive proofs.
- **Auditability:** All state-changing manager actions, payment verifications/rejections, refunds, inventory adjustments, and order status transitions write immutable `AuditLog` records.
