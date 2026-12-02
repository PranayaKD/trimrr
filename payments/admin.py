from django.contrib import admin

from payments.models import PaymentTransaction, Subscription


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'user',
        'plan',
        'is_active',
        'current_period_start',
        'current_period_end',
        'updated_at',
    )
    list_filter = ('plan', 'is_active')
    search_fields = ('user__username', 'user__email', 'razorpay_customer_id')
    readonly_fields = ('updated_at',)
    raw_id_fields = ('user',)


@admin.register(PaymentTransaction)
class PaymentTransactionAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'user',
        'razorpay_order_id',
        'razorpay_payment_id',
        'amount',
        'status',
        'paid_at',
        'created_at',
    )
    list_filter = ('status',)
    search_fields = ('razorpay_order_id', 'razorpay_payment_id', 'user__username', 'user__email')
    readonly_fields = ('created_at', 'updated_at', 'paid_at')
    raw_id_fields = ('user',)
