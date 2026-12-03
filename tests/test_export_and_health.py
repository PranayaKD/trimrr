from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse

from analytics.models import ClickEvent
from core.models import ShortenedLink

User = get_user_model()


@pytest.mark.django_db
def test_analytics_export_csv_and_json(client):
    user = User.objects.create_user(username='exporter', email='exp@example.com', password='pw123456')
    link = ShortenedLink.objects.create(
        owner=user,
        original_url='https://example.com/landing',
        short_code='exp123',
    )
    ClickEvent.objects.create(
        link=link,
        country='India',
        city='Bengaluru',
        device='Desktop',
        browser='Chrome',
        referrer='https://google.com',
        source='link',
    )

    client.force_login(user)

    csv_resp = client.get(reverse('link_analytics_export', args=['exp123']) + '?format=csv')
    assert csv_resp.status_code == 200
    assert 'text/csv' in csv_resp['Content-Type']
    body = csv_resp.content.decode('utf-8')
    assert 'timestamp,country,city,device,browser,referrer,source' in body
    assert 'India,Bengaluru,Desktop,Chrome' in body

    json_resp = client.get(reverse('link_analytics_export', args=['exp123']) + '?format=json')
    assert json_resp.status_code == 200
    data = json_resp.json()
    assert data['short_code'] == 'exp123'
    assert len(data['clicks']) == 1
    assert data['clicks'][0]['country'] == 'India'


@pytest.mark.django_db
def test_link_health_check_view_updates_status(client):
    user = User.objects.create_user(username='healthuser', email='health@example.com', password='pw123456')
    link = ShortenedLink.objects.create(
        owner=user,
        original_url='https://example.com/broken',
        short_code='hlth12',
    )
    client.force_login(user)

    with patch('core.services.health.check_destination_health', return_value=('broken', 404)):
        resp = client.post(reverse('link_health_check', args=['hlth12']))

    assert resp.status_code == 200
    payload = resp.json()
    assert payload['health_status'] == 'broken'
    assert payload['health_status_code'] == 404

    link.refresh_from_db()
    assert link.health_status == 'broken'
    assert link.health_status_code == 404
    assert link.last_health_check is not None
