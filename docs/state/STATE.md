# STATE.md — Trimrr

## Current Position
- **Active Phase**: `12 — Final Verification & Local Live Server Review`
- **Last Approved Gate**: `Gate 7` (`APPROVE`, `2026-12-01`)
- **Gate Status**: Gates `1–4` (`PASS`/`APPROVED`), Gate `5` (`PASS [OFFLINE]`), Gate `6` (`PASS`), Gate `7` (`APPROVE`), Gate `8` (`AWAITING_USER_APPROVAL` for external/production deployment)
- **Workspace Path**: `C:\Users\dashp\dj1\AI-Backend-Engineering-Lab\projects\trimrr`

## Accepted Architectural & Product Decisions
- **Active Python Environment**: `C:\Users\dashp\skyler\Scripts\python.exe` (`Python 3.13.6`, `Django 6.0.5`, `DRF 3.15.2`, `google-genai 3.6.1`).
- **Database**: Local PostgreSQL 17 (`app_trimrr_dev` & `app_trimrr_test` via `settings_local.py` / `settings_test.py`) isolates runs cleanly from `.env`. Production `DB_SSL_REQUIRE` defaults to `not DEBUG` (`True` in prod, overridable to `False` in unencrypted Compose networks).
- **Billing & Auth**: Server-side Pro checkout (`39900` paise INR), HMAC webhook verification, single-use `PasswordResetToken` + JWT blacklisting, revocable SHA-256 `X-API-Key` tokens.
- **Frontend (`ADR-003`)**: Zero HTMX; Django templates + Tailwind Play CDN + Alpine.js `3.14.8` + Anime.js `3.2.2` + `fetch()` JSON endpoints.
- **AI Feature (`REQ-15`, `ADR-004`)**: `POST /api/links/ai-suggest/` with `google-genai` `3.6.1`, `store=False`, `AI_FETCH_METADATA=False` default, two-phase quota metering, deterministic local fallback.

## Known Blockers & Environment Gaps
- No local `docker` engine or `redis-server` on the Windows 11 host (`LocMemCache` + `CELERY_TASK_ALWAYS_EAGER=True` active locally; live Compose/Redis checks deferred to Linux CI or staging under `NV-04`).
- Gemini live eval test (`test_ai_eval_live_gemini_smoke`) skipped offline (`RUN_LIVE_GEMINI_EVAL=1` and `GEMINI_API_KEY` unset locally; tracked under `NV-03`).
- Reverse proxy `TRUSTED_PROXY_IPS` and live Razorpay webhooks depend on target hosting setup (`NV-01`, `NV-02`).

## Last Session Summary
Completed Waves 5–11 (`03-01` through `05-04`), passed Gates 4/5(offline)/6/7, resolved review items (`home.html` AI payload binding and `rel="noopener noreferrer"`, `privacy.html` copy, `API_CONTRACTS.md` `/home/stats/` & `429` error alignment, `.env.example`, `README.md`), validated Compose/CI YAML & production deploy checks (`manage.py check --deploy`: `0` issues), verified `79 passed, 1 skipped` (`81%` statement coverage), and prepared local PostgreSQL 17 development server for user browser testing.

## Next Steps
1. User verifies the running local site (`http://127.0.0.1:8000/`) and CI/container readiness artifacts.
2. Obtain explicit user `Gate 8` approval before provisioning any remote host/Docker staging environment or setting production secrets (`NV-01`–`NV-04`).
