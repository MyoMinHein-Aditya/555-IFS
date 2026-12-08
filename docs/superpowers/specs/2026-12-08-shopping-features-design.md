# Shopping features inspired by A Thu Thu: design

Date: 2026-12-08. Status: waiting for approval.

## Intent
Give 555 Indian Fashion Store the shopping conveniences seen in the A Thu Thu app,
while keeping its own model: selling stock the shops already hold. The owner chose
four features. All text stays bilingual (English and Burmese), mobile first.

## Not included
- Sourcing or pre-ordering goods after the customer orders.
- A customer wallet or stored balance.
- In-app chat (Viber stays), or an App Store / Play Store app.
- Any paid AI service.

## Approaches
| Question | Options | Choice |
|---|---|---|
| Which features | Picker, bulk prices, order tabs, photo search | All four (owner) |
| Photo search | Free colour matching: no fees, weaker matches. AI service: better, paid, needs a key | Free colour matching (owner) |

## 1. Multi-colour / size picker
- On the product pop-up, a product with two or more options shows one row per
  option: photo or colour dot, size and colour, price, stock left, and − / + .
- One button adds every chosen row to the bag and shows the total pieces and price.
- A product with one option looks as it does today.
- Quantities are limited to stock. If one row fails, the others are still added and
  the failed row says why.

## 2. Bulk-buy prices
- The owner adds tiers per product in Django admin: minimum quantity and price per
  piece (example: 3 or more, 24,000 Ks).
- Pieces are counted per product, so different colours of the same saree add up. (my call)
- A size/colour with its own higher or lower price never pays more than that price:
  the customer gets the lower of the option price and the tier price. (my call)
- Tier prices must be below the product price, and higher quantities must be cheaper.
- The product pop-up shows the tiers. The bag shows the reduced price per piece and
  the saving.
- The server calculates all prices. The bag, coupon check and placed order use the
  same single pricing function. Coupons apply on top of the tier price. (my call)
- Placed orders keep the price they were placed at.

## 3. Order tabs
- The account page's Orders tab gets filters with counts:
  All, To pay, Checking, Preparing, On the way, Delivered, Cancelled / returns.
- A "To pay" order shows a Pay button and the time left before the reserved stock is
  released.
- Signed-in customers only. Guests keep the existing order tracking page.

## 4. Search by photo
- A camera button in the search box. The customer takes or picks a photo.
- The phone shrinks it before sending, to save mobile data. The photo is used for
  the search and not stored.
- The server compares colours and their rough position against a small fingerprint
  of every active product photo, using Pillow (already installed).
- Results show up to 8 products, labelled "similar colours", so customers do not
  expect an exact match.
- Fingerprints are made when a product photo is saved, plus a one-time command for
  existing photos.
- Limit: it cannot reliably tell one kind of garment from another.
- Rate limited per visitor.

## Build order
Bulk prices, picker, order tabs, photo search. Each works on its own and is tested
before the next.

## Constraints
- Vercel: read-only disk, request bodies under about 4 MB, no background workers.
- Supabase: new tables go in the `store` schema; the migration is run against the
  live database before the code is deployed.
- No new paid services. No new Python packages expected.

## Done when
- Automated tests cover tier pricing (bag, coupon, order), adding several options,
  order filters and photo ranking; the existing 30 tests still pass.
- Each feature is checked in the browser on a phone-sized screen.

## Left to the builder
Screen layout details, wording, database field names, the fingerprint method.
