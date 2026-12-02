"""DRF serializers for account registration, profile management, API keys, and auth recovery."""
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models.functions import Lower
from rest_framework import serializers

from accounts.models import APIKey
from accounts.services import (
    AccountValidationError,
    find_user_by_email_ci,
    hash_token,
    normalize_email,
    register_user,
)
from payments.models import Subscription

User = get_user_model()


class RegisterSerializer(serializers.Serializer):
    """Validate and register a new user account with CI-unique email."""

    first_name = serializers.CharField(
        required=True,
        allow_blank=False,
        max_length=150,
        trim_whitespace=True,
    )
    email = serializers.EmailField(
        required=True,
        allow_blank=False,
        max_length=254,
    )
    password = serializers.CharField(
        write_only=True,
        required=True,
        allow_blank=False,
        style={'input_type': 'password'},
    )
    password2 = serializers.CharField(
        write_only=True,
        required=True,
        allow_blank=False,
        style={'input_type': 'password'},
    )

    def validate_first_name(self, value):
        clean_name = value.strip()
        if not clean_name:
            raise serializers.ValidationError('First name cannot be blank.')
        return clean_name

    def validate_email(self, value):
        normalized = normalize_email(value)
        if find_user_by_email_ci(normalized) is not None:
            raise serializers.ValidationError('Email already registered.')
        return normalized

    def validate(self, attrs):
        if attrs['password'] != attrs['password2']:
            raise serializers.ValidationError({'password2': ['Passwords do not match.']})

        normalized_email = attrs['email']
        username = (
            normalized_email
            if len(normalized_email) <= 150
            else f'u_{hash_token(normalized_email)[:24]}'
        )
        candidate = User(
            username=username,
            email=normalized_email,
            first_name=attrs['first_name'],
        )
        try:
            validate_password(attrs['password'], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({'password': list(exc.messages)})

        return attrs

    def create(self, validated_data):
        try:
            return register_user(
                first_name=validated_data['first_name'],
                email=validated_data['email'],
                password=validated_data['password'],
            )
        except AccountValidationError as exc:
            raise serializers.ValidationError(
                exc.details or {'non_field_errors': [exc.message]}
            )


class ProfileSerializer(serializers.ModelSerializer):
    """Read-only representation of user profile and subscription status."""

    plan = serializers.SerializerMethodField()
    is_pro_active = serializers.SerializerMethodField()
    current_period_end = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'first_name',
            'last_name',
            'email',
            'plan',
            'is_pro_active',
            'current_period_end',
        ]
        read_only_fields = [
            'id',
            'username',
            'plan',
            'is_pro_active',
            'current_period_end',
        ]

    def _get_subscription(self, obj):
        cache = getattr(self, '_subscription_cache', None)
        if cache is None:
            cache = {}
            self._subscription_cache = cache
        if obj.pk not in cache:
            cache[obj.pk] = Subscription.objects.filter(user=obj).first()
        return cache[obj.pk]

    def get_plan(self, obj):
        sub = self._get_subscription(obj)
        if sub is None:
            return 'free'
        return 'pro' if sub.is_pro_active else 'free'

    def get_is_pro_active(self, obj):
        sub = self._get_subscription(obj)
        return bool(sub and sub.is_pro_active)

    def get_current_period_end(self, obj):
        sub = self._get_subscription(obj)
        if sub is None or sub.current_period_end is None:
            return None
        return serializers.DateTimeField().to_representation(sub.current_period_end)


class ProfileUpdateSerializer(serializers.Serializer):
    """Allowlisted partial profile update payload."""

    first_name = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=150,
        trim_whitespace=True,
    )
    last_name = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=150,
        trim_whitespace=True,
    )
    email = serializers.EmailField(
        required=False,
        allow_blank=False,
        max_length=254,
    )

    def validate_email(self, value):
        normalized = normalize_email(value)
        user = self.context.get('user')
        qs = (
            User.objects.alias(email_ci=Lower('email'))
            .filter(email_ci=normalized)
            .exclude(email='')
        )
        if user is not None:
            qs = qs.exclude(pk=user.pk)
        if qs.exists():
            raise serializers.ValidationError('Email already in use by another account.')
        return normalized


class AccountDeleteSerializer(serializers.Serializer):
    """Require explicit confirmation string before deleting an account."""

    confirmation = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=False,
    )

    def validate_confirmation(self, value):
        if value != 'DELETE':
            raise serializers.ValidationError('Confirmation must be exactly "DELETE".')
        return value


class APIKeyCreateSerializer(serializers.Serializer):
    """Validate developer API key creation input."""

    name = serializers.CharField(
        required=True,
        allow_blank=False,
        max_length=100,
        trim_whitespace=True,
    )

    def validate_name(self, value):
        clean_name = value.strip()
        if not clean_name or len(clean_name) > 100:
            raise serializers.ValidationError(
                'API key name must be between 1 and 100 characters.'
            )
        return clean_name


class APIKeySerializer(serializers.ModelSerializer):
    """Metadata representation of a developer API key without key_hash."""

    class Meta:
        model = APIKey
        fields = [
            'id',
            'name',
            'prefix',
            'is_active',
            'created_at',
            'last_used_at',
            'revoked_at',
        ]
        read_only_fields = fields


class APIKeyCreateResponseSerializer(serializers.ModelSerializer):
    """Creation response exposing the plaintext api_key once."""

    api_key = serializers.SerializerMethodField()

    class Meta:
        model = APIKey
        fields = [
            'id',
            'name',
            'prefix',
            'api_key',
            'is_active',
            'created_at',
        ]
        read_only_fields = fields

    def get_api_key(self, obj):
        return self.context['raw_key']


class APIKeyRevokeSerializer(serializers.ModelSerializer):
    """Response payload for API key revocation."""

    class Meta:
        model = APIKey
        fields = ['id', 'prefix', 'is_active', 'revoked_at']
        read_only_fields = fields


class ForgotPasswordSerializer(serializers.Serializer):
    """Validate email address format for password reset requests."""

    email = serializers.EmailField(
        required=True,
        allow_blank=False,
        max_length=254,
    )

    def validate_email(self, value):
        return normalize_email(value)


class ResetPasswordSerializer(serializers.Serializer):
    """Validate password reset token and new password payload."""

    token = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
    )
    password = serializers.CharField(
        write_only=True,
        required=True,
        allow_blank=False,
        style={'input_type': 'password'},
    )


class LogoutSerializer(serializers.Serializer):
    """Validate refresh token payload for JWT blacklisting on logout."""

    refresh = serializers.CharField(
        required=True,
        allow_blank=False,
        trim_whitespace=True,
    )
