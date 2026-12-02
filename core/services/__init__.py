"""Core domain services package."""
import importlib

from core.services.cache import (
    invalidate_link_cache,
    invalidate_link_keys,
    link_cache_key,
    safe_cache_delete,
    safe_cache_get,
    safe_cache_incr,
    safe_cache_set,
)
from core.services.validation import (
    ALIAS_PATTERN,
    BLOCKED_EXTENSIONS,
    BLOCKED_KEYWORDS,
    MAX_URL_LENGTH,
    RESERVED_SLUGS,
    get_client_ip,
    is_ip_blocked,
    is_self_referencing_url,
    validate_alias,
    validate_url_safety,
)

_SUBMODULES = frozenset({'cache', 'validation', 'links', 'redirect'})
_LAZY_LINK_EXPORTS = frozenset({
    'FREE_MONTHLY_LINK_LIMIT',
    'GUEST_LINK_LIMIT',
    'GuestLimitError',
    'LinkConflictError',
    'LinkServiceError',
    'LinkValidationError',
    'QuotaExceededError',
    'create_authenticated_link',
    'create_guest_link',
    'current_utc_month_start',
    'deactivate_owned_link',
    'delete_owned_link',
    'get_owned_link',
    'get_user_quota_status',
    'normalize_custom_alias',
    'update_owned_link',
})
_LAZY_REDIRECT_EXPORTS = frozenset({
    'DEFAULT_REDIRECT_CACHE_TTL',
    'RedirectResult',
    'resolve_redirect_target',
})


def __getattr__(name):
    """Lazily resolve model-backed submodules and exports so pure helpers import pre-setup."""
    if name in _SUBMODULES:
        return importlib.import_module(f'.{name}', __name__)
    if name in _LAZY_LINK_EXPORTS:
        module = importlib.import_module('.links', __name__)
        return getattr(module, name)
    if name in _LAZY_REDIRECT_EXPORTS:
        module = importlib.import_module('.redirect', __name__)
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    'ALIAS_PATTERN',
    'BLOCKED_EXTENSIONS',
    'BLOCKED_KEYWORDS',
    'DEFAULT_REDIRECT_CACHE_TTL',
    'FREE_MONTHLY_LINK_LIMIT',
    'GUEST_LINK_LIMIT',
    'GuestLimitError',
    'LinkConflictError',
    'LinkServiceError',
    'LinkValidationError',
    'MAX_URL_LENGTH',
    'QuotaExceededError',
    'RESERVED_SLUGS',
    'RedirectResult',
    'create_authenticated_link',
    'create_guest_link',
    'current_utc_month_start',
    'deactivate_owned_link',
    'delete_owned_link',
    'get_client_ip',
    'get_owned_link',
    'get_user_quota_status',
    'invalidate_link_cache',
    'invalidate_link_keys',
    'is_ip_blocked',
    'is_self_referencing_url',
    'link_cache_key',
    'normalize_custom_alias',
    'resolve_redirect_target',
    'safe_cache_delete',
    'safe_cache_get',
    'safe_cache_incr',
    'safe_cache_set',
    'update_owned_link',
    'validate_alias',
    'validate_url_safety',
]
