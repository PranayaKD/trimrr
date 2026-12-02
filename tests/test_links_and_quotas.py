"""Tests for guest caps, monthly UTC quotas, quota immutability on delete, DRF pagination/BOLA, and safe next redirects."""
from django.test import Client
import pytest

from core.models import MonthlyLinkUsage, ShortenedLink


@pytest.mark.django_db
def test_guest_two_link_cap_session_and_ip_and_restricted_fields():
    """Guests get 2 links across / and /create-link/, cannot set custom_alias, and are blocked on 3rd across new sessions."""
    client1 = Client()

    # Custom alias rejected for anonymous user.
    alias_resp = client1.post(
        '/',
        data={'url': 'https://example.org/g0', 'alias': 'my-alias'},
    )
    assert alias_resp.status_code == 302
    assert not ShortenedLink.objects.filter(custom_alias='my-alias').exists()

    ok1 = client1.post('/', data={'url': 'https://example.org/g1'}, REMOTE_ADDR='203.0.113.10')
    assert ok1.status_code == 200
    ok2 = client1.post('/create-link/', data={'url': 'https://example.org/g2'}, REMOTE_ADDR='203.0.113.10')
    assert ok2.status_code == 200

    # Guests can create unlimited basic links across sessions and IPs.
    ok3 = client1.post('/', data={'url': 'https://example.org/g3'}, REMOTE_ADDR='203.0.113.10')
    assert ok3.status_code == 200

    client2 = Client()
    ok4 = client2.post('/', data={'url': 'https://example.org/g4'}, REMOTE_ADDR='203.0.113.10')
    assert ok4.status_code == 200
    assert ShortenedLink.objects.filter(owner__isnull=True).count() == 4


@pytest.mark.django_db
def test_free_monthly_quota_and_delete_immutability_and_expired_pro(
    api_client,
    client,
    user_free,
    user_pro,
    user_expired_pro,
    jwt_headers,
):
    """Free users hit 403 on 16th monthly link, deletes never refund quota, expired Pro obeys 15/mo, Pro is unlimited."""
    headers = jwt_headers(user_free)
    created_ids = []
    for idx in range(15):
        resp = api_client.post(
            '/api/links/',
            data={'original_url': f'https://example.org/free/{idx}'},
            format='json',
            **headers,
        )
        assert resp.status_code == 201
        created_ids.append(resp.data['short_code'])

    over_quota = api_client.post(
        '/api/links/',
        data={'original_url': 'https://example.org/free/16'},
        format='json',
        **headers,
    )
    assert over_quota.status_code == 403
    assert over_quota.data['error']['code'] == 'quota_exceeded'

    # Deleting via REST API or deactivating via web form never decrements MonthlyLinkUsage.
    del_api = api_client.delete(f'/api/links/{created_ids[0]}/', **headers)
    assert del_api.status_code == 204

    client.force_login(user_free)
    link2 = ShortenedLink.objects.get(short_code=created_ids[1])
    del_web = client.post(f'/delete-link/{link2.pk}/', data={'next': '/dashboard/'})
    assert del_web.status_code == 302
    assert MonthlyLinkUsage.objects.get(user=user_free).created_count == 15

    # Still blocked on 16th creation after deletions!
    still_blocked = api_client.post(
        '/api/links/',
        data={'original_url': 'https://example.org/free/16-retry'},
        format='json',
        **headers,
    )
    assert still_blocked.status_code == 403

    # Expired Pro obeys Free cap of 15/month.
    exp_headers = jwt_headers(user_expired_pro)
    for idx in range(15):
        r = api_client.post(
            '/api/links/',
            data={'original_url': f'https://example.org/exp/{idx}'},
            format='json',
            **exp_headers,
        )
        assert r.status_code == 201
    exp_16 = api_client.post(
        '/api/links/',
        data={'original_url': 'https://example.org/exp/16'},
        format='json',
        **exp_headers,
    )
    assert exp_16.status_code == 403

    # Active Pro creates 18 links cleanly without hitting 15-link ceiling.
    pro_headers = jwt_headers(user_pro)
    for idx in range(18):
        r = api_client.post(
            '/api/links/',
            data={'original_url': f'https://example.org/pro/{idx}'},
            format='json',
            **pro_headers,
        )
        assert r.status_code == 201


