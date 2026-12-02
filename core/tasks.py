"""Celery tasks for click telemetry persistence and welcome emails."""
import ipaddress
import logging

try:
    from celery import shared_task
except ImportError:
    # Provide a synchronous .delay shim when Celery is unavailable in minimal test environments.
    def shared_task(func):
        func.delay = func
        return func

from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Q
from django.utils import timezone

logger = logging.getLogger('trimrr.tasks')


def _normalize_ip_for_inet(raw_ip):
    """Return a validated IP string for PostgreSQL INET storage, or None if empty/invalid."""
    candidate = (raw_ip or '').strip()
    if not candidate:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


@shared_task
def log_click(short_code, ip_address, user_agent_string, referrer, source='link', country='', city=''):
    """Persist a single redirect click event with clamped telemetry fields."""
    try:
        from analytics.models import ClickEvent
        from core.models import ShortenedLink

        link = (
            ShortenedLink.objects
            .filter(Q(short_code=short_code) | Q(custom_alias=short_code))
            .only('id')
            .first()
        )
        if not link:
            return

        ua_raw = user_agent_string or ''
        device = 'Other'
        browser = 'Unknown'
        try:
            from user_agents import parse

            ua = parse(ua_raw)
            if ua.is_mobile:
                device = 'Mobile'
            elif ua.is_tablet:
                device = 'Tablet'
            elif ua.is_pc:
                device = 'PC'
            elif ua.is_bot:
                device = 'Bot'
            browser = ua.browser.family or 'Unknown'
        except Exception:
            pass

        ClickEvent.objects.create(
            link=link,
            ip_address=_normalize_ip_for_inet(ip_address),
            user_agent=ua_raw,
            device=(device or 'Other')[:50],
            browser=(browser or 'Unknown')[:50],
            referrer=(referrer or '').strip()[:2048] or None,
            source=(source or 'link')[:16],
            country=(country or '').strip()[:100] or None,
            city=(city or '').strip()[:100] or None,
            timestamp=timezone.now(),
        )
    except Exception as exc:
        logger.warning('Failed to record click event: %s', type(exc).__name__)


@shared_task
def send_welcome_email_task(user_email, username):
    """Send a welcome email without logging email addresses or recipient PII."""
    subject = "Welcome to Trimrr!"
    message = (
        f"Hello {username},\n\n"
        "Welcome to Trimrr — your URL Shortener!\n\n"
        "Let us know if you need any help.\n\n"
        "Best,\nThe Trimrr Team"
    )

    try:
        send_mail(
            subject,
            message,
            getattr(settings, 'DEFAULT_FROM_EMAIL', 'Trimrr <noreply@trimrr.co>'),
            [user_email],
            fail_silently=False,
        )
    except Exception as exc:
        logger.warning('Failed to send welcome email: %s', type(exc).__name__)
