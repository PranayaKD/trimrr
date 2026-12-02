from django.contrib import admin

from core.models import AIUsageLog, MonthlyLinkUsage, ShortenedLink


@admin.register(ShortenedLink)
class ShortenedLinkAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'short_code',
        'custom_alias',
        'owner',
        'is_active',
        'expires_at',
        'created_at',
    )
    list_filter = ('is_active',)
    search_fields = ('short_code', 'custom_alias', 'title', 'owner__username', 'owner__email')
    readonly_fields = ('created_at', 'updated_at')
    raw_id_fields = ('owner',)


@admin.register(MonthlyLinkUsage)
class MonthlyLinkUsageAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'utc_month', 'created_count', 'updated_at')
    list_filter = ('utc_month',)
    search_fields = ('user__username', 'user__email')
    readonly_fields = ('updated_at',)
    raw_id_fields = ('user',)


@admin.register(AIUsageLog)
class AIUsageLogAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'user',
        'utc_date',
        'model',
        'status',
        'fallback_used',
        'total_tokens',
        'latency_ms',
        'created_at',
    )
    list_filter = ('status', 'fallback_used', 'utc_date')
    search_fields = ('model', 'user__username')
    readonly_fields = ('created_at',)
    raw_id_fields = ('user',)
