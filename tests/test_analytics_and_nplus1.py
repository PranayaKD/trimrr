"""Tests for real click analytics, dashboard/home JSON stats, O(1) N+1 query bounds, health probes, and throttling."""
from datetime import timedelta

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
import pytest

from analytics.models import ClickEvent


@pytest.mark.django_db
def test_link_analytics_by_code_or_alias_and_bounded_top10_recent20(
    api_client,
    client,
    user_free,
    user_pro,
    jwt_headers,
    link_factory,
):
    """Analytics resolves short_code and custom_alias, enforces ownership, and caps referrers=10 / recent=20."""
    link = link_factory(
        owner=user_free,
        original_url='https://example.org/analytics-target',
        short_code='ana001',
        custom_alias='ana-alias',
    )

    base_ts = timezone.now() - timedelta(hours=2)
    events = []
    for idx in range(25):
        events.append(
            ClickEvent(
                link=link,
                ip_address=f'198.51.100.{(idx % 7) + 1}',
                user_agent='TestAgent',
                device='Mobile' if idx % 3 == 0 else 'PC',
                browser='Firefox' if idx % 2 == 0 else 'Chrome',
                referrer=f'https://ref{idx % 12}.example.org/',
                timestamp=base_ts + timedelta(minutes=idx),
            )
        )
    ClickEvent.objects.bulk_create(events)

    headers = jwt_headers(user_free)
    by_code = api_client.get('/api/links/ana001/stats/', **headers)
    by_alias = api_client.get('/api/links/ana-alias/stats/', **headers)
    assert by_code.status_code == 200
    assert by_alias.status_code == 200
    assert by_code.data == by_alias.data

    data = by_code.data
    assert data['total_clicks'] == 25
    assert data['unique_visitors'] == 7
    assert len(data['top_referrers']) == 10
    assert len(data['recent_clicks']) == 20
    assert 'country' not in data and 'city' not in data
    assert 'conversion_rate' not in data

    # Foreign owner gets 404 on stats API and analytics page.
    assert api_client.get('/api/links/ana001/stats/', **jwt_headers(user_pro)).status_code == 404

    client.force_login(user_free)
    web_analytics = client.get('/analytics/ana-alias/')
    assert web_analytics.status_code == 200
    html = web_analytics.content.decode('utf-8')
    assert 'analytics-initial-data' in html
    assert 'hx-' not in html


@pytest.mark.django_db
def test_home_and_dashboard_stats_json_shapes(client, user_free, link_factory):
    """HomeStatsView and DashboardStatsView return real counts without fake conversion_rate."""
    link = link_factory(owner=user_free, short_code='st0001')
    ClickEvent.objects.create(link=link, ip_address='203.0.113.5', device='PC', browser='Chrome')

    home_resp = client.get('/home/stats/')
    assert home_resp.status_code == 200
    home_json = home_resp.json()
    assert 'active_links_count' in home_json
    assert 'total_clicks_count' in home_json
    assert 'conversion_rate' not in home_json
    assert len(home_json['daily_stats']) == 7

    assert client.get('/dashboard/stats/').status_code == 401  # Unauthenticated DRF APIView returns 401

    client.force_login(user_free)
    dash_resp = client.get('/dashboard/stats/')
    assert dash_resp.status_code == 200
    dash_json = dash_resp.json()
    assert dash_json['total_links'] == 1
    assert dash_json['total_clicks'] == 1
    assert dash_json['plan'] == 'free'
    assert dash_json['is_pro_active'] is False
    assert dash_json['monthly_links_limit'] == 15
    assert dash_json['ai_suggestions_daily_limit'] == 5


@pytest.mark.django_db
def test_nplus1_constant_query_counts_on_links_dashboard_and_stats(
    api_client,
    client,
    user_pro,
    jwt_headers,
    link_factory,
):
    """Query counts stay constant when links grow from 3 to 20 (zero per-row click COUNT queries)."""
    def _seed(count, prefix):
        for idx in range(count):
            lnk = link_factory(owner=user_pro, short_code=f'{prefix}{idx:03d}')
            ClickEvent.objects.create(link=lnk, ip_address='203.0.113.9', device='PC', browser='Edge')

    _seed(3, 'qa')
    headers = jwt_headers(user_pro)
    client.force_login(user_pro)

    with CaptureQueriesContext(connection) as q_api_small:
        assert api_client.get('/api/links/?page_size=50', **headers).status_code == 200
    with CaptureQueriesContext(connection) as q_dash_small:
        assert client.get('/dashboard/').status_code == 200
    with CaptureQueriesContext(connection) as q_mylinks_small:
        assert client.get('/dashboard/links/').status_code == 200

    # Add 17 more links (total 20) and verify query count does NOT scale with link count.
    _seed(17, 'qb')
    with CaptureQueriesContext(connection) as q_api_large:
        resp_large = api_client.get('/api/links/?page_size=50', **headers)
        assert resp_large.status_code == 200
        assert len(resp_large.data['results']) == 20
    with CaptureQueriesContext(connection) as q_dash_large:
        assert client.get('/dashboard/').status_code == 200
    with CaptureQueriesContext(connection) as q_mylinks_large:
        assert client.get('/dashboard/links/').status_code == 200

    assert len(q_api_large) == len(q_api_small)
    assert len(q_dash_large) == len(q_dash_small)
    assert len(q_mylinks_large) == len(q_mylinks_small)

    with CaptureQueriesContext(connection) as q_stats:
        assert api_client.get('/api/links/qa000/stats/', **headers).status_code == 200
    assert len(q_stats) <= 10


@pytest.mark.django_db
def test_health_probes_and_rate_limits(client, api_client, user_free):
    """Verify health probes return 200 and DRF/django-ratelimit enforce 429 when enabled."""
    for path in ('/health/live/', '/health/', '/health/ready/'):
        r = client.get(path)
        assert r.status_code == 200
        assert r.json()['status'] == 'ok'

    # Test django-ratelimit on /contact/ with RATELIMIT_ENABLE=True (limit=10/m).
    with override_settings(RATELIMIT_ENABLE=True):
        statuses = []
        for idx in range(11):
            resp = client.post(
                '/contact/',
                data={
                    'name': 'Tester',
                    'email': 'tester@example.com',
                    'subject': 'general',
                    'message': f'Msg {idx}',
                },
                REMOTE_ADDR='198.51.100.77',
            )
            statuses.append(resp.status_code)
        assert statuses[-1] == 429

    # DRF ScopedRateThrottle ('auth_login': '10/minute') returns 429 on the 11th request.
    from accounts.views import ThrottledTokenObtainPairView

    assert ThrottledTokenObtainPairView.throttle_scope == 'auth_login'
    login_statuses = [
        api_client.post(
            '/api/auth/login/',
            data={'username': user_free.username, 'password': 'wrong'},
            format='json',
        ).status_code
        for _ in range(11)
    ]
    assert all(code == 401 for code in login_statuses[:10])
    final_resp = api_client.post(
        '/api/auth/login/',
        data={'username': user_free.username, 'password': 'wrong'},
        format='json',
    )
    assert final_resp.status_code == 429
    assert final_resp.data['error']['code'] == 'rate_limited'
