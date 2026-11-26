"""Secure image upload validation and sanitization using Pillow."""

import io
import os
import uuid
from django.core.files.uploadedfile import SimpleUploadedFile, UploadedFile
from PIL import Image, UnidentifiedImageError

from .exceptions import ValidationError

ALLOWED_IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
ALLOWED_PIL_FORMATS = {'JPEG', 'PNG', 'WEBP'}
MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_IMAGE_DIMENSION = 4096


def validate_and_sanitize_image(uploaded_file: UploadedFile, *, max_size_bytes: int = MAX_IMAGE_SIZE_BYTES, prefix: str = 'img') -> SimpleUploadedFile:
    """Validate uploaded image size, extension, and binary structure; strip metadata."""
    if not uploaded_file:
        raise ValidationError('No image file was provided.')

    if uploaded_file.size > max_size_bytes:
        max_mb = round(max_size_bytes / (1024 * 1024), 1)
        raise ValidationError(f'Image file size exceeds the maximum limit of {max_mb} MB.')

    ext = os.path.splitext(uploaded_file.name or '')[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValidationError('Unsupported image type. Allowed formats: JPG, JPEG, PNG, WEBP.')

    raw_bytes = uploaded_file.read()
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
        with Image.open(io.BytesIO(raw_bytes)) as img:
            if img.format not in ALLOWED_PIL_FORMATS:
                raise ValidationError('Uploaded file content does not match an allowed image format.')
            width, height = img.size
            if width <= 0 or height <= 0 or width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION:
                raise ValidationError(f'Image dimensions must be between 1x1 and {MAX_IMAGE_DIMENSION}x{MAX_IMAGE_DIMENSION}px.')

            # Re-encode to strip EXIF/embedded payloads
            target_format = img.format
            out = io.BytesIO()
            if target_format == 'JPEG' and img.mode in ('RGBA', 'P'):
                img = img.convert('RGB')
            img.save(out, format=target_format)
            sanitized_bytes = out.getvalue()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValidationError('Invalid or corrupted image file.') from exc
    finally:
        if hasattr(uploaded_file, 'seek'):
            uploaded_file.seek(0)

    ext_map = {'JPEG': '.jpg', 'PNG': '.png', 'WEBP': '.webp'}
    content_type_map = {'JPEG': 'image/jpeg', 'PNG': 'image/png', 'WEBP': 'image/webp'}
    safe_name = f'{prefix}_{uuid.uuid4().hex}{ext_map[target_format]}'
    return SimpleUploadedFile(safe_name, sanitized_bytes, content_type=content_type_map[target_format])
