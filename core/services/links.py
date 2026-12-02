"""Domain services for atomic link creation, monthly/guest quotas, updates, and deletion."""
from datetime import timezone as dt_timezone
import hashlib

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone

from core.models import MonthlyLinkUsage, ShortenedLink
from core.services.cache import invalidate_link_cache, invalidate_link_keys, safe_cache_get, safe_cache_incr
from core.services.validation import get_client_ip, validate_alias, validate_url_safety
from payments.models import Subscription

FREE_MONTHLY_LINK_LIMIT = 15
GUEST_LINK_LIMIT = 2
_GUEST_CAP_TTL_SECONDS = 86400


class LinkServiceError(Exception):
    """Base error raised by link domain services and mapped by api_exception_handler."""

    status_code = 400
    error_code = 'validation_error'

    def __init__(self, message, details=None):
        self.details = details if isinstance(details, dict) else {}
        super().__init__(message)


class LinkValidationError(LinkServiceError):
    status_code = 400
    error_code = 'validation_error'


class LinkConflictError(LinkServiceError):
    status_code = 409
    error_code = 'conflict'


class QuotaExceededError(LinkServiceError):
    status_code = 403
    error_code = 'quota_exceeded'


class GuestLimitError(LinkServiceError):
    status_code = 403
    error_code = 'quota_exceeded'


def current_utc_month_start():
    """Return the first date of the current UTC calendar month."""
    return timezone.now().astimezone(dt_timezone.utc).date().replace(day=1)


def normalize_custom_alias(custom_alias):
    """Normalize empty or whitespace-only custom aliases to None for NULL uniqueness."""
    if custom_alias is None:
        return None
    if not isinstance(custom_alias, str):
        raise LinkValidationError("Alias must be a string.", details={'custom_alias': ["Alias must be a string."]})
    cleaned = custom_alias.strip()
    return cleaned or None


def _validate_title(title):
    """Trim and bound optional link title to ShortenedLink.title max_length."""
    if title is None:
        return ''
    if not isinstance(title, str):
        raise LinkValidationError("Title must be a string.", details={'title': ["Title must be a string."]})
    cleaned = title.strip()
    if len(cleaned) > 255:
        raise LinkValidationError(
            "Title must not exceed 255 characters.",
            details={'title': ["Title must not exceed 255 characters."]},
        )
    return cleaned


def _validate_expires_at(expires_at):
    """Ensure optional expiration timestamp is timezone-aware and strictly in the future."""
    if expires_at is None:
        return None
    candidate = expires_at
    if timezone.is_naive(candidate):
        candidate = timezone.make_aware(candidate, dt_timezone.utc)
    if candidate <= timezone.now():
        raise LinkValidationError(
            "Expiration time must be in the future.",
            details={'expires_at': ["Expiration time must be in the future."]},
        )
    return candidate


def _guest_ip_cache_key(request):
    """Build hashed cache key for anonymous link creation IP enforcement."""
    client_ip = get_client_ip(request)
    if not client_ip:
        return None
    digest = hashlib.sha256(client_ip.encode('utf-8')).hexdigest()
    return f"guest_cap:{digest}"


def create_authenticated_link(
    user,
    original_url,
    custom_alias=None,
    title='',
    expires_at=None,
    request=None,
):
    """Validate inputs, enforce atomic Free/Pro monthly quota, and create an owned link."""
    cleaned_url = original_url.strip() if isinstance(original_url, str) else original_url
    is_safe, safety_error = validate_url_safety(cleaned_url, request=request)
    if not is_safe:
        raise LinkValidationError(safety_error, details={'original_url': [safety_error]})

    normalized_alias = normalize_custom_alias(custom_alias)
    is_valid_alias, alias_error = validate_alias(normalized_alias)
    if not is_valid_alias:
        raise LinkValidationError(alias_error, details={'custom_alias': [alias_error]})

    cleaned_title = _validate_title(title)
    validated_expires_at = _validate_expires_at(expires_at)

    utc_month = current_utc_month_start()

    with transaction.atomic():
        # Acyclic lock order: Subscription -> MonthlyLinkUsage -> insert ShortenedLink.
        sub, _ = Subscription.objects.select_for_update().get_or_create(
            user=user,
            defaults={'plan': 'free'},
        )
        usage, _ = MonthlyLinkUsage.objects.select_for_update().get_or_create(
            user=user,
            utc_month=utc_month,
            defaults={'created_count': 0},
        )

        if not sub.is_pro_active and usage.created_count >= FREE_MONTHLY_LINK_LIMIT:
            raise QuotaExceededError(
                f"Free plan monthly limit of {FREE_MONTHLY_LINK_LIMIT} links reached. Upgrade to Pro for unlimited links.",
                details={
                    'monthly_links_used': usage.created_count,
                    'monthly_links_limit': FREE_MONTHLY_LINK_LIMIT,
                },
            )

        if normalized_alias:
            alias_taken = ShortenedLink.objects.filter(
                Q(short_code=normalized_alias) | Q(custom_alias=normalized_alias)
            ).exists()
            if alias_taken:
                raise LinkConflictError(
                    f"Alias '{normalized_alias}' is already taken.",
                    details={'custom_alias': [f"Alias '{normalized_alias}' is already taken."]},
                )

        short_code = ShortenedLink.generate_code()
        try:
            link = ShortenedLink.objects.create(
                owner=user,
                original_url=cleaned_url,
                short_code=short_code,
                custom_alias=normalized_alias,
                title=cleaned_title,
                expires_at=validated_expires_at,
            )
        except IntegrityError as exc:
            raise LinkConflictError(
                "Alias or short code is already taken. Please try again.",
                details={'custom_alias': ["Alias is already taken."]},
            ) from exc

        usage.created_count += 1
        usage.save(update_fields=['created_count', 'updated_at'])

    return link


