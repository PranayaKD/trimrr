# System Architecture — Trimrr

> **Phase**: 04 — System Architecture
> **Gate 2 Status**: `APPROVED` (2026-11-30 — includes `SOCIALACCOUNT_LOGIN_ON_GET=False`, `ACCESS_TOKEN_LIFETIME=30m`, `AI_FETCH_METADATA=False` default)
> **Stack**: Django `6.0.5` + DRF `3.15.2` + SimpleJWT `5.4.0` + `django-allauth` `65.11.1` + PostgreSQL `17` + Redis / Celery `5.4.0` (with `LocMemCache` & eager fallback) + `google-genai >= 3.5.0`

---

## 1. High-Level Overview

Trimrr is a modular Django monolith backed exclusively by PostgreSQL 17. Views and DRF serializers handle only HTTP transport, authentication, allowlisted input parsing, and response serialization. Business invariants, atomic quota checks, payment confirmation, cache invalidation, and AI orchestration live in per-app domain service modules (`accounts/services.py`, `core/services/`, `core/ai/`, `analytics/services.py`, `payments/services.py`).

The template layer uses Django server-rendered HTML with Tailwind Play CDN, Alpine.js `3.14.8`, Anime.js `3.2.2`, and vanilla `fetch()` JSON calls. HTMX (`htmx.org`, `hx-*`, `HX-Request`) is removed across all templates and views.

```text
                       ┌───────────────────────────────────────┐
                       │          External Clients             │
                       │  Browser (Session + CSRF / Alpine)    │
                       │  API Consumers (JWT Bearer / X-API-Key)│
                       │  Razorpay (Checkout / Webhook HMAC)   │
                       └───────────────────┬───────────────────┘
                                           │ HTTPS
                                           ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                 Django Edge & Security Middleware Layer                      │
│  SecurityMiddleware -> WhiteNoise -> RequestIDMiddleware -> Session/CSRF ->  │
│  AuthenticationMiddleware -> AccountMiddleware -> Rate Limit / DRF Throttles │
└───────────┬──────────────────────────────┬───────────────────────────────────┘
            │                              │
            ▼                              ▼
┌───────────────────────────┐  ┌───────────────────────────────────────────────┐
│  Django Web Views (HTML)  │  │         DRF API Views (JSON Envelope)         │
│  core/views/pages.py      │  │  accounts/views.py, core/views/api.py         │
│  core/views/redirect.py   │  │  JWTAuthentication, SessionAuthentication,    │
│  core/views/qr.py         │  │  APIKeyAuthentication (X-API-Key)             │
│  payments/views.py        │  └───────────────────────┬───────────────────────┘
└───────────┬───────────────┘                          │
            └──────────────────┬───────────────────────┘
                               ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                         Domain Service Layer                                 │
│  accounts/services.py   core/services/{links,cache,redirect,validation}.py   │
│  analytics/services.py  payments/services.py   core/ai/{service,client}.py   │
└──────┬──────────────────────────────┬─────────────────────────┬──────────────┘
       │                              │                         │
       ▼                              ▼                         ▼
┌─────────────────────┐  ┌──────────────────────────┐  ┌───────────────────────┐
│  PostgreSQL 17      │  │  Cache & Async Queue     │  │  External Providers   │
│  app_trimrr_dev /   │  │  Prod: Redis + Celery    │  │  Razorpay Orders/HMAC │
│  app_trimrr_test    │  │  Win11: LocMem + Eager   │  │  Gemini Interactions  │
│  (No SQLite)        │  │  (Redirect & Rate Limit) │  │  (+ Deterministic     │
└─────────────────────┘  └──────────────────────────┘  │   Slug/Title Fallback)│
                                                       └───────────────────────┘
```

