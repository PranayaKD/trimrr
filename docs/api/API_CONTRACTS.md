# API Contracts — Trimrr

> **Base Paths**: `/api/auth/*`, `/api/links/*`, `/payments/*`, `/dashboard/stats/`, `/home/stats/`, `/health/`
> **Auth Schemes**: `X-API-Key` (`APIKeyAuthentication`), `Authorization: Bearer <jwt>` (`JWTAuthentication`), `Session Cookie + X-CSRFToken` (`SessionAuthentication`)

---

## 1. Common Conventions

- **Content-Type**: `application/json` (except `/payments/checkout/` form POST, `/payments/callback/` form POST, `/qr-image/` PNG response, and `/reset-password/` HTML view).
- **Date/Time Format**: ISO-8601 UTC timestamps (`YYYY-MM-DDTHH:MM:SSZ` / `+00:00`).
- **Correlation Header**: Every response includes `X-Request-ID` matching `error.request_id` in error payloads.
- **Pagination (`GET /api/links/`)**: DRF `PageNumberPagination`:
  ```json
  {
    "count": 42,
    "next": "https://trimrr.co/api/links/?page=2",
    "previous": null,
    "results": []
  }
  ```
  Default `page_size`: `20`; client override via `?page_size=` capped at `max_page_size = 100`.
- **Standard Error Envelope**: All `4xx`/`5xx` JSON responses emitted by DRF views and `/dashboard/stats/` conform to:
  ```json
  {
    "error": {
      "code": "validation_error",
      "message": "Human-readable summary",
      "details": {},
      "request_id": "req_01J..."
    }
  }
  ```
  Common `error.code` values: `validation_error`, `authentication_failed`, `not_authenticated`, `permission_denied`, `quota_exceeded`, `ai_quota_exceeded`, `not_found`, `conflict`, `rate_limited`, `service_unavailable`, `internal_error`.

### DRF Rate-Limit Scopes (`NFR-04`)
| Scope / Class | Default Rate | Applied Endpoints |
|---|---|---|
| `AnonRateThrottle` (`anon`) | `60/hour` | Public API fallback |
| `UserRateThrottle` (`user`) | `600/hour` | Authenticated API calls |
| `ScopedRateThrottle: auth_login` | `10/minute` | `POST /api/auth/login/` |
| `ScopedRateThrottle: auth_register` | `10/hour` | `POST /api/auth/register/` |
| `ScopedRateThrottle: auth_refresh` | `30/minute` | `POST /api/auth/token/refresh/` |
| `ScopedRateThrottle: password_reset` | `5/hour` | `POST /api/auth/forgot-password/`, `POST /api/auth/reset-password/` |
| `ScopedRateThrottle: ai_suggest` | `30/minute` (burst guard; UTC daily quota `5/day` Free, `100/day` Pro enforced in DB) | `POST /api/links/ai-suggest/` |

---

## 2. Health & Public Stats Endpoints

### `GET /health/`
- **Requirement**: `NFR-03`
- **Auth & Permission**: `AllowAny`
- **Success Response (`200 OK`)**:
  ```json
  {
    "status": "ok",
    "database": "ok",
    "cache": "ok"
  }
  ```
- **Error Responses**: `503 Service Unavailable` (`database` check failed; never exposes connection strings or tracebacks).

### `GET /home/stats/`
- **Requirement**: `REQ-09`
- **Auth & Permission**: `AllowAny` (replaces HTMX polling on `home.html`; cached 60s)
- **Success Response (`200 OK`)**:
  ```json
  {
    "total_links_count": 124,
    "active_links_count": 118,
    "total_clicks_count": 1820,
    "total_clicks_formatted": "1.8k",
    "max_clicks": 410,
    "daily_stats": [
      {"date": "2026-11-24", "count": 180},
      {"date": "2026-11-30", "count": 410}
    ]
  }
  ```

---

## 3. Authentication & Account Endpoints (`/api/auth/*`)

