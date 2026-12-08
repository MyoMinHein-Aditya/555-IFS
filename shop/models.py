"""Catalog, product variants, product images, inventory, wishlist, and review models."""

from decimal import Decimal
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import CheckConstraint, Q
from django.utils.text import slugify

from core.models import TaxConfiguration
from .visual_search import fingerprint


class Category(models.Model):
    """Product category and optional subcategory (via self-referential parent)."""

    name = models.CharField(max_length=100)
    name_my = models.CharField('Name (Burmese)', max_length=150, blank=True, default='')
    slug = models.SlugField(unique=True, max_length=120)
    parent = models.ForeignKey(
        'self', on_delete=models.SET_NULL, null=True, blank=True, related_name='subcategories'
    )
    description = models.TextField(blank=True, default='')
    image = models.ImageField(upload_to='categories/', blank=True, null=True)
    is_active = models.BooleanField(default=True, db_index=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, null=True)

    class Meta:
        verbose_name_plural = 'Categories'
        ordering = ['sort_order', 'name']

    def __str__(self):
        return self.name


def _fingerprint_new_photo(instance, save_kwargs):
    """Prepare a freshly uploaded photo for search by photo (not one already in storage)."""
    if instance.image and not instance.image._committed:
        instance.fingerprint = fingerprint(instance.image.file)
        if save_kwargs.get('update_fields') is not None:
            save_kwargs['update_fields'] = {*save_kwargs['update_fields'], 'fingerprint'}


class Product(models.Model):
    """Core fashion or puja product with variant, SEO, and tax metadata."""

    STATUS_DRAFT = 'DRAFT'
    STATUS_ACTIVE = 'ACTIVE'
    STATUS_ARCHIVED = 'ARCHIVED'
    STATUS_CHOICES = [
        (STATUS_DRAFT, 'Draft'),
        (STATUS_ACTIVE, 'Active'),
        (STATUS_ARCHIVED, 'Archived'),
    ]

    GENDER_WOMEN = 'WOMEN'
    GENDER_MEN = 'MEN'
    GENDER_UNISEX = 'UNISEX'
    GENDER_KIDS = 'KIDS'
    GENDER_CHOICES = [
        (GENDER_WOMEN, 'Women'),
        (GENDER_MEN, 'Men'),
        (GENDER_UNISEX, 'Unisex / Home'),
        (GENDER_KIDS, 'Kids'),
    ]

    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name='products')
    subcategory = models.ForeignKey(
        Category, on_delete=models.SET_NULL, null=True, blank=True, related_name='subcategory_products'
    )
    name = models.CharField(max_length=200, db_index=True)
    name_my = models.CharField('Name (Burmese)', max_length=255, blank=True, default='')
    slug = models.SlugField(max_length=220, unique=True, null=True, blank=True)
    sku = models.CharField(max_length=64, unique=True, null=True, blank=True)
    short_description = models.CharField(max_length=320, blank=True, default='')
    description = models.TextField(blank=True, default='')
    description_my = models.TextField('Description (Burmese)', blank=True, default='')
    brand = models.CharField(max_length=100, blank=True, default='555 Boutique', db_index=True)

    # Pricing (in MMK)
    price = models.DecimalField(max_digits=12, decimal_places=2)
    mrp = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    stock = models.IntegerField(default=0)  # Synced aggregate of active variants' available_qty

    # Fashion & merchandising attributes
    fabric = models.CharField(max_length=100, blank=True, default='', db_index=True)
    occasion = models.CharField(max_length=100, blank=True, default='', db_index=True)
    gender = models.CharField(max_length=16, choices=GENDER_CHOICES, default=GENDER_UNISEX, db_index=True)
    tags = models.JSONField(default=list, blank=True)
    weight_grams = models.PositiveIntegerField(default=300)
    dimensions_cm = models.CharField(max_length=64, blank=True, default='')

    # Merchandising flags & status
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_ACTIVE, db_index=True)
    is_featured = models.BooleanField(default=False, db_index=True)
    is_best_seller = models.BooleanField(default=False, db_index=True)
    is_new_arrival = models.BooleanField(default=False, db_index=True)
    is_returnable = models.BooleanField(default=True)

    # Tax & SEO
    tax_config = models.ForeignKey(
        TaxConfiguration, on_delete=models.SET_NULL, null=True, blank=True, related_name='products'
    )
    hsn_code = models.CharField(max_length=32, blank=True, default='')
    seo_title = models.CharField(max_length=160, blank=True, default='')
    seo_description = models.CharField(max_length=320, blank=True, default='')

    # Cached review stats
    rating_avg = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal('0.00'))
    review_count = models.PositiveIntegerField(default=0)

    # Legacy primary image field (kept for backward compatibility; gallery lives in ProductImage)
    image = models.ImageField(upload_to='products/', blank=True, null=True)
    fingerprint = models.CharField(max_length=230, blank=True, default='', editable=False)
    related_products = models.ManyToManyField('self', blank=True, symmetrical=False)

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', 'category', '-created_at']),
            models.Index(fields=['status', 'price']),
        ]

    @property
    def discount_percent(self) -> int:
        if self.mrp and self.mrp > self.price and self.mrp > 0:
            return int(round(((self.mrp - self.price) / self.mrp) * 100))
        return 0

    @property
    def main_image_url(self) -> str | None:
        main = self.images.filter(is_main=True).first() or self.images.first()
        if main and main.image:
            return main.image.url
        if self.image:
            return self.image.url
        return None

    def save(self, *args, **kwargs):
        if not self.slug and self.name:
            base = slugify(self.name)[:180] or 'product'
            candidate = base
            counter = 1
            while Product.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                candidate = f'{base}-{counter}'
                counter += 1
            self.slug = candidate
        if self.mrp is None:
            self.mrp = self.price
        _fingerprint_new_photo(self, kwargs)
        super().save(*args, **kwargs)
        if not self.sku:
            self.sku = f'555-PRD-{self.pk:05d}'
            Product.objects.filter(pk=self.pk).update(sku=self.sku)

    def __str__(self):
        return self.name


