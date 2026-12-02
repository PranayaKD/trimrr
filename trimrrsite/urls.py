from django.contrib import admin
from django.urls import include, path

from accounts.views import (
    APIKeyListCreateView,
    APIKeyRevokeView,
    ForgotPasswordView,
    LogoutView,
    ProfileView,
    RegisterView,
    ResetPasswordView,
    ResetPasswordWebView,
    ThrottledTokenObtainPairView,
    ThrottledTokenRefreshView,
)
from core.views import (
    AISuggestAPIView,
    LinkDetailAPIView,
    LinkListCreateAPIView,
    LinkStatsAPIView,
    health_check,
    health_live,
)

urlpatterns = [
    path('health/', health_check, name='health'),
    path('health/live/', health_live, name='health_live'),
    path('health/ready/', health_check, name='health_ready'),
    path('admin/', admin.site.urls),
    path('reset-password/', ResetPasswordWebView.as_view(), name='web_reset_password'),
    path('accounts/', include('allauth.urls')),

    # --- Auth API ---
    path('api/auth/register/', RegisterView.as_view(), name='api_register'),
    path('api/auth/login/', ThrottledTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('api/auth/token/refresh/', ThrottledTokenRefreshView.as_view(), name='token_refresh'),
    path('api/auth/logout/', LogoutView.as_view(), name='api_logout'),
    path('api/auth/profile/', ProfileView.as_view(), name='api_profile'),
    path('api/auth/forgot-password/', ForgotPasswordView.as_view(), name='api_forgot_password'),
    path('api/auth/reset-password/', ResetPasswordView.as_view(), name='api_reset_password'),
    path('api/auth/api-keys/', APIKeyListCreateView.as_view(), name='api_key_list_create'),
    path(
        'api/auth/api-keys/<int:key_id>/revoke/',
        APIKeyRevokeView.as_view(),
        name='api_key_revoke',
    ),

    # --- Links API ---
    path('api/links/', LinkListCreateAPIView.as_view(), name='api_link_list'),
    path('api/links/ai-suggest/', AISuggestAPIView.as_view(), name='api_ai_suggest'),
    path('api/links/<str:short_code>/', LinkDetailAPIView.as_view(), name='api_link_detail'),
    path('api/links/<str:short_code>/stats/', LinkStatsAPIView.as_view(), name='api_link_stats'),

    # --- Payments API ---
    path('payments/', include('payments.urls')),

    # --- Core Routes (Templates & Redirects) ---
    path('', include('core.urls')),
]

handler404 = 'core.views.custom_404_view'