### `POST /api/auth/register/`
- **Requirement**: `REQ-11`, `NFR-04`
- **Auth & Permission**: `AllowAny` | Throttle: `auth_register`
- **Idempotency**: Not idempotent (duplicate normalized CI email returns `400`).
- **Request Schema**:
  ```json
  {
    "first_name": "string (1..150 chars)",
    "email": "string (valid email, normalized strip().lower(), CI unique)",
    "password": "string (write-only, Django AUTH_PASSWORD_VALIDATORS enforced)",
    "password2": "string (write-only, must equal password)"
  }
  ```
- **Success Response (`201 Created`)**:
  ```json
  {
    "message": "Account created successfully."
  }
  ```
- **Error Responses**: `400 validation_error` (password mismatch, weak password, email already registered), `429 rate_limited`.

### `POST /api/auth/login/`
- **Requirement**: `REQ-11`, `NFR-04`
- **Auth & Permission**: `AllowAny` | Throttle: `auth_login`
- **Request Schema**:
  ```json
  {
    "username": "string (username or email)",
    "password": "string (write-only)"
  }
  ```
- **Success Response (`200 OK`)**:
  ```json
  {
    "access": "eyJ...",
    "refresh": "eyJ..."
  }
  ```
- **Error Responses**: `400 validation_error`, `401 authentication_failed`, `429 rate_limited`.

### `POST /api/auth/token/refresh/`
- **Requirement**: `REQ-11`
- **Auth & Permission**: `AllowAny` | Throttle: `auth_refresh`
- **Behavior**: Rotates refresh token (`ROTATE_REFRESH_TOKENS=True`) and blacklists prior refresh token (`BLACKLIST_AFTER_ROTATION=True`).
- **Request Schema**: `{"refresh": "string"}`
- **Success Response (`200 OK`)**: `{"access": "eyJ...", "refresh": "eyJ..."}`
- **Error Responses**: `401 authentication_failed` (expired, invalid, or already blacklisted token), `429 rate_limited`.

### `POST /api/auth/logout/`
- **Requirement**: `REQ-11`
- **Auth & Permission**: `IsAuthenticated` (`JWTAuthentication`, `SessionAuthentication`)
- **Idempotency**: Safe to treat already-blacklisted/owned token error clearly (`400`); blacklists supplied refresh token and logs out active Django session if present.
- **Request Schema**:
  ```json
  {
    "refresh": "string (required JWT refresh token)"
  }
  ```
- **Success Response (`204 No Content`)**: Empty body.
- **Error Responses**: `400 validation_error` (missing, malformed, or already blacklisted refresh token), `401 not_authenticated`.

### `GET /api/auth/profile/`
- **Requirement**: `REQ-12`
- **Auth & Permission**: `IsAuthenticated` (`JWTAuthentication`, `SessionAuthentication`, `APIKeyAuthentication`)
- **Success Response (`200 OK`)**:
  ```json
  {
    "id": 12,
    "username": "alex",
    "first_name": "Alex",
    "last_name": "Ray",
    "email": "alex@example.com",
    "plan": "free",
    "is_pro_active": false,
    "current_period_end": null
  }
  ```

### `PUT /api/auth/profile/`
- **Requirement**: `REQ-12`
- **Auth & Permission**: `IsAuthenticated` (`JWTAuthentication`, `SessionAuthentication` + CSRF; `APIKeyAuthentication` permitted on profile read, restricted to Session/JWT recommended or allowlisted fields only — reject `is_staff`, `is_active`, `plan`, `id`)
- **Request Schema** (partial allowed):
  ```json
  {
    "first_name": "string (optional, max 150)",
    "last_name": "string (optional, max 150)",
    "email": "string (optional, valid email, CI unique, syncs allauth primary EmailAddress)"
  }
  ```
- **Success Response (`200 OK`)**: Same shape as `GET /api/auth/profile/`.
- **Error Responses**: `400 validation_error` (invalid email or email already in use by another account), `401 not_authenticated`.