def create_guest_link(
    request,
    original_url,
    custom_alias=None,
    title='',
    expires_at=None,
):
    """Enforce guest-only restrictions and create an unowned link."""
    normalized_alias = normalize_custom_alias(custom_alias)
    cleaned_title = _validate_title(title)
    if normalized_alias or cleaned_title or expires_at is not None:
        raise LinkValidationError(
            "Custom aliases, titles, and expiration dates require an account. Please log in or sign up."
        )

    cleaned_url = original_url.strip() if isinstance(original_url, str) else original_url
    is_safe, safety_error = validate_url_safety(cleaned_url, request=request)
    if not is_safe:
        raise LinkValidationError(safety_error, details={'original_url': [safety_error]})

    short_code = ShortenedLink.generate_code()
    try:
        link = ShortenedLink.objects.create(
            owner=None,
            original_url=cleaned_url,
            short_code=short_code,
        )
    except IntegrityError as exc:
        raise LinkConflictError("A collision occurred. Please try again.") from exc

    return link


def build_utm_url(
    base_url,
    utm_source='',
    utm_medium='',
    utm_campaign='',
    utm_term='',
    utm_content='',
):
    """Append non-empty UTM query parameters to a validated destination URL."""
    from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

    parsed = urlparse(base_url)
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    for key, val in (
        ('utm_source', utm_source),
        ('utm_medium', utm_medium),
        ('utm_campaign', utm_campaign),
        ('utm_term', utm_term),
        ('utm_content', utm_content),
    ):
        cleaned = (val or '').strip()
        if cleaned:
            params[key] = cleaned
    return urlunparse(parsed._replace(query=urlencode(params)))


def get_owned_link(identifier, user):
    """Fetch a ShortenedLink matching short_code or custom_alias owned by user, or raise 404."""
    if not user or not getattr(user, 'is_authenticated', False):
        raise Http404("Link not found.")
    return get_object_or_404(
        ShortenedLink,
        Q(short_code=identifier) | Q(custom_alias=identifier),
        owner=user,
    )


def update_owned_link(link, data, request=None):
    """Validate and apply allowlisted field edits to an owned link, then evict redirect caches."""
    if not isinstance(data, dict):
        raise LinkValidationError("Invalid update payload.")

    previous_alias = link.custom_alias
    update_fields = ['updated_at']

    if 'original_url' in data:
        raw_url = data['original_url']
        cleaned_url = raw_url.strip() if isinstance(raw_url, str) else raw_url
        is_safe, safety_error = validate_url_safety(cleaned_url, request=request)
        if not is_safe:
            raise LinkValidationError(safety_error, details={'original_url': [safety_error]})
        link.original_url = cleaned_url
        update_fields.append('original_url')

    if 'custom_alias' in data:
        normalized_alias = normalize_custom_alias(data['custom_alias'])
        is_valid_alias, alias_error = validate_alias(normalized_alias)
        if not is_valid_alias:
            raise LinkValidationError(alias_error, details={'custom_alias': [alias_error]})
        link.custom_alias = normalized_alias
        update_fields.append('custom_alias')

    if 'title' in data:
        link.title = _validate_title(data['title'])
        update_fields.append('title')

    if 'expires_at' in data:
        link.expires_at = _validate_expires_at(data['expires_at'])
        update_fields.append('expires_at')

    if 'is_active' in data:
        is_active_val = data['is_active']
        if not isinstance(is_active_val, bool):
            raise LinkValidationError(
                "is_active must be a boolean.",
                details={'is_active': ["Must be a boolean."]},
            )
        link.is_active = is_active_val
        update_fields.append('is_active')

    with transaction.atomic():
        if 'custom_alias' in update_fields and link.custom_alias:
            alias_taken = (
                ShortenedLink.objects
                .filter(Q(short_code=link.custom_alias) | Q(custom_alias=link.custom_alias))
                .exclude(pk=link.pk)
                .exists()
            )
            if alias_taken:
                raise LinkConflictError(
                    f"Alias '{link.custom_alias}' is already taken.",
                    details={'custom_alias': [f"Alias '{link.custom_alias}' is already taken."]},
                )

        try:
            link.save(update_fields=update_fields)
        except IntegrityError as exc:
            raise LinkConflictError(
                "Alias is already taken.",
                details={'custom_alias': ["Alias is already taken."]},
            ) from exc

    invalidate_link_cache(link, previous_alias=previous_alias)
    return link


def deactivate_owned_link(link):
    """Deactivate a link and evict redirect caches without decrementing monthly creation quota."""
    with transaction.atomic():
        if link.is_active:
            link.is_active = False
            link.save(update_fields=['is_active', 'updated_at'])
    invalidate_link_cache(link)
    return link


def delete_owned_link(link):
    """Hard-delete a link and evict redirect caches without decrementing monthly creation quota."""
    codes = [link.short_code, link.custom_alias]
    with transaction.atomic():
        link.delete()
    invalidate_link_keys(codes)


def get_user_quota_status(user):
    """Return plan entitlement and current UTC-month link usage summary for user."""
    sub = Subscription.objects.filter(user=user).first()
    is_pro = bool(sub and sub.is_pro_active)
    usage = (
        MonthlyLinkUsage.objects
        .filter(user=user, utc_month=current_utc_month_start())
        .only('created_count')
        .first()
    )
    monthly_links_used = usage.created_count if usage else 0
    return {
        'plan': 'pro' if is_pro else 'free',
        'is_pro_active': is_pro,
        'current_period_end': sub.current_period_end if sub else None,
        'monthly_links_used': monthly_links_used,
        'monthly_links_limit': None if is_pro else FREE_MONTHLY_LINK_LIMIT,
    }
