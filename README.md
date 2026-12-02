# Trimrr — URL Shortener, QR Code Generator & Analytics SaaS

Trimrr is a multi-user Django and PostgreSQL URL shortener, authenticated QR PNG generator, click analytics service, Razorpay Pro subscription platform, and AI-assisted link metadata helper.

[![Python](https://img.shields.io/badge/Python-3.13.6-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Django](https://img.shields.io/badge/Django-6.0.5-092E20?style=flat-square&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![DRF](https://img.shields.io/badge/DRF-3.15.2-A30000?style=flat-square)](https://www.django-rest-framework.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?style=flat-square&logo=postgresql&logoColor=white)](https://www.postgresql.org/)

Repository: [github.com/PranayaKD/trimrr](https://github.com/PranayaKD/trimrr)

---

## 1. Tech Stack

- **Runtime & Framework**: Python `3.13.6`, Django `6.0.5`, Django REST Framework `3.15.2`
- **Authentication**: Session auth + `django-allauth` `65.11.1` (Google OAuth via POST), `djangorestframework-simplejwt` `5.4.0` (`30`-minute access / `7`-day rotating blacklisted refresh), SHA-256 hashed `X-API-Key` credentials
- **Database**: PostgreSQL `17` (`psycopg2-binary` `2.9.10`, `dj-database-url` `2.3.0`)
- **Cache, Rate Limiting & Queue**: Redis (`redis` `5.2.1`, `django-redis` `6.0.0`), `django-ratelimit` `4.1.0`, Celery `5.4.0` (with automatic `LocMemCache` + eager Celery fallback on local hosts without Redis)
- **Payments**: Razorpay Python SDK `1.4.1` (one-time Pro upgrade checkout + HMAC webhook handler)
- **AI Link Suggestions**: `google-genai` `3.6.1` (`gemini-3.5-flash-lite` via Interactions API) + `pydantic` `2.14.4` + deterministic local fallback
- **Utilities & Serving**: `qrcode` `8.0`, `Pillow` `11.1.0`, `user-agents` `2.2.0`, WhiteNoise `6.8.2`, Gunicorn `23.0.0`, `python-decouple` `3.8`
- **Frontend**: Server-rendered Django templates + Tailwind Play CDN + Alpine.js `3.14.8` + Anime.js `3.2.2` + `fetch()` JSON endpoints (zero HTMX)
- **Testing**: `pytest` `9.0.3`, `pytest-django` `4.12.0`, `pytest-cov` `7.1.0`

---

## 2. MVP Scope & Exclusions (`REQ-14`)

Included in the current MVP:
- Guest shortening (session- + IP-capped) and authenticated user link CRUD with custom aliases, optional `expires_at` (`410 Gone` after expiry), active status toggles, and search/filtering
- Monthly Free tier limit (`15` created links per UTC month; Pro tier unlimited), immutable monthly quota counters on link deletion/deactivation
- Cached short code + custom alias redirect resolution (`302`) with async Celery `ClickEvent` logging (`ip_address`, `user_agent`, `device`, `browser`, `referrer`)
- Daily click totals, device/browser splits, and top-10 referrer domains in analytics
- Authenticated PNG QR generator (`/qr/`, `/qr-image/`)
- AI-assisted slug and title generation (`POST /api/links/ai-suggest/`, `5`/day Free, `100`/day Pro) with deterministic fallback
- Razorpay Pro checkout (`Rs. 399` / `39900` paise INR) and idempotent `payment.captured` / `order.paid` webhook processing
- Revocable `X-API-Key` management on `/dashboard/settings/` and `/api/auth/keys/`
- Contact form routing safely to support (`dashpranaya786@gmail.com`) via configured SMTP backend

Explicitly excluded from MVP (`REQ-14`):
- Custom domains
- GeoIP `country` / `city` lookups (columns are unused / absent from analytics telemetry)
- Synthetic metrics (no fake conversion rates or fabricated dashboard badges)
- Separate post-signup onboarding wizard

---

## 3. Directory Structure

```text
trimrr/
├── manage.py
├── Dockerfile
├── docker-compose.yml
├── Procfile
├── pytest.ini
├── requirements.txt
├── runtime.txt
├── .env.example
├── .github/workflows/ci.yml
├── trimrrsite/
│   ├── settings.py              # Base / production settings
│   ├── settings_local.py        # Isolated local Windows dev (PG17 app_trimrr_dev)
│   ├── settings_test.py         # Isolated pytest runner (PG17 app_trimrr_test)
│   ├── celery.py
│   ├── exceptions.py            # Unified {error: {code, message, details, request_id}} handler
│   ├── middleware.py            # RequestIDMiddleware
│   └── urls.py
├── core/
│   ├── models.py                # ShortenedLink, MonthlyLinkUsage, AIUsageLog
│   ├── serializers.py
│   ├── tasks.py                 # log_click, send_password_reset_email
│   ├── urls.py
│   ├── ai/
│   │   ├── client.py            # GeminiInteractionsClient (store=False, 10s timeout)
│   │   ├── fallback.py          # Shared slug validation + deterministic generator
│   │   ├── metadata.py          # SSRF-guarded optional metadata fetcher (default off)
│   │   ├── schemas.py
│   │   └── service.py           # Two-phase select_for_update quota + LLM orchestration
│   ├── services/
│   │   ├── cache.py
│   │   ├── links.py
│   │   ├── redirect.py
│   │   └── validation.py        # SSRF checks + TRUSTED_PROXY_IPS extraction
│   └── views/
│       ├── api.py               # Link CRUD, stats, AI suggest DRF views
│       ├── health.py            # /health/, /health/live/, /health/ready/
│       ├── helpers.py
│       ├── pages.py             # HTMX-free web views & JSON stats
│       ├── qr.py                # Login-required QR generator & PNG streamer
│       └── redirect.py
├── accounts/
│   ├── adapters.py              # TrimrrAccountAdapter
│   ├── admin.py
│   ├── authentication.py        # APIKeyAuthentication
│   ├── models.py                # APIKey (SHA-256), PasswordResetToken
│   ├── serializers.py
│   ├── services.py              # Account lifecycle, token hashing, session/JWT cleanup
│   ├── signals.py               # Provisions Free Subscription on User creation
│   └── views.py                 # Auth, profile, password reset, API key endpoints
├── analytics/
│   ├── models.py                # ClickEvent
│   ├── serializers.py
│   └── services.py              # Click aggregation & 60s cached home summary
├── payments/
│   ├── models.py                # Subscription, PaymentTransaction
│   ├── services.py              # Razorpay orders, callbacks, HMAC webhooks
│   ├── urls.py
│   └── views.py
├── templates/                   # Base shell, partials, dashboard, analytics, settings, auth
├── static/
├── tests/                       # Automated pytest suite (unit, DB, AI eval, API, pages)
└── docs/                        # Architecture, ERD, API contracts, security, reviews, runbook
```

---

## 4. Key Routes & API Surface

Web & operational routes:
- `GET /`, `POST /` — Public landing page and guest link shortener
- `GET /home/stats/` — Cached public summary (`60s` TTL, `AllowAny`)
- `GET /dashboard/`, `GET /dashboard/links/`, `GET /dashboard/settings/`, `GET /analytics/<identifier>/` — Authenticated web portal (Session)
- `GET /dashboard/stats/` — Live JSON dashboard summary (Session)
- `GET /qr/`, `GET /qr-image/` — QR generator page & PNG bytes (`auth required: yes (Session)`)
- `GET /pricing/`, `GET /contact/`, `GET /privacy/`, `GET /terms/` — Public pages
- `GET /health/`, `GET /health/live/`, `GET /health/ready/` — Health probes (`200 OK` / `503`)
- `GET /<short_code>/` — Redirect resolver (`302` active, `410` expired, `404` missing)

REST & billing APIs (full schemas in [docs/api/API_CONTRACTS.md](docs/api/API_CONTRACTS.md)):
- `POST /api/auth/register/`, `POST /api/auth/login/`, `POST /api/auth/token/refresh/`, `POST /api/auth/logout/`
- `GET/PUT/PATCH/DELETE /api/auth/profile/`, `POST /api/auth/forgot-password/`, `POST /api/auth/reset-password/`
- `GET/POST /api/auth/keys/`, `DELETE /api/auth/keys/<int:key_id>/`
- `GET/POST /api/links/`, `GET/PATCH/DELETE /api/links/<str:identifier>/`, `GET /api/links/<str:identifier>/stats/`
- `POST /api/links/ai-suggest/` — AI slug and title suggestions
- `POST /payments/checkout/`, `POST /payments/callback/`, `POST /payments/webhook/`

---

## 5. Authentication Summary

1. **Session & Google OAuth 2.0**: Web routes under `/dashboard/*` and `/qr/*` authenticate with Django sessions. Social login is configured with `SOCIALACCOUNT_LOGIN_ON_GET = False` so OAuth flows initiate via CSRF-protected POST forms.
2. **JWT (`rest_framework_simplejwt`)**: Access tokens expire in **30 minutes**; refresh tokens last **7 days** with rotation and blacklisting (`ROTATE_REFRESH_TOKENS = True`, `BLACKLIST_AFTER_ROTATION = True`).
3. **API Keys (`X-API-Key`)**: Prefix-indexed `APIKey` tokens are stored exclusively as SHA-256 hashes and are restricted by `DenyAPIKeyAuthentication` from accessing profile deletion, key creation/revocation, billing, or AI endpoints.

---

## 6. Local Development & Testing (Windows `skyler` + PostgreSQL 17)

`trimrrsite.settings_local` and `trimrrsite.settings_test` isolate local PostgreSQL 17 (`127.0.0.1:5432`) from remote `.env` `DATABASE_URL` values.

```powershell
# Apply local database migrations (app_trimrr_dev)
C:\Users\dashp\skyler\Scripts\python.exe manage.py migrate --settings=trimrrsite.settings_local

# Run system checks
C:\Users\dashp\skyler\Scripts\python.exe manage.py check --settings=trimrrsite.settings_local

# Run the full pytest test suite against PostgreSQL 17 (app_trimrr_test)
C:\Users\dashp\skyler\Scripts\python.exe -m pytest -c pytest.ini tests -v --tb=short

# Start local development server
C:\Users\dashp\skyler\Scripts\python.exe manage.py runserver 127.0.0.1:8000 --settings=trimrrsite.settings_local
```

Container deployment and CI commands are documented in [docs/deployment/DEPLOYMENT_GUIDE.md](docs/deployment/DEPLOYMENT_GUIDE.md).

---

## 7. Project Documentation Index

- Architecture & Data Flow: [ARCHITECTURE.md](docs/architecture/ARCHITECTURE.md), [DATA_FLOW.md](docs/architecture/DATA_FLOW.md), [DEPLOYMENT_ARCH.md](docs/architecture/DEPLOYMENT_ARCH.md)
- Database & Migrations: [ERD.md](docs/database/ERD.md), [SCHEMA_SPEC.md](docs/database/SCHEMA_SPEC.md), [MIGRATION_STRATEGY.md](docs/database/MIGRATION_STRATEGY.md)
- API Contracts & ADRs: [API_CONTRACTS.md](docs/api/API_CONTRACTS.md), [ADR-001](docs/decisions/ADR-001-stack-and-boundaries.md), [ADR-002](docs/decisions/ADR-002-postgresql-only-and-isolation.md), [ADR-003](docs/decisions/ADR-003-htmx-removal-alpine-animejs-fetch.md), [ADR-004](docs/decisions/ADR-004-gemini-llmclient-and-fallback.md)
- Testing & AI Evaluation: [TEST_PLAN.md](docs/testing/TEST_PLAN.md), [TEST_REPORT.md](docs/testing/TEST_REPORT.md), [AI_EVAL_REPORT.md](docs/testing/AI_EVAL_REPORT.md), [VERIFICATION.md](docs/testing/VERIFICATION.md)
- Security & Independent Review: [THREAT_MODEL.md](docs/security/THREAT_MODEL.md), [SECURITY_REVIEW.md](docs/security/SECURITY_REVIEW.md), [CODE_REVIEW.md](docs/review/CODE_REVIEW.md)
- Deployment, Operations & Resume: [DEPLOYMENT_GUIDE.md](docs/deployment/DEPLOYMENT_GUIDE.md), [RUNBOOK.md](docs/deployment/RUNBOOK.md), [KNOWN_LIMITATIONS.md](docs/deployment/KNOWN_LIMITATIONS.md), [RESUME_AND_INTERVIEW.md](docs/resume/RESUME_AND_INTERVIEW.md)
