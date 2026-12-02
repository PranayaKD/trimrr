"""Shared URL safety, SSRF IP blocklist, alias, and client IP extraction rules."""
import ipaddress
import re
from urllib.parse import urlparse

from django.conf import settings

MAX_URL_LENGTH = 2048

BLOCKED_KEYWORDS = (
    'phishing',
    'malware',
    'hack',
    'exploit',
)

BLOCKED_EXTENSIONS = (
    '.exe',
    '.bat',
    '.cmd',
    '.scr',
    '.msi',
    '.ps1',
)

ALIAS_PATTERN = re.compile(r'^[a-zA-Z0-9][a-zA-Z0-9\-]{1,48}[a-zA-Z0-9]$')

RESERVED_SLUGS = frozenset({
    'admin',
    'api',
    'api-docs',
    'ai-suggest',
    'accounts',
    'analytics',
    'contact',
    'create-link',
    'dashboard',
    'delete-link',
    'favicon.ico',
    'forgot-password',
    'health',
    'login',
    'logout',
    'media',
    'payments',
    'pricing',
    'privacy',
    'qr',
    'qr-image',
    'reset-password',
    'robots.txt',
    'schema',
    'settings',
    'signup',
    'static',
    'terms',
})

_CGNAT_NETWORK = ipaddress.ip_network('100.64.0.0/10')
_DEFAULT_TRUSTED_PROXY_CIDRS = (
    '127.0.0.1/32',
    '::1/128',
    '10.0.0.0/8',
    '172.16.0.0/12',
    '192.168.0.0/16',
)
_HOSTNAME_LABEL_RE = re.compile(r'^[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?$')
_TLD_RE = re.compile(r'^(?:[a-z]{2,63}|xn--[a-z0-9\-]{1,59})$')


def is_ip_blocked(ip_obj):
    """Return True if the parsed IP is private, loopback, link-local, CGNAT, or non-public."""
    ipv4_mapped = getattr(ip_obj, 'ipv4_mapped', None)
    if ipv4_mapped is not None and is_ip_blocked(ipv4_mapped):
        return True

    sixtofour = getattr(ip_obj, 'sixtofour', None)
    if sixtofour is not None and is_ip_blocked(sixtofour):
        return True

    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
        or getattr(ip_obj, 'is_site_local', False)
    ):
        return True

    if isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _CGNAT_NETWORK:
        return True

    return False


def _extract_host_without_port(raw_host):
    """Extract normalized lowercase hostname from a host[:port] string, including IPv6 literals."""
    candidate = (raw_host or '').strip()
    if not candidate:
        return ''
    try:
        parsed_host = urlparse(f'//{candidate}').hostname
    except ValueError:
        return ''
    return (parsed_host or '').lower().rstrip('.')


def _get_blocked_self_hosts(request=None):
    """Collect hostnames owned by this deployment to block redirect loops."""
    blocked = {'localhost', '127.0.0.1', '::1', '0.0.0.0'}

    public_base_url = getattr(settings, 'PUBLIC_BASE_URL', '')
    if public_base_url:
        try:
            public_host = urlparse(public_base_url).hostname
        except ValueError:
            public_host = None
        if public_host:
            blocked.add(public_host.lower().rstrip('.'))

    for entry in getattr(settings, 'ALLOWED_HOSTS', ()):
        normalized = (entry or '').strip().lower().rstrip('.')
        if not normalized or '*' in normalized or normalized.startswith('.'):
            continue
        if normalized.startswith('[') and normalized.endswith(']'):
            normalized = normalized[1:-1]
        if normalized:
            blocked.add(normalized)

    if request is not None:
        try:
            request_host = request.get_host()
        except Exception:
            request_host = ''
        extracted = _extract_host_without_port(request_host)
        if extracted:
            blocked.add(extracted)

    return blocked


def _parse_literal_ip(hostname):
    """Parse a standard IPv4 or IPv6 literal, stripping any IPv6 zone identifier."""
    candidate = hostname.split('%', 1)[0]
    try:
        return ipaddress.ip_address(candidate)
    except ValueError:
        return None


def _is_valid_public_hostname(hostname):
    """Validate standard DNS hostname syntax and reject integer, octal, or hex IP tricks."""
    if not hostname or ':' in hostname or len(hostname) > 253:
        return False

    try:
        ascii_host = hostname.encode('idna').decode('ascii').lower()
    except UnicodeError:
        return False

    labels = ascii_host.split('.')
    # Require a multi-label domain with a non-numeric TLD so decimal/octal/hex IP forms fail.
    if len(labels) < 2:
        return False

    if not all(_HOSTNAME_LABEL_RE.fullmatch(label) for label in labels):
        return False

    return bool(_TLD_RE.fullmatch(labels[-1]))


def is_self_referencing_url(url, request=None):
    """Return True if url targets the current app host, PUBLIC_BASE_URL, or loopback."""
    if not isinstance(url, str):
        return False
    cleaned = url.strip()
    if not cleaned:
        return False
    try:
        parsed = urlparse(cleaned)
        raw_host = parsed.hostname
    except ValueError:
        return False

    if not raw_host:
        return False

    hostname = raw_host.lower().rstrip('.')
    if hostname == 'localhost' or hostname.endswith('.localhost'):
        return True

    return hostname in _get_blocked_self_hosts(request=request)


