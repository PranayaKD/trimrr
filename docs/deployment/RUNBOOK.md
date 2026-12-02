# Trimrr Operations Runbook

> **Scope**: Day-2 operational recovery, incident triage, webhook verification, and credential rotation for Trimrr (`web`, `worker`, `postgres`, `redis`).

---

## 1. Service Health Triage

1. **Liveness vs Readiness**:
   - Query `GET /health/live/` to verify Gunicorn workers respond even if Postgres/Redis fail.
   - Query `GET /health/ready/` to check PostgreSQL `SELECT 1` and cache connectivity (`200 OK` vs `503 Service Unavailable`).
2. **PostgreSQL Connectivity**:
   - Managed cloud hosts (Render/RDS/Neon) require TLS (`DB_SSL_REQUIRE=True`, default when `DEBUG=False`).
   - Internal container networks without Postgres TLS require `DB_SSL_REQUIRE=False`.
   - Confirm active migrations before rolling web dynos forward:
     ```bash
     python manage.py showmigrations
     python manage.py migrate --noinput
     ```
3. **Redis & Celery Outages**:
   - Note that at Django process startup (`trimrrsite/settings.py:_redis_available`), if `REDIS_URL` is unreachable, the process falls back to `LocMemCache` + eager Celery tasks. Once Redis recovers, **restart `web` and `worker` processes** so they rebind to `django-redis` and queue tasks asynchronously again.
   - Check queued click logging tasks in Celery logs (`worker` service) if redirect analytics lag. Remember redirects always complete `302` even if Celery/broker dispatch raises an exception (`core/services/redirect.py`).

---

## 2. Database Migration Rollback & Safety

- Forward migrations run cleanly via `release: python manage.py migrate --noinput`.
- Before applying schema changes manually, verify model parity:
  ```bash
  python manage.py makemigrations --check --dry-run
  ```
- If a migration introduces a regression, pause traffic or scale `worker`/`web` safely, reverse the specific app migration to the previous known-good revision (`python manage.py migrate <app> <previous_migration>`), and redeploy the previous release image. Do not edit applied migration files once run in production.

---

## 3. Redirect Cache Mismatch / Stale Target

- Redirect lookups cache `short_code` and `custom_alias` entries in Redis (`core/services/cache.py`). Link updates/deactivations call `invalidate_link_cache()` for old and new aliases.
- If a manual SQL edit or partial failure leaves stale cache data:
  ```bash
  python manage.py shell -c "from django.core.cache import cache; cache.delete_many(['link:<code>', 'link:<alias>'])"
  ```

---

## 4. Razorpay Payment & Webhook Incidents (`NV-02`)

1. **Webhook Signature Failures (`400` / `503`)**:
   - Verify `RAZORPAY_WEBHOOK_SECRET` matches the active webhook secret configured in the Razorpay Dashboard for `POST /payments/webhook/`.
   - Confirm reverse proxy forwards `X-Razorpay-Signature` header untouched and raw request body is not altered before Django reads `request.body`.
2. **Duplicate Callback / Webhook Replay**:
   - `confirm_razorpay_payment` (`payments/services.py`) acquires `select_for_update()` on `PaymentTransaction` then `Subscription`, enforces unique `razorpay_payment_id` (`uq_payment_razorpay_payment_id`), and is idempotent on already `paid` rows.
   - If a payment succeeded at Razorpay while callback failed in the browser, verify webhook events (`payment.captured` or `order.paid`) arrived; Razorpay's retry delivery automatically upgrades the user subscription once signature checks pass.
   - Check failed or stuck orders cleanly in Django Admin (`PaymentTransaction`) without downgrading already-paid subscriptions (`fail_unpaid_transaction` ignores non-`created` rows).

---

## 5. Gemini AI Service Outage / Cost Spike (`NV-03`)

- **Behavior on Provider Outage**: If Gemini times out (`10.0s`), raises an exception, or `GEMINI_API_KEY` is blank/unset, `suggest_link_metadata` (`core/ai/service.py`) falls back cleanly to deterministic suggestions (`fallback_used=True`, `model='deterministic-fallback'`) so `/api/links/ai-suggest/` stays responsive without returning `5xx`.
- **Disable Live LLM Immediately (Emergency Kill Switch)**:
  - Unset `GEMINI_API_KEY` (set to empty string) and restart `web`; AI suggest automatically uses zero-cost deterministic generation.
- **Metadata SSRF Guard (`AI_FETCH_METADATA`)**:
  - Keep `AI_FETCH_METADATA=False` unless title/meta extraction from public target URLs is explicitly desired. Enabling it activates DNS IP checks, max 2 `allow_redirects=False` hops, and 64 KB HTML body limits (`core/ai/metadata.py`).

---

## 6. Secret & Credential Rotation

| Secret | Impact When Rotated | Procedure |
|---|---|---|
| `SECRET_KEY` | Invalidates existing signed sessions, CSRF tokens, and SimpleJWT tokens (`HS256`) | Update env var cleanly; users log in again with active passwords/OAuth |
| `RAZORPAY_KEY_SECRET` / `RAZORPAY_WEBHOOK_SECRET` | `get_razorpay_client()` reads settings at call time; rotate during low checkout traffic and update dashboard + web env together |
| `GEMINI_API_KEY` | Update env var and restart `web` (deterministic fallback covers transient downtime) |
| User `X-API-Key` | User revokes key via `/dashboard/settings/` or `DELETE /api/auth/keys/<id>/` (immediate rejection; raw secret is never stored) |
| Email SMTP Password | Update `EMAIL_HOST_PASSWORD`; restart `web` and verify password reset delivery |
