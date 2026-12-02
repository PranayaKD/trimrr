"""Tests for CI email uniqueness, allauth runtime, JWT blacklist logout, API keys, password resets, and profile lifecycle."""
from datetime import timedelta
import re

from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.core import mail
from django.db import IntegrityError, transaction
from django.test import override_settings
from django.utils import timezone
import pytest
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from accounts.models import APIKey, PasswordResetToken
from accounts.services import hash_token
from core.services.cache import link_cache_key, safe_cache_get, safe_cache_set

User = get_user_model()


@pytest.mark.django_db
def test_ci_email_uniqueness_and_registration_conflict(api_client, user_factory):
    """Enforce case-insensitive unique non-empty email across PostgreSQL partial index and API registration."""
    user_factory(username='alice', email='Alice.Dev@Example.COM')

    resp = api_client.post(
        '/api/auth/register/',
        data={
            'first_name': 'Alice',
            'email': 'alice.dev@example.com',
            'password': 'StrongTestPassword!99',
            'password2': 'StrongTestPassword!99',
        },
        format='json',
    )
    assert resp.status_code == 400
    assert resp.data['error']['code'] == 'validation_error'
    assert 'email' in resp.data['error']['details']

    with pytest.raises(IntegrityError):
        with transaction.atomic():
            User.objects.create(username='raw_dup', email='ALICE.DEV@example.com')


@pytest.mark.django_db
def test_allauth_html_signup_and_mixed_case_login(client, api_client):
    """Verify django-allauth 65.11.1 signup/login on Django 6.0.5 plus mixed-case API register and JWT login."""
    signup_resp = client.post(
        '/accounts/signup/',
        data={
            'email': 'webuser@example.com',
            'password1': 'StrongTestPassword!99',
            'password2': 'StrongTestPassword!99',
        },
    )
    assert signup_resp.status_code in (200, 302)
    web_user = User.objects.get(email__iexact='webuser@example.com')
    assert EmailAddress.objects.filter(user=web_user, email__iexact='webuser@example.com').exists()

    # Signup logs the user in automatically; log out to verify login page and mixed-case POST login.
    client.logout()
    login_page = client.get('/accounts/login/')
    assert login_page.status_code == 200
    login_resp = client.post(
        '/accounts/login/',
        data={'login': 'WEBUSER@example.com', 'password': 'StrongTestPassword!99'},
    )
    assert login_resp.status_code == 302

    # Separate API registration verifying normalized lowercase email storage and JWT issue.
    reg_resp = api_client.post(
        '/api/auth/register/',
        data={
            'first_name': 'JwtUser',
            'email': 'JwtUser@Example.COM',
            'password': 'StrongTestPassword!99',
            'password2': 'StrongTestPassword!99',
        },
        format='json',
    )
    assert reg_resp.status_code == 201
    token_resp = api_client.post(
        '/api/auth/login/',
        data={'username': 'jwtuser@example.com', 'password': 'StrongTestPassword!99'},
        format='json',
    )
    assert token_resp.status_code == 200
    assert 'access' in token_resp.data and 'refresh' in token_resp.data


@pytest.mark.django_db
def test_jwt_refresh_rotation_and_blacklist_logout(api_client, user_free):
    """Verify refresh token rotation blacklists old refresh token and logout revokes active token + session."""
    login_resp = api_client.post(
        '/api/auth/login/',
        data={'username': user_free.username, 'password': 'StrongTestPassword!99'},
        format='json',
    )
    assert login_resp.status_code == 200
    access1 = login_resp.data['access']
    refresh1 = login_resp.data['refresh']

    refresh_resp = api_client.post(
        '/api/auth/token/refresh/',
        data={'refresh': refresh1},
        format='json',
    )
    assert refresh_resp.status_code == 200
    refresh2 = refresh_resp.data['refresh']
    assert refresh2 != refresh1

    # Reusing rotated token must fail because ROTATE_REFRESH_TOKENS + BLACKLIST_AFTER_ROTATION is active.
    reuse_resp = api_client.post(
        '/api/auth/token/refresh/',
        data={'refresh': refresh1},
        format='json',
    )
    assert reuse_resp.status_code == 401

    logout_resp = api_client.post(
        '/api/auth/logout/',
        data={'refresh': refresh2},
        format='json',
        HTTP_AUTHORIZATION=f'Bearer {access1}',
    )
    assert logout_resp.status_code == 204

    post_logout_refresh = api_client.post(
        '/api/auth/token/refresh/',
        data={'refresh': refresh2},
        format='json',
    )
    assert post_logout_refresh.status_code == 401


