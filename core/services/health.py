"""Destination URL health check service for shortened links."""

from __future__ import annotations

import urllib.error
import urllib.request
from django.utils import timezone

from core.models import ShortenedLink


def check_destination_health(url: str, timeout: float = 5.0) -> tuple[str, int | None]:
    """Return ('healthy'|'broken', status_code) for a destination URL."""
    headers = {'User-Agent': 'TrimrrHealthCheck/1.0'}
    for method in ('HEAD', 'GET'):
        req = urllib.request.Request(url, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                code = getattr(resp, 'status', None) or resp.getcode()
                if code and code >= 400:
                    return 'broken', int(code)
                return 'healthy', int(code) if code else 200
        except urllib.error.HTTPError as exc:
            if method == 'HEAD' and exc.code in (403, 405):
                continue
            return 'broken', int(exc.code)
        except Exception:
            if method == 'HEAD':
                continue
            return 'broken', None
    return 'broken', None


def update_link_health(link: ShortenedLink, timeout: float = 5.0) -> ShortenedLink:
    """Check and persist health_status, health_status_code, and last_health_check."""
    status, code = check_destination_health(link.original_url, timeout=timeout)
    link.health_status = status
    link.health_status_code = code
    link.last_health_check = timezone.now()
    link.save(update_fields=['health_status', 'health_status_code', 'last_health_check'])
    return link
