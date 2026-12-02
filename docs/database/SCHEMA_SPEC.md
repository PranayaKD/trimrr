# Database Schema Specification — Trimrr

> **Database Engine**: PostgreSQL 17 (no SQLite fallback)
> **Isolated Local DBs**: `app_trimrr_dev` (dev), `app_trimrr_test` (test via `DATABASES['default']['TEST']['NAME']`; or Django default `test_app_trimrr_dev` if omitted)

## 1. Engine & Connection Contract

- **Host / Driver**: Local PostgreSQL 17 (`127.0.0.1:5432`, Windows service `postgresql-x64-17`) using `psycopg2-binary==2.9.10` and `dj-database-url==2.3.0`.
- **Connection Reuse**: Set `conn_max_age=600` and `conn_health_checks=True` in `DATABASES['default']` so stale pooled connections recover cleanly without failed requests.
- **Timezone Storage**: `TIME_ZONE = 'UTC'` and `USE_TZ = True`. Every Django `DateTimeField` maps to PostgreSQL `TIMESTAMPTZ`.
- **Transaction Mode**: `ATOMIC_REQUESTS = False`. Wrap multi-step database invariants in explicit `transaction.atomic()` blocks and never hold a database transaction or row lock open across external HTTP calls (Razorpay API or Google Gemini).
- **Remote Isolation**: Local development and `pytest` overrides must target `127.0.0.1:5432` (`app_trimrr_dev` / `app_trimrr_test`) and never touch the remote Render `DATABASE_URL` in `.env`.

---

## 2. Tables

