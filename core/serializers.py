"""DRF serializers and pagination for shortened links and AI alias suggestions."""
from datetime import timezone as dt_timezone

from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination

from core.models import ShortenedLink
from core.services.validation import MAX_URL_LENGTH, validate_alias, validate_url_safety


class LinkPagination(PageNumberPagination):
    """Bounded page-number pagination for link collection endpoints."""

    page_size = 20
    page_size_query_param = 'page_size'
    max_page_size = 100

    def get_page_size(self, request):
        if self.page_size_query_param and self.page_size_query_param in request.query_params:
            raw_value = request.query_params.get(self.page_size_query_param, '').strip()
            if raw_value == '':
                return self.page_size
            try:
                parsed = int(raw_value)
            except (TypeError, ValueError) as exc:
                raise ValidationError({'page_size': ['page_size must be a positive integer.']}) from exc
            if parsed <= 0:
                raise ValidationError({'page_size': ['page_size must be a positive integer.']})
            return min(parsed, self.max_page_size)
        return self.page_size


class LinkSerializer(serializers.ModelSerializer):
    """Read representation of ShortenedLink using annotated click totals when available."""

    total_clicks = serializers.SerializerMethodField()
    short_url = serializers.SerializerMethodField()

    class Meta:
        model = ShortenedLink
        fields = [
            'id',
            'original_url',
            'short_code',
            'custom_alias',
            'title',
            'is_active',
            'created_at',
            'expires_at',
            'short_url',
            'total_clicks',
        ]
        read_only_fields = ['id', 'short_code', 'created_at', 'short_url', 'total_clicks']

    def get_total_clicks(self, obj):
        # Prefer annotated total_clicks from list querysets to avoid per-row COUNT queries.
        annotated = getattr(obj, 'total_clicks', None)
        if annotated is not None:
            return annotated
        return obj.clicks.count()

    def get_short_url(self, obj):
        request = self.context.get('request')
        code = obj.custom_alias or obj.short_code
        if request:
            return request.build_absolute_uri(f'/{code}/')
        return f'/{code}/'


class _BaseLinkWriteSerializer(serializers.Serializer):
    """Shared field validators for allowlisted link creation and partial update payloads."""

    def validate_original_url(self, value):
        request = self.context.get('request')
        is_safe, safety_error = validate_url_safety(
            value,
            request=request,
            max_length=MAX_URL_LENGTH,
        )
        if not is_safe:
            raise serializers.ValidationError(safety_error)
        return value.strip()

    def validate_custom_alias(self, value):
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        is_valid, alias_error = validate_alias(cleaned)
        if not is_valid:
            raise serializers.ValidationError(alias_error)
        return cleaned

    def validate_title(self, value):
        if value is None:
            return ''
        return value.strip()

    def validate_expires_at(self, value):
        if value is None:
            return None
        candidate = value
        if timezone.is_naive(candidate):
            candidate = timezone.make_aware(candidate, dt_timezone.utc)
        if candidate <= timezone.now():
            raise serializers.ValidationError('Expiration time must be in the future.')
        return candidate


class LinkCreateSerializer(_BaseLinkWriteSerializer):
    """Allowlisted input schema for POST /api/links/."""

    # Preserve raw control characters until validate_url_safety inspects them.
    original_url = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=False,
    )
    custom_alias = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        default=None,
        trim_whitespace=True,
    )
    title = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        max_length=255,
        default='',
    )
    expires_at = serializers.DateTimeField(
        required=False,
        allow_null=True,
        default=None,
    )


class LinkUpdateSerializer(_BaseLinkWriteSerializer):
    """Allowlisted partial update schema for PATCH /api/links/<identifier>/."""

    # Omit field defaults on PATCH so absent keys do not overwrite existing values.
    original_url = serializers.CharField(
        required=False,
        allow_blank=False,
        trim_whitespace=False,
    )
    custom_alias = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        trim_whitespace=True,
    )
    title = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        max_length=255,
    )
    expires_at = serializers.DateTimeField(
        required=False,
        allow_null=True,
    )
    is_active = serializers.BooleanField(required=False)


class AISuggestRequestSerializer(serializers.Serializer):
    """Validated input schema for POST /api/links/ai-suggest/."""

    url = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=False,
    )
    hint = serializers.CharField(
        required=False,
        allow_null=True,
        allow_blank=True,
        max_length=200,
        default='',
        trim_whitespace=False,
    )

    def validate_url(self, value):
        request = self.context.get('request')
        is_safe, safety_error = validate_url_safety(
            value,
            request=request,
            max_length=MAX_URL_LENGTH,
        )
        if not is_safe:
            raise serializers.ValidationError(safety_error)
        return value.strip()

    def validate_hint(self, value):
        if value is None:
            return ''
        return ''.join(ch for ch in value if ord(ch) >= 32 and ord(ch) != 127).strip()
