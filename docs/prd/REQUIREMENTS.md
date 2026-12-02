# Requirements Traceability — Trimrr

> **Milestone**: `v1.0`
> **Gate 1 Status**: `APPROVED` (2026-11-30 — includes `REQ-15` and `NFR-06`)

## Functional Requirements
| ID | Requirement | Acceptance Criteria | Priority | Phase / Scope | Status |
|---|---|---|---|---|---|
| REQ-01 | Web Link Shortening & Guest Cap | `POST /` and `POST /create-link/` validate URL, optional `custom_alias`/`title`/`expires_at` (authenticated users), and generate unique `short_code`; unauthenticated guests may shorten up to 2 links before login/signup is required; modal submissions from dashboard/links return cleanly to dashboard/links instead of stranding user on `/`. | Must-have | MVP | Pending |
| REQ-02 | REST API Link CRUD & `X-API-Key` Auth | `GET/POST /api/links/` and `GET/PATCH/DELETE /api/links/<identifier>/` authenticate via JWT Bearer, Session, or revocable `X-API-Key` header, resolve `short_code` or `custom_alias` owned by `request.user`, accept JSON `custom_alias: null`, paginate lists, and invalidate cache on toggle/delete. | Must-have | MVP | Pending |
| REQ-03 | URL Safety & Alias Validation | Reject non-`http`/`https` schemes (`javascript:`, `data:`, `file:`), loopback/private IPs, self-referencing domain URLs on both web and API, blocked keywords/executables, reserved slugs, and invalid alias syntax (`3-50` alphanumeric/hyphen). | Must-have | MVP | Pending |
| REQ-04 | Redirect Engine & Cache Expiry | `GET /<short_code>/` resolves `short_code` or `custom_alias` from cache (`86400s` TTL) or PostgreSQL; returns `404` when missing/inactive and `410` when `expires_at < now` even if cached. | Must-have | MVP | Pending |
| REQ-05 | Click Telemetry Logging | Successful redirects trigger `log_click` (Celery `.delay` with sync fallback) capturing `ip_address`, `user_agent`, parsed `device`, parsed `browser`, `referrer`, and `timestamp`; telemetry errors never fail the `302` redirect. | Must-have | MVP | Pending |
| REQ-06 | Free Plan Monthly Quota | Authenticated Free users (`plan='free'` or expired Pro) are capped at 15 links created in the current UTC calendar month (all created links counted, even if later deactivated) across web and `POST /api/links/`; the 16th attempt returns `403` (API JSON) or error toast/redirect (web) without creating a row. | Must-have | MVP | Pending |
| REQ-07 | Pro Billing, Callback & Webhook Idempotency | `POST /payments/checkout/` creates a ₹399 INR Razorpay order; `POST /payments/callback/` and `POST /payments/webhook/` verify Razorpay HMAC signatures, ensure `Subscription` exists, atomically mark `PaymentTransaction` paid once, and activate 365-day Pro without double-extending on duplicate events. | Must-have | MVP | Pending |
| REQ-08 | Real Per-Link & Dashboard Analytics | `/analytics/<identifier>/`, `GET /api/links/<identifier>/stats/`, and JSON stats endpoints resolve by `short_code` or `custom_alias` for owner only (`404` otherwise), returning real daily counts, unique IPs, device/browser/referrer breakdowns, and recent clicks with zero fake percentages or GeoIP claims. | Must-have | MVP | Pending |
| REQ-09 | HTMX Removal & Dynamic UI Wiring | Remove `htmx.org`, `hx-*` attributes, and `HX-Request` branches; use Tailwind CSS + Alpine.js + Anime.js + vanilla `fetch()` JSON endpoints for live dashboard/analytics refresh and UI animations; render accurate Free/Pro badge, working mobile nav links, My Links search/copy/QR/delete, and sidebar Analytics entry. | Must-have | MVP | Pending |
| REQ-10 | Authenticated QR Code Generation | `/qr/` and `/qr-image/` require authenticated user login (`302` redirect to login when anonymous) and render/stream PNG QR codes after validating URL scheme/safety and length bounds (`400` on empty/unsafe input). | Must-have | MVP | Pending |
| REQ-11 | Auth, JWT Blacklist & Password Reset | Enable `rest_framework_simplejwt.token_blacklist`, resolve `allauth` `account.W001` warning, preserve session/Google OAuth + JWT login/refresh, and wire `/reset-password` web/API completion enforcing Django password validators and single-use tokens. | Must-have | MVP | Pending |
| REQ-12 | Settings Profile, Revocable API Keys & Deletion | Wire `/dashboard/settings/` and `/api/auth/profile/` to update display name and unique email, create/display-once/revoke hashed `X-API-Key` credentials (removing hardcoded `tm_live_...`), and execute confirmed account deletion with cascade cleanup and logout. | Must-have | MVP | Pending |
| REQ-13 | Public Pages & 404 Issue Link | Serve accurate `/pricing/` (Free ₹0/mo, Pro ₹399/yr, Business disabled Coming Soon, no custom-domain claims), `/privacy/`, `/terms/`, `/contact/` form delivery to `dashpranaya786@gmail.com`, and wire `404.html` "Report Issue" to `/contact/?subject=bug`. | Must-have | MVP | Pending |
| REQ-14 | Deferred Features (Business, Custom Domains, GeoIP, Onboarding) | Business tier stays disabled; custom domain routing, GeoIP lookup, and Stitch `onboarding` screen remain unimplemented and excluded from MVP APIs/UI claims. | Out of Scope | Post-MVP | Deferred |
| REQ-15 | AI Smart Alias & Title Suggestions | `POST /api/links/ai-suggest/` (plus UI trigger in link-creation flow) for authenticated users accepts validated `url` and optional `hint`/SSRF-guarded metadata treated strictly as untrusted data; calls Google Gemini (`google-genai >= 3.5.0`) via an `LLMClient` abstraction; returns 3–5 unique `ALIAS_PATTERN` slug candidates (non-reserved, non-colliding), suggested `title`, and `category` validated by Pydantic; executes deterministic slug/title fallback when `GEMINI_API_KEY` is missing or the provider fails. | Must-have | MVP | Pending |