@pytest.mark.django_db
def test_api_key_lifecycle_throttled_last_used_and_self_mgmt_block(
    api_client,
    user_free,
    user_pro,
    jwt_headers,
):
    """Verify display-once API keys, X-API-Key auth, 60s last_used_at throttling, revocation, and 403 blocks."""
    headers = jwt_headers(user_free)
    create_resp = api_client.post(
        '/api/auth/api-keys/',
        data={'name': 'CI Deploy Key'},
        format='json',
        **headers,
    )
    assert create_resp.status_code == 201
    raw_key = create_resp.data['api_key']
    key_id = create_resp.data['id']
    assert raw_key.startswith('tm_live_')

    # List never returns plaintext secret or key_hash.
    list_resp = api_client.get('/api/auth/api-keys/', **headers)
    assert list_resp.status_code == 200
    assert len(list_resp.data['results']) == 1
    row = list_resp.data['results'][0]
    assert 'api_key' not in row and 'key_hash' not in row

    # X-API-Key authenticates /api/links/.
    link_resp = api_client.post(
        '/api/links/',
        data={'original_url': 'https://example.org/via-apikey'},
        format='json',
        HTTP_X_API_KEY=raw_key,
    )
    assert link_resp.status_code == 201

    key_obj = APIKey.objects.get(pk=key_id)
    first_used = key_obj.last_used_at
    assert first_used is not None

    # Immediate second request does not churn last_used_at within 60s window.
    api_client.get('/api/links/', HTTP_X_API_KEY=raw_key)
    key_obj.refresh_from_db()
    assert key_obj.last_used_at == first_used

    # Backdate last_used_at beyond 60s and verify throttled timestamp update fires.
    stale_time = first_used - timedelta(seconds=120)
    APIKey.objects.filter(pk=key_id).update(last_used_at=stale_time)
    api_client.get('/api/links/', HTTP_X_API_KEY=raw_key)
    key_obj.refresh_from_db()
    assert key_obj.last_used_at > stale_time

    # Self-management and credential routes must reject X-API-Key with 403.
    for method, url, payload in (
        ('get', '/api/auth/api-keys/', None),
        ('post', '/api/auth/api-keys/', {'name': 'Escalated'}),
        ('post', f'/api/auth/api-keys/{key_id}/revoke/', None),
        ('put', '/api/auth/profile/', {'first_name': 'Blocked'}),
        ('delete', '/api/auth/profile/', {'confirmation': 'DELETE'}),
    ):
        r = getattr(api_client, method)(url, data=payload, format='json', HTTP_X_API_KEY=raw_key)
        assert r.status_code == 403, f'{method.upper()} {url} expected 403, got {r.status_code}'

    # Cross-user revoke returns 404.
    cross_revoke = api_client.post(f'/api/auth/api-keys/{key_id}/revoke/', **jwt_headers(user_pro))
    assert cross_revoke.status_code == 404

    # Owner revoke succeeds and immediately blocks subsequent X-API-Key requests with 401.
    revoke_resp = api_client.post(f'/api/auth/api-keys/{key_id}/revoke/', **headers)
    assert revoke_resp.status_code == 200
    assert revoke_resp.data['is_active'] is False

    rejected = api_client.get('/api/links/', HTTP_X_API_KEY=raw_key)
    assert rejected.status_code == 401

    # Malformed or non-ASCII X-API-Key fails with 401 cleanly.
    bad_ascii = api_client.get('/api/links/', HTTP_X_API_KEY='tm_live_bad_\u2603_key')
    assert bad_ascii.status_code == 401