### `DELETE /api/auth/profile/`
- **Requirement**: `REQ-12`
- **Auth & Permission**: `IsAuthenticated` (`JWTAuthentication`, `SessionAuthentication` + CSRF; `APIKeyAuthentication` rejected `403` to prevent key-based account wipe)
- **Behavior**: Requires `{"confirmation": "DELETE"}`. Inside `transaction.atomic()`, purges user `OutstandingToken` records, deletes user (cascading `APIKey`, `PasswordResetToken`, `ShortenedLink`, `MonthlyLinkUsage`, `Subscription`, `PaymentTransaction`; `AIUsageLog.user` -> `NULL`), evicts all redirect cache keys on commit, and flushes Django session.
- **Request Schema**: `{"confirmation": "DELETE"}`
- **Success Response (`204 No Content`)**: Empty body.
- **Error Responses**: `400 validation_error` (missing/incorrect confirmation), `401 not_authenticated`, `403 permission_denied`.

### `POST /api/auth/forgot-password/`
- **Requirement**: `REQ-11`, `NFR-04`
- **Auth & Permission**: `AllowAny` | Throttle: `password_reset`
- **Behavior**: Normalizes `email`, creates hashed single-use `PasswordResetToken` (`15m` TTL), invalidates prior unused tokens, emails `{PUBLIC_BASE_URL}/reset-password/?token=...`. Always returns identical `200` message.
- **Request Schema**: `{"email": "string (required valid email)"}`
- **Success Response (`200 OK`)**: `{"message": "If this email exists, a reset link has been sent."}`
- **Error Responses**: `400 validation_error` (malformed email format), `429 rate_limited`.

### `POST /api/auth/reset-password/`
- **Requirement**: `REQ-11`
- **Auth & Permission**: `AllowAny` | Throttle: `password_reset`
- **Behavior**: Locks `PasswordResetToken` via `select_for_update()`, runs Django `AUTH_PASSWORD_VALIDATORS`, sets new password, marks `used_at`, blacklists all unexpired JWT `OutstandingToken` records for the user, and invalidates sessions. (Also served via web HTML form at `GET/POST /reset-password/`.)
- **Request Schema**:
  ```json
  {
    "token": "string (required)",
    "password": "string (required, validated by AUTH_PASSWORD_VALIDATORS)"
  }
  ```
- **Success Response (`200 OK`)**: `{"message": "Password reset successful."}`
- **Error Responses**: `400 validation_error` (missing/invalid/expired/used token or weak password), `429 rate_limited`.

### `GET /api/auth/api-keys/`
- **Requirement**: `REQ-12`
- **Auth & Permission**: `IsAuthenticated` (`SessionAuthentication` or `JWTAuthentication` only; `APIKeyAuthentication` -> `403`)
- **Success Response (`200 OK`)**:
  ```json
  {
    "results": [
      {
        "id": 4,
        "name": "CI Deploy Script",
        "prefix": "tm_live_a1b2c3d4",
        "is_active": true,
        "created_at": "2026-11-30T10:00:00Z",
        "last_used_at": "2026-11-30T11:15:00Z",
        "revoked_at": null
      }
    ]
  }
  ```

### `POST /api/auth/api-keys/`
- **Requirement**: `REQ-12`
- **Auth & Permission**: `IsAuthenticated` (`SessionAuthentication` + CSRF or `JWTAuthentication` only; `APIKeyAuthentication` -> `403`)
- **Request Schema**: `{"name": "string (required, 1..100 non-whitespace chars)"}`
- **Success Response (`201 Created`)**: Returns metadata plus plaintext `api_key` **once** (never stored or returned again):
  ```json
  {
    "id": 5,
    "name": "Analytics Worker",
    "prefix": "tm_live_9f8e7d6c",
    "api_key": "tm_live_9f8e7d6c_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
    "is_active": true,
    "created_at": "2026-11-30T12:00:00Z"
  }
  ```
