"""Hot-path link resolution with cache-hit expiration enforcement."""
from dataclasses import dataclass
import time

from django.db.models import Q
from django.utils import timezone

from core.models import ShortenedLink
from core.services.cache import (
    invalidate_link_keys,
    link_cache_key,
    safe_cache_get,
    safe_cache_set,
)

DEFAULT_REDIRECT_CACHE_TTL = 86400


@dataclass(frozen=True)
class RedirectResult:
    """Outcome of resolving a short_code or custom_alias for HTTP redirect."""

    status: str
    original_url: str | None = None
    http_status: int = 200
    short_code: str | None = None


def resolve_redirect_target(identifier):
    """Resolve a short code or custom alias via cache then DB, enforcing expiry on both paths."""
    cache_key = link_cache_key(identifier)
    cached = safe_cache_get(cache_key)

    if isinstance(cached, dict) and cached.get('original_url'):
        expires_at_ts = cached.get('expires_at_ts')
        short_code = cached.get('short_code')
        custom_alias = cached.get('custom_alias')
        if expires_at_ts is not None and time.time() >= expires_at_ts:
            invalidate_link_keys([short_code, custom_alias, identifier])
            return RedirectResult(status='expired', http_status=410, short_code=short_code)
        return RedirectResult(
            status='ok',
            original_url=cached['original_url'],
            http_status=302,
            short_code=short_code or identifier,
        )

    link = (
        ShortenedLink.objects
        .filter(Q(short_code=identifier) | Q(custom_alias=identifier), is_active=True)
        .only('id', 'original_url', 'short_code', 'custom_alias', 'expires_at')
        .first()
    )

    if not link:
        return RedirectResult(status='not_found', http_status=404)

    now = timezone.now()
    if link.expires_at is not None and link.expires_at <= now:
        invalidate_link_keys([link.short_code, link.custom_alias, identifier])
        return RedirectResult(status='expired', http_status=410, short_code=link.short_code)

    if link.expires_at is not None:
        remaining = int((link.expires_at - now).total_seconds())
        ttl = min(DEFAULT_REDIRECT_CACHE_TTL, max(1, remaining))
        expires_at_ts = link.expires_at.timestamp()
    else:
        ttl = DEFAULT_REDIRECT_CACHE_TTL
        expires_at_ts = None

    payload = {
        'original_url': link.original_url,
        'expires_at_ts': expires_at_ts,
        'short_code': link.short_code,
        'custom_alias': link.custom_alias,
    }
    safe_cache_set(link_cache_key(link.short_code), payload, timeout=ttl)
    if link.custom_alias:
        safe_cache_set(link_cache_key(link.custom_alias), payload, timeout=ttl)

    return RedirectResult(
        status='ok',
        original_url=link.original_url,
        http_status=302,
        short_code=link.short_code,
    )
