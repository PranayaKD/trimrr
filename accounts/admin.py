from django.contrib import admin

from accounts.models import APIKey, PasswordResetToken


@admin.register(APIKey)
class APIKeyAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'name',
        'owner',
        'prefix',
        'is_active',
        'created_at',
        'last_used_at',
        'revoked_at',
    )
    list_filter = ('is_active',)
    search_fields = ('name', 'prefix', 'owner__username', 'owner__email')
    readonly_fields = ('prefix', 'masked_key_hash', 'created_at', 'last_used_at', 'revoked_at')
    exclude = ('key_hash',)
    raw_id_fields = ('owner',)

    @admin.display(description='Key Hash (masked)')
    def masked_key_hash(self, obj):
        if not obj or not obj.key_hash:
            return '-'
        return f"{obj.key_hash[:8]}...{obj.key_hash[-4:]}"

    def has_add_permission(self, request):
        # Hashed API keys must be generated via the API/service so plaintext is shown once.
        return False


@admin.register(PasswordResetToken)
class PasswordResetTokenAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'expires_at', 'used_at', 'created_at')
    list_filter = ('used_at',)
    search_fields = ('user__username', 'user__email')
    readonly_fields = ('user', 'masked_token_hash', 'expires_at', 'used_at', 'created_at')
    exclude = ('token_hash',)
    raw_id_fields = ('user',)

    @admin.display(description='Token Hash (masked)')
    def masked_token_hash(self, obj):
        if not obj or not obj.token_hash:
            return '-'
        return f"{obj.token_hash[:8]}...{obj.token_hash[-4:]}"

    def has_add_permission(self, request):
        return False
