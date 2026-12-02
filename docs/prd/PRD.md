# Product Requirements Document (PRD) — Trimrr

> **Phase**: 02 — Requirements Engineering
> **Status**: `APPROVED` (Gate 1 approved 2026-11-30 including AI scope `REQ-15` & `NFR-06`)

## 1. Overview
Trimrr is a multi-user URL shortener, QR code generator, and click analytics SaaS built on Django 5.2+, Django REST Framework, and PostgreSQL 17. This rebuild converts the existing brownfield prototype into a verified production-ready backend: enforcing Free tier monthly quotas (15 links/month), supporting idempotent ₹399/yr Pro upgrades via Razorpay checkout and webhooks, recording real click telemetry (device, browser, referrer, daily counts), replacing HTMX polling with Alpine.js, Anime.js, and vanilla `fetch()` JSON endpoints, wiring every dead UI control, and adding AI-assisted alias, title, and category suggestions (`POST /api/links/ai-suggest/`) backed by Google Gemini (`google-genai`) with deterministic fallback and daily tier quotas.

## 2. Goals & Success Metrics
1. **Enforce Plan Boundaries**: 100% of Free user link-creation requests beyond 15 links created in the current UTC calendar month fail cleanly with an explicit quota error across both web forms and `POST /api/links/`, while active Pro users face no monthly cap. Guest visitors are capped at 2 links on `/` before login is required, and QR generation (`/qr/`, `/qr-image/`) requires authentication.
2. **Idempotent Billing State**: Repeated Razorpay callbacks or webhook deliveries for the same `razorpay_order_id` or `razorpay_payment_id` never extend `current_period_end` twice or duplicate paid `PaymentTransaction` transitions.
3. **Accurate Redirects & Cache Safety**: `GET /<short_code>/` enforces `is_active` and `expires_at` on both cache hits and database lookups, returning `404` for missing/inactive links and `410` for expired links.
4. **Complete HTMX Removal**: Zero references to `htmx.org`, `hx-*` template attributes, or `HX-Request` branches remain in templates or views; dashboard and analytics live refreshes operate via vanilla `fetch()` JSON endpoints with Alpine.js state and Anime.js transitions.
5. **Reliable AI Suggestions & Cost Controls (Gate 5)**: `POST /api/links/ai-suggest/` returns 3–5 non-reserved, non-colliding `ALIAS_PATTERN` slug candidates, a suggested `title`, and `category` via Pydantic-validated Gemini output (`google-genai`) behind `LLMClient`, falls back deterministically when `GEMINI_API_KEY` is absent or the provider fails, enforces UTC daily quotas (5/day Free, 100/day Pro), and logs non-PII token/latency telemetry in PostgreSQL.
6. **Verified Backend, AI & Security Gates**: Automated `pytest` suite and offline AI evaluations run against local PostgreSQL 17 (`skyler` environment) covering models, quotas, API keys, payments, redirects, permissions, AI schemas/fallbacks/prompt-injection guards, API contracts, and N+1 query bounds before Gate 4–8 approval.

## 3. User Stories & Acceptance Criteria

### Story 1: Shorten a URL (Web & API) with Validation
**As a** visitor or registered user, **I want** to shorten a valid destination URL with an optional custom alias and expiration date, **so that** I receive a working short link without open-redirect or loop vulnerabilities.
- **Given** a destination URL submitted to `POST /`, `POST /create-link/`, or `POST /api/links/`
- **When** the URL has an invalid scheme (e.g., `javascript:`, `data:`, `file:`), targets localhost/private IP or the app's own host, contains a blocked keyword/executable extension, or uses a reserved/invalid alias
- **Then** the request is rejected with `400 Bad Request` (API) or a form error message (web) and no `ShortenedLink` row is created.
- **Given** valid inputs (including JSON `{"custom_alias": null}` on the API) within plan limits
- **When** submitted to `POST /api/links/` by an authenticated user
- **Then** the backend returns `201 Created` with `short_code`, `short_url`, `is_active=True`, and `total_clicks=0`.

