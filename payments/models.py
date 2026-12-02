from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models.functions import Now
from django.utils import timezone


class Subscription(models.Model):
    PLAN_CHOICES = [
        ('free', 'Free'),
        ('pro', 'Pro'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='subscription',
    )
    plan = models.CharField(max_length=20, choices=PLAN_CHOICES, default='free')
    razorpay_customer_id = models.CharField(max_length=255, blank=True, null=True)
    is_active = models.BooleanField(default=True)
    current_period_start = models.DateTimeField(default=timezone.now)
    current_period_end = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True, db_default=Now())

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(plan__in=['free', 'pro']),
                name='chk_subscription_plan',
            ),
        ]

    def __str__(self):
        return f"{self.user.email} - {self.plan}"

    @property
    def is_pro_active(self) -> bool:
        return bool(
            self.plan == 'pro'
            and self.is_active
            and self.current_period_end is not None
            and self.current_period_end > timezone.now()
        )

    def activate_pro(self):
        now = timezone.now()
        self.plan = 'pro'
        self.current_period_start = now
        self.current_period_end = now + timedelta(days=365)
        self.is_active = True
        self.save(
            update_fields=[
                'plan',
                'current_period_start',
                'current_period_end',
                'is_active',
                'updated_at',
            ]
        )


class PaymentTransaction(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='transactions',
    )
    razorpay_order_id = models.CharField(max_length=255, unique=True)
    razorpay_payment_id = models.CharField(max_length=255, blank=True, null=True)
    razorpay_signature = models.CharField(max_length=512, blank=True, null=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=50, default='created')
    paid_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, db_default=Now())

    class Meta:
        indexes = [
            models.Index(fields=['user', '-created_at'], name='idx_payment_tx_user_created'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=['created', 'paid', 'failed']),
                name='chk_payment_status',
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name='chk_payment_amount_pos',
            ),
            models.UniqueConstraint(
                fields=['razorpay_payment_id'],
                condition=models.Q(razorpay_payment_id__isnull=False) & ~models.Q(razorpay_payment_id=''),
                name='uq_payment_razorpay_payment_id',
            ),
        ]

    def __str__(self):
        return f"Order: {self.razorpay_order_id} - User: {self.user.email} - Status: {self.status}"