### `auth_user` (`django.contrib.auth.models.User`) — Existing Brownfield Table
- **Purpose**: Core user identity for session/allauth login, JWT auth, and API key ownership.
- **Decision**: Retain Django's built-in `auth_user` instead of swapping `AUTH_USER_MODEL` mid-project, avoiding destructive brownfield foreign-key rewrites across `core`, `payments`, and `allauth`.
- **Email Uniqueness & Lookup Fix (`REQ-11`, `REQ-12`)**:
  - **Existing Risks**: `auth_user.email` has no database `UNIQUE` constraint or index. `accounts/views.py` (`ForgotPasswordView`) calls `User.objects.get(email=email)`, which throws `MultipleObjectsReturned` if duplicate or mixed-case emails exist. `RegisterSerializer` runs a case-sensitive `filter(email=...)` check without DB enforcement, and `ProfileSerializer` does not validate email uniqueness on update.
  - **Schema Enforcement**: Add a PostgreSQL partial functional unique index via `accounts` migration (`atomic = False`):
    - `idx_auth_user_email_ci_unique`: `UNIQUE INDEX ON auth_user (LOWER(email)) WHERE email <> ''`
    - Allowing `email = ''` prevents migration failures if legacy superuser or username-only rows have blank emails, while blocking any duplicate non-empty email regardless of casing.
  - **Application Contract**:
    1. Normalize `email = email.strip().lower()` on all writes (`RegisterSerializer`, `ProfileSerializer`, Settings profile form, `ForgotPasswordView`, `TrimrrAccountAdapter`).
    2. Query by `User.objects.alias(email_ci=Lower('email')).filter(email_ci=normalized_email)` so PostgreSQL uses `idx_auth_user_email_ci_unique` directly (Django's `email__iexact` compiles to `UPPER(email)` and would miss a `LOWER(email)` expression index). Use `.first()` in `ForgotPasswordView` as defense-in-depth.
    3. Catch `IntegrityError` on user registration and profile email updates, returning `400 Bad Request` instead of `500`.
    4. Sync `allauth.account.models.EmailAddress` (`primary=True`) when `auth_user.email` changes via Settings or `PUT /api/auth/profile/`.
    5. Fix `allauth` `account.W001` by removing deprecated `ACCOUNT_EMAIL_REQUIRED` and aligning `ACCOUNT_SIGNUP_FIELDS` with `ACCOUNT_LOGIN_METHODS = {'email', 'username'}`.

---

### `accounts_apikey` (`accounts.models.APIKey`) — New Model (`REQ-02`, `REQ-12`)
- **Purpose**: Stores revocable, hashed developer API credentials used via the `X-API-Key` HTTP header. Plaintext tokens are shown once at creation and never persisted.
- **Columns**:
  | Column | Type | Null | Default | Constraints |
  |---|---|---|---|---|
  | `id` | `BIGINT` | NO | identity (`BigAutoField`) | `PRIMARY KEY` |
  | `owner_id` | `BIGINT` | NO | — | `FK -> auth_user(id) ON DELETE CASCADE` |
  | `name` | `VARCHAR(100)` | NO | — | `CHECK (length(btrim(name)) > 0)` |
  | `prefix` | `VARCHAR(20)` | NO | — | `UNIQUE` (`tm_live_<8 hex chars>`) |
  | `key_hash` | `VARCHAR(64)` | NO | — | `UNIQUE`, `CHECK (length(key_hash) = 64)` (SHA-256 hex digest) |
  | `is_active` | `BOOLEAN` | NO | `TRUE` | `CHECK (NOT (is_active = TRUE AND revoked_at IS NOT NULL))` |
  | `created_at` | `TIMESTAMPTZ` | NO | `now()` | — |
  | `last_used_at` | `TIMESTAMPTZ` | YES | `NULL` | — |
  | `revoked_at` | `TIMESTAMPTZ` | YES | `NULL` | — |
- **Indexes**:
  | Index Name | Columns | Type | Query Pattern Served |
  |---|---|---|---|
  | `accounts_apikey_prefix_key` | `(prefix)` | B-tree (`UNIQUE`) | `X-API-Key` authentication lookup (`SELECT ... JOIN auth_user WHERE prefix = $1`). Avoid extra `db_index=True` to prevent redundant `_like` index. |
  | `accounts_apikey_key_hash_key` | `(key_hash)` | B-tree (`UNIQUE`) | Guarantees uniqueness of issued SHA-256 digests. |
  | `idx_apikey_owner_act_crt` | `(owner_id, is_active, created_at DESC)` | B-tree | Settings developer interface list (`WHERE owner_id = $1 ORDER BY is_active DESC, created_at DESC`). |
- **Auth & Write-Amplification Rules**:
  - `APIKeyAuthentication` parses `prefix` from `HTTP_X_API_KEY`, executes one `select_related('owner').filter(prefix=prefix, is_active=True).first()` query, checks `hmac.compare_digest(key_hash, sha256(raw_key))` and `owner.is_active`.
  - Throttle `last_used_at` updates (update via `.filter(pk=key.pk).update(last_used_at=now)` only when `last_used_at IS NULL` or older than 60 seconds) to avoid row-lock contention on concurrent API bursts.
  - Revocation sets `is_active = False` and `revoked_at = timezone.now()` atomically.

---

### `accounts_passwordresettoken` (`accounts.models.PasswordResetToken`) — New Model (`REQ-11`)
- **Purpose**: Replaces unhashed cache-stored password reset tokens so active single-use reset tokens survive process restarts and cannot be read in plaintext if cache or DB snapshots leak.
- **Columns**:
  | Column | Type | Null | Default | Constraints |
  |---|---|---|---|---|
  | `id` | `BIGINT` | NO | identity (`BigAutoField`) | `PRIMARY KEY` |
  | `user_id` | `BIGINT` | NO | — | `FK -> auth_user(id) ON DELETE CASCADE` |
  | `token_hash` | `VARCHAR(64)` | NO | — | `UNIQUE`, `CHECK (length(token_hash) = 64)` (SHA-256 hex digest of raw token) |
  | `expires_at` | `TIMESTAMPTZ` | NO | — | `CHECK (expires_at > created_at)` (15-minute TTL) |
  | `used_at` | `TIMESTAMPTZ` | YES | `NULL` | Set once on atomic redemption |
  | `created_at` | `TIMESTAMPTZ` | NO | `now()` | — |
- **Indexes**:
  | Index Name | Columns | Type | Query Pattern Served |
  |---|---|---|---|
  | `accounts_passwordresettoken_token_hash_key` | `(token_hash)` | B-tree (`UNIQUE`) | Single-use token verification (`SELECT ... FOR UPDATE WHERE token_hash = $1`) |
  | `idx_pwdreset_user_used` | `(user_id, used_at)` | B-tree | Invalidating prior unused tokens for a user (`WHERE user_id = $1 AND used_at IS NULL`) |

---

### `core_shortenedlink` (`core.models.ShortenedLink`) — Existing Table + Index/Constraint Updates
- **Purpose**: Stores shortened URLs, optional custom aliases, expiration timestamps, and active flags for authenticated users and anonymous guest creations (`owner_id IS NULL`).
- **Columns**:
  | Column | Type | Null | Default | Constraints |
  |---|---|---|---|---|
  | `id` | `BIGINT` | NO | identity (`BigAutoField`) | `PRIMARY KEY` |
  | `owner_id` | `BIGINT` | YES | `NULL` | `FK -> auth_user(id) ON DELETE CASCADE` (`NULL` = guest link) |
  | `original_url` | `VARCHAR(10000)` | NO | — | Scheme/SSRF/keyword validated before insert |
  | `short_code` | `VARCHAR(20)` | NO | — | `UNIQUE` |
  | `custom_alias` | `VARCHAR(50)` | YES | `NULL` | `UNIQUE`, `CHECK (custom_alias IS NULL OR custom_alias <> '')` |
  | `title` | `VARCHAR(255)` | NO | `''` | — |
  | `created_at` | `TIMESTAMPTZ` | NO | `now()` | — |
  | `updated_at` | `TIMESTAMPTZ` | NO | `now()` | — |
  | `expires_at` | `TIMESTAMPTZ` | YES | `NULL` | — |
  | `is_active` | `BOOLEAN` | NO | `TRUE` | — |
- **Indexes**:
  | Index Name | Columns | Type | Query Pattern Served |
  |---|---|---|---|
  | `core_shortenedlink_short_code_key` | `(short_code)` | B-tree (`UNIQUE`) | Uniqueness & `short_code` exact match |
  | `core_shortenedlink_custom_alias_key` | `(custom_alias)` | B-tree (`UNIQUE`) | Uniqueness across non-null aliases |
  | `core_shorte_short_c_0d5b68_idx` (existing) | `(short_code, is_active)` | B-tree | Redirect cache-miss `short_code` lookup (`REQ-04`) |
  | `idx_core_link_alias_active` (**new**) | `(custom_alias, is_active)` | B-tree | Redirect cache-miss `BitmapOr` scan `(short_code = $1 OR custom_alias = $1) AND is_active = TRUE`, plus detail/stats lookup by alias (`REQ-02`, `REQ-04`, `REQ-08`) |
  | `idx_core_link_owner_act_crt` (**new**) | `(owner_id, is_active, created_at DESC)` | B-tree | `DashboardView`, `MyLinksView`, and `HomeView` recent active links (`WHERE owner_id = $1 AND is_active = TRUE ORDER BY created_at DESC`) |
  | `idx_core_link_owner_created` (**new**) | `(owner_id, created_at)` | B-tree | `GET /api/links/` (`WHERE owner_id = $1 ORDER BY created_at DESC` via backward scan) and historical/backfill range queries |
- **Application Data Rules**:
  - Normalize empty `custom_alias` (`""`) to `None` (`NULL`) before persistence so `UNIQUE (custom_alias)` never collides on empty strings (`REQ-02`).
  - Update `ShortenedLink.generate_code()` to verify `not ShortenedLink.objects.filter(Q(short_code=code) | Q(custom_alias=code)).exists()` so random codes cannot collide with an existing `custom_alias`.

---

### `core_monthlylinkusage` (`core.models.MonthlyLinkUsage`) — New Model (`REQ-06`)
- **Purpose**: Immutable per-user UTC calendar month link creation counter. Enables `DELETE /api/links/<identifier>/` to hard-delete `ShortenedLink` (and cascaded `ClickEvent` rows) while strictly enforcing the Free tier 15 links/UTC month cap without keeping deleted URLs.
- **Columns**:
  | Column | Type | Null | Default | Constraints |
  |---|---|---|---|---|
  | `id` | `BIGINT` | NO | identity (`BigAutoField`) | `PRIMARY KEY` |
  | `user_id` | `BIGINT` | NO | — | `FK -> auth_user(id) ON DELETE CASCADE` |
  | `utc_month` | `DATE` | NO | — | `CHECK (EXTRACT(DAY FROM utc_month) = 1)` (first day of UTC month, e.g., `2026-11-01`) |
  | `created_count` | `INTEGER` | NO | `0` | `CHECK (created_count >= 0)` |
  | `updated_at` | `TIMESTAMPTZ` | NO | `now()` (`db_default=Now()`) | Auto-updated on creation increment |
- **Constraints & Indexes**:
  | Index / Constraint Name | Columns | Type | Query Pattern Served |
  |---|---|---|---|
  | `uq_core_monthlylinkusage_user_month` | `(user_id, utc_month)` | B-tree (`UNIQUE`) | Atomic monthly quota read/lock (`WHERE user_id = $1 AND utc_month = $2 FOR UPDATE`) and dashboard quota badge lookup |
- **Immutability Rule**: Incremented on every authenticated link creation (Free and Pro alike so mid-month Pro expirations reflect accurate usage) and **never** decremented when a link is deactivated or deleted.

---

### `analytics_clickevent` (`analytics.models.ClickEvent`) — Existing Table + Index Updates
- **Purpose**: Records individual redirect hit telemetry for real-time and historical click analytics (`REQ-05`, `REQ-08`).
- **Columns**:
  | Column | Type | Null | Default | Constraints |
  |---|---|---|---|---|
  | `id` | `BIGINT` | NO | identity (`BigAutoField`) | `PRIMARY KEY` |
  | `link_id` | `BIGINT` | NO | — | `FK -> core_shortenedlink(id) ON DELETE CASCADE` |
  | `timestamp` | `TIMESTAMPTZ` | NO | `now()` | — |
  | `ip_address` | `INET` | YES | `NULL` | Empty strings coerced to `NULL` before save |
  | `user_agent` | `TEXT` | YES | `NULL` | — |
  | `device` | `VARCHAR(50)` | YES | `NULL` | Truncated to `[:50]` |
  | `browser` | `VARCHAR(50)` | YES | `NULL` | Truncated to `[:50]` |
  | `referrer` | `VARCHAR(2048)` | YES | `NULL` | Truncated to `[:2048]`, empty string coerced to `NULL` |
  | `country` | `VARCHAR(100)` | YES | `NULL` | Legacy nullable column retained (GeoIP deferred per `REQ-14`; never queried/claimed in MVP) |
  | `city` | `VARCHAR(100)` | YES | `NULL` | Legacy nullable column retained (GeoIP deferred per `REQ-14`) |
- **Indexes**:
  | Index Name | Columns | Type | Query Pattern Served |
  |---|---|---|---|
  | `analytics_clickevent_link_id_*` (existing) | `(link_id)` | B-tree | Legacy Django FK index |
  | `idx_click_link_ts` (**new**) | `(link_id, timestamp DESC)` | B-tree | Recent clicks (`WHERE link_id = $1 ORDER BY timestamp DESC LIMIT 20`), per-link daily `TruncDate`, and per-link analytics aggregations (`REQ-08`) |
  | `idx_click_ts` (**new**) | `(timestamp DESC)` | B-tree | Global 7-day home chart (`WHERE timestamp >= $1`) and most recent click timestamp queries |
- **Data Safety & Sargability Rules**:
  - **Referrer Truncation**: `core/tasks.py` currently passes `referrer=referrer or ''` without length clamping, causing PostgreSQL `DataError` (`value too long for type character varying(2048)`) on oversized `Referer` headers and dropping click events. Truncate explicitly: `referrer = (referrer or '')[:2048] or None`, and `ip_address = ip_address or None` (prevents `inet` parse failure on `''`).
  - **Sargable Date Range**: Replace `ClickEvent.objects.filter(timestamp__date__gte=...)` in `HomeView._get_stats_context` with `ClickEvent.objects.filter(timestamp__gte=utc_start_dt)`. Using `__date__gte` forces a cast (`(timestamp AT TIME ZONE 'UTC')::date`) that defeats `idx_click_ts`.

---

### `core_aiusagelog` (`core.models.AIUsageLog`) — New Model (`REQ-15`, `NFR-06`)
- **Purpose**: Tracks daily UTC AI suggestion quota consumption (`5/day` Free, `100/day` Pro) and non-PII Gemini token/latency/fallback telemetry.
- **Privacy Guarantee (`NFR-06`)**: Stores zero raw destination URLs, hints, page titles, aliases, IP addresses, emails, or API keys.
- **Columns**:
  | Column | Type | Null | Default | Constraints |
  |---|---|---|---|---|
  | `id` | `BIGINT` | NO | identity (`BigAutoField`) | `PRIMARY KEY` |
  | `user_id` | `BIGINT` | YES | — | `FK -> auth_user(id) ON DELETE SET NULL` (always populated on create; nullable only to preserve anonymous aggregate totals if account is deleted) |
  | `utc_date` | `DATE` | NO | — | UTC calendar date (`timezone.now().astimezone(timezone.utc).date()`) |
  | `model` | `VARCHAR(100)` | NO | `'pending'` | e.g., `'gemini-3.5-flash-lite'`, `'deterministic-fallback'` |
  | `prompt_tokens` | `INTEGER` | NO | `0` | `CHECK (prompt_tokens >= 0)` |
  | `output_tokens` | `INTEGER` | NO | `0` | `CHECK (output_tokens >= 0)` |
  | `total_tokens` | `INTEGER` | NO | `0` | `CHECK (total_tokens >= 0)` |
  | `latency_ms` | `INTEGER` | NO | `0` | `CHECK (latency_ms >= 0)` |
  | `fallback_used` | `BOOLEAN` | NO | `FALSE` | — |
  | `status` | `VARCHAR(20)` | NO | `'pending'` | `CHECK (status IN ('pending', 'success', 'fallback', 'failed'))` |
  | `created_at` | `TIMESTAMPTZ` | NO | `now()` | — |
- **Indexes**:
  | Index Name | Columns | Type | Query Pattern Served |
  |---|---|---|---|
  | `idx_aiusage_user_utcdate` | `(user_id, utc_date)` | B-tree | Daily UTC quota count (`WHERE user_id = $1 AND utc_date = $2 AND status IN ('pending', 'success', 'fallback')`) |
  | `idx_aiusage_utcdate_status` | `(utc_date, status)` | B-tree | Daily aggregate cost, fallback rate, and latency evaluation reports |

---

### `payments_subscription` (`payments.models.Subscription`) — Existing Table + Constraints
- **Purpose**: Stores user billing tier (`free` or `pro`), Razorpay customer identifier, and 365-day Pro billing window.
- **Columns**:
  | Column | Type | Null | Default | Constraints |
  |---|---|---|---|---|
  | `id` | `BIGINT` | NO | identity (`BigAutoField`) | `PRIMARY KEY` |
  | `user_id` | `BIGINT` | NO | — | `UNIQUE`, `FK -> auth_user(id) ON DELETE CASCADE` |
  | `plan` | `VARCHAR(20)` | NO | `'free'` | `CHECK (plan IN ('free', 'pro'))` |
  | `razorpay_customer_id` | `VARCHAR(255)` | YES | `NULL` | — |
  | `is_active` | `BOOLEAN` | NO | `TRUE` | — |
  | `current_period_start` | `TIMESTAMPTZ` | NO | `now()` | — |
  | `current_period_end` | `TIMESTAMPTZ` | YES | `NULL` | — |
  | `updated_at` (**new**) | `TIMESTAMPTZ` | NO | `now()` (`db_default=Now()`) | Auto-updated on save |
- **Indexes**: Covered by `UNIQUE (user_id)` (`payments_subscription_user_id_key`).
- **Effective Pro Rule**: A user is active Pro only when `plan == 'pro' and is_active and current_period_end is not None and current_period_end > timezone.now()`. When `current_period_end <= now`, existing short links keep redirecting while link and AI quotas enforce Free limits (`15/mo` and `5/day`).

---

### `payments_paymenttransaction` (`payments.models.PaymentTransaction`) — Existing Table + Constraints/Indexes
- **Purpose**: Immutable-once-paid ledger of Razorpay checkout orders, HMAC signatures, and payment verification state.
- **Columns**:
  | Column | Type | Null | Default | Constraints |
  |---|---|---|---|---|
  | `id` | `BIGINT` | NO | identity (`BigAutoField`) | `PRIMARY KEY` |
  | `user_id` | `BIGINT` | NO | — | `FK -> auth_user(id) ON DELETE CASCADE` |
  | `razorpay_order_id` | `VARCHAR(255)` | NO | — | `UNIQUE` |
  | `razorpay_payment_id` | `VARCHAR(255)` | YES | `NULL` | Partial `UNIQUE` (`WHERE razorpay_payment_id IS NOT NULL AND razorpay_payment_id <> ''`) |
  | `razorpay_signature` | `VARCHAR(512)` | YES | `NULL` | — |
  | `amount` | `NUMERIC(10, 2)` | NO | — | `CHECK (amount > 0)` (e.g., `399.00` INR) |
  | `status` | `VARCHAR(50)` | NO | `'created'` | `CHECK (status IN ('created', 'paid', 'failed'))` |
  | `paid_at` (**new**) | `TIMESTAMPTZ` | YES | `NULL` | Set once on `'paid'` transition |
  | `created_at` | `TIMESTAMPTZ` | NO | `now()` | — |
  | `updated_at` (**new**) | `TIMESTAMPTZ` | NO | `now()` (`db_default=Now()`) | Auto-updated on save |
- **Indexes**:
  | Index Name | Columns | Type | Query Pattern Served |
  |---|---|---|---|
  | `payments_paymenttransaction_razorpay_order_id_key` | `(razorpay_order_id)` | B-tree (`UNIQUE`) | Checkout callback and webhook order lookup |
  | `uq_payment_razorpay_payment_id` (**new**) | `(razorpay_payment_id)` | Partial Unique B-tree | Prevents duplicate processing of the same Razorpay payment ID (`WHERE razorpay_payment_id IS NOT NULL AND razorpay_payment_id <> ''`) |
  | `idx_payment_tx_user_created` (**new**) | `(user_id, created_at DESC)` | B-tree | User billing history lookup |

---

### `token_blacklist_outstandingtoken` & `token_blacklist_blacklistedtoken` (`rest_framework_simplejwt.token_blacklist`)
- **Purpose**: Enables `ROTATE_REFRESH_TOKENS = True` and `BLACKLIST_AFTER_ROTATION = True` already configured in `settings.py` (`REQ-11`).
- **Tables**:
  - `token_blacklist_outstandingtoken`: `id` (`BIGINT PK`), `user_id` (`BIGINT NULL FK -> auth_user(id) ON DELETE SET NULL`), `jti` (`VARCHAR(255) UNIQUE`), `token` (`TEXT`), `created_at` (`TIMESTAMPTZ`), `expires_at` (`TIMESTAMPTZ`).
  - `token_blacklist_blacklistedtoken`: `id` (`BIGINT PK`), `token_id` (`BIGINT UNIQUE FK -> token_blacklist_outstandingtoken(id) ON DELETE CASCADE`), `blacklisted_at` (`TIMESTAMPTZ`).
- **Account Deletion Cleanup**: Before calling `user.delete()` on account deletion (`REQ-12`), delete `OutstandingToken.objects.filter(user=user)` inside `transaction.atomic()` so token strings with user claims do not remain behind `SET NULL`.

---

## 3. N+1 Elimination & Query Optimization Rules (`NFR-02`)

1. **`GET /api/links/`, `DashboardView`, `MyLinksView` (`LinkSerializer`)**:
   - **Defect**: `LinkSerializer.get_total_clicks` currently executes `obj.clicks.count()` per link (`1 + N` queries).
   - **Fix**: Annotate querysets with `.annotate(total_clicks=Count('clicks'))`. Read `obj.total_clicks` directly in `LinkSerializer` (falling back to `obj.clicks.count()` only on unannotated single instances). Enforce bounded DRF `PageNumberPagination` (`page_size=20`, `max_page_size=100`) on `GET /api/links/`.
2. **`DashboardView` & `DashboardStatsView`**:
   - **Defect**: Runs 3 separate queries (`count()`, `values('ip_address').distinct().count()`, `order_by('-timestamp').first()`) over `ClickEvent`.
   - **Fix**: Consolidate into one aggregate query:
     `ClickEvent.objects.filter(link__owner=request.user).aggregate(total_clicks=Count('id'), unique_visitors=Count('ip_address', distinct=True), last_clicked_at=Max('timestamp'))`.
   - Fetch the user's `Subscription` once and read `MonthlyLinkUsage` for `(user_id, current_utc_month)` via `uq_core_monthlylinkusage_user_month` for the Free/Pro plan badge (`REQ-09`).
3. **`AnalyticsView` & `LinkStatsAPIView` (`REQ-08`)**:
   - Resolve target link with `Q(short_code=identifier) | Q(custom_alias=identifier)` and `owner=request.user` (`404` otherwise).
   - Run 1 summary aggregate (`Count('id')`, `Count('ip_address', distinct=True)`, `Max('timestamp')`), 1 daily `TruncDate('timestamp', tzinfo=UTC)` query, 1 device breakdown, 1 browser breakdown, 1 bounded top-10 referrer breakdown (`.exclude(referrer__isnull=True).exclude(referrer='')[:10]`), and 1 recent-clicks slice (`.order_by('-timestamp').only('timestamp', 'ip_address', 'device', 'browser', 'referrer')[:20]`) hitting `idx_click_link_ts`.
4. **`LinkRedirectView` (`REQ-04`)**:
   - Cache structured dict `{"url": original_url, "expires_at": iso_str_or_none}` under `link:<identifier>` (`86400s` TTL). Validate `expires_at` on both cache hits and cache misses before issuing `302` (evict cache and return `410` if expired).
   - On cache miss, select minimal fields: `.only('id', 'original_url', 'short_code', 'custom_alias', 'expires_at')`.
   - In `log_click`, select `.only('id')` instead of loading `original_url`.
5. **`HomeView._get_stats_context`**:
   - Cache global `total_links` and `total_clicks` counters (`60s` TTL) to avoid full table counts on unauthenticated `/` hits, and replace `timestamp__date__gte` with UTC `timestamp__gte` so `idx_click_ts` is used.

---

## 4. Transaction & Locking Rules

### Strict Lock-Acquisition Order (Deadlock Prevention)
- **Quota & Billing DAG**:
  - **Billing Flow**: `PaymentTransaction` (`select_for_update`) -> `Subscription` (`select_for_update`).
  - **Link Creation Quota Flow**: `Subscription` (`select_for_update`) -> `MonthlyLinkUsage` (`select_for_update`) -> insert `ShortenedLink`.
  - **AI Daily Quota Reserve Flow**: `Subscription` (`select_for_update`) -> count/insert `AIUsageLog`.
  - **Password Reset Consumption Flow**: `PasswordResetToken` (`select_for_update`) -> `auth_user` update -> `OutstandingToken` blacklist/invalidation.
  Because lock direction never inverts between `PaymentTransaction`, `Subscription`, and usage tables, concurrent transactions cannot deadlock.

### Workflow Rules
1. **Razorpay Checkout Callback & Webhook Idempotency (`REQ-07`)**:
   - Verify HMAC signature (`verify_payment_signature` for callback, `verify_webhook_signature` against raw unparsed `request.body` for webhook) outside or before mutation.
   - Inside `with transaction.atomic():`:
     1. Lock order row: `tx = PaymentTransaction.objects.select_for_update().get(razorpay_order_id=order_id)`.
     2. **Idempotency Guard**: If `tx.status == 'paid'`, exit immediately with success without calling `activate_pro()` or extending `current_period_end`.
     3. **Valid Signature Path**: Ensure `Subscription` row exists (`get_or_create`), lock it via `Subscription.objects.select_for_update().get(user_id=tx.user_id)`, update `tx` (`razorpay_payment_id` normalized non-empty, `razorpay_signature`, `status='paid'`, `paid_at=now`), and call `subscription.activate_pro()`.
     4. **Invalid Signature Path**: Update `tx.status = 'failed'` **only** if `tx.status == 'created'`. Never downgrade an already `'paid'` transaction on a tampered callback.
2. **Free Monthly Link Quota Enforcement (`REQ-06`)**:
   - For authenticated link creation (web `POST /`, `POST /create-link/`, and API `POST /api/links/`), execute inside `with transaction.atomic():`:
     1. Ensure and lock `Subscription`: `sub, _ = Subscription.objects.get_or_create(user=user, defaults={'plan': 'free'})` then `sub = Subscription.objects.select_for_update().get(pk=sub.pk)`.
     2. Ensure and lock monthly counter row for `utc_month = timezone.now().astimezone(timezone.utc).date().replace(day=1)`: `MonthlyLinkUsage.objects.get_or_create(user=user, utc_month=utc_month, defaults={'created_count': 0})` then `usage = MonthlyLinkUsage.objects.select_for_update().get(user=user, utc_month=utc_month)`.
     3. Evaluate active Pro status on locked `sub`. If Free or expired Pro and `usage.created_count >= 15`, reject with `403` (API) / error redirect (web) without inserting `ShortenedLink` or incrementing `usage`.
     4. Verify alias uniqueness, insert `ShortenedLink`, and increment `usage.created_count += 1` (`save(update_fields=['created_count', 'updated_at'])`). Never decrement `created_count` on link deletion or deactivation.
3. **AI Daily UTC Quota Reserve-Then-Update (`REQ-15`, `NFR-06`)**:
   - **Never hold a DB lock during the Gemini API request (`timeout=10.0`)**. Split into two short transactions:
     1. **Tx 1 (Reserve Slot, `< 5ms`)**: Inside `with transaction.atomic():`, ensure and lock `Subscription` (`select_for_update()`), evaluate active Pro status (`100/UTC day` vs `5/UTC day` Free), count `AIUsageLog` rows for `(user_id, utc_date=utc_today)` where `status IN ('pending', 'success', 'fallback')` via `idx_aiusage_user_utcdate`. If `count >= limit`, abort with `429 Too Many Requests`. Otherwise insert `AIUsageLog(user=user, utc_date=utc_today, model='pending', status='pending', fallback_used=False)` and commit.
     2. **External Provider Call (No DB Transaction Open)**: Execute `LLMClient.suggest(...)` or deterministic fallback.
     3. **Tx 2 (Finalize Telemetry, `< 5ms`)**: Update the reserved `AIUsageLog` row by `id` with `model`, `prompt_tokens`, `output_tokens`, `total_tokens`, `latency_ms`, `fallback_used`, and final `status` (`'success'`, `'fallback'`, or `'failed'`).
4. **Password Reset Token Atomic Redemption (`REQ-11`)**:
   - Inside `with transaction.atomic():`:
     1. Lock matching token row: `reset_obj = PasswordResetToken.objects.select_for_update().select_related('user').filter(token_hash=sha256_hex(raw_token), used_at__isnull=True, expires_at__gt=timezone.now()).first()`. Return `400 Bad Request` if `None`.
     2. Run `django.contrib.auth.password_validation.validate_password(new_password, user=reset_obj.user)` before mutating state.
     3. Mark `reset_obj.used_at = now` (and mark any remaining unused reset tokens for that user as used), call `user.set_password(new_password)`, and save `user`.
     4. Blacklist all unexpired SimpleJWT `OutstandingToken` records for `user` (`BlacklistedToken.objects.get_or_create(token=tok)`) and invalidate active Django sessions for `user`.

---
*Last updated: 2026-11-30*