@pytest.mark.django_db
@override_settings(PUBLIC_BASE_URL='https://trimrr.example.test')
def test_password_reset_flow_web_and_api_single_use_and_revocation(client, api_client, user_free):
    """Verify forgot-password builds PUBLIC_BASE_URL link, preserves token on weak passwords, and invalidates JWTs/sessions."""
    # Log user in via JWT and Django session to verify both revoke upon reset.
    jwt_login = api_client.post(
        '/api/auth/login/',
        data={'username': user_free.username, 'password': 'StrongTestPassword!99'},
        format='json',
    )
    refresh_token = jwt_login.data['refresh']
    assert client.login(username=user_free.username, password='StrongTestPassword!99')

    forgot = api_client.post(
        '/api/auth/forgot-password/',
        data={'email': user_free.email.upper()},
        format='json',
    )
    assert forgot.status_code == 200
    assert len(mail.outbox) == 1
    body = mail.outbox[0].body
    assert 'https://trimrr.example.test/reset-password/?token=' in body
    match = re.search(r'token=([^\s]+)', body)
    assert match is not None
    raw_token = match.group(1)

    token_row = PasswordResetToken.objects.get(token_hash=hash_token(raw_token))
    assert token_row.used_at is None

    # Weak password rejected by AUTH_PASSWORD_VALIDATORS without burning token.
    weak_web = client.post(
        '/reset-password/',
        data={'token': raw_token, 'password': '123', 'password2': '123'},
    )
    assert weak_web.status_code == 400
    token_row.refresh_from_db()
    assert token_row.used_at is None

    # Successful reset via web form consumes token, blacklists JWTs, and clears sessions.
    ok_web = client.post(
        '/reset-password/',
        data={
            'token': raw_token,
            'password': 'UpdatedStrongPassword!88',
            'password2': 'UpdatedStrongPassword!88',
        },
    )
    assert ok_web.status_code == 302
    assert ok_web.url.endswith('/accounts/login/')
    token_row.refresh_from_db()
    assert token_row.used_at is not None

    outstanding_ids = list(OutstandingToken.objects.filter(user=user_free).values_list('id', flat=True))
    assert BlacklistedToken.objects.filter(token_id__in=outstanding_ids).count() == len(outstanding_ids)

    # Refresh token issued before reset cannot be exchanged afterward.
    refresh_after = api_client.post(
        '/api/auth/token/refresh/',
        data={'refresh': refresh_token},
        format='json',
    )
    assert refresh_after.status_code == 401

    # Reusing already redeemed token via API fails cleanly.
    replay_api = api_client.post(
        '/api/auth/reset-password/',
        data={'token': raw_token, 'password': 'AnotherStrongPassword!77'},
        format='json',
    )
    assert replay_api.status_code == 400


@pytest.mark.django_db
def test_profile_put_syncs_allauth_and_confirmed_delete_cascades(
    api_client,
    user_free,
    user_pro,
    jwt_headers,
    link_factory,
    api_key_factory,
    django_capture_on_commit_callbacks,
):
    """Verify PUT /api/auth/profile/ syncs primary EmailAddress and DELETE cascades owned data + cache."""
    headers = jwt_headers(user_free)
    update_resp = api_client.put(
        '/api/auth/profile/',
        data={'first_name': 'Pranaya', 'last_name': 'Dash', 'email': 'UpdatedFree@Example.com'},
        format='json',
        **headers,
    )
    assert update_resp.status_code == 200
    assert update_resp.data['email'] == 'updatedfree@example.com'
    assert EmailAddress.objects.filter(
        user=user_free,
        email='updatedfree@example.com',
        primary=True,
    ).exists()

    # Colliding email with user_pro returns 400.
    colliding = api_client.put(
        '/api/auth/profile/',
        data={'email': user_pro.email.upper()},
        format='json',
        **headers,
    )
    assert colliding.status_code == 400

    # Wrong confirmation rejects DELETE.
    bad_delete = api_client.delete(
        '/api/auth/profile/',
        data={'confirmation': 'delete'},
        format='json',
        **headers,
    )
    assert bad_delete.status_code == 400

    # Seed owned link, redirect cache entry, and API key before account deletion.
    link = link_factory(owner=user_free, short_code='delme1', custom_alias='delme-alias')
    api_key_factory(user_free, name='Before Delete')
    safe_cache_set(link_cache_key('delme1'), {'original_url': link.original_url}, timeout=60)
    safe_cache_set(link_cache_key('delme-alias'), {'original_url': link.original_url}, timeout=60)

    with django_capture_on_commit_callbacks(execute=True):
        ok_delete = api_client.delete(
            '/api/auth/profile/',
            data={'confirmation': 'DELETE'},
            format='json',
            **headers,
        )
    assert ok_delete.status_code == 204
    assert not User.objects.filter(pk=user_free.pk).exists()
    assert safe_cache_get(link_cache_key('delme1')) is None
    assert safe_cache_get(link_cache_key('delme-alias')) is None
