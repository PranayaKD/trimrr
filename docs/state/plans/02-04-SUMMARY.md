# Plan 2.4 Summary — Core Serializers, API & Page View Refactoring, and Root URL Wiring

- **Executed**: 2026-11-30
- **Plan**: `projects/trimrr/docs/state/plans/02-04-PLAN.md`
- **Status**: Implementation complete; host-level `skyler` Django runtime verification pending parent orchestrator execution

## Files & Symbols Modified

1. `projects/trimrr/trimrrsite/settings.py`
   - Prepended `'accounts.authentication.APIKeyAuthentication'` before `'JWTAuthentication'` and `'SessionAuthentication'` in `REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES']`.

2. `projects/trimrr/core/serializers.py`
   - Added `LinkPagination(PageNumberPagination)` (`page_size = 20`, `page_size_query_param = 'page_size'`, `max_page_size = 100`) raising `ValidationError` (`400`) on non-integer or non-positive `page_size`.
   - Updated `LinkSerializer` to prefer annotated `total_clicks` (`getattr(obj, 'total_clicks', None)`) before falling back to `obj.clicks.count()`, and build `short_url` from `custom_alias or short_code`.
   - Added `_BaseLinkWriteSerializer`, `LinkCreateSerializer`, and `LinkUpdateSerializer` allowlisting `['original_url', 'custom_alias', 'title', 'expires_at']` (plus `'is_active'` on `LinkUpdateSerializer`), coercing `custom_alias == ''` to `None`, preserving raw control characters until `validate_url_safety(..., request=...)` inspects them, enforcing `validate_alias`, and requiring future `expires_at`.
   - Added `AISuggestRequestSerializer` (`url` validated via `validate_url_safety`, optional `hint` capped at `200` chars with ASCII control characters stripped) for Wave 6 (`04-01`).

3. `projects/trimrr/core/views/api.py`
   - Refactored `LinkListCreateAPIView`: `get` filters by `owner=request.user`, optional `q` (`icontains` across `original_url`, `short_code`, `custom_alias`, `title`), optional `is_active` (`'true'`/`'false'`), allowlisted `sort` (`-created_at`, `created_at`, `-total_clicks`, `total_clicks`), annotates `.annotate(total_clicks=Count('clicks'))`, and paginates with `LinkPagination`; `post` validates via `LinkCreateSerializer` and delegates to `create_authenticated_link` (`QuotaExceededError` -> `403 quota_exceeded`, `LinkConflictError` -> `409 conflict`, `LinkValidationError` -> `400 validation_error` via `api_exception_handler`).
   - Refactored `LinkDetailAPIView`: resolves `get_owned_link(short_code, request.user)` (`404` otherwise); `patch` validates via `LinkUpdateSerializer` and delegates to `update_owned_link` (evicting `short_code`, old alias, and new alias caches, returning updated `LinkSerializer`); `delete` calls `delete_owned_link` (`204`).
   - Refactored `LinkStatsAPIView`: resolves `get_owned_link(short_code, request.user)` and returns `get_link_analytics(link)` (`ClickSerializer` omits `country`/`city`).