class ProductImage(models.Model):
    """Ordered product image gallery."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField(upload_to='products/')
    fingerprint = models.CharField(max_length=230, blank=True, default='', editable=False)
    alt_text = models.CharField(max_length=200, blank=True, default='')
    is_main = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-is_main', 'sort_order', 'id']

    def save(self, *args, **kwargs):
        _fingerprint_new_photo(self, kwargs)
        super().save(*args, **kwargs)

    def __str__(self):
        return f'Image({self.product.name}, main={self.is_main})'


class ProductVariant(models.Model):
    """Purchasable SKU variant with distinct size, color, price override, and inventory."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='variants')
    sku = models.CharField(max_length=80, unique=True)
    size = models.CharField(max_length=40, default='Free Size', db_index=True)
    color = models.CharField(max_length=50, default='Default', db_index=True)
    color_hex = models.CharField(max_length=16, blank=True, default='')
    price_override = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    barcode = models.CharField(max_length=64, blank=True, default='')
    image = models.ForeignKey(
        ProductImage, on_delete=models.SET_NULL, null=True, blank=True, related_name='variants'
    )
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('product', 'size', 'color')]
        ordering = ['id']

    @property
    def effective_price(self) -> Decimal:
        return self.price_override if self.price_override is not None else self.product.price

    def __str__(self):
        return f'{self.product.name} ({self.size} / {self.color})'


