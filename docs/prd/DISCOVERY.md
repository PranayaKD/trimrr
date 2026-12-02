# Project Discovery — Trimrr

> **Phase**: 01 — Idea Discovery
> **Project Slug**: `trimrr`

## 1. Problem Statement
- **What pain does this solve?**: Trimrr exists as an unfinished brownfield Django URL shortener with working redirect and QR prototypes alongside broken SaaS billing checks, dead settings and link-management UI controls, HTMX polling fragments, N+1 query loops, zero automated tests, and unimplemented marketing claims. Users also lack fast, collision-free custom alias and title drafting when creating campaign links.
- **Current workaround**: Visitors and registered users can create links on `/` or `/api/links/`, yet Free users bypass the advertised 15 links/month cap, Settings and `my_links` controls fail silently, Razorpay callbacks lack webhook idempotency, users manually invent aliases and titles, and local development points at a remote Render PostgreSQL database without Redis or Docker.
- **Why build this now?**: Rebuild Trimrr through the 12-phase engineering lifecycle (`Gate 1`–`Gate 8`) into a tested, PostgreSQL-backed SaaS backend where core shortening, billing, analytics, UI controls, and AI alias/title suggestions work end to end.

## 2. Target Users & Consumers
| Persona / Client | Role / Permissions | Primary Goal |
|---|---|---|
| Anonymous Visitor | Unauthenticated web client | Shorten up to 2 URLs on `/` before login is required, resolve short links (`/<short_code>/`), read pricing/legal pages, and submit `/contact/` forms. |
| Free Tier User | Authenticated web/API user (`plan='free'`) | Create up to 15 short links per UTC calendar month, run up to 5 AI alias/title suggestion requests per UTC day, generate QR codes (`/qr/`), manage active links and revocable API keys, view real click analytics, and upgrade to Pro. |
| Pro Tier User | Authenticated web/API user (`plan='pro'`, active period) | Create unlimited short links, run up to 100 AI alias/title suggestion requests per UTC day, generate QR codes, manage revocable API keys, and inspect full click analytics (daily history, device, browser, referrer). |
| API Consumer | External script or app using JWT Bearer or `X-API-Key` auth | Authenticate via `/api/auth/*` or `X-API-Key` and manage/inspect owned links or request AI alias suggestions programmatically via `/api/links/*`. |
| Google Gemini API | External LLM provider via `google-genai` SDK | Generate structured slug, title, and category candidates behind an `LLMClient` interface when `GEMINI_API_KEY` is configured. |
| Razorpay Gateway | External payment webhook caller | Deliver signed payment confirmation events (`POST /payments/webhook/`) idempotently so subscriptions activate even if browser redirect fails. |
| Django Admin | Superuser operator | Inspect users, links, click events, subscriptions, payment transactions, API keys, and AI usage telemetry via `/admin/`. |

## 3. Core Backend Workflows
1. **Link Shortening & Quota Enforcement**: User or guest submits destination URL (plus optional `custom_alias`, `title`, `expires_at` for authenticated flows) -> backend validates URL safety, scheme, non-self-referencing host, alias syntax/reserved slugs, guest cap (2 links max) or Free tier 15 links/month limit -> persists `ShortenedLink` with bounded unique `short_code` -> returns short URL via page/redirect or `201 Created` JSON.
2. **Low-Latency Redirection & Async Telemetry**: Visitor requests `GET /<short_code>/` -> view checks cache (`link:<identifier>`) -> on hit or PostgreSQL miss, verifies `is_active=True` and `expires_at` has not passed -> warms cache (`86400s` TTL) -> dispatches `log_click.delay(...)` (or runs synchronously when broker is unreachable) -> returns `302` redirect (or `404`/`410`).
3. **Clickstream Analytics**: `log_click` parses `User-Agent` into `device` and `browser`, records `ip_address` and `referrer`, and saves `ClickEvent` -> owner opens `/analytics/<identifier>/` or calls `GET /api/links/<identifier>/stats/` -> backend returns aggregated totals, unique visitor count (distinct IP), daily counts, device/browser/referrer distributions, and recent clicks.
4. **Razorpay Pro Subscription Upgrade**: Authenticated user visits `/pricing/` and posts to `/payments/checkout/` -> backend creates Razorpay order (₹399/yr) and `PaymentTransaction(status='created')` -> user completes Razorpay Checkout -> backend verifies HMAC signature on `POST /payments/callback/` and/or `POST /payments/webhook/` inside an atomic transaction -> marks transaction `paid` idempotently and activates 365-day Pro `Subscription`.
5. **Account & Link Management (No HTMX)**: Authenticated user opens `/dashboard/`, `/dashboard/links/`, or `/dashboard/settings/` -> frontend uses Django templates, Tailwind CSS, Alpine.js, Anime.js, and vanilla `fetch()` JSON calls to refresh stats, search/copy/deactivate links, update profile details, manage revocable `X-API-Key` credentials, reset passwords, or delete their account.
6. **AI Smart Alias & Title Suggestions**: Authenticated user triggers AI suggestion in the link-creation UI or calls `POST /api/links/ai-suggest/` with a validated destination `url` and optional `hint` / SSRF-guarded metadata -> backend enforces daily UTC quota (5/day Free, 100/day Pro), isolates untrusted text from system instructions, calls Google Gemini via `LLMClient` (`google-genai`), validates 3–5 slug candidates (`ALIAS_PATTERN`, non-reserved, non-colliding), `title`, and `category` with Pydantic (falling back deterministically if `GEMINI_API_KEY` is missing or the call fails), and records usage telemetry in PostgreSQL.

