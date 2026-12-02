"""Domain services for user accounts, API keys, password resets, and token lifecycle."""
from datetime import timedelta
import hashlib
import logging
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.contrib.sessions.models import Session
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models.functions import Lower
from django.http import Http404
from django.utils import timezone

from accounts.models import APIKey, PasswordResetToken

logger = logging.getLogger('trimrr.accounts')

PASSWORD_RESET_TTL = timedelta(minutes=15)


class AccountValidationError(Exception):
    """Domain validation error rendered into the standard 400 API error envelope."""

    status_code = 400
    error_code = 'validation_error'

    def __init__(self, message, details=None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


def normalize_email(email: str) -> str:
    """Normalize email addresses consistently across reads and writes."""
    if not isinstance(email, str):
        return ''
    return email.strip().lower()


def hash_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest of a raw secret token."""
    return hashlib.sha256(raw_token.encode('utf-8')).hexdigest()


def find_user_by_email_ci(email: str):
    """Lookup a user by normalized email using the idx_auth_user_email_ci_unique index."""
    normalized = normalize_email(email)
    if not normalized:
        return None
    User = get_user_model()
    # Include exclude(email='') so PostgreSQL matches the partial index predicate.
    return (
        User.objects.alias(email_ci=Lower('email'))
        .filter(email_ci=normalized)
        .exclude(email='')
        .order_by('id')
        .first()
    )


def _sync_primary_email_address(user, normalized_email: str) -> None:
    """Keep django-allauth EmailAddress aligned with auth_user.email."""
    from allauth.account.models import EmailAddress

    existing = (
        EmailAddress.objects.alias(email_ci=Lower('email'))
        .filter(user=user, email_ci=normalized_email)
        .first()
    )
    if existing is not None:
        EmailAddress.objects.filter(user=user).exclude(pk=existing.pk).delete()
        fields_to_update = []
        if existing.email != normalized_email:
            existing.email = normalized_email
            fields_to_update.append('email')
        if not existing.primary:
            existing.primary = True
            fields_to_update.append('primary')
        if fields_to_update:
            existing.save(update_fields=fields_to_update)
    else:
        EmailAddress.objects.filter(user=user).delete()
        EmailAddress.objects.create(
            user=user,
            email=normalized_email,
            primary=True,
            verified=False,
        )


def _invalidate_user_sessions(user_id: int) -> None:
    """Delete active database sessions belonging to user_id."""
    target = str(user_id)
    for session in Session.objects.filter(expire_date__gt=timezone.now()).iterator():
        try:
            data = session.get_decoded()
        except Exception:
            continue
        if str(data.get('_auth_user_id')) == target:
            session.delete()


def register_user(first_name: str, email: str, password: str):
    """Create a user with normalized CI-unique email and validated password."""
    clean_first_name = (first_name or '').strip() if isinstance(first_name, str) else ''
    if not clean_first_name or len(clean_first_name) > 150:
        raise AccountValidationError(
            'First name must be between 1 and 150 characters.',
            details={'first_name': ['First name must be between 1 and 150 characters.']},
        )

    normalized_email = normalize_email(email)
    if not normalized_email or len(normalized_email) > 254:
        raise AccountValidationError(
            'Enter a valid email address.',
            details={'email': ['Enter a valid email address.']},
        )
    try:
        validate_email(normalized_email)
    except DjangoValidationError as exc:
        raise AccountValidationError(
            exc.messages[0],
            details={'email': list(exc.messages)},
        )

    if find_user_by_email_ci(normalized_email) is not None:
        raise AccountValidationError(
            'Email already registered.',
            details={'email': ['Email already registered.']},
        )

    if not isinstance(password, str) or not password:
        raise AccountValidationError(
            'Password is required.',
            details={'password': ['Password is required.']},
        )

    User = get_user_model()
    username = (
        normalized_email
        if len(normalized_email) <= 150
        else f'u_{hash_token(normalized_email)[:24]}'
    )
    candidate_user = User(
        username=username,
        email=normalized_email,
        first_name=clean_first_name,
    )
    try:
        validate_password(password, user=candidate_user)
    except DjangoValidationError as exc:
        raise AccountValidationError(
            exc.messages[0],
            details={'password': list(exc.messages)},
        )

    # Keep try outside transaction.atomic() so IntegrityError rolls back the savepoint cleanly.
    try:
        with transaction.atomic():
            user = User.objects.create_user(
                username=username,
                email=normalized_email,
                first_name=clean_first_name,
                password=password,
            )
            _sync_primary_email_address(user, normalized_email)
            return user
    except IntegrityError:
        raise AccountValidationError(
            'Email already registered.',
            details={'email': ['Email already registered.']},
        )


def update_user_profile(user, first_name=None, last_name=None, email=None):
    """Update allowlisted profile fields and sync allauth primary EmailAddress."""
    User = get_user_model()
    update_fields = []
    normalized_email = None
    email_provided = email is not None

    if first_name is not None:
        if not isinstance(first_name, str):
            raise AccountValidationError(
                'Invalid first name.',
                details={'first_name': ['Invalid first name.']},
            )
        clean_first = first_name.strip()
        if len(clean_first) > 150:
            raise AccountValidationError(
                'First name cannot exceed 150 characters.',
                details={'first_name': ['First name cannot exceed 150 characters.']},
            )
        user.first_name = clean_first
        update_fields.append('first_name')

    if last_name is not None:
        if not isinstance(last_name, str):
            raise AccountValidationError(
                'Invalid last name.',
                details={'last_name': ['Invalid last name.']},
            )
        clean_last = last_name.strip()
        if len(clean_last) > 150:
            raise AccountValidationError(
                'Last name cannot exceed 150 characters.',
                details={'last_name': ['Last name cannot exceed 150 characters.']},
            )
        user.last_name = clean_last
        update_fields.append('last_name')

    if email_provided:
        normalized_email = normalize_email(email)
        if not normalized_email or len(normalized_email) > 254:
            raise AccountValidationError(
                'Enter a valid email address.',
                details={'email': ['Enter a valid email address.']},
            )
        try:
            validate_email(normalized_email)
        except DjangoValidationError as exc:
            raise AccountValidationError(
                exc.messages[0],
                details={'email': list(exc.messages)},
            )

        conflict = (
            User.objects.alias(email_ci=Lower('email'))
            .filter(email_ci=normalized_email)
            .exclude(email='')
            .exclude(pk=user.pk)
            .exists()
        )
        if conflict:
            raise AccountValidationError(
                'Email already in use by another account.',
                details={'email': ['Email already in use by another account.']},
            )

        if user.email != normalized_email:
            user.email = normalized_email
            update_fields.append('email')

    try:
        with transaction.atomic():
            if update_fields:
                user.save(update_fields=update_fields)
            if email_provided and normalized_email:
                _sync_primary_email_address(user, normalized_email)
    except IntegrityError:
        raise AccountValidationError(
            'Email already in use by another account.',
            details={'email': ['Email already in use by another account.']},
        )

    return user


def delete_user_account(user) -> None:
    """Purge JWT tokens, sessions, and owned user records, then evict redirect cache."""
    from core.models import ShortenedLink
    from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

    with transaction.atomic():
        link_pairs = list(
            ShortenedLink.objects.filter(owner=user).values_list('short_code', 'custom_alias')
        )
        codes_to_invalidate = [
            code
            for pair in link_pairs
            for code in pair
            if code
        ]
        OutstandingToken.objects.filter(user=user).delete()
        _invalidate_user_sessions(user.pk)
        user.delete()

        if codes_to_invalidate:
            def _evict_cache():
                from core.services.cache import invalidate_link_keys

                invalidate_link_keys(codes_to_invalidate)

            transaction.on_commit(_evict_cache)


def create_api_key(user, name: str):
    """Mint a revocable API key, returning (APIKey, plaintext_key) once."""
    clean_name = name.strip() if isinstance(name, str) else ''
    if not clean_name or len(clean_name) > 100:
        raise AccountValidationError(
            'API key name must be between 1 and 100 characters.',
            details={'name': ['API key name must be between 1 and 100 characters.']},
        )

    for _ in range(5):
        prefix = f'tm_live_{secrets.token_hex(4)}'
        raw_key = f'{prefix}_{secrets.token_urlsafe(32)}'
        key_hash = hash_token(raw_key)
        try:
            with transaction.atomic():
                api_key = APIKey.objects.create(
                    owner=user,
                    name=clean_name,
                    prefix=prefix,
                    key_hash=key_hash,
                    is_active=True,
                )
            return api_key, raw_key
        except IntegrityError:
            continue

    raise AccountValidationError('Could not allocate a unique API key prefix. Please retry.')


def list_api_keys(user):
    """Return all API keys owned by user ordered by active status and creation time."""
    return APIKey.objects.filter(owner=user).order_by('-is_active', '-created_at')


def revoke_api_key(user, key_id: int) -> APIKey:
    """Idempotently revoke an API key owned by user, raising Http404 otherwise."""
    with transaction.atomic():
        api_key = (
            APIKey.objects.select_for_update()
            .filter(pk=key_id, owner=user)
            .first()
        )
        if api_key is None:
            raise Http404('API key not found.')
        if api_key.is_active:
            api_key.is_active = False
            api_key.revoked_at = timezone.now()
            api_key.save(update_fields=['is_active', 'revoked_at'])
        return api_key


def issue_password_reset_token(email: str) -> None:
    """Create a 15-minute single-use password reset token and email PUBLIC_BASE_URL link."""
    user = find_user_by_email_ci(email)
    if user is None or not user.is_active:
        return

    raw_token = secrets.token_urlsafe(32)
    token_digest = hash_token(raw_token)
    now = timezone.now()

    with transaction.atomic():
        PasswordResetToken.objects.filter(
            user=user,
            used_at__isnull=True,
        ).update(used_at=now)
        PasswordResetToken.objects.create(
            user=user,
            token_hash=token_digest,
            expires_at=now + PASSWORD_RESET_TTL,
        )

    base_url = getattr(settings, 'PUBLIC_BASE_URL', 'http://127.0.0.1:8000').rstrip('/')
    reset_link = f'{base_url}/reset-password/?token={raw_token}'
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'Trimrr <noreply@trimrr.co>')

    try:
        send_mail(
            'Reset your Trimrr password',
            (
                'Use the link below to reset your Trimrr password. '
                'This link expires in 15 minutes and can only be used once.\n\n'
                f'{reset_link}\n\n'
                'If you did not request a password reset, you can ignore this email.'
            ),
            from_email,
            [user.email],
            fail_silently=False,
        )
    except Exception:
        logger.exception(
            'Failed to send password reset email for user_id=%s',
            user.pk,
        )


def redeem_password_reset_token(raw_token: str, new_password: str):
    """Atomically validate and consume a reset token, update password, and revoke sessions/JWTs."""
    from rest_framework_simplejwt.token_blacklist.models import (
        BlacklistedToken,
        OutstandingToken,
    )

    token_str = raw_token.strip() if isinstance(raw_token, str) else ''
    if not token_str:
        raise AccountValidationError(
            'Invalid or expired token.',
            details={'token': ['Invalid or expired token.']},
        )
    if not isinstance(new_password, str) or not new_password:
        raise AccountValidationError(
            'Password is required.',
            details={'password': ['Password is required.']},
        )

    token_digest = hash_token(token_str)

    with transaction.atomic():
        now = timezone.now()
        reset_obj = (
            PasswordResetToken.objects.select_for_update()
            .select_related('user')
            .filter(
                token_hash=token_digest,
                used_at__isnull=True,
                expires_at__gt=now,
            )
            .first()
        )
        if reset_obj is None or not reset_obj.user.is_active:
            raise AccountValidationError(
                'Invalid or expired token.',
                details={'token': ['Invalid or expired token.']},
            )

        user = reset_obj.user
        # Validate password before marking the token used so weak-password retries stay possible.
        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            raise AccountValidationError(
                exc.messages[0],
                details={'password': list(exc.messages)},
            )

        PasswordResetToken.objects.filter(
            user=user,
            used_at__isnull=True,
        ).update(used_at=now)

        user.set_password(new_password)
        user.save(update_fields=['password'])

        unexpired_tokens = OutstandingToken.objects.filter(
            user=user,
            expires_at__gt=now,
        )
        for outstanding in unexpired_tokens:
            BlacklistedToken.objects.get_or_create(token=outstanding)

        _invalidate_user_sessions(user.pk)

    return user


def blacklist_refresh_token(refresh_token: str, user=None) -> None:
    """Blacklist an active SimpleJWT refresh token on logout."""
    from rest_framework_simplejwt.exceptions import TokenError
    from rest_framework_simplejwt.tokens import RefreshToken

    token_str = refresh_token.strip() if isinstance(refresh_token, str) else ''
    if not token_str:
        raise AccountValidationError(
            'Refresh token is required.',
            details={'refresh': ['Refresh token is required.']},
        )

    try:
        token = RefreshToken(token_str)
        if user is not None:
            token_user_id = token.get('user_id')
            if token_user_id is None or str(token_user_id) != str(user.pk):
                raise AccountValidationError(
                    'Refresh token does not belong to the authenticated user.',
                    details={'refresh': ['Refresh token does not belong to the authenticated user.']},
                )
        token.blacklist()
    except TokenError as exc:
        raise AccountValidationError(
            'Token is invalid or already blacklisted.',
            details={'refresh': [str(exc) or 'Token is invalid or already blacklisted.']},
        )
