"""Resilient cache operations and dual-key redirect cache invalidation."""
from django.core.cache import cache


def link_cache_key(code):
    """Return the canonical redirect cache key for a short code or custom alias."""
    return f"link:{code}"


def safe_cache_get(key, default=None):
    """Get a value from cache, returning default if the cache backend fails."""
    try:
        return cache.get(key, default)
    except Exception:
        return default


def safe_cache_set(key, value, timeout=86400):
    """Set a value in cache, silently ignoring backend errors."""
    try:
        cache.set(key, value, timeout=timeout)
    except Exception:
        pass


def safe_cache_delete(key):
    """Delete a key from cache, silently ignoring backend errors."""
    try:
        cache.delete(key)
    except Exception:
        pass


def safe_cache_incr(key, delta=1, timeout=86400):
    """Increment a numeric cache key, seeding it if absent, or return None on backend error."""
    try:
        if cache.add(key, delta, timeout=timeout):
            return delta
        return cache.incr(key, delta)
    except ValueError:
        # Handle key expiration between add() and incr().
        try:
            if cache.add(key, delta, timeout=timeout):
                return delta
            return cache.incr(key, delta)
        except Exception:
            return None
    except Exception:
        return None


def invalidate_link_keys(codes):
    """Delete redirect cache entries for every non-empty code or alias in codes."""
    seen = set()
    for code in codes or ():
        if code and code not in seen:
            seen.add(code)
            safe_cache_delete(link_cache_key(code))


def invalidate_link_cache(link, previous_alias=None):
    """Evict short_code, current custom_alias, and changed previous_alias from cache."""
    current_alias = getattr(link, 'custom_alias', None)
    codes = [getattr(link, 'short_code', None), current_alias]
    if previous_alias and previous_alias != current_alias:
        codes.append(previous_alias)
    invalidate_link_keys(codes)
