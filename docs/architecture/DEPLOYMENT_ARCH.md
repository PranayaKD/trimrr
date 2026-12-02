# Deployment Architecture — Trimrr

> **Phase**: 04 — System Architecture
> **Python Runtime**: `3.13.6` (`C:\Users\dashp\skyler\Scripts\python.exe` locally; `runtime.txt` updated to `python-3.13.6`)
> **Database**: PostgreSQL 17 only (no SQLite fallback)

---

## 1. Environment Matrix (Production PaaS vs. Windows 11 Local Host)

| Concern | Production / CI (Render / Railway / Linux Container) | Local Windows 11 Development & `pytest` |
|---|---|---|
| **Python Executable** | `python 3.13.6` (`runtime.txt`) | `C:\Users\dashp\skyler\Scripts\python.exe` (`3.13.6`) |
| **Web Server** | `gunicorn trimrrsite.wsgi:application` (behind TLS proxy) | `C:\Users\dashp\skyler\Scripts\python.exe manage.py runserver` (`gunicorn` is Unix-only) |
| **Async Worker** | `celery -A trimrrsite worker --loglevel=info` | In-process `CELERY_TASK_ALWAYS_EAGER = True` (Redis & Windows prefork unavailable locally) |
| **Database Target** | Managed PostgreSQL 17 (`DATABASE_URL` with `?sslmode=require`) | Local PostgreSQL 17 (`127.0.0.1:5432`): `app_trimrr_dev` & `app_trimrr_test` |
| **Cache & Rate-Limit Store** | Managed Redis (`django_redis.cache.RedisCache`) | `LocMemCache` fallback + guarded `SILENCED_SYSTEM_CHECKS` when Redis unreachable |
| **Docker / Compose** | Valid `Dockerfile` + `docker-compose.yml` generated in Phase 10 for Linux CI/cloud | Not installed on Windows 11 host (`CON-03`); flagged unavailable locally |
| **Settings Module** | `trimrrsite.settings` (`DEBUG=False` default, strict security headers) | `trimrrsite.settings_local` (dev) / `trimrrsite.settings_test` (`pytest.ini`) |

---

## 2. Production Topology (Render / Railway / Containerized Linux)

```text
                       ┌─────────────────────────────┐
                       │  Edge Proxy / TLS (HTTPS)   │
                       │  Render / Railway Router    │
                       └──────────────┬──────────────┘
                                      │ HTTP (X-Forwarded-Proto: https)
                                      ▼
                       ┌─────────────────────────────┐
                       │  Web Process (Stateless)    │
                       │  gunicorn trimrrsite.wsgi   │
                       │  WhiteNoise static serving  │
                       └──┬───────────┬───────────┬──┘
                          │           │           │
            ┌─────────────┘           │           └──────────────────┐
            ▼                         ▼                              ▼
┌───────────────────────┐  ┌─────────────────────┐  ┌────────────────────────────────┐
│   PostgreSQL 17       │  │   Redis Instance    │  │   External HTTPS APIs          │
│   Primary DB          │  │   Cache + Celery    │  │   - Razorpay Orders/Webhooks   │
│   conn_max_age=600    │  │   Broker +          │  │   - Google Gemini API          │
│   conn_health_checks  │  │   django-ratelimit  │  │   - SMTP Relay (Gmail TLS)     │
└───────────────────────┘  └──────────┬──────────┘  └────────────────────────────────┘
                                      │
                                      ▼
                       ┌─────────────────────────────┐
                       │  Celery Worker Process      │
                       │  celery -A trimrrsite worker│
                       │  (log_click, welcome email) │
                       └─────────────────────────────┘
```

### Process Definitions (`Procfile`)
- **`web`**: `python manage.py migrate --noinput && gunicorn trimrrsite.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 30`
  - Serves WSGI HTTP requests and compressed static assets via `WhiteNoiseMiddleware`.
  - Runs `GET /health/` for platform readiness probes (`SELECT 1` on PostgreSQL + non-fatal cache status).
- **`worker`**: `celery -A trimrrsite worker --loglevel=info --concurrency=2`
  - Executes `core.tasks.log_click` (User-Agent parsing + `ClickEvent` insert) and `core.tasks.send_welcome_email_task`.
  - Uses Redis (`CELERY_BROKER_URL`) and shares PostgreSQL access.

---

## 3. Windows 11 Local Fallback & Remote DB Isolation

1. **Remote `.env` Protection (`CON-02`)**:
   - `projects/trimrr/.env` currently stores a remote Render `DATABASE_URL` with `DEBUG=True`.
   - `trimrrsite/settings_local.py` and `trimrrsite/settings_test.py` import base config and explicitly overwrite `DATABASES['default']` to target `127.0.0.1:5432` (`app_trimrr_dev` and `app_trimrr_test`) using `LOCAL_DB_*` variables or localhost defaults—never reading the remote Render `DATABASE_URL`.
   - `pytest.ini` pins `DJANGO_SETTINGS_MODULE = trimrrsite.settings_test`, guaranteeing `C:\Users\dashp\skyler\Scripts\python.exe -m pytest` never touches remote Render data.
