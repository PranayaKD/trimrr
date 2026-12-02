# Trimrr Deployment Guide

> **Phase**: 10 — Deployment & Infrastructure Readiness (Gate 8)
> **Python Runtime**: `3.13.6` (`runtime.txt`)
> **Target Topology**: Gunicorn WSGI web service (`web`) + Celery worker (`worker`) backed by PostgreSQL 17 and Redis 7 (`docs/architecture/DEPLOYMENT_ARCH.md`)

---

## 1. Environment Configuration

Copy [`.env.example`](../../.env.example) to `.env` for local or container testing, or configure variables directly in your hosting platform's secret manager. Never commit `.env` to git (`.gitignore` excludes it).

| Variable | Required In Prod | Default / Example | Purpose |
|---|---|---|---|
| `DEBUG` | Yes (`False`) | `False` | Enables strict host/secret validation and production TLS cookies/headers |
| `SECRET_KEY` | Yes | Random >=50 chars | Startup fails with `ImproperlyConfigured` if unset or default when `DEBUG=False` |
| `ALLOWED_HOSTS` | Yes | `trimrr.example.com` | Comma-separated canonical hosts (`*` rejected when `DEBUG=False`) |
| `PUBLIC_BASE_URL` | Yes | `https://trimrr.example.com` | Canonical origin for short links and password reset links |
| `SECURE_SSL_REDIRECT` | Prod HTTPS | `True` (prod), `False` (local HTTP) | Enforces HTTPS redirects when proxy handles TLS termination |
| `TRUSTED_PROXY_IPS` | Optional | Loopback + RFC1918 CIDRs | Right-to-left proxy strip list for real client IP extraction (`X-Forwarded-For`) |
| `DATABASE_URL` | Yes | `postgres://user:pass@host:5432/db` | Primary PostgreSQL 17 connection URI (`DB_*` used as fallback) |
| `DB_SSL_REQUIRE` | Conditional | `True` when `DEBUG=False` | Set `True` for external managed Postgres; set `False` for unencrypted internal Compose Postgres |
| `REDIS_URL` | Yes (prod) | `redis://redis:6379/1` | Shared `django-redis` cache, `django-ratelimit` backend, and Celery broker/result URL |
| `RATELIMIT_ENABLE` | Optional | `True` | Controls `django-ratelimit` view protection |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | Yes (password reset/contact) | SMTP credentials | Outbound email delivery |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` | Yes (Pro upgrades) | Razorpay keys | Payment order creation, checkout verification, and webhook HMAC verification |
| `GEMINI_API_KEY`, `GEMINI_MODEL`, `AI_FETCH_METADATA` | Optional | Empty / `gemini-3.5-flash-lite` / `False` | Enables Gemini Interactions API slug suggestions (deterministic fallback runs if empty) |
| `LOG_LEVEL` | Optional | `INFO` | Controls structured stdout logger verbosity |
| `LOCAL_DB_*` | Local Windows only | `app_trimrr_dev` on `127.0.0.1:5432` | Used exclusively by `trimrrsite.settings_local` and `trimrrsite.settings_test` |

---

## 2. Docker & Docker Compose Setup

Files provided at project root:
- [`Dockerfile`](../../Dockerfile): Multi-stage `python:3.13.6-slim` build installing `requirements.txt` into `/opt/venv`, running as non-root user `trimrr`, exposing port `8000`, with HTTP `HEALTHCHECK` against `/health/live/`.
- [`docker-compose.yml`](../../docker-compose.yml): Provisions `postgres:17-alpine`, `redis:7-alpine`, `web`, and `worker` with named volumes (`trimrr_pgdata`, `trimrr_redis`).
- [`.dockerignore`](../../.dockerignore): Excludes `.git`, `.env`, caches, static artifacts, and reference stitch assets.

```bash
# Build and start PostgreSQL 17, Redis 7, web, and Celery worker
docker compose up --build -d

# Inspect service health and logs
docker compose ps
docker compose logs -f web worker

