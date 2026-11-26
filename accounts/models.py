"""Accounts, RBAC roles/permissions, auth tokens, verification tokens, and addresses."""

from django.conf import settings
from django.db import models


class Role(models.Model):
    """Named RBAC role assigned to users."""

    slug = models.SlugField(max_length=50, unique=True)
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True, default='')
    is_system = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Permission(models.Model):
    """Fine-grained permission code."""

    code = models.CharField(max_length=100, unique=True)
    name = models.CharField(max_length=120)
    module = models.CharField(max_length=50, db_index=True)

    class Meta:
        ordering = ['module', 'code']

    def __str__(self):
        return self.code


class RolePermission(models.Model):
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name='role_permissions')
    permission = models.ForeignKey(Permission, on_delete=models.CASCADE, related_name='permission_roles')

    class Meta:
        unique_together = [('role', 'permission')]

    def __str__(self):
        return f'{self.role.slug} -> {self.permission.code}'


class UserRole(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='user_roles')
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name='user_assignments')
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='assigned_roles'
    )
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('user', 'role')]

    def __str__(self):
        return f'{self.user.username} ({self.role.slug})'


class CustomerProfile(models.Model):
    """Extended profile for customers and staff users."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='profile')
    phone = models.CharField(max_length=32, blank=True, default='', db_index=True)
    phone_verified = models.BooleanField(default=False)
    email_verified = models.BooleanField(default=False)
    preferred_language = models.CharField(max_length=5, default='en')
    support_notes = models.TextField(blank=True, default='')
    is_blocked = models.BooleanField(default=False)
    failed_login_attempts = models.PositiveIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Profile({self.user.username})'


class AuthToken(models.Model):
    """Hashed bearer access & refresh token with rotation family and revocation."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='auth_tokens')
    token_hash = models.CharField(max_length=64, unique=True)
    refresh_token_hash = models.CharField(max_length=64, unique=True)
    token_family = models.CharField(max_length=64, db_index=True)
    expires_at = models.DateTimeField(db_index=True)
    refresh_expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True, db_index=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    device_info = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=['user', 'revoked_at'])]

    def __str__(self):
        return f'AuthToken(user={self.user_id}, family={self.token_family[:8]})'


class VerificationToken(models.Model):
    """Single-use hashed token for email/phone verification and password reset."""

    PURPOSE_EMAIL = 'EMAIL_VERIFY'
    PURPOSE_PHONE = 'PHONE_VERIFY'
    PURPOSE_RESET = 'PASSWORD_RESET'
    PURPOSES = [
        (PURPOSE_EMAIL, 'Email Verification'),
        (PURPOSE_PHONE, 'Phone Verification'),
        (PURPOSE_RESET, 'Password Reset'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='verification_tokens')
    purpose = models.CharField(max_length=24, choices=PURPOSES, db_index=True)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.purpose}({self.user_id})'


class Address(models.Model):
    """Saved shipping/billing address for a customer."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='addresses')
    label = models.CharField(max_length=50, default='Home')
    recipient_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=32)
    address_line1 = models.CharField(max_length=255)
    address_line2 = models.CharField(max_length=255, blank=True, default='')
    township = models.CharField(max_length=100, blank=True, default='')
    city = models.CharField(max_length=100, default='Yangon')
    state_region = models.CharField(max_length=100, default='Yangon Region')
    postal_code = models.CharField(max_length=20, blank=True, default='')
    country = models.CharField(max_length=80, default='Myanmar')
    is_default = models.BooleanField(default=False)
    is_billing_default = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_default', '-updated_at']
        indexes = [models.Index(fields=['user', 'is_default'])]

    def to_snapshot(self) -> dict:
        return {
            'id': self.id,
            'label': self.label,
            'recipient_name': self.recipient_name,
            'phone': self.phone,
            'address_line1': self.address_line1,
            'address_line2': self.address_line2,
            'township': self.township,
            'city': self.city,
            'state_region': self.state_region,
            'postal_code': self.postal_code,
            'country': self.country,
        }

    def __str__(self):
        return f'{self.label}: {self.recipient_name} ({self.city})'
