# AI Evaluation Report — Trimrr

> **Phase**: 07 — AI Engineering (Gate 5 Evidence)
> **Applicable**: `YES` (`REQ-15`, `NFR-06`)
> **Date**: 2026-12-01

## 1. AI Use Case & Provider Configuration

- **Task**: Optional short-link slug, title, and category suggestions for authenticated users via `POST /api/links/ai-suggest/`.
- **Why AI Fits**: Deriving readable multi-word slug options and categorizing landing pages from arbitrary URLs and short campaign hints benefits from semantic summarization while core link creation, validation, and quota metering stay deterministic.
- **Provider Abstraction**: `LLMClient` protocol in `core/ai/client.py`, with `GeminiInteractionsClient` isolating all `google.genai` (`3.6.1`) calls.
- **Configured Model & Parameters**:
  - `GEMINI_MODEL = "gemini-3.5-flash-lite"` (`settings.py`)
  - `store = False`
  - `generation_config = {"max_output_tokens": 300, "thinking_level": "minimal"}`
  - `response_format = {"type": "text", "mime_type": "application/json", "schema": AISuggestOutput.model_json_schema()}`
- **Deterministic Fallback**: When `GEMINI_API_KEY` is absent, optional metadata fetch fails, the provider call times out (`10.0s`) or raises, JSON/Pydantic validation fails, or fewer than 3 valid non-colliding candidates survive filtering, `core/ai/fallback.py` returns 3–5 valid slugs (`fallback_used: true`, `model: "deterministic-fallback"`).

## 2. Guardrails & Telemetry Design

- **SSRF & URL Validation**: `validate_url_safety(..., max_length=2048)` runs before `Tx 1` quota reservation (`core/ai/service.py`). Optional HTML metadata fetching (`core/ai/metadata.py`) is gated off (`AI_FETCH_METADATA = False` in local/test defaults) and, when enabled, resolves DNS up front, rejects private/loopback/link-local/CGNAT IPs, disables auto-redirects (max 2 re-validated hops), caps reads at 64 KB, and sets `timeout=(2.0s, 3.0s)`.
- **Prompt-Injection Boundaries**: Immutable instructions stay in `system_instruction`; user-supplied URL, sanitized hint (`<= 200` chars, control chars stripped), and fetched metadata sit inside `<untrusted_url>`, `<untrusted_hint>`, and `<untrusted_metadata>` tags with embedded closing delimiter tags stripped.
- **Post-Generation Enforcement**: Server code validates completions with Pydantic v2 (`AISuggestOutput`), normalizes slugs to lowercase `[a-z0-9-]`, checks `ALIAS_PATTERN` (`3–50` chars), rejects `RESERVED_SLUGS` and `BLOCKED_KEYWORDS`, sanitizes HTML/control characters out of `suggested_title`, and queries `ShortenedLink` (`short_code`, `custom_alias`) in one batch before accepting candidates.
- **Two-Phase Quota & Non-PII Logging**: `Tx 1` acquires `select_for_update()` on `payments_subscription` to enforce `5/UTC day` (Free / expired Pro) and `100/UTC day` (active Pro) via `AIUsageLog`. External calls run unlocked; `Tx 2` finalizes `model`, token counts, `latency_ms`, `fallback_used`, and `status` with zero URLs, hints, titles, or emails stored.

## 3. Observed Evaluation Suite Results (`app_trimrr_test`)

Command executed against local PostgreSQL 17 (`trimrrsite.settings_test`):

```powershell
C:\Users\dashp\skyler\Scripts\python.exe -m pytest -c AI-Backend-Engineering-Lab/projects/trimrr/pytest.ini AI-Backend-Engineering-Lab/projects/trimrr/tests/test_ai_eval.py -v
```

- **Exit Code**: `0`
- **Observed Result**: `24 passed, 1 skipped, 13 warnings in 11.82s` (`25 collected items`)

| Eval Category | Cases | Passed | Skipped | Pass Rate | Verified Behavior |
|---|---|---|---|---|---|
| Golden functional cases (`tests/fixtures/ai_eval_cases.json`) | 8 | 8 | 0 | 100.0% | Schema validation, delimiter wrapping, `status='success'`, non-PII `AIUsageLog` |
| Prompt-injection & output filtering cases | 5 | 5 | 0 | 100.0% | Delimiter breakout stripped, HTML tags removed from titles, reserved/blocked/colliding slugs filtered & replaced via fallback |
| Abstention / unsafe URL cases (`javascript:`, `file:`, loopback, metadata IP, CGNAT) | 5 | 5 | 0 | 100.0% | Rejected with HTTP `400 validation_error` and `0` `AIUsageLog` rows consumed |
| Provider absence, timeout & invalid schema fallback cases | 4 | 4 | 0 | 100.0% | HTTP `200`, `fallback_used: true`, `model: "deterministic-fallback"`, 3–5 valid unique slugs |
| Endpoint authentication & UTC daily quota enforcement (`401`, `5/day` Free, `100/day` Pro, expired Pro reversion) | 2 | 2 | 0 | 100.0% | Anonymous `401`; 6th Free, 6th expired Pro, and 101st Pro requests return `429 ai_quota_exceeded` |
| Optional live Gemini Interactions smoke test | 1 | 0 | 1 | N/A (skipped) | Skipped offline (`RUN_LIVE_GEMINI_EVAL=1` and `GEMINI_API_KEY` not set) |

## 4. Latency, Retries, Token Budget & Cost Basis

- **Configured Timeout**: `10.0` seconds (`core/ai/client.py:DEFAULT_AI_TIMEOUT_SECONDS`).
- **In-Request Retries**: `0` provider retries per request — a failed or timed-out call switches immediately to deterministic fallback (`core/ai/fallback.py`) rather than compounding latency or blocking DB transactions.
- **Output Token Cap**: `max_output_tokens = 300`, `thinking_level = "minimal"`.
- **Offline Mock Measurement vs Live Execution**:
  - In offline golden runs using `_MockJSONClient`, observed recorded fixture metrics were `95` input tokens, `42` output tokens, `137` total tokens, and `110 ms` latency per call.
  - Because live `GEMINI_API_KEY` evaluation was skipped offline (`test_ai_eval_live_gemini_smoke` skipped), **live Gemini token usage, live latency, and live monetary spend are not measured here**.
  - Cost formula at scale: `cost_per_1k = ((avg_input_tokens * input_rate_per_1M) + (avg_output_tokens * output_rate_per_1M)) / 1000`, bounded on output by `max_output_tokens = 300` and capped per user by `5/day` Free and `100/day` Pro UTC quotas.

## 5. Gate 5 Checklist Status

- [x] AI use case justified and bounded over deterministic core redirects/quotas.
- [x] Provider SDK isolated strictly inside `core/ai/client.py` behind `LLMClient`.
- [x] Pydantic v2 `AISuggestOutput` and post-generation slug/DB-collision filters enforced server-side.
- [x] `10.0s` timeout and zero-retry deterministic fallback tested (`24 passed, 1 skipped` offline).
- [x] Prompt-injection delimiters, SSRF abstention (`400` without consuming quota), and UTC daily quotas verified against `app_trimrr_test`.
- [ ] Optional live smoke evaluation (`RUN_LIVE_GEMINI_EVAL=1`) deferred until a funded `GEMINI_API_KEY` is provided in a target environment.