def validate_url_safety(url, request=None, max_length=MAX_URL_LENGTH):
    """Validate destination URL scheme, length, SSRF IP rules, self-reference, and blocklists."""
    if not isinstance(url, str):
        return False, "Please enter a valid URL."

    # Check control characters before stripping so trailing \r or \n cannot pass silently.
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in url):
        return False, "URL contains invalid control characters."

    cleaned = url.strip()
    if not cleaned:
        return False, "URL cannot be empty."

    if len(cleaned) > max_length:
        return False, f"URL must not exceed {max_length} characters."

    try:
        parsed = urlparse(cleaned)
        _ = parsed.port
        raw_host = parsed.hostname
    except ValueError:
        return False, "Please enter a valid URL."

    scheme = (parsed.scheme or '').lower()
    if scheme not in {'http', 'https'}:
        return False, "Only http and https URLs are allowed."

    if not raw_host or '\\' in (parsed.netloc or ''):
        return False, "URL must include a valid hostname."

    hostname = raw_host.lower().rstrip('.')
    if not hostname:
        return False, "URL must include a valid hostname."

    if hostname == 'localhost' or hostname.endswith('.localhost') or hostname in _get_blocked_self_hosts(request=request):
        return False, "You cannot shorten URLs from this domain."

    ip_obj = _parse_literal_ip(hostname)
    if ip_obj is not None:
        if is_ip_blocked(ip_obj):
            return False, "URLs targeting internal or restricted IP addresses are not allowed."
    elif not _is_valid_public_hostname(hostname):
        return False, "URL hostname is invalid or uses an unsupported address format."

    lower = cleaned.lower()
    for kw in BLOCKED_KEYWORDS:
        if kw in lower:
            return False, f"This URL contains a blocked keyword ('{kw}') and cannot be shortened."

    path = (parsed.path or '').lower()
    for ext in BLOCKED_EXTENSIONS:
        if path.endswith(ext):
            return False, f"Direct links to executable files ({ext}) are not allowed."

    return True, None


def validate_alias(alias):
    """Validate optional custom alias syntax and reserved route slug exclusions."""
    if not alias:
        return True, None

    if not isinstance(alias, str):
        return False, "Alias must be a string."

    if alias.lower() in RESERVED_SLUGS:
        return False, f"'{alias}' is a reserved word and cannot be used as an alias."

    if not ALIAS_PATTERN.fullmatch(alias):
        return False, "Alias must be 3-50 characters, alphanumeric and hyphens only."

    return True, None


def _parse_ip(raw_value):
    """Parse an IPv4 or IPv6 string cleanly, returning None on empty or malformed input."""
    candidate = (raw_value or '').strip()
    if not candidate:
        return None
    try:
        return ipaddress.ip_address(candidate)
    except ValueError:
        return None


def _get_trusted_proxy_networks():
    """Compile configured trusted reverse-proxy CIDRs into ipaddress network objects."""
    raw_cidrs = getattr(settings, 'TRUSTED_PROXY_IPS', _DEFAULT_TRUSTED_PROXY_CIDRS)
    networks = []
    for entry in raw_cidrs:
        text = (entry or '').strip()
        if not text:
            continue
        try:
            networks.append(ipaddress.ip_network(text, strict=False))
        except ValueError:
            continue
    return networks


def _is_trusted_proxy(ip_obj, trusted_networks):
    """Check whether ip_obj (or its embedded IPv4-mapped address) belongs to trusted_networks."""
    candidates = [ip_obj]
    ipv4_mapped = getattr(ip_obj, 'ipv4_mapped', None)
    if ipv4_mapped is not None:
        candidates.append(ipv4_mapped)

    for candidate in candidates:
        for net in trusted_networks:
            if candidate.version == net.version and candidate in net:
                return True
    return False


def get_client_ip(request):
    """Extract the rightmost untrusted client IP when behind a trusted proxy, else REMOTE_ADDR."""
    remote_raw = (request.META.get('REMOTE_ADDR') or '').strip()
    remote_ip = _parse_ip(remote_raw)
    if remote_ip is None:
        return remote_raw

    trusted_networks = _get_trusted_proxy_networks()
    if not _is_trusted_proxy(remote_ip, trusted_networks):
        return str(remote_ip)

    xff_raw = request.META.get('HTTP_X_FORWARDED_FOR', '')
    if not xff_raw or not xff_raw.strip():
        return str(remote_ip)

    parts = [part.strip() for part in xff_raw.split(',') if part.strip()]
    if not parts:
        return str(remote_ip)

    # Walk right-to-left so client-forged leftmost headers cannot bypass proxy stripping.
    for entry in reversed(parts):
        entry_ip = _parse_ip(entry)
        if entry_ip is None:
            return str(remote_ip)
        if _is_trusted_proxy(entry_ip, trusted_networks):
            continue
        return str(entry_ip)

    return str(remote_ip)
