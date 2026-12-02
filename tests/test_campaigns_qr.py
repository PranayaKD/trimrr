"""Tests for Phase A Bitly parity: tracked QR redirects and UTM campaign builder."""
import pytest
from analytics.models import ClickEvent
from core.models import Campaign, ShortenedLink
from core.services.links import build_utm_url


def test_build_utm_url_appends_non_empty_params():
    result = build_utm_url(
        'https://example.org/launch?ref=blog',
        utm_source='twitter',
        utm_medium='social',
        utm_campaign='spring_26',
        utm_term='',
        utm_content='cta_top',
    )
    assert 'ref=blog' in result
    assert 'utm_source=twitter' in result
    assert 'utm_medium=social' in result
    assert 'utm_campaign=spring_26' in result
    assert 'utm_content=cta_top' in result
    assert 'utm_term' not in result


@pytest.mark.django_db
def test_tracked_qr_redirect_records_qr_source(client, user_free):
    link = ShortenedLink.objects.create(
        owner=user_free,
        original_url='https://example.org/qr-target',
        short_code='qrtrack1',
    )
    resp = client.get('/q/qrtrack1/')
    assert resp.status_code == 302
    assert resp['Location'] == 'https://example.org/qr-target'

    click = ClickEvent.objects.get(link=link)
    assert click.source == 'qr'

    Campaign.objects.create(
        owner=user_free,
        name='Spring Launch',
        utm_source='qr',
        utm_medium='print',
        utm_campaign='spring_26',
    )
    assert Campaign.objects.filter(owner=user_free).count() == 1
