# Technical Research — Trimrr

> **Phase**: 03 — Technical Research
> **Lead**: `technical-researcher`
> **Target Environment**: `C:\Users\dashp\skyler\Scripts\python.exe` (`Python 3.13.6`, Windows 11)
> **Scope Note**: In the subagent sandbox, direct execution of `C:\Users\dashp\skyler\Scripts\python.exe` returned `Access is denied` and loopback TCP to `127.0.0.1:5432` was blocked by sandbox policy. Package versions in `skyler`, the active `127.0.0.1:5432` PostgreSQL listener, and host `manage.py check` / `makemigrations --check --dry-run` results are cited from the parent orchestrator's pre-verified host runs; `psql (PostgreSQL) 17.11`, absence of `docker` and `redis-server` on `PATH`, codebase inspection, official documentation checks, and `gemini-api-docs` MCP schema checks were verified directly in this session.

---

## 1. `skyler` Compatibility Verification

### 1.1 Installed Stack Matrix vs. `Django 6.0.5` & `Python 3.13.6`

| Package | Installed in `skyler` | Official Docs Checked | Compatibility Status | Key Notes / Risks |
|---|---|---|---|---|
| `Django` | `6.0.5` | [Django 6.0 Release Notes](https://docs.djangoproject.com/en/6.0/) | Baseline | Requires Python `3.12`–`3.14` (matches `3.13.6`). Removes `timezone.utc`, `available_attrs()`, and flips `forms.URLField` default scheme to `https`. |
| `djangorestframework` | `3.15.2` | [DRF Release Notes](https://www.django-rest-framework.org/community/release-notes/) | **Compatibility Risk (Runtime OK on `check`)** | Official Django 6.0 support was added in **DRF 3.17+** (`3.16` targeted Django 5.1/5.2). Host `manage.py check` passed with exit code `0`, but `Paginator` and Browsable API paths require runtime verification in Phase 06/08. |
| `djangorestframework_simplejwt` | `5.4.0` | [SimpleJWT Docs](https://django-rest-framework-simplejwt.readthedocs.io/) | Compatible (verify `PyJWT`) | Supports rotation and `token_blacklist`. Version `5.5.0` later capped `PyJWT<2.10.0` for `sub` claim typing; verify JWT issue/refresh tests in `skyler`. |
| `drf-spectacular` | `0.28.0` | [drf-spectacular Changelog](https://drf-spectacular.readthedocs.io/) | **Compatibility Risk** | Official Django 6.0 + DRF 3.17 support landed in **`0.30.0`** (PR #1496). `0.28.0` is untested against Django 6.0 schema generation. |
| `django-allauth` | `65.11.1` | [django-allauth Docs](https://docs.allauth.org/en/latest/) | **Compatibility Risk + Config Mismatch** | Official Django 6.0 support landed in **`65.13.1`** (Nov 2025). Host `manage.py check` exited `0` emitting `account.W001` and `ACCOUNT_EMAIL_REQUIRED` deprecation warning; active auth/OAuth paths must be tested in Phase 08. |
| `razorpay` | `1.4.1` | [razorpay-python GitHub](https://github.com/razorpay/razorpay-python) | Compatible with Warning | Uses `pkg_resources`, emitting `DeprecationWarning` with `setuptools==80.9.0` on Python `3.13.6` (observed during host `manage.py check`). Breaks if `setuptools>=82` removes `pkg_resources`. |
| `psycopg2-binary` | `2.9.10` | [Django PostgreSQL Backend](https://docs.djangoproject.com/en/stable/ref/settings/#databases) | Compatible | Meets Django 6.0 minimum (`psycopg2 >= 2.9.9`). Native `OPTIONS['pool']` requires `psycopg` v3; `psycopg2` relies on `conn_max_age`. |
| `dj-database-url` | `2.3.0` | [dj-database-url PyPI](https://pypi.org/project/dj-database-url/) | Compatible | Supports `conn_max_age` and `conn_health_checks=True`. `ssl_require` is still accepted, though `?sslmode=require` in `DATABASE_URL` is preferred. |
| `celery` | `5.4.0` | [Celery Docs](https://docs.celeryq.dev/en/stable/) | Compatible (Eager Locally) | Official docs state Microsoft Windows is unsupported for prefork workers. Local dev/tests require `CELERY_TASK_ALWAYS_EAGER=True`. |
| `django-redis` / `redis` | `6.0.0` / `5.2.1` | [Django Cache Docs](https://docs.djangoproject.com/en/stable/topics/cache/) | Compatible (Prod Only) | Supports atomic `.incr()` for `django-ratelimit`. Unavailable at runtime on Windows 11 host (no local Redis server). |
| `django-ratelimit` | `4.1.0` | [django-ratelimit Docs](https://django-ratelimit.readthedocs.io/) | Compatible (Prod) / Check Warning Locally | Requires shared cache with atomic `.incr()`. Triggers `django_ratelimit.E003` / `W001` on `LocMemCache` unless silenced or disabled in local/test config. |
| `pytest` / `pytest-django` | `9.0.3` / `4.12.0` | [pytest-django Docs](https://pytest-django.readthedocs.io/) | Compatible | Manages PostgreSQL test DB lifecycle (`--reuse-db` / `--create-db`). Must isolate from remote Render `.env`. |
| `qrcode` / `pillow` | `8.0` / `11.1.0` | `core/views/qr.py` | Compatible | Pure Python + Pillow PNG generation; no Django 6.0 / Python 3.13 blockers found. |
| `user-agents` | `2.2.0` | `core/tasks.py#L39` | Compatible (Missing in `requirements.txt`) | Installed in `skyler` and imported in `log_click`, but missing from `projects/trimrr/requirements.txt`. |
| `whitenoise` / `gunicorn` | `6.8.2` / `23.0.0` | `trimrrsite/settings.py#L59`, `Procfile` | Compatible (Linux Prod) | Static serving and WSGI worker for Linux deployment (`gunicorn` is Unix-only; Windows local dev uses `runserver`). |
| `python-decouple` | `3.8` | `trimrrsite/settings.py#L2` | Compatible | Reads `.env` / environment variables; note `.env` overrides shell env unless carefully ordered. |
| `setuptools` | `80.9.0` | [Setuptools Docs](https://setuptools.pypa.io/) | Compatible with Warning | Required at runtime by `razorpay==1.4.1` for `pkg_resources`; pin `<82` in `requirements.txt`. |
| `django-crispy-forms` / `crispy-bootstrap5` / `django-extensions` | `2.6` / `2025.6` / `4.1` | `trimrrsite/settings.py#L46-L48` | Installed but Unused | Verified installed in `skyler`, with zero template/code usage in `projects/trimrr`. Remove from `INSTALLED_APPS`, `CRISPY_*`, and `requirements.txt`. |
| `pydantic` / `jsonschema` | `2.12.0` / `4.26.0` | `gemini-api-docs` MCP | Compatible | Installed in `skyler`; used for strict structured output schemas (`Model.model_json_schema()`, `Model.model_validate_json()`) for `REQ-15`. |
| `requests` / `aiohttp` | `2.32.5` / `3.13.3` | `requirements.txt#L17` | Compatible | Installed in `skyler`. |
| `google-genai` | **Not installed** | `gemini-api-docs` MCP (`python-sdk`) | **Missing in `skyler` (Install Approved)** | Target `google-genai >= 3.5.0` for `REQ-15` / `NFR-06` (Gate 5 pending). User approved installing `google-genai` in Phase 06/07 and adding `google-genai>=3.5.0` + `pydantic>=2.0` to `requirements.txt`. |

---

## 2. Detailed Technical Findings

### 2.1 Django 6.0.5, DRF 3.15.2, SimpleJWT 5.4.0, and `X-API-Key` Auth

1. **DRF & OpenAPI Version Gap (`Host Check Passed; Runtime Endpoints Pending Verification`)**:
   - Official Django 6.0 compatibility was added in **DRF 3.17+** and **`drf-spectacular 0.30.0`**. `skyler` has `djangorestframework==3.15.2` and `drf-spectacular==0.28.0`.
   - Host runs of `C:\Users\dashp\skyler\Scripts\python.exe manage.py check` and `makemigrations --check --dry-run` (using an isolated in-memory SQLite override) exited `0` with only the expected `allauth` and `razorpay` warnings.
   - Known DRF 3.15.2 risk surfaces on Django 6.0 remain `django.core.paginator.Paginator` (used by `PageNumberPagination` / `LimitOffsetPagination` for `REQ-02`) and `format_html` / Browsable API rendering. Test DRF pagination and JSON endpoints explicitly in Phase 06/08. If `DRF 3.15.2` or `drf-spectacular 0.28.0` fails on a runtime path, request explicit user permission to upgrade `djangorestframework>=3.17` (and `drf-spectacular>=0.30.0`, or omit `drf-spectacular` if unused).

2. **SimpleJWT `token_blacklist` & Rotation (`REQ-11`)**:
   - `projects/trimrr/trimrrsite/settings.py` (lines 179–184) already defines `ROTATE_REFRESH_TOKENS: True` and `BLACKLIST_AFTER_ROTATION: True`.
   - However, `INSTALLED_APPS` (`trimrrsite/settings.py` lines 31–55) omits `'rest_framework_simplejwt.token_blacklist'`. Without this app and its migrations (`token_blacklist_outstandingtoken` and `token_blacklist_blacklistedtoken`), refresh rotation cannot blacklist spent refresh tokens and `RefreshToken(...).blacklist()` on logout will fail.
   - SimpleJWT `5.4.0` disables token refresh for inactive users (`is_active=False`) and handles nullable `OutstandingToken` entries in `BlacklistMixin.blacklist`.

3. **Custom `BaseAuthentication` for `X-API-Key` + `SessionAuthentication` CSRF (`REQ-02`, `REQ-12`)**:
   - Subclass `rest_framework.authentication.BaseAuthentication`:
     - Read `request.META.get('HTTP_X_API_KEY')` (Django normalizes `X-API-Key` to `HTTP_X_API_KEY`).
     - Return `None` if the header is absent so `JWTAuthentication` and `SessionAuthentication` still evaluate.
     - Look up by key prefix + constant-time hash comparison (`hmac.compare_digest` on stored digest), verify `is_active=True` and `user.is_active=True`, and raise `rest_framework.exceptions.AuthenticationFailed` when an invalid/revoked key is supplied.
     - Return `(api_key.user, api_key)` on success and implement `authenticate_header(self, request)` returning `'API-Key'` so DRF emits `401 Unauthorized` instead of `403`.
   - **CSRF Interaction**: DRF applies `csrf_exempt` to `APIView` subclasses and delegates CSRF enforcement to `SessionAuthentication.enforce_csrf(request)` *only* when session auth succeeds. Consequently, `JWTAuthentication` and `APIKeyAuthentication` remain stateless (no CSRF token required), while same-origin browser `fetch()` calls using session cookies must include `X-CSRFToken`.

4. **Django 6.0 Behavioral Changes Relevant to Trimrr**:
   - `forms.URLField` defaults scheme-less inputs to `https` instead of `http`; verify URL normalization/validation in `core/views/helpers.py` and `core/serializers.py` explicitly rejects `javascript:`, `data:`, and `file:` (`REQ-03`).
   - `DEFAULT_AUTO_FIELD` defaults to `BigAutoField` globally (already set in `trimrrsite/settings.py` line 140).

### 2.2 `django-allauth` 65.11.1 (`account.W001`, Deprecations, Google OAuth PKCE)

1. **`account.W001` & `ACCOUNT_EMAIL_REQUIRED` Deprecation (`REQ-11`)**:
   - `django-allauth` 65.5.0+ deprecated `ACCOUNT_EMAIL_REQUIRED` and `ACCOUNT_USERNAME_REQUIRED` in favor of `ACCOUNT_SIGNUP_FIELDS` and `ACCOUNT_LOGIN_METHODS`.
   - In `projects/trimrr/trimrrsite/settings.py` (lines 154–156):
     - `ACCOUNT_SIGNUP_FIELDS = ['password1*', 'password2*']`
     - `ACCOUNT_LOGIN_METHODS = {'email', 'username'}`
     - `ACCOUNT_EMAIL_REQUIRED = False`
   - Host `manage.py check` confirmed both warnings: `account.W001` (because `'email'` and `'username'` are in `ACCOUNT_LOGIN_METHODS` while neither appears in `ACCOUNT_SIGNUP_FIELDS`) and the deprecation warning for `ACCOUNT_EMAIL_REQUIRED`.
   - **Resolution**: Remove `ACCOUNT_EMAIL_REQUIRED` and align `ACCOUNT_SIGNUP_FIELDS` with `ACCOUNT_LOGIN_METHODS` (e.g., `['username*', 'email*', 'password1*', 'password2*']` for required email, or `'email'` without `*` if optional).

2. **Django 6.0 Support Gap in `allauth 65.11.1`**:
   - `django-allauth` officially added Django 6.0 support in `65.13.1`. `skyler` has `65.11.1`; while `manage.py check` exited `0`, login, signup, password reset, and Google OAuth views must be executed in Phase 08 tests to confirm no internal Django 6.0 incompatibility affects active `allauth` paths.

3. **Google OAuth PKCE & `SOCIALACCOUNT_LOGIN_ON_GET`**:
   - `OAUTH_PKCE_ENABLED: True` under `SOCIALACCOUNT_PROVIDERS['google']` (`trimrrsite/settings.py` line 237) is supported in `allauth 65.x`.
   - `SOCIALACCOUNT_LOGIN_ON_GET = True` (`trimrrsite/settings.py` line 240) allows GET-initiated OAuth handshakes (`<a href="...">`). Official `django-allauth` docs recommend `False` (POST form with `{% csrf_token %}`) to prevent login CSRF; if retained as `True` for UI link compatibility, document as a conscious trade-off in Phase 04/Security Review.

### 2.3 Razorpay Python SDK 1.4.1 & `pkg_resources` Warning

1. **Signature Verification API (`REQ-07`)**:
   - **Checkout Callback (`verify_payment_signature`)**: Used in `payments/views.py` line 73. Accepts `{'razorpay_order_id', 'razorpay_payment_id', 'razorpay_signature'}`; returns `None` on valid HMAC-SHA256 signature and raises `razorpay.errors.SignatureVerificationError` on mismatch.
   - **Server-to-Server Webhook (`verify_webhook_signature`)**: Signature is `client.utility.verify_webhook_signature(webhook_body, webhook_signature, webhook_secret)`. Official docs require passing the **raw unparsed `request.body`** (bytes or decoded raw string without JSON re-serialization), `request.headers.get('X-Razorpay-Signature')`, and the dashboard webhook secret.
   - **Existing Code Gap**: `payments/views.py` lacks a webhook endpoint (`POST /payments/webhook/`), relies on `@csrf_exempt` callback without `transaction.atomic()` + `select_for_update()`, and overwrites `transaction.status = 'failed'` on invalid signature even if the order was already marked `paid`.

2. **`pkg_resources` Deprecation Warning (`setuptools==80.9.0`, `Python 3.13.6`)**:
   - `razorpay==1.4.1` imports `pkg_resources` in `razorpay/client.py` (warning confirmed on host `manage.py check`).
   - `setuptools 80.9.0` emits `DeprecationWarning: pkg_resources is deprecated as an API` on import; `setuptools>=82` removes `pkg_resources` entirely.
   - **Mitigation**: Keep `setuptools<82` in `requirements.txt` for production/CI builds and filter the specific `pkg_resources` `DeprecationWarning` in `pytest` configuration (`filterwarnings`) so test output stays clean without modifying `skyler`.

### 2.4 PostgreSQL 17, `dj-database-url`, `django-ratelimit`, and `pytest-django`

1. **PostgreSQL 17 + `psycopg2-binary 2.9.10` + `dj-database-url 2.3.0`**:
   - Django 6.0 `django.db.backends.postgresql` supports `psycopg2 >= 2.9.9` (`2.9.10` installed).
   - `trimrrsite/settings.py` (lines 92–98) configures `conn_max_age=600` via `dj_database_url.config(...)` without `conn_health_checks=True`. Official Django/dj-database-url docs recommend `conn_health_checks=True` whenever `conn_max_age > 0` so stale/restarted DB connections are re-established cleanly before request queries fail.
   - Native Django client-side pooling (`OPTIONS['pool']`) is only available with `psycopg` v3, not `psycopg2-binary`.

2. **`django-ratelimit 4.1.0` Cache Compatibility (`NFR-04`)**:
   - `django-ratelimit` requires a cache backend that is **shared across workers** and supports **atomic `.incr()`** (`django_redis.cache.RedisCache` or `django.core.cache.backends.redis.RedisCache`).
   - `LocMemCache` (`trimrrsite/settings.py` lines 211–217) is single-process only and triggers `django-ratelimit` system checks (`django_ratelimit.E003` / `django_ratelimit.W001`).
   - **Mitigation**: Use Redis (`django_redis.cache.RedisCache`) in production/CI. On local Windows dev/tests where Redis is absent (`_redis_available() == False`), either route rate limits through `LocMemCache` with `SILENCED_SYSTEM_CHECKS = ['django_ratelimit.E003', 'django_ratelimit.W001']` guarded behind `not _redis_available()`, or guard `@ratelimit` behind a dedicated `RATELIMIT_ENABLE` setting with explicit tests verifying single-process rate limiting.

3. **`pytest-django 4.12.0` PostgreSQL Test DB Lifecycle & `.env` Isolation**:
   - `pytest-django` automatically creates and destroys `test_<DB_NAME>` on the configured PostgreSQL server (`--reuse-db` keeps it between runs; `--create-db` forces rebuild after migrations change).
   - `projects/trimrr/.env` currently sets `DATABASE_URL` to a remote Render PostgreSQL instance (`STATE.md` line 24). Running `pytest` without overriding `DATABASE_URL` / `DB_*` will attempt to create `test_*` on the remote Render DB or fail permissions. Dedicated local `trimrr_dev` / `test_trimrr` settings or pytest env overrides pointing to `127.0.0.1:5432` are mandatory before running migrations or tests.

### 2.5 Frontend CDN Stack & HTMX Removal (`REQ-09`)

1. **HTMX Removal**:
   - `templates/base.html` line 18 loads `https://unpkg.com/htmx.org@1.9.12`.
   - `templates/dashboard.html` (line 48), `templates/analytics.html` (lines 34, 38–43), `templates/home.html` (line 110), `templates/partials/*.html`, and `core/views/pages.py` (lines 43, 189, 284) rely on `hx-*` / `HX-Request`. All must be replaced with explicit vanilla `fetch()` JSON endpoints + Alpine.js reactive state.

2. **Tailwind CSS Play CDN**:
   - `templates/base.html` line 15 loads `https://cdn.tailwindcss.com?plugins=forms,container-queries`.
   - Official Tailwind docs mark Play CDN for development/prototyping (runs JIT compiler in-browser). Acceptable under `SPEC.md` CDN-only frontend constraints, with browser JIT parse overhead noted in `KNOWN_LIMITATIONS.md` later.

3. **Alpine.js 3.x**:
   - **Bug Found**: `alpinejs@3.x.x` is loaded twice on dashboard pages—once in `templates/base.html` line 17 and again in `templates/dashboard.html` line 8—which risks double component initialization. Remove the duplicate script from `dashboard.html` and pin a concrete 3.x release (e.g., `alpinejs@3.14.8` with `defer`).

4. **Anime.js (`v3.2.2` vs `v4`)**:
   - Not yet loaded in `templates/base.html`.
   - **v3.2.2**: `https://cdn.jsdelivr.net/npm/animejs@3.2.2/lib/anime.min.js` exposes global `anime({ targets: '.el', translateX: 250 })`.
   - **v4**: ESM-first rewrite; global UMD bundle `https://cdn.jsdelivr.net/npm/animejs/dist/bundles/anime.umd.min.js` exposes `const { animate, stagger } = anime;` and uses `animate('.el', { x: 250 })`.
   - **Risk**: Loading unpinned `animejs` (`v4`) with v3 `anime({ targets: ... })` calls throws `TypeError: anime is not a function`. Pin `animejs@3.2.2` (or pin `animejs@4.x` UMD with v4 `anime.animate(...)` syntax consistently) in Phase 04/06.

### 2.6 AI Integration: Google Gemini Interactions API (`google-genai >= 3.5.0`, `REQ-15`, `NFR-06`, `Gate 5`)

1. **SDK & Package Availability**:
   - `REQ-15` / `NFR-06` adds AI Smart Alias & Title Suggestions via the official `google-genai >= 3.5.0` SDK (`Gate 5` is now `PENDING`).
   - `pydantic==2.12.0`, `jsonschema==4.26.0`, `requests==2.32.5`, and `aiohttp==3.13.3` are already installed in `skyler`.
   - `google-genai` is **not yet installed** in `skyler`; user approval has been granted to install `google-genai` in Phase 06/07 and add `google-genai>=3.5.0` and `pydantic>=2.0` to `projects/trimrr/requirements.txt`.

2. **Verified Current SDK Contract (`gemini-api-docs` MCP, Interactions API)**:
   - Use `google-genai >= 3.5.0` (`from google import genai`), **never** the deprecated `google-generativeai` package or legacy `gemini-2.5-*` / `gemini-2.0-*` models.
   - Recommended fast/low-cost default model: **`gemini-3.5-flash-lite`** (with **`gemini-4-hydrogen`** as fallback/alternative).
   - Canonical structured-output call pattern (`python-sdk/google/genai/_gaos/types/interactions/textresponseformat.py.md`):
     ```python
     from google import genai

     client = genai.Client(api_key=...)
     interaction = client.interactions.create(
         model="gemini-3.5-flash-lite",
         input=...,
         system_instruction=...,
         generation_config={
             "max_output_tokens": 300,
             "thinking_level": "minimal",
         },
         response_format={
             "type": "text",
             "mime_type": "application/json",
             "schema": Model.model_json_schema(),
         },
         store=False,
         timeout=10.0,
     )
     result = Model.model_validate_json(interaction.output_text)
     ```
   - **Schema Breaking Change Note**: Top-level `response_mime_type` was removed in the May 2026 Interactions API; `mime_type` must be placed inside `response_format` alongside `"type": "text"`.
   - **Token Telemetry**: Read usage counters from `interaction.usage.total_input_tokens`, `interaction.usage.total_output_tokens`, and `interaction.usage.total_tokens`.
   - **Failure / Key-Absent Degradation**: Never hardcode credentials or crash link creation if `GEMINI_API_KEY` is missing, rate-limited, or times out (`timeout=10.0`). Fall back deterministically to server-side URL/slug parsing or return a bounded graceful error on the suggestion endpoint.

---

## 3. Missing Packages, Codebase Mismatches, and Local Host Gaps

1. **Unavailable Host Services (Windows 11)**:
   - `docker` and `redis-server` are not installed on this host (verified absent on `PATH`).
   - `celery==5.4.0` does not support Windows prefork workers; `CELERY_TASK_ALWAYS_EAGER = not _redis_available()` (`trimrrsite/settings.py` line 229) and `LocMemCache` fallback (lines 211–217) are required locally while keeping `Procfile` / Docker / Redis configs valid for Linux CI and production.
   - `psql (PostgreSQL) 17.11` is installed at `C:\Program Files\PostgreSQL\17\bin\psql.exe` (listening on `127.0.0.1:5432` per host check).

2. **`projects/trimrr/requirements.txt` Gaps**:
   - Missing `user-agents` (imported by `core/tasks.py` line 39; `2.2.0` installed in `skyler`).
   - Missing `setuptools<82` (required at runtime by `razorpay==1.4.1`; `80.9.0` installed in `skyler`).
   - Missing `django-ratelimit` (required by `NFR-04`; `4.1.0` installed in `skyler`).
   - Missing `drf-spectacular` (if OpenAPI schema generation is enabled; `0.28.0` installed in `skyler`).
   - Missing `google-genai>=3.5.0` and `pydantic>=2.0` (required by `REQ-15` / `NFR-06`; user approved installing `google-genai` in Phase 06/07; `pydantic==2.12.0` already installed in `skyler`).

3. **Unused Apps in `settings.py` & `requirements.txt`**:
   - `crispy_forms` (`django-crispy-forms==2.6`), `crispy_bootstrap5` (`crispy-bootstrap5==2025.6`), and `django_extensions` (`django-extensions==4.1`) are installed in `skyler` and listed in `trimrrsite/settings.py` (lines 46–48, 165–166) and `requirements.txt` (lines 11–13), with zero usages across all `.py` and `.html` files in `projects/trimrr`. Remove these unused entries in Phase 06 to reduce surface area.

4. **`projects/trimrr/runtime.txt` Mismatch**:
   - `runtime.txt` specifies `python-3.11.0`, which is incompatible with `Django 6.0.5` (requires Python `>=3.12`) and mismatches `skyler` (`Python 3.13.6`). Update `runtime.txt` to `python-3.13.6` (or `python-3.13.x` supported by PaaS) in Phase 06/10.

5. **Hardcoded Placeholder Secret in Template**:
   - `projects/trimrr/templates/settings.html` line 79 renders a hardcoded fake key `tm_live_7231_928k_architecture_pulse`; replace with real `APIKey` creation/display-once/revocation UI (`REQ-12`).

---

## 4. Escalation Summary, Integration Risks & Unknowns

| Risk / Unknown | Severity | Impact | Mitigation / Next Step |
|---|---|---|---|
| `DRF 3.15.2`, `drf-spectacular 0.28.0`, and `allauth 65.11.1` vs `Django 6.0.5` | **High** | Host `manage.py check` exited `0`, but official Django 6.0 support landed in DRF 3.17+, `drf-spectacular 0.30.0`, and `allauth 65.13.1`. Pagination, schema gen, or allauth views could still fail at runtime. | Exercise DRF pagination, Browsable API, and `allauth` flows in Phase 08 tests on `skyler`; escalate for upgrade permission only if a runtime failure occurs. |
| `google-genai` not yet installed in `skyler` | **Medium** | `REQ-15` AI service cannot run live or import `google.genai` until installed. | User approved installing `google-genai>=3.5.0` in Phase 06/07; mock client in unit tests (`Gate 4`) and run live/eval checks (`Gate 5`) once installed and `GEMINI_API_KEY` is provided. |
| `GEMINI_API_KEY` availability & SSRF / prompt-injection on URL metadata | **Medium** | Unvalidated URLs or untrusted HTML `<title>` text passed into `client.interactions.create` could trigger prompt injection or leak SSRF targets. | Treat URL/page text strictly as untrusted input in `system_instruction`, enforce URL safety checks (`REQ-03`) before any outbound fetch, enforce `timeout=10.0`, and provide deterministic fallback. |
| `django-ratelimit` `E003`/`W001` under local `LocMemCache` fallback | **Medium** | `manage.py check` fails or warns locally when Redis is unreachable. | Guard `SILENCED_SYSTEM_CHECKS` or `RATELIMIT_ENABLE` cleanly for `LocMemCache` fallback; enforce Redis in production/CI. |
| `razorpay 1.4.1` `pkg_resources` deprecation | **Medium** | Warning noise in tests (confirmed on host `manage.py check`); breakage if `setuptools>=82` is installed in CI/prod. | Pin `setuptools<82` in `requirements.txt` and filter `pkg_resources` `DeprecationWarning` in pytest config. |
| `.env` pointing to remote Render PostgreSQL | **High** | Running `manage.py` or `pytest` locally without isolated DB env risks touching remote DB. | Configure isolated local PostgreSQL 17 settings (`trimrr_dev` / `test_trimrr`) in Phase 04/06 before running migrations or tests. |
| Unused `crispy_forms` / `crispy_bootstrap5` / `django_extensions` in `INSTALLED_APPS` | **Low** | Unnecessary startup overhead and dependency bloat despite being present in `skyler`. | Remove unused entries from `INSTALLED_APPS`, `CRISPY_*` settings, and `requirements.txt` in Phase 06. |

---
*Last updated: 2026-11-30*