4. `projects/trimrr/core/views/pages.py` & `projects/trimrr/core/views/__init__.py`
   - Removed all `HX-Request` and `HX-Target` branches across `HomeView`, `DashboardView`, and `AnalyticsView`.
   - Updated `HomeView`: `get` uses `get_home_stats_summary()` plus user `recent_links` annotated with `total_clicks`; `post` is guarded by `@method_decorator(ratelimit(key='ip', rate='30/m', method='POST', block=True))` (returning `429` on `Ratelimited`), enforces `_resolve_safe_next_url` (`url_has_allowed_host_and_scheme` + `{'/', '/dashboard/', '/dashboard/links/'}`), delegates authenticated requests to `create_authenticated_link` (parsing `expires_at` via `parse_datetime`), and delegates anonymous requests to `create_guest_link` (`GuestLimitError` flashes limit message and redirects to `'account_login'`).
   - Added `HomeStatsView(View)` returning `JsonResponse(get_home_stats_summary())`.
   - Updated `DashboardView` to annotate `links` with `total_clicks` and merge `get_dashboard_summary(request.user)` context.
   - Updated `DashboardStatsView(APIView)` (`permission_classes = [IsAuthenticated]`) returning `get_dashboard_summary(request.user)` JSON (`200 OK`, `401 not_authenticated` envelope when anonymous, supporting Session, JWT, and `X-API-Key`).
   - Updated `ShortenedLinkDeleteView` to call `deactivate_owned_link(link)` and honor safe `next` redirects (`'/dashboard/'` or `'/dashboard/links/'`).
   - Updated `MyLinksView` to annotate active links with `total_clicks`.
   - Updated `AnalyticsView` to resolve `get_owned_link(short_code, request.user)` (`short_code | custom_alias`) and pass `get_link_analytics(link)` context plus `link` and `analytics_data`.
   - Updated `SettingsView` (`get` passes `get_user_quota_status(request.user)`; `post` calls `accounts.services.update_user_profile` for `first_name`, `last_name`, `email`).
   - Updated `ContactView`: rate-limited on `POST` (`10/m`, `429` on `Ratelimited`), validates required fields, rejects `\r`/`\n` header injection, validates `email` via `validate_email`, sends via `EmailMessage` with `from_email=settings.DEFAULT_FROM_EMAIL`, `reply_to=[email]`, and `to=['dashpranaya786@gmail.com']` (removing `dashpranaya28@gmail.com`).
   - Updated `core/views/__init__.py` to export `HomeStatsView`, `health_check`, and `health_live`.

5. `projects/trimrr/core/urls.py` & `projects/trimrr/trimrrsite/urls.py`
   - Added `path('home/stats/', views.HomeStatsView.as_view(), name='home_stats')` in `core/urls.py` before `path('<str:short_code>/', views.LinkRedirectView.as_view(), name='redirect')`.
   - Wired `trimrrsite/urls.py` per `API_CONTRACTS.md` and `02-04-PLAN.md` (with `health/`, `health/live/`, `health/ready/`, `reset-password/` -> `ResetPasswordWebView`, `accounts/`, `api/auth/login/` -> `ThrottledTokenObtainPairView`, `api/auth/token/refresh/` -> `ThrottledTokenRefreshView`, `api/auth/logout/` -> `LogoutView`, `api/auth/api-keys/` -> `APIKeyListCreateView`, `api/auth/api-keys/<int:key_id>/revoke/` -> `APIKeyRevokeView`, `api/links/*`, and `payments/` all mounted before `path('', include('core.urls'))`).
   - Note on contract alignment: kept `API_CONTRACTS.md` and `02-04-PLAN.md` canonical routes (`/health/`, `/home/stats/`, `/api/auth/api-keys/`, `/api/auth/api-keys/<int:key_id>/revoke/`), which match `accounts.models.APIKey` (`BigAutoField` PK) and `accounts.views.APIKeyRevokeView(key_id)`; left a comment marker above `api/links/<str:short_code>/` for Wave 6 (`04-01`) to mount `api/links/ai-suggest/`.

## Verification Status

- **Sandbox Constraint**: `C:\Users\dashp\skyler\Scripts\python.exe` is inaccessible from the subagent sandbox (`ObjectNotFound`).
- **Completed Checks**:
  - `C:\Users\dashp\AppData\Local\Programs\Python\Python312\python.exe -B` AST syntax parse across all 7 modified files (`AST_PARSE_OK 7`, exit code `0`).
  - AST local import cross-reference across all 7 files (`MISSING_LOCAL_IMPORTS: []`, exit code `0`).
  - `Select-String` scan across `projects/trimrr/core/views/*.py` confirmed zero `HX-Request`, `HX-Target`, `htmx`, `hx-`, or `dashpranaya28` occurrences, and `_CONTACT_RECIPIENTS = ['dashpranaya786@gmail.com']`.
- **Parent Host Verification Required**:
  - Run `C:\Users\dashp\skyler\Scripts\python.exe projects/trimrr/manage.py check --settings=trimrrsite.settings_local`
  - Run `C:\Users\dashp\skyler\Scripts\python.exe -c "import os, sys; sys.path.insert(0, 'projects/trimrr'); os.environ['DJANGO_SETTINGS_MODULE']='trimrrsite.settings_test'; import django; django.setup(); from django.urls import reverse; print(reverse('health'), reverse('home_stats'), reverse('api_logout'), reverse('api_key_list_create'), reverse('web_reset_password'), reverse('razorpay_webhook'))"`
