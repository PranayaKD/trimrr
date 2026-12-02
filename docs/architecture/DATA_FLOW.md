# Data Flow Architecture — Trimrr

> **Phase**: 04 — System Architecture
> **Database**: PostgreSQL 17 (`TIME_ZONE = 'UTC'`, `ATOMIC_REQUESTS = False`)
> **Cache / Async**: Redis + Celery (Prod) / `LocMemCache` + Eager Celery (Windows 11 Local)

---

## 1. Primary Request Lifecycle

1. **Ingress & Correlation**: HTTP request enters `gunicorn` (Linux prod) or Django `runserver` (local Windows 11). `SecurityMiddleware` and `WhiteNoiseMiddleware` process TLS/static headers, and `RequestIDMiddleware` binds a correlation token (`request.request_id`, echoing `X-Request-ID`).
2. **Host, Session & Rate Guards**: Django validates `ALLOWED_HOSTS` (with `USE_X_FORWARDED_HOST = False`), loads session/CSRF state for browser routes, and applies `django-ratelimit` (web POSTs) or DRF `AnonRateThrottle` / `UserRateThrottle` / `ScopedRateThrottle` (`/api/*`).
3. **Authentication & Transport Validation**:
   - Web views enforce `LoginRequiredMixin` / `@login_required` + `{% csrf_token %}`.
   - DRF views evaluate `APIKeyAuthentication` -> `JWTAuthentication` -> `SessionAuthentication` (CSRF enforced when session cookie authenticates an unsafe verb).
   - Serializers / validators strip inputs and enforce allowlisted fields (`original_url`, `custom_alias`, `title`, `expires_at`, `is_active`).
4. **Domain Service Execution**: Service function validates business rules and executes mutations inside `transaction.atomic()` following the acyclic lock order (`PaymentTransaction` -> `Subscription` -> `MonthlyLinkUsage` / `AIUsageLog`) without holding transactions open across external HTTP calls.
5. **Post-Commit & Response**: Cache evictions (`invalidate_link_cache`) and async task dispatches (`log_click.delay`) execute after commit or safely outside transaction failure paths. API errors map through `api_exception_handler` into `{error: {code, message, details, request_id}}`.

---

## 2. Link Creation & Monthly / Guest Quota Flows (`REQ-01`, `REQ-02`, `REQ-03`, `REQ-06`)

### 2.1 Authenticated Creation (`POST /`, `POST /create-link/`, `POST /api/links/`)

```mermaid
sequenceDiagram
    autonumber
    participant C as "Client (Web Modal / API)"
    participant V as "Transport (View + Serializer)"
    participant Val as "core/services/validation.py"
    participant Svc as "core/services/links.py"
    participant DB as "PostgreSQL 17"

    C->>V: "POST url, custom_alias?, title?, expires_at?"
    V->>Val: "validate_url_safety + is_self_referencing_url + validate_alias"
    alt "Validation Fails"
        Val-->>C: "400 validation_error (API) or Flash + Safe Redirect (Web)"
    else "Valid Input"
        V->>Svc: "create_authenticated_link(user, ...)"
        Svc->>DB: "BEGIN transaction.atomic()"
        Svc->>DB: "SELECT ... FROM payments_subscription WHERE user_id=$1 FOR UPDATE"
        Svc->>DB: "GET/CREATE + SELECT ... FROM core_monthlylinkusage WHERE user_id=$1 AND utc_month=$2 FOR UPDATE"
        alt "Not Active Pro AND created_count >= 15"
            Svc->>DB: "ROLLBACK (no link row, no increment)"
            Svc-->>C: "403 quota_exceeded (API) or Error Toast + Safe Redirect (Web)"
        else "Quota Available"
            Svc->>DB: "Check Q(short_code=alias) | Q(custom_alias=alias) collision"
            Svc->>DB: "INSERT core_shortenedlink + UPDATE created_count = created_count + 1"
            Svc->>DB: "COMMIT"
            Svc-->>C: "201 Created JSON (API) or 302 to validated next path (Web)"
        end
    end
```

