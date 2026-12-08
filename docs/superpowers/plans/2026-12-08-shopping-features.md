# Shopping Features Implementation Plan

**Goal:** Add bulk-buy prices, a multi-option picker, order tabs and photo search.

**Spec:** `docs/superpowers/specs/2026-12-08-shopping-features-design.md`

**Architecture:** Django 6 + vanilla JS, no new packages. Pricing and photo matching
each live in one small module; views and services call them.

**Execution:** inline in this session. No commits until the owner asks.

## Global constraints
- All customer text is bilingual (English and Burmese).
- Server computes every price. Request bodies stay under 4 MB. No new paid services.
- Tests: `venv/Scripts/python.exe manage.py test`.

## Review focus
1. Coupon with category limits on a tier-priced bag must discount the tier price.
2. Option with its own price below the tier price must keep the lower price.
3. Bulk add where one row exceeds stock must still add the others.
4. A product photo that cannot be read must not block saving or searching.
5. Customer with more than 15 orders must still get correct tab counts.

## Task 1: Bulk-buy prices
- `shop.PriceTier(product FK related_name='price_tiers', min_quantity, unit_price)`, unique per quantity.
- `shop/pricing.py`: `unit_prices(items) -> dict[item.id, Decimal]` (counts pieces per product;
  returns `min(variant.effective_price, tier price)`).
- Use it in cart summary, coupon eligibility, coupon API subtotals, tax and order placement.
- Cart item gains `base_price`; cart gains `savings_total`; product gains `price_tiers`.
- Admin inline: min_quantity >= 2, price below product price, more pieces must be cheaper.
- Tests (`shop/tests_features.py`): tiers count across colours; cheaper option price wins;
  category coupon uses tier price; placed order stores tier price; admin rejects bad tiers.

## Task 2: Multi-option picker
- `POST /api/v1/cart/items/bulk {items:[{variant_id, quantity}]}` (max 30) ->
  `{cart, added, errors:[{variant_id, message}]}`.
- Product pop-up: rows with steppers when 2+ options; tier list; live total.
- Tests: partial success; empty and oversize requests rejected.

## Task 3: Order tabs
- `orders.services.ORDER_BUCKETS`: to_pay, checking, preparing, shipping, delivered, closed.
- `GET /api/v1/orders?bucket=<name>` filters; response adds `bucket_counts` over all orders.
- Account page: filter chips, Pay button, countdown from `reservation_expires_at`, show more.
- Tests: counts with 16+ orders; filter; every order status belongs to exactly one bucket.

## Task 4: Photo search
- `shop/visual_search.py`: `fingerprint(file) -> str` ('' if unreadable),
  `distance(a, b) -> float`, `similar_products(fp, limit=8) -> list[Product]`.
- `fingerprint` field on Product and ProductImage, set on save of a new file;
  command `fingerprint_photos` backfills.
- `POST /api/v1/search/photo` (multipart `photo`), 10 per minute, photo not stored.
- Camera button in the header search; results sheet labelled "similar colours".
- Tests: same-colour product ranks first; unreadable photo saves with ''; bad upload rejected.

## Task 5: Verify
- Full test run; browser check of each feature at 360px on a copy of the local database.
