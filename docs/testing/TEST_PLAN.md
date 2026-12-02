# Test Plan — Trimrr

> **Phase**: 08 — Testing (`Gate 4`)
> **Runner**: `C:\Users\dashp\skyler\Scripts\python.exe -m pytest -c AI-Backend-Engineering-Lab/projects/trimrr/pytest.ini`
> **Database**: Isolated PostgreSQL 17 `app_trimrr_test` via `trimrrsite.settings_test`

## 1. Requirements & Non-Functional Traceability Matrix

| Test ID | Requirement | Category | Scenarios & Negative Cases Verified | Test Module |
|---|---|---|---|---|
| `TC-01` | `REQ-01` | Integration / Web | Home `/` & `/create-link/` valid creation, safe allowlisted `next` redirects (`/`, `/dashboard/`, `/dashboard/links/`), open-redirect rejection (`https://evil.com`, `//evil.com`), invalid date errors | `tests/test_links_and_quotas.py` |
| `TC-02` | `REQ-02`, `NFR-04` | API Contract + BOLA | `GET`/`POST /api/links/`, `LinkPagination` (`20`/`100`, bad `page_size` -> `400`), `PATCH` allowlist (`custom_alias: ""` -> `NULL`, `owner`/`short_code` protected), `DELETE` -> `204`, cross-owner `404` | `tests/test_links_and_quotas.py` |
| `TC-03` | `REQ-03` | Unit / Security | URL scheme allowlist, `>2048` length cap, control chars, SSRF IPs (`127.0.0.1`, `::1`, `10.x`, `169.254.169.254`, `100.64.x`, `::ffff:127.0.0.1`), self-host block, blocked keywords/extensions, alias syntax & `RESERVED_SLUGS` | `tests/test_validation_and_redirect.py` |
| `TC-04` | `REQ-04`, `NFR-05` | Integration / Cache | `LinkRedirectView` `302` cache fill & hit, `404` missing/inactive, `410 Gone` expired DB & cache hit eviction, cache invalidation on `PATCH`/`DELETE`, `log_click` telemetry clamping & `INET` NULL safety | `tests/test_validation_and_redirect.py` |
| `TC-05` | `REQ-05` | Integration / Web | Guest 2-link limit across `/` and `/create-link/` via session + hashed client IP cache across new sessions; rejects guest custom alias/title/expiry | `tests/test_links_and_quotas.py` |
| `TC-06` | `REQ-06`, `NFR-01` | DB Integrity / Quotas | Free 15/UTC-month quota (`403 quota_exceeded` on 16th), `MonthlyLinkUsage` immutability after hard API `DELETE` & web deactivate, expired Pro reverting to 15/mo, active Pro unlimited | `tests/test_links_and_quotas.py` |
| `TC-07` | `REQ-07` | Integration / Security | `/payments/checkout/` `GET` -> `405`, `POST` creates `399.00` INR order; callback ownership enforcement, bad HMAC preserves existing `'paid'` rows; concurrent callback + raw-body HMAC webhook idempotency (365-day Pro activated strictly once); unset webhook secret fails closed (`503`) | `tests/test_payments_idempotency.py` |
| `TC-08` | `REQ-08` | API / Analytics / N+1 | Owner-only `AnalyticsView` & `/api/links/<id>/stats/` via `short_code` & `custom_alias` (`404` cross-user); accurate daily UTC, device, browser, top-10 referrer, recent-20 events; `DashboardStatsView` & `HomeStatsView` JSON; constant `assertNumQueries` bounds | `tests/test_analytics_and_nplus1.py` |
| `TC-09` | `REQ-09`, `REQ-10` | Auth / Lifecycle | Case-insensitive unique email registration & login, `allauth` HTML signup/login, JWT login + refresh rotation + `token_blacklist` `/api/auth/logout/`, profile `PUT` syncing `EmailAddress`, confirmed `DELETE /api/auth/profile/` cascade cleanup & cache eviction | `tests/test_auth_and_apikeys.py` |
| `TC-10` | `REQ-11`, `REQ-12` | Security / Auth | Single-use 15m `PasswordResetToken` (`PUBLIC_BASE_URL` email, weak password preserves token, consumes token + blacklists `OutstandingToken` + clears sessions), `APIKey` create once, `X-API-Key` auth, 60s throttled `last_used_at`, revoke -> `401`, self-management block -> `403` | `tests/test_auth_and_apikeys.py` |
| `TC-11` | `REQ-13`, `NFR-03` | Web UI / QR / Contact | `/qr/` and `/qr-image/` auth redirect (`302`), URL SSRF/length validation (`400`), PNG output (`image/png`); `/contact/` delivery & header injection guard; `404.html` -> `/contact/?subject=bug`; `/pricing/` POST checkout form; Google OAuth CSRF POST forms | `tests/test_web_pages_and_qr.py` |
| `TC-12` | `REQ-14` | Exclusion Audit | Absence of custom domains, fake `conversion_rate`, `country`/`city` GeoIP fields, standalone onboarding flow, dummy `tm_live_7231`, `htmx`/`hx-*`, duplicate `alpinejs`, and `HX-Request` branches across templates & backend | `tests/test_web_pages_and_qr.py`, `tests/test_analytics_and_nplus1.py` |
| `TC-13` | `REQ-15`, `NFR-06` | AI Safety & Eval | `POST /api/links/ai-suggest/` golden validation, prompt-injection delimiter containment, SSRF `400` pre-quota abstention, provider absence/timeout/bad-JSON deterministic fallback (`200`), `5/day` Free vs `100/day` Pro quotas, non-PII `AIUsageLog` rows | `tests/test_ai_eval.py` |
| `TC-14` | `NFR-02`, `NFR-03` | Security / Throttling | Health `/health/`, `/health/live/`, `/health/ready/` probes; DRF `ScopedRateThrottle` (`auth_login`) & `django-ratelimit` `429` behavior under `@override_settings` | `tests/test_analytics_and_nplus1.py` |

## 2. Test Environment Rules

- Execute strictly against isolated local PostgreSQL 17 (`app_trimrr_test`) rather than SQLite so partial unique indexes (`Lower('email')`), `INET`, `CheckConstraint`, and `select_for_update()` locking match production behavior.
- Cache tests clear `LocMemCache` via `clear_cache_autouse` in `tests/conftest.py`.
- External paid APIs (Google Gemini network calls, Razorpay remote order HTTP API) stay mocked at transport/client boundaries in offline CI runs; signature verification and DB transactions execute real code.