class PriceTier(models.Model):
    """Bulk-buy price: this many pieces of a product (any option) or more."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='price_tiers')
    min_quantity = models.PositiveIntegerField('Minimum pieces')
    unit_price = models.DecimalField('Price per piece (MMK)', max_digits=12, decimal_places=2)

    class Meta:
        ordering = ['min_quantity']
        constraints = [
            models.UniqueConstraint(fields=['product', 'min_quantity'], name='unique_price_tier_quantity'),
        ]

    def __str__(self):
        return f'{self.product.name}: {self.min_quantity}+ @ {self.unit_price}'


class Inventory(models.Model):
    """Per-variant stock balances with strict non-negative DB constraints."""

    variant = models.OneToOneField(ProductVariant, on_delete=models.CASCADE, related_name='inventory')
    available_qty = models.IntegerField(default=0)
    reserved_qty = models.IntegerField(default=0)
    sold_qty = models.IntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=3)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = 'Inventories'
        constraints = [
            CheckConstraint(condition=Q(available_qty__gte=0), name='inv_available_non_negative'),
            CheckConstraint(condition=Q(reserved_qty__gte=0), name='inv_reserved_non_negative'),
            CheckConstraint(condition=Q(sold_qty__gte=0), name='inv_sold_non_negative'),
        ]

    @property
    def is_low_stock(self) -> bool:
        return 0 < self.available_qty <= self.low_stock_threshold

    def __str__(self):
        return f'{self.variant.sku}: avail={self.available_qty}, res={self.reserved_qty}, sold={self.sold_qty}'


class InventoryMovement(models.Model):
    """Immutable ledger of every stock quantity change."""

    BUCKET_AVAILABLE = 'AVAILABLE'
    BUCKET_RESERVED = 'RESERVED'
    BUCKET_SOLD = 'SOLD'
    BUCKET_DAMAGED = 'DAMAGED'

    REASON_INITIAL = 'INITIAL_STOCK'
    REASON_ADJUSTMENT = 'ADMIN_ADJUSTMENT'
    REASON_BULK_UPDATE = 'BULK_UPDATE'
    REASON_RESERVED = 'ORDER_RESERVED'
    REASON_COMMITTED = 'ORDER_COMMITTED'
    REASON_RELEASED = 'ORDER_RELEASED'
    REASON_EXPIRED = 'RESERVATION_EXPIRED'
    REASON_RETURN_RESTOCK = 'RETURN_RESTOCK'
    REASON_DAMAGED = 'DAMAGED_STOCK'
    REASON_TRANSFER_OUT = 'STOCK_TRANSFER_OUT'
    REASON_TRANSFER_IN = 'STOCK_TRANSFER_IN'

    branch = models.ForeignKey(
        'branches.Branch', on_delete=models.SET_NULL, null=True, blank=True, related_name='inventory_movements'
    )
    variant = models.ForeignKey(ProductVariant, on_delete=models.CASCADE, related_name='inventory_movements')
    bucket = models.CharField(max_length=16, default=BUCKET_AVAILABLE)
    change_qty = models.IntegerField()
    previous_qty = models.IntegerField()
    new_qty = models.IntegerField()
    reason = models.CharField(max_length=40, db_index=True)
    reference_type = models.CharField(max_length=40, blank=True, default='')
    reference_id = models.CharField(max_length=64, blank=True, default='', db_index=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='inventory_movements'
    )
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.variant.sku} {self.bucket} {self.change_qty:+d} ({self.reason})'


class Wishlist(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='wishlist')
    created_at = models.DateTimeField(auto_now_add=True)


class WishlistItem(models.Model):
    wishlist = models.ForeignKey(Wishlist, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='wishlisted_by')
    variant = models.ForeignKey(ProductVariant, on_delete=models.SET_NULL, null=True, blank=True)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('wishlist', 'product')]
        ordering = ['-added_at']


class Review(models.Model):
    STATUS_PENDING = 'PENDING'
    STATUS_APPROVED = 'APPROVED'
    STATUS_REJECTED = 'REJECTED'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending Moderation'),
        (STATUS_APPROVED, 'Approved'),
        (STATUS_REJECTED, 'Rejected'),
    ]

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='reviews')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='reviews')
    order_number = models.CharField(max_length=40, blank=True, default='')
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    title = models.CharField(max_length=150, blank=True, default='')
    comment = models.TextField(blank=True, default='')
    is_verified_purchase = models.BooleanField(default=False)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    report_count = models.PositiveIntegerField(default=0)
    moderated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='moderated_reviews'
    )
    moderated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('product', 'user')]
        ordering = ['-created_at']
