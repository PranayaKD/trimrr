"""DRF authentication backend for revocable X-API-Key developer credentials."""
from datetime import timedelta
import hashlib
import hmac

from django.utils import timezone
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from accounts.models import APIKey


class APIKeyAuthentication(BaseAuthentication):
    """Authenticate requests carrying a valid active X-API-Key header."""

    keyword = 'API-Key'

    def authenticate(self, request):
        raw_key = request.META.get('HTTP_X_API_KEY')
        if raw_key is None or not raw_key.strip():
            return None

        raw_key = raw_key.strip()
        if not raw_key.isascii():
            raise AuthenticationFailed('Invalid or revoked API key.')

        # Key format: tm_live_<8hex>_<urlsafe_secret>
        parts = raw_key.split('_', 3)
        if (
            len(parts) != 4
            or parts[0] != 'tm'
            or parts[1] != 'live'
            or not parts[2]
            or not parts[3]
        ):
            raise AuthenticationFailed('Invalid or revoked API key.')

        prefix = f'{parts[0]}_{parts[1]}_{parts[2]}'
        if len(prefix) > 20:
            raise AuthenticationFailed('Invalid or revoked API key.')

        api_key = (
            APIKey.objects.select_related('owner')
            .filter(prefix=prefix, is_active=True)
            .first()
        )
        if api_key is None or api_key.revoked_at is not None:
            raise AuthenticationFailed('Invalid or revoked API key.')

        candidate_hash = hashlib.sha256(raw_key.encode('utf-8')).hexdigest()
        if not hmac.compare_digest(api_key.key_hash, candidate_hash):
            raise AuthenticationFailed('Invalid or revoked API key.')

        if not api_key.owner.is_active:
            raise AuthenticationFailed('User account is inactive.')

        # Throttle last_used_at writes to avoid row-lock contention on bursts.
        now = timezone.now()
        if api_key.last_used_at is None or (now - api_key.last_used_at) > timedelta(seconds=60):
            APIKey.objects.filter(pk=api_key.pk).update(last_used_at=now)
            api_key.last_used_at = now

        return (api_key.owner, api_key)

    def authenticate_header(self, request):
        return self.keyword
