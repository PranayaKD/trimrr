import secrets
import string

from django.conf import settings
from django.db import models
from django.db.models.functions import Now
from django.utils import timezone


class ShortenedLink(models.Model):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='links',
        null=True,
        blank=True,
    )
    original_url = models.URLField(max_length=10000)
    short_code = models.CharField(max_length=20, unique=True, db_index=True)
    custom_alias = models.CharField(
        max_length=50, unique=True, null=True, blank=True, db_index=True,
    )
    title = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    health_status = models.CharField(
        max_length=16,
        choices=[
            ('unknown', 'Unknown'),
            ('healthy', 'Healthy'),
            ('broken', 'Broken'),
        ],
        default='unknown',
    )
    health_status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    last_health_check = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            # Speed up the redirect lookup — the hottest query in the app.
            models.Index(fields=['short_code', 'is_active'], name='core_shorte_short_c_0d5b68_idx'),
            models.Index(fields=['custom_alias', 'is_active'], name='idx_core_link_alias_active'),
            models.Index(fields=['owner', 'is_active', '-created_at'], name='idx_core_link_owner_act_crt'),
            models.Index(fields=['owner', 'created_at'], name='idx_core_link_owner_created'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(custom_alias__isnull=True) | ~models.Q(custom_alias=''),
                name='chk_shortlink_custom_alias_nonempty',
            ),
        ]

    def __str__(self):
        return f"{self.short_code} -> {self.original_url[:50]}"

    @staticmethod
    def generate_code(length=6):
        """Generate a unique random code that does not collide with short codes or custom aliases."""
        chars = string.ascii_letters + string.digits
        for _ in range(10):  # Bounded retries instead of infinite while-loop.
            code = ''.join(secrets.choice(chars) for _ in range(length))
            if not ShortenedLink.objects.filter(
                models.Q(short_code=code) | models.Q(custom_alias=code)
            ).exists():
                return code
        # Extremely unlikely fallback: increase length.
        return ShortenedLink.generate_code(length=length + 1)


class MonthlyLinkUsage(models.Model):
    """Immutable per-user UTC calendar month link creation counter."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='monthly_link_usage',
    )
    utc_month = models.DateField()
    created_count = models.IntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True, db_default=Now())

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'utc_month'],
                name='uq_core_monthlylinkusage_user_month',
            ),
            models.CheckConstraint(
                condition=models.Q(utc_month__day=1),
                name='chk_monthlylinkusage_day_1',
            ),
            models.CheckConstraint(
                condition=models.Q(created_count__gte=0),
                name='chk_monthlylinkusage_count_nonneg',
            ),
        ]

    def __str__(self):
        return f"MonthlyLinkUsage(user_id={self.user_id}, month={self.utc_month}, count={self.created_count})"


class AIUsageLog(models.Model):
    """Non-PII telemetry and UTC daily quota log for AI slug/title suggestions."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ai_usage_logs',
    )
    utc_date = models.DateField()
    model = models.CharField(max_length=100, default='pending')
    prompt_tokens = models.IntegerField(default=0)
    output_tokens = models.IntegerField(default=0)
    total_tokens = models.IntegerField(default=0)
    latency_ms = models.IntegerField(default=0)
    fallback_used = models.BooleanField(default=False)
    status = models.CharField(max_length=20, default='pending')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=['user', 'utc_date'], name='idx_aiusage_user_utcdate'),
            models.Index(fields=['utc_date', 'status'], name='idx_aiusage_utcdate_status'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(prompt_tokens__gte=0),
                name='chk_aiusage_prompt_tokens_nonneg',
            ),
            models.CheckConstraint(
                condition=models.Q(output_tokens__gte=0),
                name='chk_aiusage_output_tokens_nonneg',
            ),
            models.CheckConstraint(
                condition=models.Q(total_tokens__gte=0),
                name='chk_aiusage_total_tokens_nonneg',
            ),
            models.CheckConstraint(
                condition=models.Q(latency_ms__gte=0),
                name='chk_aiusage_latency_ms_nonneg',
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=['pending', 'success', 'fallback', 'failed']),
                name='chk_aiusage_status',
            ),
        ]

    def __str__(self):
        return f"AIUsageLog(user_id={self.user_id}, date={self.utc_date}, status={self.status})"


class Campaign(models.Model):
    """Marketing campaign with reusable UTM defaults owned by an authenticated user."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='campaigns',
    )
    name = models.CharField(max_length=120)
    utm_source = models.CharField(max_length=100, blank=True, default='')
    utm_medium = models.CharField(max_length=100, blank=True, default='')
    utm_campaign = models.CharField(max_length=100, blank=True, default='')
    utm_term = models.CharField(max_length=100, blank=True, default='')
    utm_content = models.CharField(max_length=100, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['owner', '-created_at'], name='idx_campaign_owner_created'),
        ]

    def __str__(self):
        return f"Campaign({self.name}, owner_id={self.owner_id})"


class BioPage(models.Model):
    """Link-in-bio landing page owned by an authenticated user."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='bio_pages',
    )
    slug = models.SlugField(max_length=60, unique=True)
    title = models.CharField(max_length=120)
    bio = models.TextField(blank=True, default='')
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"BioPage({self.slug})"


class BioLink(models.Model):
    """Individual link item displayed on a BioPage."""

    page = models.ForeignKey(BioPage, on_delete=models.CASCADE, related_name='items')
    label = models.CharField(max_length=120)
    url = models.URLField(max_length=2048)
    position = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['position', 'id']

    def __str__(self):
        return f"BioLink({self.label} -> {self.page.slug})"


class CustomDomain(models.Model):
    """Customer-owned branded domain with TXT verification state."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='custom_domains',
    )
    domain = models.CharField(max_length=255, unique=True)
    is_verified = models.BooleanField(default=False)
    verification_token = models.CharField(max_length=64, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        self.domain = (self.domain or '').strip().lower()
        if not self.verification_token:
            self.verification_token = secrets.token_hex(16)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"CustomDomain({self.domain}, verified={self.is_verified})"


class Workspace(models.Model):
    """Team workspace for collaborative link and campaign management."""

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=80, unique=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='owned_workspaces',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Workspace({self.slug})"


class WorkspaceMembership(models.Model):
    """Role-based membership linking users to a team Workspace."""

    ROLE_CHOICES = [
        ('owner', 'Owner'),
        ('admin', 'Admin'),
        ('member', 'Member'),
    ]

    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name='memberships')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='workspace_memberships',
    )
    role = models.CharField(max_length=16, choices=ROLE_CHOICES, default='member')
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['workspace', 'user'], name='uq_workspace_member'),
        ]

    def __str__(self):
        return f"WorkspaceMembership(workspace_id={self.workspace_id}, user_id={self.user_id}, role={self.role})"