- **Modal `next` Safety**: Web modal submissions from `/dashboard/` or `/dashboard/links/` include `<input type="hidden" name="next" value="{{ request.path }}">`. `HomeView.post` validates `next` with `url_has_allowed_host_and_scheme` and an explicit path allowlist (`/`, `/dashboard/`, `/dashboard/links/`) so users return to their originating screen without open-redirect risk.
- **Immutability on Delete/Deactivate**: `DELETE /api/links/<identifier>/` deletes the `ShortenedLink` row and `POST /delete-link/<pk>/` sets `is_active = False`. Neither mutates `core_monthlylinkusage.created_count`, preventing delete-and-recreate quota bypasses.

### 2.2 Guest Creation (`POST /`, `POST /create-link/` when Anonymous)
1. Reject non-empty `custom_alias`, `title`, or `expires_at` for anonymous callers (require login).
2. Extract validated `client_ip = get_client_ip(request)` (rightmost untrusted IP).
3. Check **both** `request.session.get('guest_links_created', 0) >= 2` and cache IP counter `guest_cap:<sha256(client_ip)> >= 2`. If either reaches `2`, flash `"Guest limit of 2 links reached. Please log in or sign up."` and redirect (`302`) to `account_login` without inserting a row.
4. Otherwise validate URL safety, generate collision-free `short_code`, insert `ShortenedLink(owner=None)`, increment `request.session['guest_links_created']` and cache IP counter (`86400s` TTL), and render result card.

---

## 3. Redirect Engine & Asynchronous Click Telemetry (`REQ-04`, `REQ-05`)

```mermaid
flowchart TD
    Req["GET /{identifier}/"] --> CacheGet["safe_cache_get('link:' + identifier)"]
    CacheGet -->|"Cache Hit"| ExpCheckHit{"expires_at_ts <= now?"}
    ExpCheckHit -->|"Yes"| Evict["Delete link:short_code & link:custom_alias"] --> Gone410["Return 410 Gone (404.html)"]
    ExpCheckHit -->|"No"| LogClick["Enqueue log_click.delay(identifier, ip, ua, ref)"] --> Redir302["Return 302 Redirect"]

    CacheGet -->|"Cache Miss"| DBQuery["SELECT id, original_url, short_code, custom_alias, expires_at FROM core_shortenedlink WHERE (short_code=$1 OR custom_alias=$1) AND is_active=TRUE"]
    DBQuery -->|"None"| NotFound404["Return 404 Not Found (404.html)"]
    DBQuery -->|"Found"| ExpCheckDB{"expires_at < now?"}
    ExpCheckDB -->|"Yes"| Gone410
    ExpCheckDB -->|"No"| Warm["Cache dict {original_url, expires_at_ts, short_code, custom_alias} under both keys (TTL <= min(86400, remaining))"]
    Warm --> LogClick
```

### `log_click` Task Execution (`core/tasks.py`)
1. `LinkRedirectView._log_click` extracts `ip = get_client_ip(request)`, `ua = HTTP_USER_AGENT`, `ref = HTTP_REFERER`, and invokes `log_click.delay(identifier, ip, ua, ref)`.
2. If Redis broker dispatch raises an exception (or `CELERY_TASK_ALWAYS_EAGER=True` locally), `_log_click` runs `log_click(...)` synchronously. Any analytics error is swallowed so `302` redirects never fail.
3. Inside `log_click`, `ShortenedLink.objects.filter(Q(short_code=...) | Q(custom_alias=...)).only('id').first()` resolves `link_id`.
4. `user-agents` parses `device` (`Mobile` / `Tablet` / `PC` / `Bot` / `Other`, sliced `[:50]`) and `browser` (`[:50]`). `referrer` is clamped to `(ref or '')[:2048] or None`, `ip_address` empty strings coerce to `None`, and `ClickEvent` inserts into `analytics_clickevent`.

---

## 4. AI Smart Alias & Title Suggestion Flow (`REQ-15`, `NFR-06`)