### Story 2: Free Plan Quota & Pro Upgrade Flow
**As a** Free tier user, **I want** my monthly 15-link quota enforced and a reliable ₹399/yr Pro upgrade via Razorpay, **so that** plan limits are fair and paid upgrades activate predictably.
- **Given** an authenticated user with `plan='free'` (or an expired Pro subscription) who has reached 15 links in the current month
- **When** the user submits `POST /create-link/` or `POST /api/links/`
- **Then** link creation is blocked with an upgrade prompt (`403 Forbidden` / quota error on API; error flash message and redirect on web).
- **Given** an authenticated user initiating `POST /payments/checkout/`
- **When** Razorpay returns a valid signature on `POST /payments/callback/` or a signed `payment.captured` / `order.paid` payload on `POST /payments/webhook/`
- **Then** `PaymentTransaction.status` updates to `'paid'` atomically, `Subscription.activate_pro()` sets `plan='pro'` for 365 days, and any duplicate delivery of the same event is a safe no-op (`200 OK` without extending `current_period_end` again).

### Story 3: Redirect Resolution & Click Telemetry
**As a** link visitor, **I want** fast redirects to active destinations, **so that** valid links forward cleanly and expired or deactivated links stop resolving immediately.
- **Given** an active, unexpired `ShortenedLink` cached under `link:<identifier>`
- **When** the owner deactivates or deletes the link, or `expires_at` passes
- **Then** cache entries for `short_code` and `custom_alias` are invalidated or checked on read so `GET /<identifier>/` returns `404` (inactive/deleted) or `410` (expired) instead of redirecting.
- **Given** an active link with a valid redirect
- **When** `GET /<identifier>/` succeeds
- **Then** `log_click` records `ip_address`, `user_agent`, parsed `device`, parsed `browser`, `referrer`, and `timestamp` without failing the `302` redirect if Celery or the `user-agents` parser errors.

### Story 4: Real Analytics & Link Management (No HTMX)
**As an** authenticated user, **I want** working dashboard stats, link search, copy/delete controls, and full per-link analytics, **so that** I can inspect real traffic without fake metrics or broken UI buttons.
- **Given** an authenticated user viewing `/dashboard/`, `/dashboard/links/`, or `/analytics/<identifier>/`
- **When** the user filters links by URL/code/alias, copies a short link, deletes/deactivates a link, or loads analytics by either `short_code` or `custom_alias`
- **Then** all actions execute against real backend data via standard forms or vanilla `fetch()` JSON endpoints, displaying real plan tier (`Free (X/15)` or `Pro`), daily click counts, device breakdown, browser breakdown, top referrers, and recent clicks.
- **Given** an authenticated user requesting another user's link stats (`/analytics/<other_code>/` or `/api/links/<other_code>/stats/`)
- **Then** the server returns `404 Not Found` (ownership enforced).

### Story 5: Account Settings, Revocable API Keys, Password Reset & QR
**As an** authenticated user, **I want** working profile updates, revocable API keys, password reset links, QR generation, and account deletion, **so that** every settings control, developer integration, and recovery workflow functions end to end.
- **Given** an authenticated user on `/dashboard/settings/`
- **When** the user updates display name or unique email, creates/revokes an `X-API-Key` credential (plaintext displayed once on creation, stored as prefix + hash), or confirms account deletion
- **Then** changes persist in PostgreSQL, real revocable API keys authenticate `/api/links/*` via `X-API-Key`, and confirmed deletion removes the user and cascades owned assets safely.
- **Given** an unauthenticated visitor requesting `/qr/` or `/qr-image/`
- **Then** access is blocked and redirected to login (`302` on web, `401`/`403` if API), while authenticated users receive validated QR PNGs.
- **Given** a user requesting `POST /api/auth/forgot-password/`
- **When** the user follows the generated reset URL and submits a valid new password
- **Then** Django password validators run, the password updates, the reset token is invalidated, and the user can log in with the new password.