- **Error Responses**: `400 validation_error`, `401 not_authenticated`, `403 permission_denied`.

### `POST /api/auth/api-keys/<int:key_id>/revoke/`
- **Requirement**: `REQ-12`
- **Auth & Permission**: `IsAuthenticated` (`SessionAuthentication` + CSRF or `JWTAuthentication` only; `owner=request.user` else `404`)
- **Idempotency**: Idempotent; revoking an already revoked owned key returns `200` with existing `revoked_at`.
- **Request Schema**: Empty JSON `{}` or empty body.
- **Success Response (`200 OK`)**:
  ```json
  {
    "id": 5,
    "prefix": "tm_live_9f8e7d6c",
    "is_active": false,
    "revoked_at": "2026-11-30T12:05:00Z"
  }
  ```
- **Error Responses**: `401 not_authenticated`, `403 permission_denied`, `404 not_found`.

---

## 4. Links, Dashboard Stats & AI Endpoints (`/api/links/*`, `/dashboard/stats/`)

### `GET /api/links/`
- **Requirement**: `REQ-02`, `NFR-02`
- **Auth & Permission**: `IsAuthenticated` (`JWTAuthentication`, `SessionAuthentication`, `APIKeyAuthentication`)
- **Query Params**:
  - `page` (int `>= 1`), `page_size` (int `1..100`, default `20`)
  - `q` (optional substring match on `original_url`, `short_code`, `custom_alias`, `title`)
  - `is_active` (optional `'true'` | `'false'`)
  - `sort` (allowlisted: `'-created_at'`, `'created_at'`, `'-total_clicks'`, `'total_clicks'`; default `'-created_at'`)
- **Success Response (`200 OK`)**:
  ```json
  {
    "count": 1,
    "next": null,
    "previous": null,
    "results": [
      {
        "id": 101,
        "original_url": "https://docs.djangoproject.com/en/6.0/",
        "short_code": "aB3x9K",
        "custom_alias": "django6",
        "title": "Django 6.0 Docs",
        "is_active": true,
        "created_at": "2026-11-30T09:00:00Z",
        "expires_at": null,
        "short_url": "https://trimrr.co/django6/",
        "total_clicks": 14
      }
    ]
  }
  ```
- **Error Responses**: `400 validation_error` (invalid `sort` or `page_size`), `401 not_authenticated`.

### `POST /api/links/`
- **Requirement**: `REQ-01`, `REQ-02`, `REQ-03`, `REQ-06`
- **Auth & Permission**: `IsAuthenticated` (`JWTAuthentication`, `SessionAuthentication` + CSRF, `APIKeyAuthentication`)
- **Idempotency**: Optional `Idempotency-Key` not required for standard shortening; duplicate `custom_alias` returns `409 conflict`.
- **Request Schema**:
  ```json
  {
    "original_url": "string (required, http/https, <= 2048 chars, SSRF & keyword safe)",
    "custom_alias": "string | null (optional, 3..50 chars ^[a-zA-Z0-9][a-zA-Z0-9\\-]{1,48}[a-zA-Z0-9]$, '' normalized to null)",
    "title": "string (optional, max 255 chars)",
    "expires_at": "ISO-8601 datetime | null (optional, must be future UTC if provided)"
  }
  ```
- **Success Response (`201 Created`)**: Link object (same shape as `GET /api/links/` item).
- **Error Responses**:
  - `400 validation_error`: Unsafe scheme (`javascript:`, `data:`, `file:`), loopback/private IP, self-host URL, blocked keyword/executable, reserved/invalid alias, past `expires_at`.
  - `401 not_authenticated`
  - `403 quota_exceeded`: Free or expired Pro account reached `15` created links in current UTC calendar month (`MonthlyLinkUsage`).
  - `409 conflict`: `custom_alias` already exists in `short_code` or `custom_alias` (or transient `short_code` collision).

