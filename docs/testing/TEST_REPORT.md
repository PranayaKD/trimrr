# Test Report — Trimrr

> **Phase**: 08 — Testing (`Gate 4` Evidence)
> **Executed At**: 2026-12-01 17:58 IST
> **Target Database**: Local PostgreSQL 17 `app_trimrr_test` (`trimrrsite.settings_test`)

## 1. Commands Executed

1. **Full automated pytest & coverage run** (after final test edit):
   ```powershell
   C:\Users\dashp\skyler\Scripts\python.exe -m pytest -c AI-Backend-Engineering-Lab/projects/trimrr/pytest.ini AI-Backend-Engineering-Lab/projects/trimrr/tests -v --tb=short --cov=accounts --cov=analytics --cov=core --cov=payments --cov=trimrrsite --cov-report=term-missing
   ```
2. **Django system check**:
   ```powershell
   C:\Users\dashp\skyler\Scripts\python.exe AI-Backend-Engineering-Lab/projects/trimrr/manage.py check --settings=trimrrsite.settings_local
   ```

## 2. Observed Summary

- **Pytest Exit Code**: `0`
- **Collected**: `80` test items
- **Passed**: `79`
- **Failed**: `0`
- **Skipped**: `1` (`tests/test_ai_eval.py::test_ai_eval_live_gemini_smoke` — reason: `'Live Gemini eval disabled offline'` because `RUN_LIVE_GEMINI_EVAL=1` and `GEMINI_API_KEY` are unset locally)
- **Duration**: `22.53s`
- **Measured Total Statement Coverage**: `81%` (`3027` statements, `589` missed across `accounts`, `analytics`, `core`, `payments`, `trimrrsite`)
- **Django `manage.py check` Exit Code**: `0` (`System check identified no issues (0 silenced).`)

## 3. Module Breakdown

| Test Module | Covered Focus | Outcome |
|---|---|---|
| `tests/test_ai_eval.py` | Gate 5 offline AI evaluation (`22` parameterized fixture cases + auth & daily quotas + live-guarded skip) | `24 passed, 1 skipped` |
| `tests/test_auth_and_apikeys.py` | Case-insensitive unique emails, `allauth` HTML signup/login, JWT rotation/blacklist logout, revocable `X-API-Key`, password reset (`PUBLIC_BASE_URL` + validator + token/JWT revocation), profile sync & delete cascade | `6 passed` |
| `tests/test_validation_and_redirect.py` | URL/SSRF safety matrix, self-host rejection, alias validation, redirect cache fill/hit/`404`/`410` expiry eviction, `PATCH`/`DELETE` invalidation, `log_click` clamping & `INET` `NULL` safety | `32 passed` |
| `tests/test_links_and_quotas.py` | Guest 2-link session + IP cap, Free `15/mo` quota + immutable `MonthlyLinkUsage` after delete, expired Pro reversion, Pro unlimited, `LinkPagination`, `PATCH` allowlist, cross-user `404` BOLA, safe `next` redirects | `4 passed` |
| `tests/test_payments_idempotency.py` | `GET /payments/checkout/` `405`, server-priced ₹399 order (`json_script`), callback ownership & signature protection against status downgrade, atomic callback + raw-body HMAC webhook Pro idempotency, unset secret `503` | `3 passed` |
| `tests/test_analytics_and_nplus1.py` | Owner analytics by `short_code`/`custom_alias` (`404` BOLA, top-10 referrers, recent-20 clicks), home/dashboard JSON endpoints, constant `CaptureQueriesContext` query counts across `N=3 -> N=20`, `/health*` probes, DRF & `django-ratelimit` `429` enforcement | `4 passed` |
| `tests/test_web_pages_and_qr.py` | Authenticated `/qr/` & `/qr-image/` validation/PNG bytes, `/contact/` mail routing (`dashpranaya786@gmail.com`) & header-injection rejection, `/pricing/` POST checkout form, Google OAuth CSRF POST forms, `home.html` AI slug string payload regression test, global static scan (`0` HTMX/`hx-`/`tm_live_7231`/duplicate Alpine/`REQ-14` violations) | `5 passed` (`79 total passed` verified) |

## 4. Verbatim Pytest Tail & Coverage Excerpt

```text
---------------------------------------------------------------------------------------------------------------------------------------------------------------
TOTAL                                                                                                                              3027    589    81%
================= 79 passed, 1 skipped, 35 warnings in 22.53s =================
```

Key application modules measured coverage (`term-missing`):
- `accounts/serializers.py`: `93%` (`122` stmts)
- `accounts/authentication.py`: `89%` (`37` stmts)
- `accounts/views.py`: `88%` (`150` stmts)
- `accounts/services.py`: `80%` (`234` stmts)
- `analytics/services.py`: `91%` (`102` stmts)
- `analytics/serializers.py`: `100%` (`7` stmts)
- `core/ai/schemas.py`: `100%` (`32` stmts)
- `core/ai/service.py`: `94%` (`144` stmts)
- `core/ai/fallback.py`: `94%` (`115` stmts)
- `core/services/redirect.py`: `93%` (`42` stmts)
- `core/views/api.py`: `88%` (`73` stmts)
- `core/views/qr.py`: `86%` (`49` stmts)
- `payments/models.py`: `95%` (`43` stmts)
- `payments/services.py`: `80%` (`143` stmts)

Note: `core/ai/client.py` (`38%`) and `core/ai/metadata.py` (`21%`) stay intentionally uncalled over the network during offline tests (`AI_FETCH_METADATA=False`, mock `LLMClient` boundary).

## 5. Gate 4 Verdict

- **Status**: `PASS`
- **Owner**: `qa-engineer`
- **Basis**: `79 passed, 0 failed` against local PostgreSQL 17 `app_trimrr_test` (`1` live external Gemini test explicitly skipped via `skipif` offline guard), zero `manage.py check` issues, and `81%` measured backend coverage.
