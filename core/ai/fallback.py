"""Shared alias sanitization and deterministic fallback generator for AI suggestions."""
from collections.abc import Iterable
import hashlib
import html
import re
from urllib.parse import urlparse

from core.ai.schemas import AISuggestOutput
from core.services.validation import ALIAS_PATTERN, BLOCKED_KEYWORDS, RESERVED_SLUGS

_HTML_TAG_RE = re.compile(r'<[^>]+>')
_NON_SLUG_CHAR_RE = re.compile(r'[^a-z0-9]+')
_GENERIC_HOST_TOKENS = frozenset({'www', 'm', 'amp', 'app', 'com', 'org', 'net', 'io', 'co', 'in'})
_GENERIC_PATH_TOKENS = frozenset({'en', 'us', 'index', 'html', 'htm', 'php', 'aspx', 'page', 'pages'})


def sanitize_plain_text(value: str, max_len: int = 255) -> str:
    """Strip HTML tags and control characters from untrusted or generated titles."""
    unescaped = html.unescape(str(value or ''))
    no_tags = _HTML_TAG_RE.sub(' ', unescaped)
    no_ctrl = ''.join(ch if (ord(ch) >= 32 and ord(ch) != 127) else ' ' for ch in no_tags)
    collapsed = ' '.join(no_ctrl.split())
    if len(collapsed) > max_len:
        return collapsed[:max_len].rstrip()
    return collapsed


def normalize_slug_candidate(raw: str) -> str:
    """Normalize arbitrary text into a lowercase hyphenated slug up to 50 chars."""
    cleaned = _NON_SLUG_CHAR_RE.sub('-', str(raw or '').lower()).strip('-')
    if len(cleaned) > 50:
        cleaned = cleaned[:50].strip('-')
    return cleaned


def is_candidate_allowed(slug: str, existing_taken: set[str] | frozenset[str] | None = None) -> bool:
    """Enforce ALIAS_PATTERN, reserved routes, safety keywords, and collision checks."""
    if not slug or not ALIAS_PATTERN.fullmatch(slug):
        return False
    lowered = slug.lower()
    if lowered in RESERVED_SLUGS:
        return False
    if any(kw in lowered for kw in BLOCKED_KEYWORDS):
        return False
    if existing_taken and lowered in existing_taken:
        return False
    return True


def filter_valid_suggestions(
    candidates: Iterable[str],
    existing_taken: set[str] | frozenset[str] | None = None,
    limit: int = 5,
) -> list[str]:
    """Normalize, deduplicate, and filter slug candidates against safety/collision rules."""
    accepted: list[str] = []
    seen: set[str] = set()
    for raw in candidates:
        slug = normalize_slug_candidate(raw)
        if not is_candidate_allowed(slug, existing_taken=existing_taken):
            continue
        if slug in seen:
            continue
        seen.add(slug)
        accepted.append(slug)
        if len(accepted) >= limit:
            break
    return accepted


def _infer_category(hostname: str, path: str, hint: str) -> str:
    combined = f'{hostname} {path} {hint}'.lower()
    if any(tok in combined for tok in ('docs', 'readthedocs', 'wiki', 'guide', 'manual', 'tutorial')):
        return 'documentation'
    if any(tok in combined for tok in ('github', 'gitlab', 'pypi', 'npm', 'api', 'dev', 'code', 'sdk')):
        return 'engineering'
    if any(tok in combined for tok in ('utm', 'campaign', 'promo', 'launch', 'newsletter', 'blog')):
        return 'marketing'
    if any(tok in combined for tok in ('shop', 'store', 'cart', 'buy', 'price', 'checkout', 'deal')):
        return 'commerce'
    if any(tok in combined for tok in ('youtube', 'youtu', 'vimeo', 'video', 'podcast', 'spotify')):
        return 'media'
    if any(tok in combined for tok in ('product', 'feature', 'release', 'pricing', 'platform')):
        return 'product'
    return 'other'