### `POST /api/links/ai-suggest/`
- **Requirement**: `REQ-15`, `NFR-06`
- **Auth & Permission**: `IsAuthenticated` (`JWTAuthentication`, `SessionAuthentication` + CSRF, `APIKeyAuthentication`) | Throttle: `ai_suggest` + UTC Daily DB Quota (`5/day` Free, `100/day` Pro)
- **Request Schema**:
  ```json
  {
    "url": "string (required, validated via REQ-03 rules, <= 2048 chars)",
    "hint": "string | null (optional, max 200 chars, control chars stripped)"
  }
  ```
- **Success Response (`200 OK`)**:
  ```json
  {
    "suggestions": ["django-6-docs", "dj6-release", "django-notes"],
    "suggested_title": "Django 6.0 Release Documentation",
    "category": "documentation",
    "fallback_used": false,
    "model": "gemini-3.5-flash-lite",
    "quota": {
      "used_today": 1,
      "daily_limit": 5,
      "remaining_today": 4
    }
  }
  ```
  - Guarantees `3 <= len(suggestions) <= 5`, every item lowercase/valid `ALIAS_PATTERN`, non-reserved, non-blocked, and non-colliding with existing `ShortenedLink.short_code` / `custom_alias`.
  - On provider absence/failure/timeout, returns `200 OK` with deterministic fallback candidates, `"fallback_used": true`, `"model": "deterministic-fallback"`.
- **Error Responses**:
  - `400 validation_error`: Missing/unsafe/SSRF/self-referencing `url` or invalid `hint`.
  - `401 not_authenticated`: Anonymous caller rejected before quota or LLM invocation.
  - `429 ai_quota_exceeded`: Daily UTC AI suggestion quota exhausted (`5` Free / `100` Pro).
  - `429 rate_limited`: Burst `ai_suggest` scope throttle exceeded.

### `GET /api/links/<str:identifier>/`
- **Requirement**: `REQ-02`
- **Auth & Permission**: `IsAuthenticated` (`owner=request.user`, matches `short_code` or `custom_alias`)
- **Success Response (`200 OK`)**: Single Link object.
- **Error Responses**: `401 not_authenticated`, `404 not_found`.

### `PATCH /api/links/<str:identifier>/`
- **Requirement**: `REQ-02`, `REQ-03`, `REQ-04`
- **Auth & Permission**: `IsAuthenticated` (`owner=request.user`)
- **Behavior**: Partial update over allowlisted fields only (`original_url`, `custom_alias`, `title`, `expires_at`, `is_active`). Empty `""` `custom_alias` normalizes to `null`. Re-runs `REQ-03` URL/alias validation if modified. Calls `invalidate_link_cache(link, previous_alias)` for both `short_code`, old alias, and new alias.
- **Request Schema**: Any subset of `original_url`, `custom_alias`, `title`, `expires_at`, `is_active`. Rejects unknown or read-only fields (`short_code`, `owner`, `created_at`) if passed? Ignore read-only or return `400` on invalid types; explicit `Serializer` allowlist ensures `owner` and `short_code` cannot be modified.
- **Success Response (`200 OK`)**: Updated Link object.
- **Error Responses**: `400 validation_error`, `401 not_authenticated`, `404 not_found`, `409 conflict` (`custom_alias` already in use).

### `DELETE /api/links/<str:identifier>/`
- **Requirement**: `REQ-02`, `REQ-06`
- **Auth & Permission**: `IsAuthenticated` (`owner=request.user`)
- **Behavior**: Evicts `link:{short_code}` and `link:{custom_alias}` from cache and hard-deletes `ShortenedLink` (cascading `ClickEvent`). Leaves `MonthlyLinkUsage.created_count` unchanged.
- **Success Response (`204 No Content`)**: Empty body.
- **Error Responses**: `401 not_authenticated`, `404 not_found`.

