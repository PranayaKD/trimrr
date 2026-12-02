"""Optional SSRF-guarded metadata fetcher for AI link title and slug enrichment."""
from html.parser import HTMLParser
import ipaddress
import socket
from urllib.parse import urljoin, urlparse

from django.conf import settings
import requests

from core.services.validation import is_ip_blocked, validate_url_safety

_CONNECT_TIMEOUT_SECONDS = 2.0
_READ_TIMEOUT_SECONDS = 3.0
_MAX_HTML_BYTES = 65536
_MAX_REDIRECT_HOPS = 2
_ALLOWED_CONTENT_TYPES = ('text/html', 'application/xhtml+xml')
_USER_AGENT = 'TrimrrMetadataBot/1.0 (+https://trimrr.local)'


class _MetaTagParser(HTMLParser):
    """Minimal HTML head parser extracting page title and meta description safely."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._in_title = False
        self.title_parts: list[str] = []
        self.description: str = ''

    def handle_starttag(self, tag, attrs):
        tag_lower = tag.lower()
        if tag_lower == 'title':
            self._in_title = True
            return
        if tag_lower == 'meta' and not self.description:
            attr_map = {str(k).lower(): str(v or '') for k, v in attrs}
            meta_name = attr_map.get('name', '').strip().lower()
            meta_prop = attr_map.get('property', '').strip().lower()
            if meta_name == 'description' or meta_prop == 'og:description':
                content = attr_map.get('content', '').strip()
                if content:
                    self.description = content

    def handle_endtag(self, tag):
        if tag.lower() == 'title':
            self._in_title = False

    def handle_data(self, data):
        if self._in_title and data:
            self.title_parts.append(data)


def _clean_text(raw: str, max_len: int) -> str:
    stripped = ''.join(ch if (ord(ch) >= 32 and ord(ch) != 127) else ' ' for ch in (raw or ''))
    collapsed = ' '.join(stripped.split())
    if len(collapsed) > max_len:
        return collapsed[:max_len].rstrip()
    return collapsed


def _validate_resolved_ips(hostname: str, port: int) -> bool:
    """Resolve DNS up front and reject any private, loopback, link-local, or CGNAT IP."""
    try:
        addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except OSError:
        return False

    if not addr_info:
        return False

    for _, _, _, _, sockaddr in addr_info:
        ip_raw = sockaddr[0]
        # Strip IPv6 scope ID if present before ipaddress parsing.
        ip_clean = ip_raw.split('%', 1)[0]
        try:
            ip_obj = ipaddress.ip_address(ip_clean)
        except ValueError:
            return False
        if is_ip_blocked(ip_obj):
            return False
    return True


def fetch_safe_url_metadata(url: str) -> tuple[str, str]:
    """Fetch bounded HTML title and description when AI_FETCH_METADATA is enabled."""
    if not getattr(settings, 'AI_FETCH_METADATA', False):
        return '', ''

    current_url = (url or '').strip()
    try:
        for _ in range(_MAX_REDIRECT_HOPS + 1):
            is_safe, _ = validate_url_safety(current_url)
            if not is_safe:
                return '', ''

            parsed = urlparse(current_url)
            hostname = (parsed.hostname or '').strip()
            port = parsed.port or (443 if parsed.scheme.lower() == 'https' else 80)
            if not hostname or not _validate_resolved_ips(hostname, port):
                return '', ''

            with requests.get(
                current_url,
                headers={'User-Agent': _USER_AGENT},
                timeout=(_CONNECT_TIMEOUT_SECONDS, _READ_TIMEOUT_SECONDS),
                allow_redirects=False,
                stream=True,
            ) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get('Location', '').strip()
                    if not location:
                        return '', ''
                    current_url = urljoin(current_url, location)
                    continue

                if response.status_code >= 400:
                    return '', ''

                content_type = response.headers.get('Content-Type', '').split(';', 1)[0].strip().lower()
                if content_type not in _ALLOWED_CONTENT_TYPES:
                    return '', ''

                raw_chunks: list[bytes] = []
                total_bytes = 0
                for chunk in response.iter_content(chunk_size=8192):
                    if not chunk:
                        continue
                    remaining = _MAX_HTML_BYTES - total_bytes
                    if remaining <= 0:
                        break
                    raw_chunks.append(chunk[:remaining])
                    total_bytes += min(len(chunk), remaining)
                    if total_bytes >= _MAX_HTML_BYTES:
                        break

                encoding = response.encoding or 'utf-8'
                html_text = b''.join(raw_chunks).decode(encoding, errors='replace')
                parser = _MetaTagParser()
                parser.feed(html_text)
                parser.close()

                title = _clean_text(' '.join(parser.title_parts), max_len=200)
                description = _clean_text(parser.description, max_len=400)
                return title, description
    except Exception:
        return '', ''

    return '', ''