### Trust Boundaries
1. **Public HTTP Edge -> Application**: Untrusted URLs, aliases, `Host` / `X-Forwarded-For` headers, contact messages, and auth credentials enter through `RequestIDMiddleware`, `ALLOWED_HOSTS`, CSRF middleware (for session web routes), DRF throttles / `django-ratelimit`, and shared input validators before reaching domain services.
2. **Auth Gate -> User-Owned Data & Quotas**: Every link detail, stats, API key, profile, and AI suggestion operation filters strictly by `owner=request.user` (returning `404` on cross-user access) and locks `Subscription` / usage rows before mutating quota-governed state.
3. **App Backend -> Razorpay**: Checkout initiation creates server-priced `₹399.00` (`39900` paise) orders. Browser callbacks require CSRF + session + user ownership + `verify_payment_signature`; server-to-server webhooks verify raw `request.body` HMAC-SHA256 (`X-Razorpay-Signature`) fail-closed before entering `transaction.atomic()`.
4. **App Backend -> Untrusted Target Hosts & Google Gemini**: Optional URL metadata fetching runs pre-connect DNS resolution and blocks all loopback, private, link-local, metadata, and reserved IPs. Inputs to Gemini (`url`, `hint`, stripped page title/description) are wrapped as delimited untrusted data; `LLMClient` enforces `store=False`, `timeout=10.0`, Pydantic schema validation, server-side `ALIAS_PATTERN` + collision filtering, and deterministic fallback.

---

## 2. Module Boundaries & Directory Layout

Every view and serializer delegates state transitions to its owning service module. Service modules call Django ORM models inside `transaction.atomic()` and never import HTTP request objects (`HttpRequest`) except for thin boundary helpers like IP extraction (`get_client_ip`).

| App / Module | Responsibility | Owned Models / Tables | Key Dependencies |
|---|---|---|---|
| `trimrrsite/` | Settings (`settings.py`, `settings_local.py`, `settings_test.py`), `RequestIDMiddleware`, `api_exception_handler`, root URLs, Celery app (`celery.py`) | `django_*`, `token_blacklist_*` | `dj-database-url`, `python-decouple`, `whitenoise`, `simplejwt` |
| `accounts/models.py` | Hashed developer API keys and single-use password reset tokens | `accounts_apikey`, `accounts_passwordresettoken`, extends `auth_user` via `0002` CI email index | `auth_user`, `allauth` tables |
| `accounts/authentication.py` | Custom DRF `APIKeyAuthentication` (`X-API-Key`), prefix lookup + `hmac.compare_digest` + 60s throttled `last_used_at` update | Reads/updates `accounts_apikey` | `rest_framework.authentication.BaseAuthentication` |
| `accounts/services.py` | User registration, CI email normalization + `EmailAddress` sync, confirmed account deletion (`OutstandingToken` purge + cache eviction), `APIKey` create/revoke, atomic `PasswordResetToken` issue/consume, JWT logout blacklisting | `auth_user`, `accounts_apikey`, `accounts_passwordresettoken`, `token_blacklist_*` | `core.services.cache`, `django.core.mail`, `PUBLIC_BASE_URL` |
| `accounts/views.py`, `serializers.py`, `adapters.py`, `signals.py` | Auth REST API endpoints, `/reset-password/` web view, `allauth` account adapter (`account.W001` resolved), idempotent `Subscription` signal | Transport only | `accounts/services.py` |
| `core/models.py` | Shortened URLs, immutable monthly link counter, non-PII AI usage/cost telemetry | `core_shortenedlink`, `core_monthlylinkusage`, `core_aiusagelog` | `auth_user` |
| `core/services/validation.py` | Shared URL scheme (`http`/`https`), SSRF/IP blocklist (`ipaddress`), self-reference check, `ALIAS_PATTERN`, expanded `RESERVED_SLUGS`, `BLOCKED_KEYWORDS`, `BLOCKED_EXTENSIONS`, hardened `get_client_ip` | Stateless rules | `ipaddress`, `urllib.parse`, `django.conf.settings` |
| `core/services/cache.py` | Structured redirect payload caching (`link:<short_code>`, `link:<custom_alias>`) with bounded TTL (`min(86400, remaining)`) and `invalidate_link_cache` | Redis / `LocMemCache` | `django.core.cache`, `core/views/helpers.py` |
| `core/services/links.py` | Atomic link creation (Free 15/UTC-month quota via `Subscription` -> `MonthlyLinkUsage` lock order), dual guest 2-link cap, ownership lookup, allowlisted edits, hard delete / deactivation, user quota summary | `core_shortenedlink`, `core_monthlylinkusage`, `payments_subscription` | `core/services/validation.py`, `core/services/cache.py` |
| `core/services/redirect.py` | Hot-path `short_code` / `custom_alias` resolution, `expires_at` enforcement on both cache hits (`410 Gone` + eviction) and minimal `.only(...)` DB fallback | Reads `core_shortenedlink` | `core/services/cache.py` |
| `core/ai/` (`client.py`, `schemas.py`, `metadata.py`, `fallback.py`, `service.py`) | `LLMClient` protocol, `GeminiInteractionsClient` (`google-genai >= 3.5.0`), Pydantic output validation, SSRF-guarded optional metadata fetch, deterministic slug/title fallback, two-phase `AIUsageLog` daily quota (`5/day` Free, `100/day` Pro) | `core_aiusagelog`, reads `core_shortenedlink`, locks `payments_subscription` | `google.genai`, `pydantic >= 2.0`, `core/services/validation.py` |
| `core/views/` (`pages.py`, `api.py`, `redirect.py`, `qr.py`), `core/tasks.py` | Thin HTML pages, JSON endpoints (`/dashboard/stats/`, `/home/stats/`, `/api/links/*`), redirect controller, authenticated QR PNG views, `log_click` Celery task with clamped fields | Transport + task dispatch | `core/services/*`, `core/ai/service.py`, `analytics/services.py` |
| `analytics/models.py`, `services.py`, `serializers.py` | Click event storage and consolidated N+1-free aggregates (dashboard KPIs, daily UTC chart, device/browser/top-10 referrers, recent 20 clicks) | `analytics_clickevent` | `core_shortenedlink`, `core/services/links.py` |
| `payments/models.py`, `services.py`, `views.py`, `urls.py` | `Subscription` (`is_pro_active`), `PaymentTransaction`, call-time Razorpay client, `₹399` checkout order creation, atomic `select_for_update()` callback & webhook confirmation | `payments_subscription`, `payments_paymenttransaction` | `razorpay`, `core.tasks.send_welcome_email_task` |

