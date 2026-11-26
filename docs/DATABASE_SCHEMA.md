# 555 Indian Fashion Store — Relational Database Schema

## Entity Overview & Relationships

### 1. Core & Configuration (`core`)
- **`StoreSettings`**: Singleton configuration (`store_name`, `store_phone`, `store_viber_number`, `store_address`, `currency_code='MMK'`, `free_shipping_threshold`, `default_shipping_fee`, `cod_enabled`, `cod_min_order_amount`, `cod_max_order_amount`, `reservation_expiry_minutes`, `return_window_days`, `kbzpay_account_name`, `kbzpay_account_number`, `kbzpay_qr_image`, `kbzpay_instructions`, `kbzpay_payment_expiry_minutes`, `ninjavan_mode`, `tax_enabled`, `tax_inclusive_pricing`, `invoice_prefix`, `business_registration_no`).
- **`TaxConfiguration`**: `name`, `code`, `hsn_code`, `rate_percent`, `is_default`, `is_active`.
- **`AuditLog`**: `actor` (FK User SET_NULL), `actor_email`, `action`, `entity_type`, `entity_id`, `previous_state` (JSON), `new_state` (JSON), `ip_address`, `user_agent`, `notes`, `created_at` (indexed).

### 2. Accounts & RBAC (`accounts`)
- **`Role`**: `slug` (unique), `name`, `description`, `is_system`.
- **`Permission`**: `code` (unique), `name`, `module`.
- **`RolePermission`**: `role` (FK), `permission` (FK), unique `(role, permission)`.
- **`UserRole`**: `user` (FK User), `role` (FK Role), `assigned_by` (FK User), unique `(user, role)`.
- **`CustomerProfile`**: `user` (OneToOne User), `phone` (indexed), `phone_verified`, `email_verified`, `preferred_language`, `support_notes`, `is_blocked`, `failed_login_attempts`, `locked_until`, `deleted_at`.
- **`AuthToken`**: `user` (FK), `token_hash` (unique), `refresh_token_hash` (unique), `token_family`, `expires_at`, `refresh_expires_at`, `revoked_at`, `ip_address`, `device_info`.
- **`VerificationToken`**: `user` (FK), `purpose` (`EMAIL_VERIFY`/`PHONE_VERIFY`/`PASSWORD_RESET`), `token_hash` (unique), `expires_at`, `used_at`.
- **`Address`**: `user` (FK), `label`, `recipient_name`, `phone`, `address_line1`, `address_line2`, `township`, `city`, `state_region`, `postal_code`, `country`, `is_default`, `is_billing_default`.

### 3. Catalog, Variants & Inventory (`shop`)
- **`Category`**: `name`, `slug` (unique), `parent` (self FK nullable), `description`, `image`, `is_active`, `sort_order`.
- **`Product`**: `category` (FK), `subcategory` (FK nullable), `name`, `slug` (unique), `sku` (unique), `short_description`, `description`, `brand`, `price` (selling price), `mrp`, `discount_percent`, `fabric`, `occasion`, `gender`, `tags` (JSON), `weight_grams`, `dimensions`, `status` (`DRAFT`/`ACTIVE`/`ARCHIVED`), `is_featured`, `is_best_seller`, `is_new_arrival`, `is_returnable`, `tax_config` (FK nullable), `hsn_code`, `seo_title`, `seo_description`, `rating_avg`, `review_count`, `image`, `related_products` (M2M self).
- **`ProductImage`**: `product` (FK), `image`, `alt_text`, `is_main`, `sort_order`.
- **`ProductVariant`**: `product` (FK), `sku` (unique), `size`, `color`, `color_hex`, `price_override`, `barcode`, `image` (FK ProductImage nullable), `is_active`, unique `(product, size, color)`.
- **`Inventory`**: `variant` (OneToOne ProductVariant), `available_qty`, `reserved_qty`, `sold_qty`, `low_stock_threshold`, `updated_at`. Constraints: all qty fields `>= 0`.
- **`InventoryMovement`**: `variant` (FK), `bucket`, `change_qty`, `previous_qty`, `new_qty`, `reason`, `reference_type`, `reference_id`, `actor` (FK nullable), `notes`, `created_at`.
- **`Wishlist`** & **`WishlistItem`**: `user` (OneToOne) -> `variant`/`product`.
- **`Review`**: `product` (FK), `user` (FK), `order` (FK nullable), `rating` (1..5), `title`, `comment`, `is_verified_purchase`, `status` (`PENDING`/`APPROVED`/`REJECTED`), `report_count`, `moderated_by`, `moderated_at`, unique `(product, user)`.

