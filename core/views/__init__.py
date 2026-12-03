"""
core/views/__init__.py
Re-exports all views so existing imports like
`from core.views import HomeView` continue to work.
"""

# ── Page & Stats Views ──────────────────────────────────────────────
from core.views.pages import (
    custom_404_view,
    HomeView,
    HomeStatsView,
    DashboardView,
    DashboardStatsView,
    ShortenedLinkDeleteView,
    MyLinksView,
    AnalyticsView,
    AnalyticsExportView,
    LinkHealthCheckView,
    PricingView,
    PrivacyView,
    TermsView,
    SettingsView,
    ContactView,
    BioPagePublicView,
    FeaturesView,
)

# ── Health Probes ───────────────────────────────────────────────────
from core.views.health import health_check, health_live

# ── Redirect Engine ─────────────────────────────────────────────────
from core.views.redirect import LinkRedirectView, QRRedirectView

# ── QR Code ─────────────────────────────────────────────────────────
from core.views.qr import QRGeneratorView, qr_image_view

# ── REST API ────────────────────────────────────────────────────────
from core.views.api import (
    AISuggestAPIView,
    LinkListCreateAPIView,
    LinkDetailAPIView,
    LinkStatsAPIView,
)

__all__ = [
    # Pages & Stats
    'custom_404_view',
    'HomeView',
    'HomeStatsView',
    'DashboardView',
    'DashboardStatsView',
    'ShortenedLinkDeleteView',
    'MyLinksView',
    'AnalyticsView',
    'AnalyticsExportView',
    'LinkHealthCheckView',
    'PricingView',
    'PrivacyView',
    'TermsView',
    'SettingsView',
    'ContactView',
    # Health
    'health_check',
    'health_live',
    # Redirect
    'LinkRedirectView',
    # QR
    'QRGeneratorView',
    'qr_image_view',
    # API
    'AISuggestAPIView',
    'LinkListCreateAPIView',
    'LinkDetailAPIView',
    'LinkStatsAPIView',
]