# Verify container HTTP and DB readiness endpoints
curl -f http://127.0.0.1:8000/health/live/
curl -f http://127.0.0.1:8000/health/ready/
```

Notes for Docker Compose:
- `docker-compose.yml` sets `DB_SSL_REQUIRE: False` and `SECURE_SSL_REDIRECT: False` by default because the bundled `postgres:17-alpine` service runs inside the private Docker network without TLS. Override both to `True` behind an HTTPS reverse proxy and TLS-enabled database.
- Override the default Compose `SECRET_KEY` via `.env` before deploying anywhere publicly reachable.

---

## 3. Managed PaaS Deployment (`Procfile`)

[`Procfile`](../../Procfile) defines three process entries compatible with Render, Railway, or Heroku-style platforms:

```text
release: python manage.py migrate --noinput
web: python manage.py collectstatic --noinput && gunicorn trimrrsite.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers 2 --timeout 30 --log-file -
worker: celery -A trimrrsite worker --loglevel=info --concurrency=2
```

For Render or single-command hosts where `release:` is not executed automatically:
- **Build Command**: `pip install -r requirements.txt && python manage.py collectstatic --noinput`
- **Pre-Deploy / Release Command**: `python manage.py migrate --noinput`
- **Web Start Command**: `gunicorn trimrrsite.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 30 --log-file -`
- **Worker Start Command**: `celery -A trimrrsite worker --loglevel=info --concurrency=2`

Platform checklist before public traffic (Gate 8 sign-off items):
1. Configure `TRUSTED_PROXY_IPS` so upstream reverse proxy hops append client IPs safely (`NV-01`).
2. Configure Razorpay Dashboard webhook URL (`POST https://<domain>/payments/webhook/`) for `payment.captured` and `order.paid` with matching `RAZORPAY_WEBHOOK_SECRET` (`NV-02`).
3. Configure Google OAuth callback URL (`https://<domain>/accounts/google/login/callback/`) and social credentials in Django Admin (`SocialApp`).
4. Set Google Cloud billing cap and `GEMINI_API_KEY` if enabling live LLM slug generation (`NV-03`).

---

## 4. CI Pipeline (`.github/workflows/ci.yml`)

GitHub Actions workflow [`.github/workflows/ci.yml`](../../.github/workflows/ci.yml) triggers on pushes and pull requests to `main`:
1. Spins up health-checked `postgres:17-alpine` and `redis:7-alpine` service containers.
2. Installs `requirements.txt`, `pytest`, `pytest-django`, and `pytest-cov` on Python `3.13.6`.
3. Verifies zero ungenerated migrations (`python manage.py makemigrations --check --dry-run`).
4. Runs `python manage.py check --deploy --fail-level WARNING` with production flags (`DEBUG=False`, `SECURE_SSL_REDIRECT=True`, live CI Redis).
5. Executes `migrate --noinput`, `collectstatic --noinput`, and the full `pytest` suite against PostgreSQL 17.

---

## 5. Health & Readiness Endpoints

| Endpoint | Checks | Purpose |
|---|---|---|
| `GET /health/live/` | Django WSGI response (`200 OK`) | Container liveness probe without DB dependency |
| `GET /health/` | `SELECT 1` on PostgreSQL + active cache ping | Overall health check (`503` if degraded) |
| `GET /health/ready/` | Same as `/health/` | Load-balancer readiness gate |

---

## 6. Host Verification Results (2026-12-01)

Checks executed on this Windows 11 host (`C:\Users\dashp\skyler\Scripts\python.exe`, `Python 3.13.6`):

```text
=== YAML PARSE VALIDATION ===
YAML_OK docker-compose.yml keys=['services', 'volumes']
YAML_OK .github/workflows/ci.yml keys=['name', True, 'jobs']

=== MAKEMIGRATIONS CHECK ===
rc=0 out=No changes detected

=== DEPLOY CHECK (DEBUG=False, SECURE_SSL_REDIRECT=True, DB_SSL_REQUIRE=False, REDIS_URL=redis://127.0.0.1:6379/1) ===
rc=0 out=System check identified no issues (0 silenced).
```

Environment limitation recorded honestly: `docker` and local `redis-server` are not installed on this Windows host, so `docker build` / `docker compose up` and multi-worker Redis rate limiting (`NV-04`) must be verified on Linux/Docker before public production launch (`Gate 8`).