## 4. Technical & Operational Constraints
- **Preferred Stack**: Django 5.2+ + Django REST Framework + PostgreSQL 17 only (dedicated local PostgreSQL 17 DB `trimrr_dev` and Django `test_` DB; remote Render database in `.env` stays untouched; no SQLite fallback).
- **Auth Model**: Triple API/web support — Django session + `django-allauth` (email/username + Google OAuth) for web portals, `djangorestframework-simplejwt` (`JWTAuthentication` with rotation + `token_blacklist`), and revocable hashed `APIKey` (`X-API-Key` header) for `/api/*` endpoints.
- **Async / Caching Needs**: Redis + Celery in production; host lacks local Docker and Redis, so startup fallback to `LocMemCache` and `CELERY_TASK_ALWAYS_EAGER=True` must keep local dev and `pytest` working cleanly without Redis.
- **AI Justification & SDK**: Semantic alias, title, and category extraction from arbitrary URLs and page hints cannot be handled accurately by static string rules alone when URLs use opaque IDs or marketing slugs. MVP adds `POST /api/links/ai-suggest/` via Google Gemini (`google-genai >= 3.5.0`, approved for install in `skyler`) behind an explicit `LLMClient` abstraction with Pydantic schema enforcement, SSRF/prompt-injection guards, deterministic fallback, and per-tier daily quotas (`Gate 5: PENDING`).
- **Compliance / Budget Limits**: Zero paid hosting expansion for local rebuild; Gemini calls run only when `GEMINI_API_KEY` is present, capped by daily per-user quotas and `max_output_tokens`, with offline mocks for automated tests and Gate 5 evals; no unverified GeoIP databases or custom domain DNS provisioning in MVP.

## 5. Explicit Non-Goals (Out of MVP Scope)
- **HTMX**: Remove `htmx.org`, all `hx-*` attributes, and all `HX-Request` view branches completely.
- **Business Tier Checkout**: Keep the ₹1,999/mo Business plan disabled ("Coming Soon") on `/pricing/`.
- **Custom Domain Routing**: Remove unimplemented custom domain claims from `/` and `/pricing/`; multi-tenant host header routing is deferred.
- **GeoIP Country/City Resolution**: Drop unimplemented `country`/`city` lookup claims from UI copy until a real GeoIP dataset is scoped post-MVP.
- **Hardcoded Fake Metrics**: Remove fake conversion rate (`98.2%`), hardcoded `"Pro Account"` header badge, unverified review counters (`4.8 stars from 1,200+ users`), and dummy API key strings (`tm_live_7231_928k_architecture_pulse`).
- **Stitch `onboarding` Screen**: Excluded from MVP unless explicitly requested later.
- **Out-of-Scope AI Workflows**: No conversational chatbots, no RAG/vector search, no autonomous link creation without user confirmation, and no background crawling of unvalidated URLs.

## 6. Confirmed Decisions & Gate 1 Re-Approval Status
- [x] **Quota Counting Rule (Free 15 links/month)**: Confirmed — count all links created by the user in the current UTC calendar month (prevents delete-and-recreate bypass).
- [x] **Guest Link Creation & QR Access**: Confirmed — allow up to 2 guest shortened links on `/` before requiring login/signup; require login for `/qr/` and `/qr-image/`.
- [x] **Settings "Developer Interface" Credential Type**: Confirmed — build a dedicated revocable API Key model (`X-API-Key` header + prefix/hash stored in PostgreSQL).
- [x] **Contact Email Confirmation**: Confirmed — keep `dashpranaya786@gmail.com` (revert the two unstaged `dashpranaya28@gmail.com` edits in `core/views/pages.py` and `templates/contact.html` during Phase 06).
- [x] **Stitch `onboarding` Screen**: Confirmed — keep Stitch `onboarding` out of MVP scope and use standard signup/login redirects.
- [x] **Expired Pro Subscription Link Behavior**: Confirmed — existing links keep redirecting when `current_period_end < now`, while new link creation reverts to the Free 15/month cap (and Free 5/day AI suggest cap).
- [x] **AI Integration Scope (`REQ-15`, `NFR-06`, `Gate 5`)**: Confirmed — AI Smart Alias & Title Suggestions (`POST /api/links/ai-suggest/` + creation UI trigger) via Google Gemini (`google-genai >= 3.5.0` authorized in `skyler`), `LLMClient` abstraction, Pydantic schema validation, deterministic fallback, and 5/day Free vs. 100/day Pro UTC daily limits.
- [ ] **Updated Gate 1 Re-Approval**: Awaiting user sign-off on revised `SPEC.md` and `REQUIREMENTS.md` (`Gate 1: PENDING`, `Gate 5: PENDING`).

---
*Last updated: 2026-11-30*