### Story 6: AI Smart Alias & Title Suggestions
**As an** authenticated user creating a short link, **I want** AI-suggested custom aliases, a clean link title, and a category derived from my destination URL and optional context, **so that** I can pick memorable, collision-free slugs quickly.
- **Given** an authenticated user triggering AI suggestion in the link-creation form or calling `POST /api/links/ai-suggest/` with a validated `url` and optional `hint` / SSRF-guarded metadata
- **When** the user has remaining UTC daily AI quota (5/day for Free, 100/day for active Pro) and the URL passes `REQ-03` safety checks
- **Then** the backend isolates untrusted metadata/hints from system instructions, calls Gemini via `LLMClient` (`google-genai`), validates the Pydantic response schema, filters out reserved slugs (`RESERVED_SLUGS`) and existing DB collisions (`short_code` / `custom_alias`), returns 3–5 valid `ALIAS_PATTERN` slug candidates plus `title`, `category`, and `fallback_used`, and records `model`, `prompt_tokens`, `output_tokens`, `latency_ms`, and `fallback_used` in PostgreSQL without raw PII or API keys.
- **Given** `GEMINI_API_KEY` is missing, the Gemini call times out/errors, or schema validation fails
- **When** `POST /api/links/ai-suggest/` executes
- **Then** the backend returns 3–5 deterministic slug candidates plus deterministic `title` and `category` with `fallback_used=True` and logs the fallback event cleanly.
- **Given** an unauthenticated caller or an authenticated user who exceeded their daily AI quota (5/day Free or 100/day Pro)
- **When** calling `POST /api/links/ai-suggest/`
- **Then** unauthenticated callers receive `401 Unauthorized` and quota-exceeded users receive `429 Too Many Requests` without calling the LLM provider.

## 4. MVP Scope vs. Out of Scope
### In Scope (MVP)
- PostgreSQL 17 database backend (local `trimrr_dev` + isolated `pytest` test DB; zero SQLite fallback).
- URL shortening, safety validation (scheme + host/IP + keyword/extension + reserved slug checks), alias support, and optional expiration (`expires_at`).
- Free tier 15 links per UTC calendar month quota (all created links counted) and 2-link guest limit on `/` before requiring login.
- Pro tier ₹399/yr Razorpay checkout, HMAC callback verification, signed webhook endpoint, and atomic idempotent activation.
- Redirect engine with cache-hit expiration enforcement and async/eager click logging (`device`, `browser`, `referrer`, `ip_address`).
- Real analytics endpoints and templates (daily clicks, unique visitors, device/browser/referrer breakdown, recent click log).
- Full HTMX removal; Tailwind CSS + Alpine.js + Anime.js + vanilla `fetch()` JSON endpoints for dynamic dashboard/analytics updates and motion transitions.
- Wired UI flows: Settings (profile, revocable `X-API-Key` credentials, delete account), My Links (search, copy, QR shortcut, delete), Dashboard (accurate plan badge, working mobile nav, modal redirect fix), 404 report link (`/contact/?subject=bug`), and `/reset-password` completion flow.
- Authenticated QR code generator (`/qr/` and `/qr-image/`) with URL safety and payload-length validation.
- Dedicated revocable API key model (`prefix` + SHA-256 hash, `X-API-Key` authentication) alongside JWT auth (`token_blacklist`) and Google OAuth (`django-allauth` warning resolved).
- AI Smart Alias & Title Suggestions (`POST /api/links/ai-suggest/` + creation UI trigger) via Google Gemini (`google-genai >= 3.5.0`) behind an `LLMClient` abstraction, Pydantic output validation, SSRF/prompt-injection protection on optional metadata, deterministic fallback, daily UTC quotas (5/day Free, 100/day Pro), and non-PII PostgreSQL usage telemetry (`Gate 5`).

### Out of Scope (Deferred)
- Business tier (`₹1,999/mo`) billing, team seats, and SLA workflows ("Coming Soon").
- Custom domain routing (`Host` header resolution and TLS/DNS verification).
- GeoIP `country`/`city` lookup and database integration.
- Stitch `onboarding` screen.
- Conversational AI chatbots, vector/RAG pipelines, or autonomous link creation without user confirmation.

## 5. Constraints & Assumptions
- **Environment**: `C:\Users\dashp\skyler\Scripts\python.exe` (Python 3.13.6); never create another virtual environment or modify `skyler` without explicit permission. User authorized installing `google-genai >= 3.5.0` in `skyler` for Phase 06/07.
- **Local Services**: PostgreSQL 17 runs on `127.0.0.1:5432`; Redis and Docker are not installed on this Windows 11 host, so `LocMemCache` + `CELERY_TASK_ALWAYS_EAGER=True` fallback must work automatically when Redis is unreachable while preserving Redis/Celery support for Docker/production.
- **Secrets & Remote Isolation**: Never touch the remote Render PostgreSQL database configured in `.env` during development or automated tests. `GEMINI_API_KEY` is supplied via environment variables only and never hardcoded or logged.
- **Dependencies**: `requirements.txt` must include `user-agents`, `setuptools`, and `google-genai>=3.5.0` (verified in Phase 03/04).

---
*Last updated: 2026-11-30*