### Dependency Direction Rules
1. `views` / `serializers` -> `services` / `ai` -> `models`. Views must never write direct multi-table quota or billing logic.
2. `accounts/services.py` may call `core/services/cache.py` for redirect cache eviction on account deletion; `core/services/` never imports `accounts/views.py`.
3. `core/services/links.py` and `core/ai/service.py` depend on `payments.models.Subscription` (locking order: `PaymentTransaction` -> `Subscription` -> `MonthlyLinkUsage` / `AIUsageLog`), while `payments/services.py` never locks `MonthlyLinkUsage` or `AIUsageLog`, keeping the lock graph strictly acyclic.
4. `core/ai/client.py` isolates `google.genai` imports so all unit tests (`Gate 4`) and offline deterministic fallback operate without network access or an active `GEMINI_API_KEY`.

---

## 3. Requirements Traceability Matrix (`REQ-01`–`REQ-15`, `NFR-01`–`NFR-06`)

| ID | Architectural Component(s) | Key Mechanism |
|---|---|---|
| `REQ-01` | `core/views/pages.py`, `core/services/links.py`, `templates/home.html`, `templates/partials/create_link_modal.html` | Dual guest cap (session + IP cache `<= 2`), authenticated modal `next` host-validated redirect or `fetch()` JSON creation |
| `REQ-02` | `core/views/api.py`, `accounts/authentication.py`, `core/serializers.py`, `core/services/links.py` | `APIKeyAuthentication` + JWT + Session, `PageNumberPagination` (`20`/`100`), allowlisted `PATCH` (`custom_alias: null`), `invalidate_link_cache` |
| `REQ-03` | `core/services/validation.py` | Shared `http`/`https` scheme allowlist, `ipaddress` SSRF/loopback/private/metadata block, self-host block, `ALIAS_PATTERN`, expanded `RESERVED_SLUGS` |
| `REQ-04` | `core/views/redirect.py`, `core/services/redirect.py`, `core/services/cache.py` | Dual-key cache (`link:<short_code>`, `link:<custom_alias>`), `expires_at_ts` check on cache hit (`410 Gone` + eviction), minimal `.only()` DB fallback |
| `REQ-05` | `core/views/redirect.py`, `core/tasks.py`, `analytics/models.py` | `log_click.delay(...)` with sync fallback, `user-agents` parsing, clamped `device[:50]`, `browser[:50]`, `referrer[:2048] or None`, `ip_address or None` |
| `REQ-06` | `core/models.py` (`MonthlyLinkUsage`), `core/services/links.py` | Atomic `Subscription` -> `MonthlyLinkUsage` `select_for_update()` lock; `created_count` incremented on creation and never decremented on delete/deactivate (`15/UTC month` Free cap) |
| `REQ-07` | `payments/views.py`, `payments/services.py`, `payments/models.py`, `payments/urls.py` | `POST /payments/checkout/` (`₹399`), CSRF-checked `POST /payments/callback/`, raw-body HMAC `POST /payments/webhook/`, `select_for_update()` idempotent Pro activation |
| `REQ-08` | `analytics/services.py`, `analytics/serializers.py`, `core/views/pages.py`, `core/views/api.py` | Owner-scoped `short_code \| custom_alias` lookup (`404` otherwise), real daily/device/browser/top-10 referrer/recent-20 click queries, no fake percentages or GeoIP claims |
| `REQ-09` | `templates/base.html`, `templates/{home,dashboard,my_links,analytics,settings}.html`, `core/views/pages.py` | Zero HTMX, single `alpinejs@3.14.8`, `animejs@3.2.2`, `fetch()` JSON polling (`/dashboard/stats/`, `/api/links/`, `/api/links/<id>/stats/`), Free/Pro badge, mobile nav, My Links search/QR/delete |
| `REQ-10` | `core/views/qr.py`, `core/services/validation.py` | `LoginRequiredMixin` / `@login_required` (`302` redirect if anonymous), URL safety + `<= 2048` length check (`400` on invalid input) |
| `REQ-11` | `trimrrsite/settings.py`, `accounts/models.py` (`PasswordResetToken`), `accounts/services.py`, `accounts/views.py` | `token_blacklist` app + `POST /api/auth/logout/`, `allauth` `ACCOUNT_SIGNUP_FIELDS` fix (`account.W001` cleared), CI email index `idx_auth_user_email_ci_unique`, `/reset-password/` web/API atomic redemption |
| `REQ-12` | `accounts/models.py` (`APIKey`), `accounts/views.py`, `accounts/services.py`, `templates/settings.html` | Profile `first_name`/`last_name`/`email` update + `allauth` sync, `APIKey` create/display-once/revoke, confirmed account deletion (`OutstandingToken` purge + cascade) |
| `REQ-13` | `core/views/pages.py`, `templates/{pricing,contact,404}.html` | Accurate Free (`₹0/mo`), Pro (`₹399/yr`), disabled Business (`Coming Soon`), `/contact/` delivery via `DEFAULT_FROM_EMAIL` + `reply_to` to `dashpranaya786@gmail.com`, `404.html` -> `/contact/?subject=bug` |
| `REQ-14` | `templates/pricing.html`, `analytics/serializers.py` | Business billing, custom domain routing, GeoIP lookups, and `onboarding` screen excluded from MVP models, APIs, and UI copy |
| `REQ-15` | `core/ai/` (`client.py`, `schemas.py`, `metadata.py`, `fallback.py`, `service.py`), `core/views/api.py` | `POST /api/links/ai-suggest/` + creation UI trigger, `google-genai >= 3.5.0` `LLMClient`, Pydantic validation, SSRF/prompt isolation, collision filter, deterministic fallback |
| `NFR-01` | `accounts/authentication.py`, `core/services/validation.py`, `payments/services.py`, `trimrrsite/settings.py` | Owner filtering (`404`), CSRF on web forms/sessions, HMAC on Razorpay, SSRF + prompt delimiting, prod `DEBUG=False` & secret guards |
| `NFR-02` | `core/views/api.py`, `analytics/services.py`, `core/services/redirect.py`, migrations | `.annotate(total_clicks=Count('clicks'))`, consolidated `ClickEvent` aggregate, sargable UTC range filters, concurrent B-tree indexes (`SCHEMA_SPEC.md`) |
| `NFR-03` | `trimrrsite/settings*.py`, `payments/services.py`, `core/ai/fallback.py` | PostgreSQL 17 only, `conn_health_checks=True`, atomic billing/quota blocks, `LocMemCache` + eager Celery local fallback, deterministic AI fallback |
| `NFR-04` | `trimrrsite/settings.py`, `core/views/pages.py`, `core/views/api.py` | DRF `AnonRateThrottle`, `UserRateThrottle`, `ScopedRateThrottle`, `django-ratelimit` on web POSTs (guarded when Redis absent locally) |
| `NFR-05` | `requirements.txt`, `runtime.txt`, `core/ai/client.py`, `templates/` | Complete dependency pins (`user-agents`, `setuptools<82`, `django-ratelimit`, `google-genai>=3.5.0`, `pydantic>=2.0`), unused `crispy_*`/`django_extensions` removed, `python-3.13.6`, zero HTMX |
| `NFR-06` | `core/models.py` (`AIUsageLog`), `core/ai/service.py` | `5/UTC day` Free vs `100/UTC day` Pro atomic reserve/finalize (`429` when exhausted), zero PII/keys in `AIUsageLog`, offline Gate 5 eval readiness |

