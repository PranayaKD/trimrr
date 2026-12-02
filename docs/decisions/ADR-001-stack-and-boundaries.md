# ADR-001: Stack Selection and Modular App Service Boundaries

- **Date**: 2026-11-30
- **Status**: `ACCEPTED`
- **Owner**: `system-architect`

## Context
Trimrr is a brownfield Django application (`Django 6.0.5`, `Python 3.13.6`) with four existing apps (`accounts`, `core`, `analytics`, `payments`), Django templates, `django-allauth`, `djangorestframework` (`3.15.2`), `djangorestframework_simplejwt` (`5.4.0`), `razorpay` (`1.4.1`), and Celery (`5.4.0`). Existing views embed business logic, quota checks, cache invalidation, and ORM queries directly inside HTTP handlers (`core/views/pages.py`, `core/views/api.py`, `payments/views.py`, `accounts/views.py`), causing rule drift between web forms and REST endpoints, N+1 queries, and missing idempotency. Phase 04 also introduces `APIKeyAuthentication` (`X-API-Key`), unified JSON error envelopes, and AI link suggestions (`REQ-15`).

## Options Considered
1. **Django 6.0.5 + DRF Modular Monolith with Explicit Service Layer**: Keep the four Django apps (`accounts`, `core`, `analytics`, `payments`), enforce thin transport views/serializers, and extract shared domain logic into `accounts/services.py`, `accounts/authentication.py`, `core/services/`, `core/ai/`, `analytics/services.py`, and `payments/services.py` alongside `RequestIDMiddleware` and `api_exception_handler`.
2. **FastAPI Rewrite or Split Hybrid (Django Web + FastAPI API/AI)**: Introduce FastAPI + SQLAlchemy/asyncpg for REST and AI endpoints while keeping Django for admin, `allauth`, and web templates.
   - *Rejected*: Splitting ORM ownership across two frameworks duplicates auth (`Session`, `allauth`, `SimpleJWT`, `APIKey`), forces dual schema governance over `MonthlyLinkUsage` and `Subscription` locks, adds deployment processes without latency benefit at current scale, and drops zero-setup `skyler` package alignment (`django-ratelimit`, `allauth`, `SimpleJWT` are already installed in `skyler`).
3. **Keep Fat Views and Fat Serializers**: Patch validation and quota checks inside existing view methods.
   - *Rejected*: Web views (`HomeView`, `/create-link/`, `ShortenedLinkDeleteView`) and DRF views (`LinkListCreateAPIView`, `LinkDetailAPIView`) already diverged on URL safety, self-reference checks, and cache invalidation.

## Decision
Retain **Django `6.0.5` + DRF `3.15.2`** as a modular monolith with strict view-to-service separation:
- **Transport Only in Views/Serializers**: `accounts/views.py`, `core/views/{pages,api,redirect,qr}.py`, and `payments/views.py` parse/validate request shape, attach auth context, call domain services, and map outputs to HTML or JSON.
- **Explicit Domain Service Modules**:
  - `accounts/authentication.py` (`APIKeyAuthentication` via `HTTP_X_API_KEY`) and `accounts/services.py` (CI email normalization, `allauth` sync, `APIKey` lifecycle, atomic `PasswordResetToken`, JWT logout blacklisting).
  - `core/services/{validation,cache,links,redirect}.py` (shared URL/SSRF/alias rules, dual-key cache invalidation, atomic `Subscription` -> `MonthlyLinkUsage` link creation, guest dual cap, expiry-safe redirect).
  - `core/ai/{client,schemas,metadata,fallback,service}.py` (`LLMClient` abstraction and two-phase `AIUsageLog` orchestration).
  - `analytics/services.py` (consolidated KPI aggregates and sargable click breakdowns).
  - `payments/services.py` (call-time Razorpay client, raw-body webhook HMAC verification, atomic `select_for_update()` payment confirmation).
- **Cross-Cutting Transport Contract**: Add `RequestIDMiddleware` (`X-Request-ID`) and `api_exception_handler` returning `{error: {code, message, details, request_id}}` across DRF JSON routes.
- **Compatibility Guard**: `TECHNICAL_RESEARCH.md` flagged that official Django 6.0 support landed in DRF `3.17+`, `drf-spectacular 0.30.0`, and `allauth 65.13.1`. Keep current `skyler` versions (`DRF 3.15.2`, `allauth 65.11.1`) unless Phase 08 runtime tests uncover a breaking bug requiring explicit upgrade approval.

## Consequences
- **Positive**: Web and API routes execute identical URL safety, Free quota, and cache invalidation logic; unit and integration tests can exercise service functions directly; single WSGI process deployment stays simple.
- **Trade-offs / Risks**: Synchronous WSGI views hold one worker thread during the 10-second Gemini or Razorpay HTTP call (bounded by explicit timeouts and two-phase DB transactions with zero locks held during external I/O).
- **Reversibility**: Low cost to extract `core/ai/` or `analytics/` behind an internal interface later because views never query models directly for multi-step mutations.

---
*Last updated: 2026-11-30*
