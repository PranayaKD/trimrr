"""Tests for URL SSRF/safety validation, alias rules, redirect caching/expiry, and telemetry persistence."""
from datetime import timedelta
import time

from django.test import RequestFactory, override_settings
from django.utils import timezone
import pytest

from analytics.models import ClickEvent
from core.services.cache import link_cache_key, safe_cache_get, safe_cache_set
from core.services.validation import validate_alias, validate_url_safety
from core.tasks import log_click


@pytest.mark.parametrize(
    'bad_url',
    [
        'javascript:alert(1)',
        'data:text/html,<script>alert(1)</script>',
        'file:///etc/passwd',
        'ftp://example.com/file',
        'https://example.com/\nheader',
        'https://example.com/' + ('a' * 2040),
        'http://127.0.0.1:8000/secret',
        'http://[::1]/local',
        'http://10.0.0.5/internal',
        'http://172.16.0.10/internal',
        'http://192.168.1.1/router',
        'http://169.254.169.254/latest/meta-data/',
        'http://100.64.0.1/cgnat',
        'http://[::ffff:127.0.0.1]/mapped',
        'http://localhost/admin/',
        'https://bad.example.com/phishing-login',
        'https://bad.example.com/dropper.exe',
        'https://bad.example.com/script.ps1',
    ],
)
def test_validate_url_safety_rejects_unsafe_inputs(bad_url):
    is_safe, err = validate_url_safety(bad_url)
    assert is_safe is False
    assert err


@override_settings(ALLOWED_HOSTS=['short.trimrr.test', 'testserver', 'localhost', '127.0.0.1'])
def test_validate_url_safety_rejects_self_host_and_accepts_public_urls():
    rf = RequestFactory()
    req = rf.get('/', HTTP_HOST='short.trimrr.test')

    is_safe, err = validate_url_safety('https://short.trimrr.test/some/path', request=req)
    assert is_safe is False
    assert 'cannot shorten URLs from this domain' in err

    ok_safe, ok_err = validate_url_safety('https://docs.djangoproject.com/en/6.0/', request=req)
    assert ok_safe is True
    assert ok_err is None


@pytest.mark.parametrize(
    'bad_alias',
    [
        'admin',
        'payments',
        'reset-password',
        'health',
        'ai-suggest',
        'ab',
        'x' * 51,
        '-leading',
        'trailing-',
        'bad_underscore',
        'has space',
    ],
)
def test_validate_alias_rejects_reserved_and_malformed_slugs(bad_alias):
    valid, err = validate_alias(bad_alias)
    assert valid is False
    assert err


@pytest.mark.django_db
def test_redirect_warm_cache_hit_404_and_410_expired_eviction(client, user_free, link_factory):
    """Verify LinkRedirectView serves 302 from DB & cache, 404 inactive, and 410 expired with cache eviction."""
    live_link = link_factory(
        owner=user_free,
        original_url='https://example.org/target-page',
        short_code='live01',
        custom_alias='live-alias',
    )

    first = client.get('/live01/', HTTP_USER_AGENT='Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/126.0')
    assert first.status_code == 302
    assert first.url == 'https://example.org/target-page'
    assert safe_cache_get(link_cache_key('live01')) is not None
    assert safe_cache_get(link_cache_key('live-alias')) is not None

    # Replace DB target while keeping cached payload to confirm cache-hit fast path serves cached URL.
    type(live_link).objects.filter(pk=live_link.pk).update(original_url='https://example.org/db-updated')
    cached_hit = client.get('/live-alias/')
    assert cached_hit.status_code == 302
    assert cached_hit.url == 'https://example.org/target-page'

    # Inactive link returns 404.
    link_factory(owner=user_free, short_code='off001', is_active=False)
    assert client.get('/off001/').status_code == 404
    assert client.get('/nonexistent99/').status_code == 404

    # Expired DB link returns 410 Gone with 'Link has expired'.
    link_factory(
        owner=user_free,
        short_code='expdb1',
        expires_at=timezone.now() - timedelta(minutes=5),
    )
    expired_db_resp = client.get('/expdb1/')
    assert expired_db_resp.status_code == 410
    assert 'Link has expired' in expired_db_resp.content.decode('utf-8')

    # Expired cached payload enforces 410 and evicts both short_code and custom_alias keys.
    safe_cache_set(
        link_cache_key('expc01'),
        {
            'original_url': 'https://example.org/expired-cached',
            'expires_at_ts': time.time() - 30,
            'short_code': 'expc01',
            'custom_alias': 'expc-alias',
        },
        timeout=300,
    )
    safe_cache_set(
        link_cache_key('expc-alias'),
        {
            'original_url': 'https://example.org/expired-cached',
            'expires_at_ts': time.time() - 30,
            'short_code': 'expc01',
            'custom_alias': 'expc-alias',
        },
        timeout=300,
    )
    expired_cache_resp = client.get('/expc01/')
    assert expired_cache_resp.status_code == 410
    assert safe_cache_get(link_cache_key('expc01')) is None
    assert safe_cache_get(link_cache_key('expc-alias')) is None


@pytest.mark.django_db
def test_patch_and_delete_invalidate_both_alias_and_code_caches(
    api_client,
    client,
    user_free,
    jwt_headers,
    link_factory,
):
    """Updating or deleting a link clears old short_code and custom_alias redirect caches."""
    link = link_factory(
        owner=user_free,
        original_url='https://example.org/v1',
        short_code='inv001',
        custom_alias='old-alias',
    )
    assert client.get('/old-alias/').status_code == 302
    assert safe_cache_get(link_cache_key('old-alias')) is not None

    headers = jwt_headers(user_free)
    patch_resp = api_client.patch(
        '/api/links/old-alias/',
        data={'original_url': 'https://example.org/v2', 'custom_alias': 'new-alias'},
        format='json',
        **headers,
    )
    assert patch_resp.status_code == 200
    assert safe_cache_get(link_cache_key('old-alias')) is None
    assert safe_cache_get(link_cache_key('inv001')) is None

    redirect_v2 = client.get('/new-alias/')
    assert redirect_v2.status_code == 302
    assert redirect_v2.url == 'https://example.org/v2'

    del_resp = api_client.delete('/api/links/new-alias/', **headers)
    assert del_resp.status_code == 204
    assert safe_cache_get(link_cache_key('inv001')) is None
    assert safe_cache_get(link_cache_key('new-alias')) is None
    assert client.get('/inv001/').status_code == 404


@pytest.mark.django_db
def test_log_click_clamps_referrer_and_handles_empty_or_invalid_ips(user_free, link_factory):
    """Verify PostgreSQL INET receives None on blank/invalid IP and oversized referrers clamp to 2048 chars."""
    link = link_factory(owner=user_free, short_code='clk001', custom_alias='clk-alias')
    long_ref = 'https://ref.example.org/' + ('r' * 2500)

    log_click('clk-alias', '', 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)', long_ref)
    log_click('clk001', 'not-an-ip', '', '')

    events = list(ClickEvent.objects.filter(link=link).order_by('id'))
    assert len(events) == 2
    assert events[0].ip_address is None
    assert len(events[0].referrer) == 2048
    assert events[0].device == 'Mobile'
    assert events[1].ip_address is None
    assert events[1].referrer is None

    # Non-existent code must not raise from telemetry logging.
    log_click('missing99', '8.8.8.8', 'curl/8.0', 'https://example.org')