### `GET /api/links/<str:identifier>/stats/`
- **Requirement**: `REQ-08`, `REQ-14`, `NFR-02`
- **Auth & Permission**: `IsAuthenticated` (`owner=request.user`, matches `short_code` or `custom_alias`)
- **Success Response (`200 OK`)**:
  ```json
  {
    "link": {
      "id": 101,
      "short_code": "aB3x9K",
      "custom_alias": "django6",
      "original_url": "https://docs.djangoproject.com/en/6.0/",
      "title": "Django 6.0 Docs",
      "is_active": true,
      "expires_at": null
    },
    "total_clicks": 14,
    "unique_visitors": 9,
    "last_clicked_at": "2026-11-30T11:20:00Z",
    "clicks_per_day": [
      {"date": "2026-11-29", "count": 4},
      {"date": "2026-11-30", "count": 10}
    ],
    "devices": [
      {"device": "PC", "count": 10},
      {"device": "Mobile", "count": 4}
    ],
    "browsers": [
      {"browser": "Chrome", "count": 11},
      {"browser": "Firefox", "count": 3}
    ],
    "top_referrers": [
      {"referrer": "https://github.com/", "count": 6}
    ],
    "recent_clicks": [
      {
        "timestamp": "2026-11-30T11:20:00Z",
        "ip_address": "203.0.113.10",
        "device": "PC",
        "browser": "Chrome",
        "referrer": "https://github.com/"
      }
    ]
  }
  ```
  - Note: Zero `country`/`city` fields and zero fabricated conversion/bounce percentages (`REQ-08`, `REQ-14`).
- **Error Responses**: `401 not_authenticated`, `404 not_found`.

### `GET /dashboard/stats/`
- **Requirement**: `REQ-08`, `REQ-09`, `NFR-02`
- **Auth & Permission**: `IsAuthenticated` (`SessionAuthentication`, `JWTAuthentication`, `APIKeyAuthentication`)
- **Behavior**: Returns live JSON summary for Alpine.js `fetch()` polling in `dashboard.html` (replaces HTMX partial response).
- **Success Response (`200 OK`)**:
  ```json
  {
    "total_links": 8,
    "total_clicks": 142,
    "unique_visitors": 67,
    "last_clicked_at": "2026-11-30T11:20:00Z",
    "last_clicked_str": "11:20 AM",
    "last_clicked_date": "Nov 30",
    "plan": "free",
    "is_pro_active": false,
    "current_period_end": null,
    "monthly_links_used": 8,
    "monthly_links_limit": 15,
    "ai_suggestions_used_today": 1,
    "ai_suggestions_daily_limit": 5
  }
  ```
- **Error Responses**: `401 not_authenticated`.

---

## 5. Payments & Billing Endpoints (`/payments/*`)

### `POST /payments/checkout/`
- **Requirement**: `REQ-07`
- **Auth & Permission**: `@login_required`, `@require_POST`, CSRF-protected (`GET` disallowed with `405 Method Not Allowed`)
- **Behavior**: Creates server-priced Razorpay order (`39900` paise / `INR`), persists `PaymentTransaction(status='created', amount=399.00)`, and renders `payments/checkout.html` with `json_script` config.
- **Responses**: `200 OK` (HTML checkout page) or `302` redirect to `/pricing/` with error toast if Razorpay client unavailable/fails; `405` on `GET`.

### `POST /payments/callback/`
- **Requirement**: `REQ-07`
- **Auth & Permission**: `@login_required`, `@require_POST`, CSRF-protected (`payments/checkout.html` `{% csrf_token %}` form)
- **Form Payload**: `razorpay_order_id`, `razorpay_payment_id`, `razorpay_signature`
- **Behavior**: Verifies order belongs to `request.user`, checks `client.utility.verify_payment_signature(...)`, runs atomic `confirm_razorpay_payment(...)` (`select_for_update()` on `PaymentTransaction` -> `Subscription`). On signature mismatch, transitions `'created'` -> `'failed'` only (never downgrades `'paid'`).
- **Responses**: `302` redirect to `/dashboard/` on success or idempotent replay; `302` redirect to `/pricing/` with error toast on invalid signature / foreign order.