```mermaid
sequenceDiagram
    autonumber
    participant U as "Browser / API Client"
    participant API as "AISuggestAPIView"
    participant SVC as "core/ai/service.py"
    participant DB as "PostgreSQL 17"
    participant META as "core/ai/metadata.py"
    participant LLM as "GeminiInteractionsClient"
    participant FB as "core/ai/fallback.py"

    U->>API: "POST /api/links/ai-suggest/ {url, hint?}"
    API->>SVC: "suggest_link_metadata(user, url, hint)"
    SVC->>SVC: "Validate url (REQ-03) & sanitize hint (<=200 chars)"
    SVC->>DB: "Tx 1: BEGIN atomic, lock Subscription, count AIUsageLog (utc_date=today)"
    alt "Count >= Daily Limit (5 Free / 100 Pro)"
        SVC->>DB: "ROLLBACK"
        SVC-->>U: "429 ai_quota_exceeded"
    else "Slot Available"
        SVC->>DB: "INSERT AIUsageLog(status='pending', model='pending') -> COMMIT"
        opt "AI_FETCH_METADATA enabled"
            SVC->>META: "SSRF-guarded DNS + IP check + HTTP GET (64KB, no redirects)"
            META-->>SVC: "Sanitized plain-text title/description or empty"
        end
        alt "GEMINI_API_KEY present"
            SVC->>LLM: "client.interactions.create(model='gemini-3.5-flash-lite', response_format=schema, store=False, timeout=10.0)"
            LLM-->>SVC: "JSON text + usage tokens + latency_ms (or Timeout/Error)"
            SVC->>SVC: "AISuggestOutput.model_validate_json() + ALIAS_PATTERN + RESERVED_SLUGS + BLOCKED_KEYWORDS + DB collision filter"
        end
        alt "No Key OR Provider Failure OR < 3 Valid Candidates"
            SVC->>FB: "Deterministic URL/hint slug & title fallback + DB collision filter"
            FB-->>SVC: "3-5 compliant candidates (fallback_used=True)"
        end
        SVC->>DB: "Tx 2: UPDATE AIUsageLog SET model, prompt_tokens, output_tokens, total_tokens, latency_ms, fallback_used, status"
        SVC-->>U: "200 OK {suggestions, suggested_title, category, fallback_used, remaining_today}"
    end
```

### Prompt Isolation & Non-PII Telemetry Contract
- **No Lock Held During External Calls**: Tx 1 commits the `'pending'` reservation before optional metadata fetch or `client.interactions.create(...)` executes (`timeout=10.0`). Tx 2 updates the reserved row with final token/latency counters after the provider completes or falls back.
- **Untrusted Data Wrapping**: `system_instruction` holds immutable JSON schema and policy instructions. Untrusted `url`, `hint`, and optional `<title>` / `<meta description>` sit inside `input` wrapped in `<untrusted_url>`, `<untrusted_hint>`, and `<untrusted_metadata>` tags.
- **Zero PII Stored**: `AIUsageLog` stores only `user_id` (`SET NULL` on delete), `utc_date`, `model`, `prompt_tokens`, `output_tokens`, `total_tokens`, `latency_ms`, `fallback_used`, `status`, and `created_at`. Raw destination URLs, hints, titles, aliases, and API keys are never persisted in `AIUsageLog` or application logs.

---

## 5. Razorpay Checkout, Callback & Webhook Idempotency (`REQ-07`)