---

## 4. Authentication & Authorization Model

### 4.1 Authentication Backends & Precedence
- **Web Routes**: Django `SessionAuthentication` (`ModelBackend` + `allauth.account.auth_backends.AuthenticationBackend` with Google OAuth2 PKCE). All state-changing web forms and session-backed `fetch()` requests require `X-CSRFToken` / `{% csrf_token %}`.
  - *Trade-off (`SOCIALACCOUNT_LOGIN_ON_GET`)*: `THREAT_MODEL.md` recommends `SOCIALACCOUNT_LOGIN_ON_GET = False` (POST button with `{% csrf_token %}`) to eliminate login CSRF. Keeping `OAUTH_PKCE_ENABLED = True` and migrating Google login triggers in `templates/account/` to POST forms allows setting `SOCIALACCOUNT_LOGIN_ON_GET = False` in Phase 06.
- **DRF Endpoints (`DEFAULT_AUTHENTICATION_CLASSES`)**:
  1. `accounts.authentication.APIKeyAuthentication`: Inspects `HTTP_X_API_KEY`. Returns `None` if header absent. Parses `prefix` (`tm_live_<8hex>`), queries `APIKey.objects.select_related('owner').filter(prefix=prefix, is_active=True).first()`, verifies `hmac.compare_digest(key.key_hash, sha256_hex(raw_key))` and `key.owner.is_active`, throttles `last_used_at` updates (`> 60s`), and returns `(key.owner, key)`. Implements `authenticate_header()` returning `'API-Key'` so bad/revoked keys yield `401`.
  2. `rest_framework_simplejwt.authentication.JWTAuthentication`: Validates `Authorization: Bearer <access_token>` (`HS256`, `ACCESS_TOKEN_LIFETIME = 60m` or tightened `30m`, `REFRESH_TOKEN_LIFETIME = 7d`, `ROTATE_REFRESH_TOKENS = True`, `BLACKLIST_AFTER_ROTATION = True` backed by `rest_framework_simplejwt.token_blacklist`).
  3. `rest_framework.authentication.SessionAuthentication`: Authenticates browser `fetch()` calls from logged-in templates and enforces Django CSRF on unsafe HTTP methods (`POST`, `PUT`, `PATCH`, `DELETE`).
