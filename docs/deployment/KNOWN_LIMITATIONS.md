# Known Limitations & Deferred Backlog — Trimrr

> **Scope**: Honest accounting of local environment boundaries, deferred Gate 8 staging validations, intentional MVP exclusions, and non-blocking review follow-ups as of 2026-12-01.

---

## 1. Local Environment & Offline Testing Boundaries

1. **No Local Docker Engine or Redis Server on Windows 11 Host**:
   - `docker` and `redis-server` are absent on the development machine.
   - `trimrrsite/settings.py:_redis_available()` falls back cleanly to `LocMemCache` and `CELERY_TASK_ALWAYS_EAGER = True` in local runs (`trimrrsite.settings_local` / `settings_test`).
   - **Carry-over (`NV-04`)**: Multi-worker `django-redis` redirect caching, cache invalidation, `django-ratelimit` enforcement (`RATELIMIT_ENABLE=True`), Docker container image builds (`Dockerfile`), and Compose orchestration (`docker-compose.yml`) are validated syntactically (`YAML_OK`) and in `.github/workflows/ci.yml`, but must be verified by running `docker compose up --build` or CI on Linux before production cutover.

2. **Live Gemini API Evaluation Executed Offline Only (`Gate 5`)**:
   - `tests/test_ai_eval.py::test_ai_eval_live_gemini_smoke` skipped offline (`RUN_LIVE_GEMINI_EVAL=1` and `GEMINI_API_KEY` unset).
   - All `24` deterministic/mocked AI evaluation assertions passed (`tests/fixtures/ai_eval_cases.json`), while live Gemini Interactions API latency and token billing behavior await staging secret configuration (`NV-03`).

3. **External Reverse Proxy & Payment Dashboard Dependencies (`NV-01`, `NV-02`)**:
   - Production TLS termination, reverse proxy header chains (`TRUSTED_PROXY_IPS`), and live Razorpay Dashboard webhook subscriptions (`POST /payments/webhook/`) depend on external infrastructure configured at deployment time.

---

## 2. Intentional MVP Exclusions (`REQ-14`)

- **No Custom Domains**: Short links resolve solely against `PUBLIC_BASE_URL`.
- **No GeoIP Analytics**: `ClickEvent` records timestamp, client IP, user-agent/device/browser, and referrer domain only; `country`/`city` resolution is omitted.
- **No Post-Signup Onboarding Wizard**: New users land directly on the dashboard after login or signup.
- **UI Asset CDNs**: `templates/base.html` loads Tailwind Play CDN, Alpine.js `3.14.8`, Anime.js `3.2.2`, and Google Fonts dynamically rather than via a prebuilt Vite/Node bundle.

---

## 3. Non-Blocking Code Review Backlog (`CODE_REVIEW.md`)

Gate 7 (`CODE_REVIEW.md`) passed (`APPROVE`) with `0 critical` and `0 high` findings, logging seven `medium`/`low` improvements suitable for a cleanup pass:
- **`CR-01` (`medium`)**: `flake8 --max-line-length=120 --exclude=migrations` reports `23` formatting/unused-import warnings (`F401`/`E501`/`F405`/`E302`/`F841`), mostly in placeholder Django `*/tests.py` files and lines `121–127` chars long.
- **`CR-02` (`medium`)**: `redeem_password_reset_token` (`accounts/services.py`) blacklists tokens in a per-row loop and scans active DB sessions inside the token lock; swap to `bulk_create(ignore_conflicts=True)` and post-commit session cleanup at scale.
- **`CR-04` / `CR-05` (`low`)**: Remove unused `recent_links` SSR query in `HomeView._get_stats_context` and precompute SSR count / cap slice on `MyLinksView.get` before Alpine pagination loads `/api/links/`.
- **`CR-06` (`low`)**: Consolidate duplicated `FREE_MONTHLY_LINK_LIMIT = 15` and control-character stripping helpers; keep guest session counter updates inside `HomeView`.
- **`CR-07(b,c,e,f)` (`low`)**: Add `maxlength="200"` attribute on the landing `aiHint` input (server already enforces `200`), refine promotional copy on `qr_generator.html`, add explicit string type guard before `.strip()` on Razorpay webhook IDs in `payments/services.py`, and keep `AI_FETCH_METADATA=False` unless socket-level IP pinning is added to prevent theoretical DNS rebinding TOCTOU windows.