```mermaid
flowchart LR
    User["Authenticated User"] -->|"POST /payments/checkout/ (CSRF)"| CreateOrder["payments/services.py: create_pro_checkout_order()"]
    CreateOrder -->|"39900 paise INR"| RzpOrderAPI["Razorpay Orders API"]
    RzpOrderAPI -->|"order_id"| InsertTx["INSERT PaymentTransaction(status='created', amount=399.00)"]
    InsertTx --> Render["Render checkout.html (json_script options)"]

    Render -->|"Browser Handler: POST /payments/callback/ (CSRF + Session)"| VerifyCB["Verify tx.user == request.user AND verify_payment_signature()"]
    RzpS2S["Razorpay Server"] -->|"POST /payments/webhook/ (raw body + X-Razorpay-Signature)"| VerifyWH["verify_webhook_signature(raw_body) + event in {payment.captured, order.paid} + amount==39900"]

    VerifyCB -->|"Valid HMAC"| Confirm["confirm_razorpay_payment()"]
    VerifyWH -->|"Valid HMAC"| Confirm
    VerifyCB -->|"Invalid HMAC"| FailCheck["Atomic lock tx: set 'failed' ONLY if status=='created'"]

    subgraph Atomic ["transaction.atomic() Lock Order: PaymentTransaction -> Subscription"]
        Confirm --> LockTx["SELECT PaymentTransaction FOR UPDATE"]
        LockTx --> PaidCheck{"tx.status == 'paid'?"}
        PaidCheck -->|"Yes (Replay / Race)"| Idempotent["Return idempotent success (do NOT extend period)"]
        PaidCheck -->|"No"| LockSub["get_or_create + SELECT Subscription FOR UPDATE"]
        LockSub --> Activate["Set tx.status='paid', paid_at=now, payment_id; subscription.activate_pro() (+365d)"]
    end
```

---

## 6. HTMX-Free Frontend Refresh & Auth Flows (`REQ-09`, `REQ-11`, `REQ-12`)

### 6.1 Alpine.js + Anime.js + Vanilla `fetch()` Flow
1. `templates/base.html` loads Tailwind Play CDN, `alpinejs@3.14.8` (`defer`, single load), `animejs@3.2.2` (`defer`), and shared client helpers (`apiFetch` attaching `X-CSRFToken`, `copyFromDataset`, `trimrrMotion`).
2. **Dashboard (`/dashboard/`)**: Renders initial context server-side; Alpine polls `GET /dashboard/stats/` every 10 seconds when `document.visibilityState === 'visible'`, updating stat cards (`total_links`, `total_clicks`, `unique_visitors`, `last_clicked_str`), Free/Pro plan badge, and monthly quota meter (`used / 15` or `Unlimited`). Link toggles/deletes invoke `PATCH` / `DELETE /api/links/<identifier>/` via `apiFetch()` and trigger `anime(...)` row/toast transitions.
3. **My Links (`/dashboard/links/`)**: Alpine queries `GET /api/links/?q=<query>&page=<n>` on debounced search/pagination, triggers `DELETE /api/links/<identifier>/` or `PATCH`, and opens QR preview via `/qr-image/?url=...`.
4. **Analytics (`/analytics/<identifier>/`)**: Alpine polls `GET /api/links/<identifier>/stats/` every 10 seconds when visible, updating daily chart bars, device/browser/top-10 referrer lists, and recent clicks ledger.
5. **Settings Developer Interface (`/dashboard/settings/`)**: Alpine calls `GET /api/auth/api-keys/` on load, `POST /api/auth/api-keys/` to generate a key (rendering plaintext `api_key` once with copy feedback), and `POST /api/auth/api-keys/<id>/revoke/` to deactivate keys immediately.

### 6.2 Password Reset & JWT Logout Flow (`REQ-11`)
1. **Forgot Password (`POST /api/auth/forgot-password/`)**: Normalizes email, looks up `User` via `Lower('email')`, invalidates prior unused `PasswordResetToken` rows inside `transaction.atomic()`, persists `token_hash = sha256(raw_token)` (`15m` expiry), builds `{PUBLIC_BASE_URL}/reset-password/?token={raw_token}`, emails user, and returns uniform `200` regardless of email existence.
2. **Reset Completion (`GET/POST /reset-password/` web & `POST /api/auth/reset-password/`)**: Locks `PasswordResetToken` (`select_for_update()`, `used_at__isnull=True`, `expires_at__gt=now`), validates new password against Django `AUTH_PASSWORD_VALIDATORS`, sets `user.set_password(...)`, marks `used_at = now`, blacklists all unexpired SimpleJWT `OutstandingToken` records for that user, and rotates/flushes Django sessions.
3. **JWT Logout (`POST /api/auth/logout/`)**: Validates submitted `refresh` token via `RefreshToken(token).blacklist()` inside SimpleJWT `token_blacklist`, returning `204` (`200` optional) or `400` if already blacklisted/malformed.

---
*Last updated: 2026-11-30*