### `POST /payments/webhook/`
- **Requirement**: `REQ-07`
- **Auth & Permission**: `@csrf_exempt`, `@require_POST`, fail-closed raw-body `X-Razorpay-Signature` HMAC verification (`RAZORPAY_WEBHOOK_SECRET`)
- **Idempotency**: Atomic `select_for_update()` on `PaymentTransaction(razorpay_order_id)` ensures duplicate `payment.captured` / `order.paid` deliveries or callback+webhook races return `200 OK` without calling `activate_pro()` twice.
- **Request Payload**: Raw JSON body from Razorpay (`event`, `payload.payment.entity` / `payload.order.entity`).
- **Success Response (`200 OK`)**: `{"status": "ok"}` (or `{"status": "ignored"}` for non-payment events).
- **Error Responses**:
  - `400 Bad Request`: Missing/invalid `X-Razorpay-Signature` or malformed JSON/amount mismatch (`!= 39900` INR).
  - `503 Service Unavailable`: `RAZORPAY_WEBHOOK_SECRET` unconfigured (fail closed).

---

## 6. Web Page, QR & Redirect Routes (Summary)

| Route | Methods | Auth | Behavior / Contract Notes |
|---|---|---|---|
| `/` | `GET`, `POST` | `AllowAny` | Renders `home.html`; `POST` creates link (guest cap `2` via session + IP cache; authenticated Free monthly cap `15`). |
| `/create-link/` | `POST` | `AllowAny` (guest rules) / `Login` | Shared `links` service; modal submits validated `next` path (`/dashboard/` or `/dashboard/links/`) to prevent stranding user on `/`. |
| `/dashboard/` | `GET` | `@login_required` | Renders `dashboard.html` with consolidated stats, Free/Pro badge, monthly quota count, and Alpine `fetch()` polling. |
| `/dashboard/links/` | `GET` | `@login_required` | Renders `my_links.html` with Alpine search, copy, QR preview, and delete controls. |
| `/dashboard/settings/` | `GET`, `POST` | `@login_required` | Renders `settings.html` + handles CSRF-protected profile update and Developer Interface API keys. |
| `/analytics/<str:identifier>/` | `GET` | `@login_required` | Owner-only `short_code \| custom_alias` lookup (`404` otherwise); Alpine polls `/api/links/<identifier>/stats/`. |
| `/delete-link/<int:pk>/` | `POST` | `@login_required` | Owner-only link deactivation (`is_active=False`) + `invalidate_link_cache`; honors safe `next` redirect. |
| `/qr/` | `GET` | `@login_required` | Anonymous -> `302` login; validates `url` (`REQ-03`, `<= 2048` chars); returns `400` on unsafe/oversized download requests. |
| `/qr-image/` | `GET` | `@login_required` | Anonymous -> `302` login; validates `url` (`REQ-03`, `<= 2048` chars); streams `image/png` (`400` on empty/unsafe). |
| `/reset-password/` | `GET`, `POST` | `AllowAny` | Web form matching `ForgotPasswordView` reset links; atomically redeems `PasswordResetToken` + enforces `AUTH_PASSWORD_VALIDATORS`. |
| `/pricing/` | `GET` | `AllowAny` | Free `₹0/mo`, Pro `₹399/yr` (`POST /payments/checkout/` form), Business disabled (`Coming Soon`), no custom-domain claims. |
| `/contact/` | `GET`, `POST` | `AllowAny` | Rate-limited contact form delivering via `DEFAULT_FROM_EMAIL` (`reply_to=[email]`) to `dashpranaya786@gmail.com`. |
| `/privacy/`, `/terms/` | `GET` | `AllowAny` | Legal pages (`templates/privacy.html`, `templates/terms.html`). |
| `/<str:short_code>/` | `GET` | `AllowAny` | Hot-path redirect (`302`), missing/inactive (`404`), expired even on cache hit (`410 Gone`), dispatches `log_click`. |

---
*Last updated: 2026-11-30*
