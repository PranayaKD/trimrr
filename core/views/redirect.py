"""Hot-path link redirect view and asynchronous click telemetry dispatch."""
from django.shortcuts import redirect, render
from django.views import View

from core.services.redirect import resolve_redirect_target
from core.services.validation import get_client_ip


class LinkRedirectView(View):
    """Resolve short code or custom alias, enforce expiry, and record click telemetry."""

    default_source = 'link'

    def get(self, request, short_code):
        result = resolve_redirect_target(short_code)
        if result.status == 'not_found':
            return render(request, '404.html', status=404)
        if result.status == 'expired':
            return render(
                request,
                '404.html',
                context={'error': 'Link has expired'},
                status=410,
            )

        source = 'qr' if (self.default_source == 'qr' or request.GET.get('src') == 'qr') else self.default_source
        self._log_click(request, short_code, source=source)
        return redirect(result.original_url)

    @staticmethod
    def _log_click(request, short_code, source='link'):
        """Dispatch click logging asynchronously, falling back to sync without failing redirects."""
        from core.tasks import log_click

        ip = get_client_ip(request)
        ua = request.META.get('HTTP_USER_AGENT', '')
        ref = request.META.get('HTTP_REFERER', '')
        country = request.META.get('HTTP_CF_IPCOUNTRY', '') or request.META.get('HTTP_X_VERCEL_IP_COUNTRY', '')
        city = request.META.get('HTTP_X_VERCEL_IP_CITY', '')

        try:
            log_click.delay(short_code, ip, ua, ref, source=source, country=country, city=city)
        except Exception:
            # Never fail a redirect if Celery or analytics persistence errors out.
            try:
                log_click(short_code, ip, ua, ref, source=source, country=country, city=city)
            except Exception:
                pass


class QRRedirectView(LinkRedirectView):
    """Tracked dynamic QR redirect endpoint (/q/<short_code>/)."""

    default_source = 'qr'