2. **Redis-Absent Fallback (`CON-03`)**:
   - `trimrrsite/settings.py` probes `REDIS_URL` with a `1s` timeout (`_redis_available()`).
   - When Redis is unreachable locally:
     - `CACHES['default']` switches to `LocMemCache`.
     - `CELERY_TASK_ALWAYS_EAGER = True` and `CELERY_TASK_EAGER_PROPAGATES = True` execute tasks synchronously in-process.
     - `SILENCED_SYSTEM_CHECKS` suppresses `django_ratelimit.E003` and `django_ratelimit.W001` only when `_redis_available()` is `False` (multi-worker Redis rate limiting remains mandatory in Linux production/CI).
3. **Google Gemini Key Absence**:
   - `settings.GEMINI_API_KEY` defaults to `''`. When unset in local dev or offline CI tests, `core/ai/service.py` bypasses network calls and uses the deterministic URL/hint slug & title generator (`fallback_used=True`, `status='fallback'`), keeping `manage.py check`, link creation, and `Gate 4`/`Gate 5` offline suites functional without an external API key.

---

## 4. Production Hardening & Configuration Contract (`NFR-01`, `NFR-05`)

### Security Settings (Active When `DEBUG = False`)
- `SECRET_KEY`: Mandatory non-placeholder environment variable (`ImproperlyConfigured` raised at startup if unset or matching `'django-insecure-default-key'`).
- `DEBUG`: Defaults to `False` in `trimrrsite/settings.py` (`True` only via explicit env or `settings_local.py`).
- `ALLOWED_HOSTS`: Explicit comma-separated hostnames (never `'*'`).
- `USE_X_FORWARDED_HOST`: `False` (prevents Host header poisoning in emails/redirects); `PUBLIC_BASE_URL` (e.g., `https://trimrr.co`) is the canonical origin for password reset links and self-reference checks.
- `TRUSTED_PROXY_IPS`: Explicit CIDR allowlist used by `get_client_ip(request)` before reading `X-Forwarded-For` from the right.
- **Transport & Cookie Flags**:
  - `SESSION_COOKIE_SECURE = True`, `CSRF_COOKIE_SECURE = True`
  - `SESSION_COOKIE_HTTPONLY = True`, `SESSION_COOKIE_SAMESITE = 'Lax'`, `CSRF_COOKIE_SAMESITE = 'Lax'`
  - `SECURE_HSTS_SECONDS = 31536000`, `SECURE_HSTS_INCLUDE_SUBDOMAINS = True`, `SECURE_HSTS_PRELOAD = True`
  - `SECURE_CONTENT_TYPE_NOSNIFF = True`, `SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'`, `X_FRAME_OPTIONS = 'DENY'`

### Required Environment Variables (`.env.example` Contract)
| Variable | Purpose | Production Requirement |
|---|---|---|
| `SECRET_KEY` | Django cryptographic signing | Required (`>= 50` random chars) |
| `DEBUG` | Debug toggle | `False` |
| `ALLOWED_HOSTS` | Allowed HTTP `Host` values | Explicit domain(s) |
| `PUBLIC_BASE_URL` | Canonical origin for reset emails & self-host checks | Required (`https://...`) |
| `DATABASE_URL` | PostgreSQL 17 connection URI (`?sslmode=require`) | Required |
| `REDIS_URL` | Redis broker + cache + rate-limit store | Required in prod/CI |
| `TRUSTED_PROXY_IPS` | Comma-separated proxy CIDRs (`127.0.0.1/32,...`) | Set to platform proxy CIDR |
| `RAZORPAY_KEY_ID` / `RAZORPAY_KEY_SECRET` | Razorpay order & callback verification | Required for billing |
| `RAZORPAY_WEBHOOK_SECRET` | Raw-body HMAC webhook secret | Required for `POST /payments/webhook/` |
| `GEMINI_API_KEY` | Google Gemini API key (`google-genai >= 3.5.0`) | Env-only; optional locally (triggers fallback) |
| `GEMINI_MODEL` | Interactions model name | Default `gemini-3.5-flash-lite` |
| `AI_FETCH_METADATA` | Enables SSRF-guarded `<title>` fetch (`True`/`False`) | Default `False` in test/local offline |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | SMTP delivery (`support`: `dashpranaya786@gmail.com`) | Required for reset & contact mail |

### Dependency & Runtime Updates (`requirements.txt` & `runtime.txt`)
- **`runtime.txt`**: `python-3.13.6` (replaces `python-3.11.0`, which violates Django 6.0 `>= 3.12`).
- **`requirements.txt` Additions**: `user-agents==2.2.0`, `setuptools<82` (required by `razorpay==1.4.1`), `django-ratelimit==4.1.0`, `google-genai>=3.5.0`, `pydantic>=2.0`.
- **`requirements.txt` & `INSTALLED_APPS` Removals**: Remove unused `django-crispy-forms`, `crispy-bootstrap5`, `django-extensions`, and `CRISPY_*` settings.

---

## 5. Verification Gaps Deferred to Gate 6 / Gate 8
- Multi-worker Redis rate limiting (`django-ratelimit`) and `Gunicorn` + `Celery` Linux runtime behavior cannot execute locally on Windows 11 (`CON-03`) and must be verified in Linux CI / container build during Phase 10 (`Gate 8`).
- Render/Railway reverse-proxy `X-Forwarded-For` hop count (`TRUSTED_PROXY_IPS`) and live `RAZORPAY_WEBHOOK_SECRET` / `GEMINI_API_KEY` secrets remain environment-bound (`THREAT_MODEL.md` `NV-01`–`NV-03`).

---
*Last updated: 2026-11-30*
