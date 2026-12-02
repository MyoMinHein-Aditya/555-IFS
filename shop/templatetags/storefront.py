"""Template helpers for the bilingual (English · မြန်မာ) storefront."""

from decimal import Decimal, InvalidOperation

from django import template
from django.utils.html import format_html

register = template.Library()


@register.simple_tag
def bi(en: str, my: str, tag: str = 'span'):
    """Render a side-by-side bilingual label: English first, Burmese beneath/next to it."""
    return format_html(
        '<{tag} class="bi"><span class="bi-en" lang="en">{en}</span>'
        '<span class="bi-my" lang="my">{my}</span></{tag}>',
        tag=tag, en=en, my=my,
    )


@register.filter
def mmk(value) -> str:
    """26000.00 -> '26,000' (Myanmar Kyat has no sub-units in everyday use)."""
    try:
        amount = Decimal(str(value)).quantize(Decimal('1'))
    except (InvalidOperation, TypeError, ValueError):
        return '0'
    return f'{int(amount):,}'
