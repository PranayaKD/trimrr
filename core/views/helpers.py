"""Backwards-compatible re-exports for core.services.cache and core.services.validation."""
from core.services.cache import (
    invalidate_link_cache,
    invalidate_link_keys,
    safe_cache_delete,
    safe_cache_get,
    safe_cache_incr,
    safe_cache_set,
)
from core.services.validation import (
    ALIAS_PATTERN,
    BLOCKED_EXTENSIONS,
    BLOCKED_KEYWORDS,
    RESERVED_SLUGS,
    get_client_ip,
    is_self_referencing_url,
    validate_alias,
    validate_url_safety,
)

__all__ = [
    'ALIAS_PATTERN',
    'BLOCKED_EXTENSIONS',
    'BLOCKED_KEYWORDS',
    'RESERVED_SLUGS',
    'get_client_ip',
    'invalidate_link_cache',
    'invalidate_link_keys',
    'is_self_referencing_url',
    'safe_cache_delete',
    'safe_cache_get',
    'safe_cache_incr',
    'safe_cache_set',
    'validate_alias',
    'validate_url_safety',
]
