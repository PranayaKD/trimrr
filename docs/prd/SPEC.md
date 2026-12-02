# SPEC.md — Trimrr

> **Status**: `FINALIZED`
> **Planning Lock**: Updated Gate 1 APPROVED by user (`2026-11-30`, including `REQ-15` & `NFR-06`; `Gate 5` active and `PENDING`). Architecture Lock (Gate 2) and Plan Lock (Gate 3) remain active before code edits.

## Vision
Trimrr is a Django + DRF + PostgreSQL URL shortener, QR code generator, and click analytics SaaS with AI-assisted slug and title suggestions. This specification governs the 12-phase rebuild of the existing brownfield codebase into a tested backend with enforced Free tier limits, idempotent Razorpay Pro billing, accurate redirect expiration handling, real traffic analytics, HTMX-free web and REST API surfaces, and a guarded Google Gemini integration with deterministic fallback.

## Goals
1. **Enforce SaaS Plan & Guest Rules** — Cap Free tier accounts at 15 created links per UTC calendar month, cap unauthenticated guests on `/` at 2 shortened links before requiring login, require authentication for `/qr/` and `/qr-image/`, and activate 365-day Pro tier access (₹399/yr) via verified, idempotent Razorpay callbacks and webhooks.
2. **Guarantee Redirect Correctness** — Resolve `short_code` and `custom_alias` via cache-aside lookup while enforcing `is_active` and `expires_at` on both cache hits and database reads.
3. **Deliver Real Click Analytics** — Record `device`, `browser`, `referrer`, and `ip_address` asynchronously (with eager fallback) and expose daily, device, browser, referrer, and recent-click metrics without fabricated percentages or GeoIP claims.
4. **Eliminate HTMX & Broken Controls** — Remove all HTMX dependencies and `HX-Request` branches; wire Settings (including revocable `X-API-Key` generation/revocation), My Links, Analytics, Dashboard badges/mobile navigation, modal redirects, password reset, and 404 issue reporting with standard Django templates, Tailwind CSS, Alpine.js, Anime.js, and vanilla `fetch()` JSON endpoints.
5. **Provide Guarded AI Alias & Title Suggestions** — Deliver `POST /api/links/ai-suggest/` and a creation UI trigger using Google Gemini (`google-genai >= 3.5.0`) behind an `LLMClient` abstraction, Pydantic output validation, SSRF/prompt-injection guards, deterministic fallback, UTC daily quotas (5/day Free, 100/day Pro), and PostgreSQL cost/latency telemetry.
6. **Pass Full Verification** — Achieve verified Gate 4, Gate 5 (AI evaluation), Gate 6, Gate 7, and Gate 8 sign-off against local PostgreSQL 17.

## Non-Goals
- Business tier billing, team seats, or webhooks-for-tenants ("Coming Soon" only).
- Custom domain DNS/routing support.
- GeoIP database lookups (`country`/`city` claims removed from MVP copy).
- HTMX usage anywhere in templates or views.
- Stitch `onboarding` screen.
- Conversational AI chatbots, RAG/vector search, or autonomous link publishing without user action.

## Users & Roles
- **Anonymous Visitor**: Up to 2 guest link creations on `/` before login is required, short URL redirection, pricing/legal/contact access (QR generator and AI suggestions require login).
- **Authenticated Free User**: Up to 15 created links per UTC calendar month, up to 5 AI alias/title suggestions per UTC day, custom aliases, expiration dates, QR generation, dashboard/My Links management, per-link analytics, profile/revocable API key management, Pro checkout.
- **Authenticated Pro User**: Unlimited link creation during active 365-day billing window, up to 100 AI alias/title suggestions per UTC day, plus all Free user capabilities.
- **API Consumer (JWT / `X-API-Key`)**: Programmatic access to `/api/links/*` (including `/api/links/ai-suggest/`) via JWT Bearer tokens or a revocable `X-API-Key` header, scoped strictly to `request.user` ownership.
- **External Providers (Razorpay & Google Gemini)**: Signed Razorpay checkout callbacks/webhooks updating `PaymentTransaction` and `Subscription`; Google Gemini API via `google-genai` generating structured alias/title/category JSON candidates behind `LLMClient`.

## Constraints
- **Database**: PostgreSQL 17 only (isolated local `trimrr_dev` and test DB; no SQLite fallback; never connect tests/dev to remote Render DB).
- **Runtime**: `C:\Users\dashp\skyler\Scripts\python.exe` (Python 3.13.6); `google-genai >= 3.5.0` authorized for `skyler`; Redis and Docker unavailable locally on Windows 11, requiring working `LocMemCache` + `CELERY_TASK_ALWAYS_EAGER` fallback alongside production Redis/Celery configs.
- **Security & AI Guardrails**: Enforce strict URL scheme/host/SSRF safety, isolate untrusted metadata/hints from LLM system prompts, validate outputs via Pydantic schemas, filter collisions/reserved slugs, enforce object-level ownership (`owner=request.user`), CSRF protection, HMAC verification on Razorpay webhooks/callbacks, `token_blacklist` for JWT rotation, and zero hardcoded secrets or raw PII in telemetry logs.
- **Code/Docs Standard**: All documentation and comments follow `unslop` prose rules.

## Success Criteria
- [x] Updated Gate 1 requirements (including `REQ-15` and `NFR-06`) confirmed by user and `SPEC.md` returned to `FINALIZED`.
- [ ] Free tier 15 links/month quota enforced identically across web creation and `POST /api/links/`.
- [ ] Razorpay checkout, callback, and webhook routes pass idempotency and signature-verification tests.
- [ ] Redirect cache hit respects `expires_at` and invalidates cleanly on edit/deactivate/delete.
- [ ] Zero `htmx` / `hx-*` / `HX-Request` code paths remain; all dashboard, settings, my-links, analytics, mobile nav, and 404 controls operate end to end.
- [ ] `POST /api/links/ai-suggest/` passes schema validation, non-reserved/non-colliding filtering, SSRF/prompt-injection guard tests, deterministic fallback tests, daily quota checks (5/day Free vs 100/day Pro), non-PII PostgreSQL telemetry checks, and offline Gate 5 evaluation.
- [ ] Full `pytest` suite passes against local PostgreSQL 17 via `C:\Users\dashp\skyler\Scripts\python.exe -m pytest` with no N+1 regressions or security blockers.

---
*Last updated: 2026-11-30*
