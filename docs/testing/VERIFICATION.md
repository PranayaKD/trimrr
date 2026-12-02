# Empirical Verification Record — Trimrr (`Gate 4`)

> **Date**: 2026-12-01
> **Settings**: `trimrrsite.settings_test` (pytest against PostgreSQL 17 `app_trimrr_test`), `trimrrsite.settings_local` (`manage.py check` against PostgreSQL 17 `app_trimrr_dev`)

## 1. Executed Checks Ledger

| Check | Command | Exit Code | Observed Result |
|---|---|---|---|
| Full pytest & coverage | `C:\Users\dashp\skyler\Scripts\python.exe -m pytest -c AI-Backend-Engineering-Lab/projects/trimrr/pytest.ini AI-Backend-Engineering-Lab/projects/trimrr/tests -v --tb=short --cov=accounts --cov=analytics --cov=core --cov=payments --cov=trimrrsite --cov-report=term-missing` | `0` | `79 passed, 1 skipped, 35 warnings in 22.53s`; `81%` total statement coverage (`3027 stmts, 589 miss`) |
| Django system check | `C:\Users\dashp\skyler\Scripts\python.exe AI-Backend-Engineering-Lab/projects/trimrr/manage.py check --settings=trimrrsite.settings_local` | `0` | `System check identified no issues (0 silenced).` |
| Template compilation | `django.template.loader.get_template(...)` across all `templates/**/*.html` | `0` | `WAVE_5_ALL_TEMPLATES_OK 25` (`GLOBAL_TEMPLATE_HITS []`) |
| Git `.env` hygiene | `git -C AI-Backend-Engineering-Lab/projects/trimrr ls-files .env` | `0` | Empty output (`.env` is untracked and excluded) |

## 2. Requirements & NFR Empirical Sign-Off

| ID | Requirement / Target | Verification Evidence | Status |
|---|---|---|---|
| `REQ-01` | Web link creation, guest cap & modal `next` routing | `test_links_and_quotas.py` | Verified Pass |
| `REQ-02` | REST API CRUD, `X-API-Key` auth, pagination, cache eviction | `test_auth_and_apikeys.py`, `test_links_and_quotas.py`, `test_validation_and_redirect.py` | Verified Pass |
| `REQ-03` | URL SSRF/scheme/self-host safety & alias validation | `test_validation_and_redirect.py` (`22` parametrized URL + `11` alias cases + self-host) | Verified Pass |
| `REQ-04` | Redirect cache hit, `404`, and `410` expired cache eviction | `test_validation_and_redirect.py` | Verified Pass |
| `REQ-05` | Async/eager `log_click` parsing & clamping (`INET` `NULL` safety) | `test_validation_and_redirect.py` | Verified Pass |
| `REQ-06` | Free `15/mo` quota & immutable usage count on delete | `test_links_and_quotas.py` | Verified Pass |
| `REQ-07` | Razorpay checkout, callback & webhook HMAC + atomic idempotency | `test_payments_idempotency.py` | Verified Pass |
| `REQ-08` | Real per-link & dashboard JSON analytics without fake metrics/GeoIP | `test_analytics_and_nplus1.py` | Verified Pass |
| `REQ-09` | HTMX removal, single Alpine `3.14.8` + Anime.js `3.2.2`, wired UI | `test_web_pages_and_qr.py`, template compilation check | Verified Pass |
| `REQ-10` | Authenticated QR code generation & URL validation | `test_web_pages_and_qr.py` | Verified Pass |
| `REQ-11` | `token_blacklist`, `allauth` cleanly checked, `/reset-password/` flow | `test_auth_and_apikeys.py`, `manage.py check` | Verified Pass |
| `REQ-12` | Settings profile sync, revocable `X-API-Key`, confirmed delete | `test_auth_and_apikeys.py` | Verified Pass |
| `REQ-13` | Public `/pricing/` POST checkout, `/contact/` routing, `404` report link | `test_web_pages_and_qr.py` | Verified Pass |
| `REQ-14` | Excluded post-MVP features absent across templates/routes/JSON | `test_web_pages_and_qr.py`, `test_analytics_and_nplus1.py` | Verified Excluded |
| `REQ-15` | `POST /api/links/ai-suggest/` (`LLMClient`, guards, fallback) | `test_ai_eval.py` (`24` offline pass; live skip documented in `AI_EVAL_REPORT.md`) | Verified Pass (Offline) |
| `NFR-01` | Security boundaries (BOLA `404`, CSRF, HMAC, SSRF, `.env` hygiene) | `test_auth_and_apikeys.py`, `test_links_and_quotas.py`, `test_payments_idempotency.py`, `test_ai_eval.py` | Verified Pass |
| `NFR-02` | Constant query count across `N=3 -> N=20` links | `test_analytics_and_nplus1.py::test_nplus1_constant_query_counts_on_links_dashboard_and_stats` | Verified Pass |
| `NFR-03` | PostgreSQL 17 constraints, atomic billing locks, local fallbacks | Entire `pytest` suite against `app_trimrr_test` | Verified Pass |
| `NFR-04` | Bounded inputs and rate-limit enforcement | `test_analytics_and_nplus1.py::test_health_probes_and_rate_limits` | Verified Pass |
| `NFR-05` | Maintainability, zero HTMX/placeholders | `test_web_pages_and_qr.py::test_static_scan_zero_htmx_placeholders_or_req14_violations` | Verified Pass |
| `NFR-06` | AI daily UTC quotas, non-PII `AIUsageLog`, offline eval | `test_ai_eval.py`, `AI_EVAL_REPORT.md` | Verified Pass (Offline) |

## 3. Gate 4 Sign-Off

- **Decision**: `PASS` — Ready for Phase 09 Security Audit (`Gate 6`) and Independent Code Review (`Gate 7`).