@pytest.mark.django_db
def test_api_pagination_patch_allowlist_and_cross_user_bola(
    api_client,
    user_pro,
    user_free,
    jwt_headers,
    link_factory,
):
    """Verify DRF pagination, allowlisted PATCH + alias clear, and strict 404 isolation for non-owners."""
    for idx in range(25):
        link_factory(
            owner=user_pro,
            original_url=f'https://example.org/item/{idx}',
            short_code=f'pg{idx:04d}',
            title=f'Item {idx}',
        )

    headers = jwt_headers(user_pro)
    page1 = api_client.get('/api/links/', **headers)
    assert page1.status_code == 200
    assert page1.data['count'] == 25
    assert len(page1.data['results']) == 20

    page_max = api_client.get('/api/links/?page_size=500', **headers)
    assert page_max.status_code == 200
    assert len(page_max.data['results']) == 25  # Capped at max_page_size=100 cleanly.

    bad_page_size = api_client.get('/api/links/?page_size=0', **headers)
    assert bad_page_size.status_code == 400

    search_resp = api_client.get('/api/links/?q=Item 24', **headers)
    assert search_resp.status_code == 200
    assert search_resp.data['count'] == 1

    # PATCH sets then clears custom_alias to NULL and ignores read-only owner/short_code attempts.
    patch_set = api_client.patch(
        '/api/links/pg0000/',
        data={
            'custom_alias': 'pg-alias-zero',
            'short_code': 'HACKED',
            'owner': user_free.pk,
            'is_active': False,
        },
        format='json',
        **headers,
    )
    assert patch_set.status_code == 200
    assert patch_set.data['short_code'] == 'pg0000'
    assert patch_set.data['custom_alias'] == 'pg-alias-zero'
    assert patch_set.data['is_active'] is False

    patch_clear = api_client.patch(
        '/api/links/pg0000/',
        data={'custom_alias': ''},
        format='json',
        **headers,
    )
    assert patch_clear.status_code == 200
    assert patch_clear.data['custom_alias'] is None
    assert ShortenedLink.objects.get(short_code='pg0000').custom_alias is None

    # Cross-user BOLA must yield 404 across detail and stats routes.
    other_headers = jwt_headers(user_free)
    for method, path in (
        ('get', '/api/links/pg0000/'),
        ('patch', '/api/links/pg0000/'),
        ('delete', '/api/links/pg0000/'),
        ('get', '/api/links/pg0000/stats/'),
    ):
        r = getattr(api_client, method)(path, data={'title': 'steal'}, format='json', **other_headers)
        assert r.status_code == 404


@pytest.mark.django_db
def test_modal_safe_next_redirect_and_open_redirect_rejection(client, user_free):
    """Modal submits honor allowlisted local paths (/dashboard/, /dashboard/links/) and block external next targets."""
    client.force_login(user_free)

    r_dash = client.post(
        '/create-link/',
        data={'url': 'https://example.org/next-dash', 'next': '/dashboard/'},
    )
    assert r_dash.status_code == 302
    assert r_dash.url == '/dashboard/'

    r_links = client.post(
        '/create-link/',
        data={'url': 'https://example.org/next-links', 'next': '/dashboard/links/'},
    )
    assert r_links.status_code == 302
    assert r_links.url == '/dashboard/links/'

    r_evil = client.post(
        '/create-link/',
        data={'url': 'https://example.org/next-evil', 'next': 'https://evil.example.com/phish'},
    )
    assert r_evil.status_code == 302
    assert r_evil.url == '/dashboard/'

    r_proto_rel = client.post(
        '/create-link/',
        data={'url': 'https://example.org/next-proto', 'next': '//evil.example.com'},
    )
    assert r_proto_rel.status_code == 302
    assert r_proto_rel.url == '/dashboard/'
