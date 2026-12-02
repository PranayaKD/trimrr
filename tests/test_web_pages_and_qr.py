"""Tests for QR endpoints, Contact form, 404/pricing/auth templates, HTMX absence, and REQ-14 exclusions."""
from pathlib import Path

from django.conf import settings as django_settings
from django.core import mail
import pytest


@pytest.mark.django_db
def test_qr_generator_and_qr_image_auth_validation_and_png(client, user_free):
    """QR endpoints work for anonymous and logged-in callers, reject unsafe/empty URLs with 400, and return PNG."""
    assert client.get('/qr/').status_code == 200
    assert client.get('/qr-image/?url=https://example.org').status_code == 200

    client.force_login(user_free)
    assert client.get('/qr/').status_code == 200

    for bad in ('', 'javascript:alert(1)', 'http://127.0.0.1:8000/admin', 'https://example.org/' + ('x' * 2048)):
        r = client.get('/qr-image/', data={'url': bad})
        assert r.status_code == 400

    png_resp = client.get('/qr-image/', data={'url': 'https://docs.djangoproject.com/en/6.0/'})
    assert png_resp.status_code == 200
    assert png_resp['Content-Type'] == 'image/png'
    assert png_resp.content.startswith(b'\x89PNG\r\n\x1a\n')

    dl_resp = client.get('/qr/', data={'url': 'https://docs.djangoproject.com/en/6.0/', 'download': '1'})
    assert dl_resp.status_code == 200
    assert dl_resp['Content-Type'] == 'image/png'
    assert 'attachment' in dl_resp['Content-Disposition']


@pytest.mark.django_db
def test_contact_form_delivery_reply_to_header_injection_and_preselection(client):
    """Contact form mails dashpranaya786@gmail.com, sets reply_to, rejects CRLF headers, and preselects subject."""
    bug_page = client.get('/contact/?subject=bug')
    assert bug_page.status_code == 200
    assert '<option value="bug" selected>' in bug_page.content.decode('utf-8')
    assert 'dashpranaya786@gmail.com' in bug_page.content.decode('utf-8')

    bad_hdr = client.post(
        '/contact/',
        data={
            'name': 'Bad\r\nBcc: evil@example.com',
            'email': 'sender@example.com',
            'subject': 'general',
            'message': 'Hello',
        },
    )
    assert bad_hdr.status_code == 302
    assert len(mail.outbox) == 0

    ok_resp = client.post(
        '/contact/',
        data={
            'name': 'Pranaya Tester',
            'email': 'sender@example.com',
            'subject': 'bug',
            'message': 'Details of the bug report.',
        },
    )
    assert ok_resp.status_code == 302
    assert len(mail.outbox) == 1
    msg = mail.outbox[0]
    assert msg.to == ['dashpranaya786@gmail.com']
    assert msg.from_email == django_settings.DEFAULT_FROM_EMAIL
    assert msg.reply_to == ['sender@example.com']


@pytest.mark.django_db
def test_pricing_404_and_oauth_post_forms(client):
    """Verify pricing POST form & copy, 404 bug report link, and Google OAuth CSRF POST forms."""
    pricing_html = client.get('/pricing/').content.decode('utf-8')
    assert 'custom domain' not in pricing_html.lower()
    assert 'method="POST"' in pricing_html
    assert 'action="/payments/checkout/"' in pricing_html
    assert 'Coming Soon' in pricing_html

    not_found = client.get('/this-route-does-not-exist-999/')
    assert not_found.status_code == 404
    not_found_html = not_found.content.decode('utf-8')
    assert '/contact/?subject=bug' in not_found_html

    login_html = client.get('/accounts/login/').content.decode('utf-8')
    signup_html = client.get('/accounts/signup/').content.decode('utf-8')
    for html in (login_html, signup_html):
        if '/accounts/google/login/' in html:
            assert 'method="post"' in html.lower()
            assert '<a href="/accounts/google/login/' not in html


def test_static_scan_zero_htmx_placeholders_or_req14_violations():
    """Verify zero HTMX, dummy tokens, duplicate Alpine scripts, or excluded REQ-14 features remain."""
    project_root = Path(__file__).resolve().parent.parent
    templates_dir = project_root / 'templates'
    core_dir = project_root / 'core'

    for tpl in templates_dir.rglob('*.html'):
        txt = tpl.read_text(encoding='utf-8')
        lower = txt.lower()
        assert 'htmx' not in lower, f'Unexpected htmx in {tpl.name}'
        assert 'hx-' not in lower, f'Unexpected hx- attribute in {tpl.name}'
        assert 'tm_live_7231' not in txt, f'Unexpected dummy key in {tpl.name}'
        assert 'dashpranaya28' not in lower, f'Unexpected email typo in {tpl.name}'
        assert 'conversion_rate' not in txt, f'Unexpected conversion_rate in {tpl.name}'
        assert 'custom domain' not in lower, f'Unexpected custom domain claim in {tpl.name}'

        if tpl.name != 'base.html':
            assert 'alpinejs' not in lower, f'Duplicate alpinejs script in {tpl.name}'

    base_txt = (templates_dir / 'base.html').read_text(encoding='utf-8')
    assert 'alpinejs@3.14.8' in base_txt
    assert 'animejs@3.2.2' in base_txt

    for py_file in core_dir.rglob('*.py'):
        py_txt = py_file.read_text(encoding='utf-8')
        assert 'HX-Request' not in py_txt, f'Unexpected HX-Request in {py_file.name}'
        assert 'conversion_rate' not in py_txt, f'Unexpected conversion_rate in {py_file.name}'
        if py_file.name == 'urls.py':
            assert 'onboarding' not in py_txt.lower(), 'REQ-14 forbids onboarding URL'


def test_home_template_ai_suggest_string_payload_binding():
    """Verify home.html binds /api/links/ai-suggest/ string slug array and suggested_title."""
    home_txt = (Path(__file__).resolve().parent.parent / 'templates' / 'home.html').read_text(encoding='utf-8')
    assert 'x-for="slug in aiSuggestions"' in home_txt
    assert 'payload.suggested_title' in home_txt
    assert 'item.alias' not in home_txt
    assert 'item.title' not in home_txt
