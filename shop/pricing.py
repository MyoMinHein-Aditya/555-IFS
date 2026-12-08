"""Bulk-buy (quantity tier) pricing: the one place a piece price is decided."""

from collections import defaultdict
from decimal import Decimal


def tier_price(product, quantity: int) -> Decimal | None:
    """Price per piece of the best tier reached by `quantity`, or None."""
    reached = [t for t in product.price_tiers.all() if quantity >= t.min_quantity]
    return min((t.unit_price for t in reached), default=None)


def unit_prices(items) -> dict:
    """Map cart item id -> price per piece.

    Pieces are counted per product, so colours/sizes of one saree add up. An
    option with its own price never pays more than that price.
    """
    pieces = defaultdict(int)
    for item in items:
        pieces[item.variant.product_id] += item.quantity
    prices = {}
    for item in items:
        base = item.variant.effective_price
        tier = tier_price(item.variant.product, pieces[item.variant.product_id])
        prices[item.id] = base if tier is None else min(base, tier)
    return prices


def items_subtotal(items) -> Decimal:
    prices = unit_prices(items)
    return sum((prices[i.id] * i.quantity for i in items), Decimal('0.00'))