- **API Key Management Restriction**: `/api/auth/api-keys/` and `/api/auth/api-keys/<id>/revoke/` accept `JWTAuthentication` and `SessionAuthentication` only (excluding `APIKeyAuthentication`), preventing a leaked `X-API-Key` from minting new persistent keys or revoking peer keys.

### 4.2 Authorization & Ownership Rules
- **Object-Level Ownership**: All link detail, edit, delete, and analytics views filter `Q(short_code=identifier) | Q(custom_alias=identifier)` combined with `owner=request.user` (non-null `owner` ensures anonymous guest links with `owner_id IS NULL` cannot be claimed by authenticated users). Cross-user or nonexistent targets return `404 Not Found`.
- **API Key & Payment Ownership**: `APIKey` revocation filters `owner=request.user` (`404` otherwise). Browser payment callback `POST /payments/callback/` verifies `tx.user_id == request.user.id` alongside Razorpay HMAC verification.
- **Entitlement Evaluation (`Subscription.is_pro_active`)**: A user has Pro entitlements only when `plan == 'pro' and is_active and current_period_end is not None and current_period_end > timezone.now()`. Expired Pro subscriptions immediately enforce Free quotas (`15 links/UTC month`, `5 AI suggestions/UTC day`) while existing active links keep redirecting.

---

## 5. External Integrations & Failure Modes