## Non-Functional Requirements
| ID | Category | Target | Verification Method | Status |
|---|---|---|---|---|
| NFR-01 | Security | Object-level ownership enforced on all user links/stats (`404` on cross-user access); CSRF on all web POST forms; HMAC verification on Razorpay callbacks/webhooks; SSRF protection and prompt-injection isolation on AI URL/metadata inputs; no hardcoded secrets or dummy keys in templates/code. | Pytest permission & security suite + Gate 6 audit | Pending |
| NFR-02 | Performance | Zero N+1 queries on dashboard, My Links, and `GET /api/links/` list endpoints; redirect DB fallback fetches minimum fields; list endpoints use bounded pagination. | Django `assertNumQueries` pytest checks | Pending |
| NFR-03 | Reliability | PostgreSQL 17 only (no SQLite fallback); atomic transactions around Razorpay payment confirmation and subscription activation; graceful cache/broker fallback (`LocMemCache` + eager Celery) when Redis is unreachable locally; deterministic AI fallback when provider is unconfigured or fails. | Pytest PostgreSQL integration & failure-mode tests | Pending |
| NFR-04 | Input & Rate Protection | Public anonymous creation/auth-reset endpoints enforce input bounds and abuse rate limiting without blocking legitimate single-user workflows. | Pytest validation & throttling tests | Pending |
| NFR-05 | Maintainability | Zero HTMX artifacts in codebase; complete runtime dependency list in `requirements.txt` (`user-agents`, `setuptools`, `google-genai>=3.5.0`); `LLMClient` interface swappable and offline-mockable; plain `unslop`-compliant comments and docs. | Grep check + Gate 7 code review | Pending |
| NFR-06 | AI Quotas, Cost Telemetry & Evaluation | Authenticated AI suggestion daily UTC quotas enforced strictly (Free: 5 requests/UTC day; active Pro: 100 requests/UTC day; `429` on exhaustion); PostgreSQL telemetry logs `model`, `prompt_tokens`, `output_tokens`, `latency_ms`, and `fallback_used` with zero raw PII or API keys; offline golden/adversarial/fallback evaluation passes before Gate 5 sign-off. | Pytest quota/telemetry tests + `AI_EVAL_REPORT.md` (Gate 5) | Pending |

## Constraints
| ID | Constraint | Scope / Impact |
|---|---|---|
| CON-01 | Python Environment | Use `C:\Users\dashp\skyler\Scripts\python.exe` (Python 3.13.6); never create new venvs or modify `skyler` without explicit user permission (`google-genai >= 3.5.0` authorized by user). |
| CON-02 | Local Database Isolation | Use local PostgreSQL 17 (`127.0.0.1:5432`) with dedicated dev/test databases; leave remote Render `DATABASE_URL` in `.env` untouched. |
| CON-03 | Host Service Availability | Docker and Redis Server are not installed on the Windows 11 host; local dev/tests run with eager/locmem fallback while keeping Redis/Celery/Docker configs valid for CI/production. |
| CON-04 | AI Integration & Gate 5 Scope | AI features use Google Gemini via `google-genai >= 3.5.0` behind `LLMClient`; `GEMINI_API_KEY` stays env-only; Gate 5 (`AI Integration Evaluated`) is active and `PENDING`. |

## Traceability Matrix
| Requirement | Architecture Ref | Plan IDs | Test IDs | Status |
|---|---|---|---|---|
| REQ-01 | `Pending Phase 04` | `Pending Phase 05` | `Pending Phase 08` | Pending |
| REQ-02 | `Pending Phase 04` | `Pending Phase 05` | `Pending Phase 08` | Pending |
| REQ-03 | `Pending Phase 04` | `Pending Phase 05` | `Pending Phase 08` | Pending |
| REQ-04 | `Pending Phase 04` | `Pending Phase 05` | `Pending Phase 08` | Pending |
| REQ-05 | `Pending Phase 04` | `Pending Phase 05` | `Pending Phase 08` | Pending |
| REQ-06 | `Pending Phase 04` | `Pending Phase 05` | `Pending Phase 08` | Pending |
| REQ-07 | `Pending Phase 04` | `Pending Phase 05` | `Pending Phase 08` | Pending |
| REQ-08 | `Pending Phase 04` | `Pending Phase 05` | `Pending Phase 08` | Pending |
| REQ-09 | `Pending Phase 04` | `Pending Phase 05` | `Pending Phase 08` | Pending |
| REQ-10 | `Pending Phase 04` | `Pending Phase 05` | `Pending Phase 08` | Pending |
| REQ-11 | `Pending Phase 04` | `Pending Phase 05` | `Pending Phase 08` | Pending |
| REQ-12 | `Pending Phase 04` | `Pending Phase 05` | `Pending Phase 08` | Pending |
| REQ-13 | `Pending Phase 04` | `Pending Phase 05` | `Pending Phase 08` | Pending |
| REQ-14 | `Deferred Post-MVP` | `N/A` | `N/A` | Deferred |
| REQ-15 | `Pending Phase 04` | `Pending Phase 05` | `Pending Phase 07/08 (Gate 5)` | Pending |

---
*Last updated: 2026-11-30*
