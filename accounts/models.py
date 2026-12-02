from django.conf import settings
from django.db import models
from django.db.models.functions import Length, Trim


class APIKey(models.Model):
    """Hashed developer API credential authenticated via X-API-Key."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='api_keys',
    )
    name = models.CharField(max_length=100)
    # unique=True already creates the exact-match B-tree index on PostgreSQL.
    prefix = models.CharField(max_length=20, unique=True)
    key_hash = models.CharField(max_length=64, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(
                fields=['owner', 'is_active', '-created_at'],
                name='idx_apikey_owner_act_crt',
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Func(
                    Length(Trim('name')),
                    template='(%(expressions)s > 0)',
                    output_field=models.BooleanField(),
                ),
                name='chk_apikey_name_nonblank',
            ),
            models.CheckConstraint(
                condition=models.Func(
                    Length('key_hash'),
                    template='(%(expressions)s = 64)',
                    output_field=models.BooleanField(),
                ),
                name='chk_apikey_key_hash_len',
            ),
            models.CheckConstraint(
                condition=~models.Q(is_active=True, revoked_at__isnull=False),
                name='chk_apikey_active_revoked',
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.prefix})"


class PasswordResetToken(models.Model):
    """Single-use SHA-256 hashed password reset token with explicit expiry."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='password_reset_tokens',
    )
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(
                fields=['user', 'used_at'],
                name='idx_pwdreset_user_used',
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Func(
                    Length('token_hash'),
                    template='(%(expressions)s = 64)',
                    output_field=models.BooleanField(),
                ),
                name='chk_pwdreset_token_hash_len',
            ),
            models.CheckConstraint(
                condition=models.Q(expires_at__gt=models.F('created_at')),
                name='chk_pwdreset_expires_after_created',
            ),
        ]

    def __str__(self):
        return f"PasswordResetToken(user_id={self.user_id}, used={self.used_at is not None})"
