"""Search by photo: match colours and where they sit, using Pillow only.

A fingerprint is 112 bytes stored as hex: the average colour of each cell in a 4x4 grid,
then a 64-colour histogram. It finds similar colours, not the same garment.
"""

from PIL import Image, ImageOps

GRID_BYTES = 4 * 4 * 3
SIZE = 64


def fingerprint(file) -> str:
    """Fingerprint of an image file object, or '' if it cannot be read."""
    try:
        file.seek(0)
        with Image.open(file) as source:
            source.draft('RGB', (SIZE * 4, SIZE * 4))  # cheap decode for big JPEGs
            img = ImageOps.exif_transpose(source).convert('RGB')
        # The garment is usually in the middle; the edges are wall, floor and shelves.
        width, height = img.size
        img = img.crop((int(width * .15), int(height * .1), int(width * .85) or 1, int(height * .9) or 1))
        img = img.resize((SIZE, SIZE))
        grid = img.resize((4, 4), Image.Resampling.BOX).tobytes()
        bins = [0] * 64
        data = img.tobytes()
        for i in range(0, len(data), 3):
            bins[(data[i] >> 6) * 16 + (data[i + 1] >> 6) * 4 + (data[i + 2] >> 6)] += 1
        histogram = bytes(round(n * 255 / (SIZE * SIZE)) for n in bins)
        return (grid + histogram).hex()
    except Exception:  # a broken photo must never block saving a product
        return ''
    finally:
        try:
            file.seek(0)
        except (OSError, ValueError, AttributeError):
            pass


def distance(a: str, b: str) -> float:
    """0 for identical colours, larger the further apart."""
    x, y = bytes.fromhex(a), bytes.fromhex(b)
    layout = sum(abs(p - q) for p, q in zip(x[:GRID_BYTES], y[:GRID_BYTES])) / (GRID_BYTES * 255)
    colours = sum(abs(p - q) for p, q in zip(x[GRID_BYTES:], y[GRID_BYTES:])) / (2 * 255)
    return layout + colours


def similar_products(wanted: str, *, limit: int = 8) -> list:
    """Active products whose closest photo is nearest to the wanted fingerprint."""
    from .models import Product, ProductImage

    best: dict[int, float] = {}
    active = Product.objects.filter(status=Product.STATUS_ACTIVE)
    rows = list(active.exclude(fingerprint='').values_list('id', 'fingerprint'))
    rows += list(
        ProductImage.objects.filter(product__status=Product.STATUS_ACTIVE)
        .exclude(fingerprint='')
        .values_list('product_id', 'fingerprint')
    )
    for product_id, stored in rows:
        score = distance(wanted, stored)
        if score < best.get(product_id, float('inf')):
            best[product_id] = score
    ids = sorted(best, key=best.get)[:limit]
    products = Product.objects.prefetch_related('images').in_bulk(ids)
    return [products[i] for i in ids]
