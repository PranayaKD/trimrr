"""Template-rendered page views and JSON dashboard/home stats views."""
import logging
from urllib.parse import urlparse

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import EmailMessage
from django.core.validators import validate_email
from django.db.models import Count
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_datetime
from django.utils.decorators import method_decorator
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django_ratelimit.decorators import ratelimit
from django_ratelimit.exceptions import Ratelimited
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.services import AccountValidationError, update_user_profile
from analytics.services import (
    get_dashboard_summary,
    get_home_stats_summary,
    get_link_analytics,
)
from core.models import ShortenedLink
from core.services.links import (
    GuestLimitError,
    LinkConflictError,
    LinkValidationError,
    QuotaExceededError,
    create_authenticated_link,
    create_guest_link,
    deactivate_owned_link,
    get_owned_link,
    get_user_quota_status,
)

logger = logging.getLogger('trimrr.pages')

_ALLOWED_NEXT_PATHS = frozenset({'/', '/dashboard/', '/dashboard/links/'})
_DASHBOARD_NEXT_PATHS = frozenset({'/dashboard/', '/dashboard/links/'})
_CONTACT_RECIPIENTS = ['dashpranaya786@gmail.com']


def _resolve_safe_next_url(request, allowed_paths=_ALLOWED_NEXT_PATHS):
    """Return an allowlisted relative redirect path on the same host, or None."""
    raw_next = (request.POST.get('next') or request.GET.get('next') or '').strip()
    if not raw_next:
        return None
    if not url_has_allowed_host_and_scheme(
        url=raw_next,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return None
    parsed = urlparse(raw_next)
    if parsed.scheme or parsed.netloc or not raw_next.startswith('/'):
        return None
    if parsed.path in allowed_paths:
        return raw_next
    return None


def custom_404_view(request, exception=None):
    return render(request, '404.html', status=404)


class HomeView(View):
    """Landing page and web link creation endpoint for guests and authenticated users."""

    template_name = 'home.html'

    def dispatch(self, request, *args, **kwargs):
        try:
            return super().dispatch(request, *args, **kwargs)
        except Ratelimited:
            return HttpResponse('Too many requests. Please try again later.', status=429)

    def get(self, request):
        return render(request, self.template_name, self._get_stats_context(request))

    @method_decorator(ratelimit(key='ip', rate='30/m', method='POST', block=True))
    def post(self, request):
        safe_next = _resolve_safe_next_url(request)
        url_name = getattr(getattr(request, 'resolver_match', None), 'url_name', None)
        is_create_link = url_name == 'create_link'

        original_url = request.POST.get('url')
        if original_url is None:
            original_url = request.POST.get('original_url', '')

        if not original_url.strip():
            if safe_next:
                messages.error(request, 'Please enter a valid URL.')
                return redirect(safe_next)
            if is_create_link:
                messages.error(request, 'Please enter a valid URL.')
                return redirect('dashboard')
            return render(request, self.template_name, self._get_stats_context(request))

        custom_alias = (
            request.POST.get('alias')
            if 'alias' in request.POST
            else request.POST.get('custom_alias')
        )
        title = request.POST.get('title', '')
        raw_expires_at = (request.POST.get('expires_at') or '').strip()

        if request.user.is_authenticated:
            expires_at = None
            if raw_expires_at:
                expires_at = parse_datetime(raw_expires_at)
                if expires_at is None:
                    messages.error(request, 'Invalid expiration date/time format.')
                    return redirect(safe_next or ('dashboard' if is_create_link else 'home'))

            try:
                link = create_authenticated_link(
                    user=request.user,
                    original_url=original_url,
                    custom_alias=custom_alias,
                    title=title,
                    expires_at=expires_at,
                    request=request,
                )
            except (QuotaExceededError, LinkConflictError, LinkValidationError) as exc:
                messages.error(request, str(exc))
                return redirect(safe_next or ('dashboard' if is_create_link else 'home'))

            messages.success(request, 'Link created successfully!')
            if safe_next and (safe_next != '/' or is_create_link):
                return redirect(safe_next)
            if is_create_link:
                return redirect('dashboard')

            short_path = f'/{link.custom_alias or link.short_code}/'
            short_url = request.build_absolute_uri(short_path)
            return render(
                request,
                self.template_name,
                {
                    'short_url': short_url,
                    **self._get_stats_context(request),
                },
            )

        try:
            link = create_guest_link(
                request,
                original_url=original_url,
                custom_alias=custom_alias,
                title=title,
                expires_at=raw_expires_at or None,
            )
        except GuestLimitError as exc:
            messages.error(request, str(exc))
            return redirect('account_login')
        except (LinkConflictError, LinkValidationError) as exc:
            messages.error(request, str(exc))
            return redirect(safe_next or 'home')

        messages.success(request, 'Link created successfully!')
        if safe_next == '/':
            return redirect('/')

        short_path = f'/{link.short_code}/'
        short_url = request.build_absolute_uri(short_path)
        return render(
            request,
            self.template_name,
            {
                'short_url': short_url,
                **self._get_stats_context(request),
            },
        )

    @staticmethod
    def _get_stats_context(request=None):
        """Return cached home statistics plus recent active links for logged-in users."""
        summary = (
            get_dashboard_summary(request.user)
            if request.user.is_authenticated
            else {'total_clicks': 0, 'active_links': 0, 'daily_stats': []}
        )
        recent_links = []
        if request and request.user.is_authenticated:
            recent_links = (
                ShortenedLink.objects
                .filter(owner=request.user, is_active=True)
                .annotate(total_clicks=Count('clicks'))
                .order_by('-created_at')[:3]
            )
        return {
            **summary,
            'recent_links': recent_links,
        }


class HomeStatsView(View):
    """Public JSON endpoint serving cached home page statistics."""

    def get(self, request):
        if request.user.is_authenticated:
            return JsonResponse(get_dashboard_summary(request.user))
        return JsonResponse({'total_clicks': 0, 'active_links': 0, 'daily_stats': []})


class DashboardView(LoginRequiredMixin, View):
    """Authenticated user dashboard with consolidated stats, plan badge, and links."""

    template_name = 'dashboard.html'

    def get(self, request):
        links = (
            ShortenedLink.objects
            .filter(owner=request.user, is_active=True)
            .annotate(total_clicks=Count('clicks'))
            .order_by('-created_at')
        )
        summary = get_dashboard_summary(request.user)
        context = {
            **summary,
            'links': links,
        }
        return render(request, self.template_name, context)


class DashboardStatsView(APIView):
    """JSON endpoint returning live dashboard KPIs, plan status, and UTC quotas."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(get_dashboard_summary(request.user), status=status.HTTP_200_OK)


class ShortenedLinkDeleteView(LoginRequiredMixin, View):
    """Deactivate an owned link and evict redirect caches without freeing quota."""

    def post(self, request, pk):
        link = get_object_or_404(ShortenedLink, pk=pk, owner=request.user)
        deactivate_owned_link(link)
        messages.success(request, 'Link deactivated successfully.')
        safe_next = _resolve_safe_next_url(request, allowed_paths=_DASHBOARD_NEXT_PATHS)
        return redirect(safe_next or 'dashboard')


class MyLinksView(LoginRequiredMixin, View):
    """Authenticated link management listing with annotated click counts."""

    template_name = 'my_links.html'

    def get(self, request):
        links = (
            ShortenedLink.objects
            .filter(owner=request.user, is_active=True)
            .annotate(total_clicks=Count('clicks'))
            .order_by('-created_at')
        )
        return render(request, self.template_name, {'links': links})


class AnalyticsView(LoginRequiredMixin, View):
    """Owner-only per-link analytics view supporting short_code or custom_alias."""

    template_name = 'analytics.html'

    def get(self, request, short_code):
        link = get_owned_link(short_code, request.user)
        analytics_data = get_link_analytics(link)
        context = {
            **analytics_data,
            'link': link,
            'analytics_data': analytics_data,
            'daily_stats': analytics_data['clicks_per_day'],
            'clicks': analytics_data['recent_clicks'],
        }
        return render(request, self.template_name, context)


class AnalyticsExportView(LoginRequiredMixin, View):
    """Export per-link click logs as CSV or JSON for the link owner."""

    def get(self, request, short_code):
        import csv
        from django.http import HttpResponse, JsonResponse

        link = get_owned_link(short_code, request.user)
        fmt = (request.GET.get('format') or 'csv').lower()
        clicks = link.clicks.order_by('-timestamp').values(
            'timestamp', 'country', 'city', 'device', 'browser', 'referrer', 'source',
        )

        if fmt == 'json':
            rows = [
                {
                    **row,
                    'timestamp': row['timestamp'].isoformat() if row['timestamp'] else None,
                }
                for row in clicks
            ]
            response = JsonResponse({'short_code': link.short_code, 'clicks': rows})
            response['Content-Disposition'] = f'attachment; filename="{link.short_code}-analytics.json"'
            return response

        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = f'attachment; filename="{link.short_code}-analytics.csv"'
        writer = csv.writer(response)
        writer.writerow(['timestamp', 'country', 'city', 'device', 'browser', 'referrer', 'source'])
        for row in clicks:
            writer.writerow([
                row['timestamp'].isoformat() if row['timestamp'] else '',
                row['country'] or '',
                row['city'] or '',
                row['device'] or '',
                row['browser'] or '',
                row['referrer'] or '',
                row['source'] or '',
            ])
        return response


class LinkHealthCheckView(LoginRequiredMixin, View):
    """On-demand destination health check for a link owned by the current user."""

    def post(self, request, short_code):
        from django.http import JsonResponse
        from core.services.health import update_link_health

        link = get_owned_link(short_code, request.user)
        update_link_health(link)
        return JsonResponse({
            'short_code': link.short_code,
            'health_status': link.health_status,
            'health_status_code': link.health_status_code,
            'last_health_check': link.last_health_check.isoformat() if link.last_health_check else None,
        })


class PricingView(View):
    template_name = 'pricing.html'

    def get(self, request):
        return render(request, self.template_name)


class PrivacyView(View):
    template_name = 'privacy.html'

    def get(self, request):
        return render(request, self.template_name)


class TermsView(View):
    template_name = 'terms.html'

    def get(self, request):
        return render(request, self.template_name)


class SettingsView(LoginRequiredMixin, View):
    """Account settings view handling CSRF-protected profile updates."""

    template_name = 'settings.html'

    def get(self, request):
        return render(request, self.template_name, get_user_quota_status(request.user))

    def post(self, request):
        first_name = request.POST.get('first_name')
        last_name = request.POST.get('last_name')
        email = request.POST.get('email')

        try:
            update_user_profile(
                request.user,
                first_name=first_name,
                last_name=last_name,
                email=email,
            )
            messages.success(request, 'Profile updated successfully.')
        except AccountValidationError as exc:
            messages.error(request, exc.message)

        return redirect('settings')


class BioPagePublicView(View):
    """Public Link-in-Bio landing page (/p/<slug>/)."""

    def get(self, request, slug):
        from core.models import BioPage

        page = BioPage.objects.filter(slug=slug, is_published=True).first()
        if not page:
            return render(request, '404.html', status=404)
        items = page.items.filter(is_active=True).order_by('position', 'id')
        return render(request, 'bio_page.html', {'page': page, 'items': items})


class FeaturesView(View):
    """Public features showcase page (/features/)."""

    def get(self, request):
        return render(request, 'features.html')


class ContactView(View):
    """Rate-limited contact form validating email and preventing SMTP header injection."""

    template_name = 'contact.html'

    def dispatch(self, request, *args, **kwargs):
        try:
            return super().dispatch(request, *args, **kwargs)
        except Ratelimited:
            return HttpResponse('Too many requests. Please try again later.', status=429)

    def get(self, request):
        return render(request, self.template_name)

    @method_decorator(ratelimit(key='ip', rate='10/m', method='POST', block=True))
    def post(self, request):
        name = request.POST.get('name', '').strip()
        email = request.POST.get('email', '').strip()
        subject = request.POST.get('subject', 'general').strip() or 'general'
        message_body = request.POST.get('message', '').strip()

        if not all([name, email, message_body]):
            messages.error(request, 'Please fill in all required fields.')
            return redirect('contact')

        if any('\r' in value or '\n' in value for value in (name, email, subject)):
            messages.error(request, 'Invalid characters in form fields.')
            return redirect('contact')

        try:
            validate_email(email)
        except DjangoValidationError:
            messages.error(request, 'Please enter a valid email address.')
            return redirect('contact')

        full_subject = f'[Trimrr Contact] {subject.title()} — from {name}'
        full_message = (
            f'Name: {name}\nEmail: {email}\nSubject: {subject}\n\n{message_body}'
        )

        try:
            email_message = EmailMessage(
                subject=full_subject,
                body=full_message,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=_CONTACT_RECIPIENTS,
                reply_to=[email],
            )
            email_message.send(fail_silently=False)
            messages.success(request, "Message sent successfully! We'll get back to you soon.")
        except Exception as exc:
            logger.warning('Contact form delivery failed: %s', type(exc).__name__)
            messages.error(
                request,
                'Unable to send your message right now. Please try again later.',
            )

        return redirect('contact')
