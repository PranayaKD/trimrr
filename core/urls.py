from django.urls import path
from . import views

urlpatterns = [
    path('', views.HomeView.as_view(), name='home'),
    path('dashboard/', views.DashboardView.as_view(), name='dashboard'),
    path('dashboard/links/', views.MyLinksView.as_view(), name='my_links'),
    path('dashboard/links/<str:short_code>/check-health/', views.LinkHealthCheckView.as_view(), name='link_health_check'),
    path('dashboard/settings/', views.SettingsView.as_view(), name='settings'),
    path('dashboard/stats/', views.DashboardStatsView.as_view(), name='dashboard_stats'),
    path('home/stats/', views.HomeStatsView.as_view(), name='home_stats'),
    path('analytics/<str:short_code>/', views.AnalyticsView.as_view(), name='link_analytics'),
    path('analytics/<str:short_code>/export/', views.AnalyticsExportView.as_view(), name='link_analytics_export'),
    path('delete-link/<int:pk>/', views.ShortenedLinkDeleteView.as_view(), name='delete_link'),
    path('pricing/', views.PricingView.as_view(), name='pricing'),
    path('features/', views.FeaturesView.as_view(), name='features'),
    path('create-link/', views.HomeView.as_view(), name='create_link'),
    path('qr/', views.QRGeneratorView.as_view(), name='qr_generator'),
    path('qr-image/', views.qr_image_view, name='qr_image'),
    path('privacy/', views.PrivacyView.as_view(), name='privacy'),
    path('terms/', views.TermsView.as_view(), name='terms'),
    path('contact/', views.ContactView.as_view(), name='contact'),
    path('p/<slug:slug>/', views.BioPagePublicView.as_view(), name='bio_page'),
    path('q/<str:short_code>/', views.QRRedirectView.as_view(), name='qr_redirect'),
    path('<str:short_code>/', views.LinkRedirectView.as_view(), name='redirect'),
]