def _extract_tokens(url: str, hint: str) -> tuple[str, list[str], list[str]]:
    parsed = urlparse(url)
    host = (parsed.hostname or '').lower()
    host_parts = [
        p for p in _NON_SLUG_CHAR_RE.sub(' ', host).split()
        if p and p not in _GENERIC_HOST_TOKENS and len(p) >= 2
    ]
    path_parts = [
        p for p in _NON_SLUG_CHAR_RE.sub(' ', parsed.path or '').split()
        if p and p not in _GENERIC_PATH_TOKENS and len(p) >= 2
    ]
    hint_parts = [
        p for p in _NON_SLUG_CHAR_RE.sub(' ', hint or '').split()
        if p and len(p) >= 2
    ]
    primary_host = host_parts[0] if host_parts else 'link'
    return primary_host, path_parts, hint_parts


def generate_deterministic_suggestions(
    url: str,
    hint: str = '',
    existing_taken: set[str] | frozenset[str] | None = None,
    count: int = 4,
) -> AISuggestOutput:
    """Produce 3..5 valid non-colliding fallback slugs, title, and category without network calls."""
    target_count = max(3, min(int(count or 4), 5))
    parsed = urlparse(url)
    primary_host, path_parts, hint_parts = _extract_tokens(url, hint)
    taken = {item.lower() for item in (existing_taken or ())}

    raw_candidates: list[str] = []
    if hint_parts and host_parts_ok(primary_host):
        raw_candidates.append('-'.join(hint_parts[:3]))
        raw_candidates.append(f'{primary_host}-{"-".join(hint_parts[:2])}')
    if path_parts:
        raw_candidates.append(f'{primary_host}-{"-".join(path_parts[:2])}')
        raw_candidates.append('-'.join(path_parts[:3]))
        if len(path_parts) > 1:
            raw_candidates.append(f'{primary_host}-{path_parts[-1]}')
    if primary_host != 'link':
        raw_candidates.append(f'{primary_host}-link')
        raw_candidates.append(f'go-{primary_host}')

    suggestions = filter_valid_suggestions(raw_candidates, existing_taken=taken, limit=target_count)

    base = suggestions[0] if suggestions else normalize_slug_candidate(f'{primary_host}-url')
    if not is_candidate_allowed(base, existing_taken=None):
        base = 'trimrr-link'

    # Deterministically expand until target_count unique valid slugs exist even under collisions.
    seed_digest = hashlib.sha256(f'{url}|{hint}'.encode('utf-8')).hexdigest()
    counter = 1
    while len(suggestions) < target_count:
        suffix = f'{seed_digest[:3]}{counter}'
        prefix = base[: max(3, 50 - len(suffix) - 1)].strip('-')
        candidate = f'{prefix}-{suffix}'
        if is_candidate_allowed(candidate, existing_taken=taken) and candidate not in suggestions:
            suggestions.append(candidate)
        else:
            alt = f'go-{seed_digest[:4]}{counter}'
            if is_candidate_allowed(alt, existing_taken=taken) and alt not in suggestions:
                suggestions.append(alt)
        counter += 1

    title_words = [w.capitalize() for w in (hint_parts[:4] or path_parts[:4])]
    host_display = (parsed.hostname or 'Link').removeprefix('www.')
    if title_words:
        raw_title = f"{host_display}: {' '.join(title_words)}"
    else:
        raw_title = f'Resource at {host_display}'
    suggested_title = sanitize_plain_text(raw_title, max_len=255) or 'Shortened Link'

    category = _infer_category(parsed.hostname or '', parsed.path or '', hint)
    return AISuggestOutput(
        suggestions=suggestions[:5],
        suggested_title=suggested_title,
        category=category,
    )


def host_parts_ok(token: str) -> bool:
    return bool(token and not any(kw in token for kw in BLOCKED_KEYWORDS))