| Integration | Purpose | Timeout / Retry Policy | Fallback & Degraded Behavior |
|---|---|---|---|
| **PostgreSQL 17** | Primary relational store (`auth_user`, links, usage counters, clicks, payments, JWT blacklist) | `conn_max_age=600`, `conn_health_checks=True`, explicit `transaction.atomic()` without external HTTP inside locks | Unreachable DB fails closed (`500` JSON envelope / `503` on `/health/`) except cached redirects while cache remains warm |
| **Redis (Prod) / `LocMemCache` (Win11 Dev/Test)** | Redirect lookup cache (`86400s` max, capped to `expires_at`), guest IP counter, DRF/`django-ratelimit` backend, Celery broker | `socket_connect_timeout=1s` startup probe; `safe_cache_*` wrappers catch transient Redis exceptions | `safe_cache_*` falls back to PostgreSQL reads on redirect without `500`s; local Windows 11 switches automatically to `LocMemCache` + `CELERY_TASK_ALWAYS_EAGER = True` |
| **Celery Worker** | Async click UA parsing & `ClickEvent` insertion (`core/tasks.py:log_click`), welcome email (`send_welcome_email_task`) | Broker-backed async `.delay()`; eager in-process when Redis unavailable locally | `LinkRedirectView._log_click` catches broker/task errors and falls back synchronously, then swallows analytics failure so `302` redirect never fails |
| **Razorpay (`1.4.1`)** | Pro plan (`₹399/yr`) order creation, checkout signature verification, webhook HMAC verification | Call-time client init checking `RAZORPAY_KEY_ID` + `RAZORPAY_KEY_SECRET`; fail-closed webhook when `RAZORPAY_WEBHOOK_SECRET` unset | Checkout error redirects to `/pricing/` with user message without creating `PaymentTransaction`; webhook replay/duplicate callback hits `tx.status == 'paid'` idempotency guard |
| **Google Gemini (`google-genai >= 3.5.0`)** | `POST /api/links/ai-suggest/` structured alias, title, and category candidates (`gemini-3.5-flash-lite`) | `timeout=10.0` seconds, zero automatic retries inside HTTP request path, `store=False`, `max_output_tokens=300`, `thinking_level="minimal"` | Missing `GEMINI_API_KEY`, SDK timeout/exception, invalid JSON/Pydantic output, or `< 3` surviving candidates triggers deterministic server-side slug/title fallback (`fallback_used=True`, `status='fallback'`) |
| **Target Web Host (Optional AI Metadata)** | Optional `<title>` / `<meta description>` extraction for `REQ-15` (gated by `AI_FETCH_METADATA`, disabled in offline tests) | `connect <= 2.0s`, `read <= 3.0s`, `allow_redirects=False` (max 2 manual SSRF-checked hops), `64 KB` max body | SSRF block, DNS error, non-HTML `Content-Type`, or timeout skips metadata silently and proceeds with URL + sanitized `hint` |
| **SMTP Relay (Gmail)** | Password reset tokens, `/contact/` messages to `dashpranaya786@gmail.com`, welcome emails | Bounded Django `EMAIL_TIMEOUT = 10` | Removed invalid `EMAIL_FAIL_SILENTLY`; explicit try/except logs non-PII error without crashing auth or contact responses |

---

## 6. Reconciled Cross-Document Decisions

1. **`APIKey.owner` Naming**: Aligned with `SCHEMA_SPEC.md` (`accounts_apikey.owner_id`). `APIKeyAuthentication` resolves `api_key.owner` (returning `(api_key.owner, api_key)`).
2. **`AIUsageLog.status` Naming**: Aligned with `SCHEMA_SPEC.md` (`status IN ('pending', 'success', 'fallback', 'failed')` plus `fallback_used` boolean), supporting two-phase quota reservation without holding DB locks across the 10-second Gemini call.
3. **`ClickSerializer` GeoIP Removal**: Aligned with `REQ-08` and `REQ-14`. Legacy `country` and `city` columns remain nullable on `analytics_clickevent` with no schema drop, while `ClickSerializer` and analytics UI omit them completely.
4. **JSON Schema vs Server Enforcement for Gemini**: `google-genai` `TextResponseFormat` ignores JSON Schema `minLength`, `maxLength`, and `uniqueItems` keywords (enforcing `minItems`/`maxItems`). Server-side Pydantic `model_validate_json()` and post-generation filtering (`ALIAS_PATTERN`, `RESERVED_SLUGS`, `BLOCKED_KEYWORDS`, DB collision check) remain mandatory.

---
*Last updated: 2026-11-30*
