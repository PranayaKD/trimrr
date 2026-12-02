# Resume Bullets & Technical Interview Guide — Trimrr

> **Phase**: 12 — Resume & Interview Preparation
> **Constraint**: Every metric and engineering claim below comes strictly from verified code and local PostgreSQL 17 execution outputs (`docs/testing/TEST_REPORT.md`, `docs/testing/AI_EVAL_REPORT.md`). No speculative latency numbers or unverified production SLAs are included.

---

## 1. Resume Bullet Options (Backend / Full-Stack Engineering)

**Short Project Summary (2 lines)**:
Re-engineered Trimrr, a multi-user Django `6.0.5` / DRF `3.15.2` / PostgreSQL `17` URL shortener, QR PNG generator, click analytics service, Razorpay Pro SaaS, and AI slug assistant. Automated verification covers `79` passing pytest tests (`1` live Gemini smoke test skipped offline), `81%` statement coverage, and `24` AI safety/fallback evaluations.

**Resume Bullet Points**:
- Designed a two-tier PostgreSQL `17` backend with acyclic row locking (`select_for_update()`), partial unique indexes, and immutable UTC monthly counters (`MonthlyLinkUsage`) enforcing concurrent Free-tier link caps (`15`/month) across deletes and deactivations without race conditions.
- Separated AI slug generation (`/api/links/ai-suggest/` via `google-genai` `3.6.1` Interactions API, `store=False`) into locked quota reservation, unlocked LLM/SSRF-guarded metadata execution (`10s` timeout), deterministic fallback, and non-PII `AIUsageLog` tracking (`24` offline eval cases passing).
- Hardened Razorpay Pro billing and webhooks (`HMAC-SHA256` signature verification, `ALLOWED_WEBHOOK_EVENTS` allowlist, idempotent `PaymentTransaction` transitions, and DB uniqueness on `razorpay_payment_id`) alongside SHA-256 hashed `X-API-Key` credentials isolated from account/billing mutations.
- Prevented IP spoofing and SSRF across redirect and QR pipelines via right-to-left `TRUSTED_PROXY_IPS` CIDR extraction (`get_client_ip`), private/loopback IP blocking (`validate_url_safety`), dual-key cache invalidation, and `410 Gone` expiry enforcement.
- Replaced fragmented HTMX fragments with vanilla `fetch()` JSON endpoints, unified `{error: {code, message, details, request_id}}` envelopes (`RequestIDMiddleware`), Alpine.js `3.14.8`, and Anime.js `3.2.2`, packaged with Docker Compose (`postgres:17`, `redis:7`, `web`, `worker`) and GitHub Actions CI.

---

## 2. Senior Backend Interview Q&A

### Q1. Why split AI quota metering (`core/ai/service.py`) into two short transactions instead of holding one DB transaction across the Gemini call?
**Verified Answer**: Holding `Subscription.objects.select_for_update()` open across a `10.0s` external HTTPS call pins a PostgreSQL row lock and connection pool slot while waiting on an upstream network boundary, risking connection starvation and lock contention under concurrency. By reserving/checking daily quota (`AIUsageLog` count against `5` Free / `100` Pro UTC daily limits) inside `Tx 1`, closing the lock before `GeminiInteractionsClient.generate()` or `generate_deterministic_suggestions()`, and finalizing status in `Tx 2`, concurrent requests stay linearized on quota checks while DB locks last milliseconds.

### Q2. How do you prevent clients from spoofing their IP address to bypass guest limits or pollute `ClickEvent` analytics?
**Verified Answer**: Naive `X-Forwarded-For.split(',')[0]` reads the client-supplied leftmost header value, which any attacker can forge. `get_client_ip()` (`core/services/validation.py`) parses `REMOTE_ADDR` first with Python's `ipaddress` module, checks membership against `TRUSTED_PROXY_IPS` CIDRs, walks `X-Forwarded-For` from **right to left** skipping trusted proxy hops, and selects the first valid non-proxy client IP—falling back to `REMOTE_ADDR` if the chain is untrusted or malformed.

### Q3. How does `payments/services.py` prevent double-upgrades, forged webhooks, or callback vs webhook race conditions?
**Verified Answer**:
1. Order amounts are computed strictly server-side (`39900` paise `INR`) in `create_pro_checkout_order`, never trusted from client parameters.
2. Both `confirm_razorpay_payment` and webhook handling lock `PaymentTransaction` then `Subscription` (`select_for_update()`) in consistent acyclic order, return cleanly if `tx.status == 'paid'`, and enforce uniqueness at the schema level (`uq_payment_razorpay_payment_id` on `payments.models.PaymentTransaction`).
3. Webhooks read raw request bytes (`request.body`), reject missing/unconfigured secrets (`503`) and failed HMAC verification (`400`), restrict events to `payment.captured` and `order.paid`, and keep failed/cancelled transitions (`fail_unpaid_transaction`) guarded behind `tx.status == 'created'` so late failures never downgrade a paid user.

### Q4. Why use dual-key redirect caching and fail-open click telemetry?
**Verified Answer**: Every shortened link can resolve via its generated `short_code` or optional `custom_alias`. Both keys store `{original_url, custom_alias, expires_at}` in cache (`core/services/cache.py`); on link edits, alias swaps, expiration, or deactivation, `invalidate_link_cache(link, previous_alias)` evicts every active and previous key atomically so aliases never point to stale destinations. Expiry is also checked on cache hits (`410 Gone` + eviction). Telemetry runs outside redirect critical paths via `log_click.delay(...)` wrapped defensively so broker outages never turn `302` redirects into `500` errors.

### Q5. How is `X-API-Key` credential storage secured against database read leaks and horizontal privilege escalation?
**Verified Answer**: `APIKeyService.create_api_key` shows the full raw token (`tm_live_...`) exactly once at creation time, storing only a visible `prefix` (`12` chars) and `hash_token(raw_key)` (`SHA-256` hex digest in `accounts/models.py`). Authentication looks up active keys by prefix and compares hashes (`accounts/authentication.py`). Sensitive account/security endpoints (`ProfileView`, `APIKeyListCreateView`, `APIKeyRevokeView`, payment routes, and AI suggest) attach `DenyAPIKeyAuthentication`, restricting API keys strictly to link/stats automation (`/api/links/*`).

### Q6. What engineering trade-offs did you make around local Redis/Docker availability vs production readiness?
**Verified Answer**: The Windows 11 development host lacks local `redis-server` and Docker Desktop, while an older `.env` pointed at a remote Render PostgreSQL database. First, `settings_local.py` and `settings_test.py` isolate all local dev and pytest runs onto local PostgreSQL 17 (`app_trimrr_dev` / `app_trimrr_test`). Second, `settings.py:_redis_available()` probes Redis with a 1s connect timeout and drops cleanly to `LocMemCache` + `CELERY_TASK_ALWAYS_EAGER=True` locally, while `.github/workflows/ci.yml` and `docker-compose.yml` spin up `postgres:17-alpine` + `redis:7-alpine` containers to test real multi-process broker/cache configuration before release.
