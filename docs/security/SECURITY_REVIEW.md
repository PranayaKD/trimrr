# Security Review — Trimrr

> **Phase**: 09 — Security Audit (Gate 6)
> **Reviewer**: `security-engineer`

## Scope & Source Ref
- **Target**: `AI-Backend-Engineering-Lab/projects/trimrr`
- **Reviewed Commit / State**: Base HEAD `426490f` plus Waves 5–9 remediation updates (`templates/home.html`, `docs/api/API_CONTRACTS.md`, `.env.example`, `tests/test_web_pages_and_qr.py`)

## Automated Checks Executed
| Check | Command | Result |
|---|---|---|
| Git `.env` tracking | `git -C projects/trimrr ls-files .env` | Exit `0`, empty output (untracked) |
| Git `.env` ignore rule | `git -C projects/trimrr check-ignore -v .env` | Exit `0`, `.gitignore:14:.env` |
| Git `.env` commit history | `git -C projects/trimrr log --all --oneline -- .env` | Exit `0`, empty output (no secret history) |
| Production deploy check (`SSL=True`) | `python.exe manage.py check --deploy` (`DEBUG=False`, ephemeral CI env) | Exit `0`, `System check identified no issues (0 silenced).` |
| Production deploy check (`SSL=False`) | `python.exe manage.py check --deploy` (`SECURE_SSL_REDIRECT=False`) | Exit `0`, 1 expected warning (`security.W008`) |
| Static OWASP & secret scan | `scratch/audit_checks.py` (`Select-String`/regex across `.py`, `.html`, `.js`) | Zero leaked secrets (`AIza...`, `rzp_live_...`, `tm_live_7231`), zero `\|safe`/`mark_safe`/`format_html`, zero `.raw()`/`RawSQL`, zero `htmx`/`hx-`/`HX-Request` |
| Security & functional test suite | `python.exe -m pytest -c pytest.ini tests -q` | `79 passed, 1 skipped` (`test_ai_eval_live_gemini_smoke` skipped offline) |

## Verified Control Matrix (`THREAT_MODEL.md`)
| Surface | Implemented Control | Verified Reference |
|---|---|---|
| SSRF & URL Validation | Scheme allowlist, DNS resolution check, private/loopback/link-local IP block, self-redirect block | `core/services/validation.py:71,174,197` |
| AI Metadata Fetch Guard | Gated behind `AI_FETCH_METADATA`, DNS IP validation (`_validate_resolved_ips`), `allow_redirects=False`, `65536`-byte response limit | `core/ai/metadata.py:14,60,83,105` |
| AI Prompt & Quota Isolation | Delimiter stripping (`_strip_delimiter_tags`), two-phase `Subscription.objects.select_for_update()` reservation, `store=False`, `timeout=10.0`, non-PII `AIUsageLog`, `ai_suggest` throttle | `core/ai/service.py:48,65,126,150`; `core/ai/client.py:52-53`; `core/views/api.py:136` |
| Trusted Proxy Client IP | Right-to-left proxy stripping against `TRUSTED_PROXY_IPS` CIDRs via `ipaddress` | `core/services/validation.py:282,311`; `trimrrsite/settings.py:36` |
| Auth, API Keys & OAuth CSRF | `APIKeyAuthentication` with SHA-256 `hash_token`, `DenyAPIKeyAuthentication` isolation, single-use `PasswordResetToken` (`select_for_update`), `BlacklistedToken` revocation, `SOCIALACCOUNT_LOGIN_ON_GET = False` | `accounts/authentication.py:13`; `accounts/services.py:45,330,412,450`; `accounts/views.py:45`; `trimrrsite/settings.py:267` |
| Payment Idempotency & Webhooks | Atomic `PaymentTransaction.objects.select_for_update()`, partial unique constraint `uq_payment_razorpay_payment_id`, HMAC signature validation (`verify_webhook_signature`) + event allowlist | `payments/models.py:93-95`; `payments/services.py:17,95,184,205` |
| Production Headers & Secrets Hygiene | `DEBUG=False` fails startup on default `SECRET_KEY` or `'*'` host, `USE_X_FORWARDED_HOST=False`, `SECURE_HSTS_SECONDS=31536000`, `rel="noopener noreferrer"` on external/target-blank links, `.env.example` aligned to all settings vars without real emails or keys | `trimrrsite/settings.py:25-56`; `templates/base.html:220`; `templates/contact.html:88`; `templates/home.html:86,90`; `.env.example` |
| Rate Limiting & Local DB Isolation | `@method_decorator(ratelimit(...))` on Home shortener, Contact form, and Password Reset; `settings_local.py` / `settings_test.py` isolate local PG17 from remote `.env` | `core/views/pages.py:88,343`; `accounts/views.py:224`; `trimrrsite/settings_local.py:21-33` |

## Confirmed Findings
No unresolved `critical` or `high` findings. Pre-gate gaps noted in `.env.example` (stale variables/email) and `templates/home.html` (`target="_blank"` missing `rel="noopener noreferrer"`, AI suggest string slug binding) were resolved and verified before Gate 6 sign-off. `templates/qr_generator.html:125-140` assigns only static Material icon markup strings to `copyBtn.innerHTML` with no user-controlled values (`info`).

## Needs Validation (Environment / External Controls)
- **`NV-01` (Proxy IP & TLS)**: Verify production reverse proxy header behavior (`TRUSTED_PROXY_IPS`) and `SECURE_SSL_REDIRECT=True` on target deployment host (`Gate 8`).
- **`NV-02` (Razorpay Secrets)**: Verify live/test `RAZORPAY_WEBHOOK_SECRET` and Razorpay Dashboard webhook subscriptions targeting `POST /payments/webhook/` (`Gate 8`).
- **`NV-03` (Gemini Key & Billing)**: Confirm `GEMINI_API_KEY` environment configuration, Google Cloud budget caps, and live Gemini smoke check (`RUN_LIVE_GEMINI_EVAL=1`).
- **`NV-04` (Redis & Multi-Worker Cache)**: Local Windows host lacks Redis/Docker and falls back to `LocMemCache` + eager Celery; verify distributed `django-ratelimit` and `django-redis` caching in Linux CI/Docker (`Gate 8`).
- **`NV-05` (Resolved in Gate 4)**: `DRF 3.15.2` and `django-allauth 65.11.1` runtime behavior on `Django 6.0.5` passed across `79 passed, 1 skipped` tests in `skyler`.

## Gate 6 Verdict
- **Status**: `PASS`

---
*Last updated: 2026-12-01*
