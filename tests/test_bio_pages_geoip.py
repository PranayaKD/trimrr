"""Tests for Phase B Bitly parity: Link-in-Bio Pages and GeoIP country/city persistence."""
import pytest
from analytics.models import ClickEvent
from core.models import BioLink, BioPage, ShortenedLink


@pytest.mark.django_db
def test_bio_page_public_view_and_unpublished_404(client, user_free):
    page = BioPage.objects.create(
        owner=user_free,
        slug='pranaya-links',
        title='Pranaya Links',
        bio='Backend engineer',
        is_published=True,
    )
    BioLink.objects.create(page=page, label='GitHub', url='https://github.com/PranayaKD', position=1)

    ok_resp = client.get('/p/pranaya-links/')
    assert ok_resp.status_code == 200
    html = ok_resp.content.decode('utf-8')
    assert 'Pranaya Links' in html
    assert 'GitHub' in html

    page.is_published = False
    page.save(update_fields=['is_published'])
    assert client.get('/p/pranaya-links/').status_code == 404
    assert client.get('/p/nonexistent-page/').status_code == 404


@pytest.mark.django_db
def test_redirect_records_geoip_country_and_city_headers(client, user_free):
    link = ShortenedLink.objects.create(
        owner=user_free,
        original_url='https://example.org/geo',
        short_code='geotest1',
    )
    resp = client.get(
        '/geotest1/',
        HTTP_CF_IPCOUNTRY='IN',
        HTTP_X_VERCEL_IP_CITY='Bengaluru',
    )
    assert resp.status_code == 302
    click = ClickEvent.objects.get(link=link)
    assert click.country == 'IN'
    assert click.city == 'Bengaluru'