### 4. Cart, Coupons, Orders & Reservations (`orders`)
- **`Cart`**: `user` (FK nullable), `session_key` (indexed), `coupon` (FK nullable).
- **`CartItem`**: `cart` (FK), `variant` (FK), `quantity`, unique `(cart, variant)`.
- **`Coupon`**: `code` (unique), `discount_type` (`PERCENT`/`FIXED`), `value`, `min_order_amount`, `max_discount`, `start_at`, `end_at`, `usage_limit`, `per_customer_limit`, `first_order_only`, `is_stackable`, `is_active`, `applicable_categories` (M2M), `applicable_products` (M2M).
- **`CouponUsage`**: `coupon` (FK), `user` (FK nullable), `customer_phone`, `order` (FK), `discount_amount`, `used_at`.
- **`Order`**: `order_number` (unique), `idempotency_key` (unique nullable), `user` (FK nullable), `customer_name`, `customer_email`, `customer_phone`, `shipping_address_snapshot` (JSON), `billing_address_snapshot` (JSON), `payment_method` (`KBZPAY`/`COD`), `payment_status`, `order_status`, `subtotal`, `discount_total`, `shipping_fee`, `tax_total`, `grand_total`, `coupon_code_snapshot`, `tax_breakdown` (JSON), `customer_notes`, `internal_notes`, `reservation_expires_at`, `stock_deducted`, `invoice_number` (unique nullable), timestamps for lifecycle states.
- **`OrderItem`**: `order` (FK), `product` (FK SET_NULL), `variant` (FK SET_NULL), `product_name_snapshot`, `sku_snapshot`, `variant_snapshot` (JSON), `quantity`, `unit_price`, `mrp_snapshot`, `discount_amount`, `tax_rate`, `tax_amount`, `hsn_code`, `line_total`.
- **`OrderStatusHistory`**: `order` (FK), `from_status`, `to_status`, `changed_by` (FK nullable), `note`, `created_at`.
- **`StockReservation`**: `order` (FK), `variant` (FK), `quantity`, `status` (`ACTIVE`/`COMMITTED`/`RELEASED`/`EXPIRED`), `expires_at`, `released_at`.

### 5. Payments (`payments`)
- **`Payment`**: `order` (FK), `method` (`KBZPAY`/`COD`), `status` (`UNPAID`/`PAYMENT_SUBMITTED`/`VERIFYING`/`PAID`/`REJECTED`/`CANCELLED`/`REFUND_PENDING`/`PARTIALLY_REFUNDED`/`REFUNDED`), `expected_amount`, `submitted_amount`, `verified_amount`, `refunded_amount`, `customer_reference`, `transaction_reference`, `proof_image`, `submitted_at`, `verified_by` (FK nullable), `verified_at`, `rejection_reason`, `notes`.
- **`PaymentEvent`**: `payment` (FK), `event_type`, `previous_status`, `new_status`, `amount`, `actor` (FK nullable), `reference`, `raw_payload` (JSON), `notes`, `created_at`.

### 6. Shipping (`shipping`)
- **`DeliveryZone`**: `township`, `city`, `region`, `postal_code`, `base_fee`, `estimated_days_min`, `estimated_days_max`, `cod_available`, `is_serviceable`.
- **`Shipment`**: `order` (FK), `provider` (`NINJAVAN_MYANMAR`), `booking_mode` (`MANUAL`/`API`), `tracking_id`, `awb_number`, `tracking_url`, `status`, `parcel_weight_grams`, `dimensions_cm`, `delivery_cost`, `booking_date`, `pickup_date`, `label_url`, `shipping_notes`, `raw_response` (JSON), `created_by` (FK nullable).
- **`ShipmentTrackingEvent`**: `shipment` (FK), `external_event_id` (unique per shipment when set), `status`, `description`, `location`, `event_time`, `raw_payload` (JSON).

### 7. Returns, Exchanges & Refunds (`returns`)
- **`ReturnRequest`**: `return_number` (unique), `order` (FK), `user` (FK nullable), `request_type` (`RETURN`/`EXCHANGE`), `status`, `reason`, `description`, `evidence_image`, `pickup_tracking_id`, `received_condition`, `restore_stock_on_receive`, `admin_notes`, `reviewed_by` (FK nullable), `reviewed_at`.
- **`ReturnItem`**: `return_request` (FK), `order_item` (FK), `quantity`, `exchange_variant` (FK nullable), `refund_amount`.
- **`Refund`**: `refund_number` (unique), `order` (FK), `payment` (FK), `return_request` (FK nullable), `amount`, `status`, `method`, `transaction_reference`, `notes`, `initiated_by` (FK), `completed_by` (FK nullable), `completed_at`, `failure_reason`.

### 8. Notifications (`notifications`)
- **`NotificationLog`**: `order` (FK nullable), `recipient`, `channel` (`VIBER`/`EMAIL`/`SMS`/`IN_APP`), `message_type`, `idempotency_key` (unique nullable), `payload` (JSON), `rendered_message`, `attempt_count`, `status` (`PENDING`/`SENT`/`FAILED`/`SKIPPED`), `provider_message_id`, `error_message`, `next_retry_at`, `sent_at`.
- **`ViberWebhookEvent`**: `event_id` (unique), `event_type`, `sender_id`, `payload` (JSON), `processed_at`.
- **`CustomerNotification`**: `user` (FK nullable), `order` (FK nullable), `title`, `message`, `is_read`, `created_at`.
