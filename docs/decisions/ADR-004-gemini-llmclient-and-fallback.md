# ADR-004: Google Gemini `LLMClient` Abstraction, Guards, and Deterministic Fallback

- **Date**: 2026-11-30
- **Status**: `ACCEPTED`
- **Owner**: `system-architect`

## Context
`REQ-15` and `NFR-06` add AI Smart Alias & Title Suggestions (`POST /api/links/ai-suggest/` and a creation UI trigger) using Google Gemini (`google-genai >= 3.5.0`). Untrusted URLs, query parameters, hints, and fetched HTML titles create SSRF and prompt-injection risks. In addition, `GEMINI_API_KEY` may be absent locally or in offline CI tests, provider calls can time out (`10s`), and Gemini's Interactions API `TextResponseFormat` ignores JSON Schema `minLength`, `maxLength`, and `uniqueItems` keywords (`google/genai/_gaos/types/interactions/textresponseformat.py`).

## Options Considered
1. **`LLMClient` Protocol + `GeminiInteractionsClient` (`google-genai >= 3.5.0`) + Two-Phase `AIUsageLog` + Deterministic Fallback**:
   - Define `core/ai/client.py:LLMClient` abstracting `suggest(prompt_input) -> LLMResult`.
   - Implement `GeminiInteractionsClient` calling `client.interactions.create(model="gemini-3.5-flash-lite", ..., generation_config={"max_output_tokens": 300, "thinking_level": "minimal"}, response_format={"type": "text", "mime_type": "application/json", "schema": ...}, store=False, timeout=10.0)`.
   - Split quota accounting into two short transactions around the external call (`Tx 1` reserves `'pending'` row under `Subscription` lock; external call runs unlocked; `Tx 2` finalizes non-PII `AIUsageLog`).
   - Validate outputs with Pydantic v2, filter through `ALIAS_PATTERN`, `RESERVED_SLUGS`, `BLOCKED_KEYWORDS`, and DB collision checks, and fall back to `core/ai/fallback.py` whenever the key is missing, the call fails, or fewer than 3 valid candidates survive.
2. **Legacy `google-generativeai` SDK or Classic `generateContent` Without Schema**:
   - *Rejected*: `google-generativeai` is deprecated; free-text responses require fragile regex parsing.
3. **Single `transaction.atomic()` Across Gemini API Request**:
   - *Rejected*: Holds a PostgreSQL row lock on `payments_subscription` for up to 10 seconds per request, stalling link creation and payment updates for the same user under network latency.

## Decision
Adopt the **`LLMClient` Protocol + `GeminiInteractionsClient` + Two-Phase Reserve/Finalize + Deterministic Fallback** architecture in `core/ai/`:
- **Provider Isolation**: Only `GeminiInteractionsClient` imports `google.genai`. Unit tests (`Gate 4`) and offline `Gate 5` evaluations inject a mock `LLMClient` or exercise `fallback.py` without network access.
- **Input & SSRF Hardening**: Every submitted `url` passes `REQ-03` validation before AI execution. Optional metadata fetching (`core/ai/metadata.py`, disabled by default via `AI_FETCH_METADATA=False` in offline tests) resolves DNS first, blocks all private/loopback/link-local/metadata/reserved IPs, disables auto-redirects (`allow_redirects=False`, max 2 re-validated hops), caps reads at `64 KB`, and extracts plain-text `<title>`/`<meta description>` only.
- **Prompt-Injection Isolation**: Immutable instructions stay in `system_instruction`. Untrusted `url`, sanitized `hint` (`<= 200` chars), and metadata sit inside `input` wrapped in `<untrusted_url>`, `<untrusted_hint>`, and `<untrusted_metadata>` delimiters.
- **Post-Generation Enforcement**: Because Gemini JSON Schema enforces `minItems`/`maxItems` but ignores `minLength`/`maxLength`/`uniqueItems`, server code runs `AISuggestOutput.model_validate_json(interaction.output_text)`, lowercases/trims candidates, checks `ALIAS_PATTERN` (`3–50` chars), excludes `RESERVED_SLUGS` and `BLOCKED_KEYWORDS`, deduplicates, checks `ShortenedLink` (`short_code` and `custom_alias`) collisions in one batch query, strips control/HTML chars from `title`, and supplements from `fallback.py` if fewer than 3 candidates remain.
- **Quota & Non-PII Telemetry (`NFR-06`)**: `Tx 1` enforces `5/UTC day` (Free/expired Pro) and `100/UTC day` (active Pro), returning `429 ai_quota_exceeded` when reached. `AIUsageLog` stores `user_id` (`SET NULL`), `utc_date`, `model`, `prompt_tokens`, `output_tokens`, `total_tokens`, `latency_ms`, `fallback_used`, and `status` (`pending`/`success`/`fallback`/`failed`) — zero raw URLs, hints, titles, IPs, or API keys.

## Consequences
- **Positive**: Zero DB locks during 10s external LLM calls; deterministic `200` behavior when `GEMINI_API_KEY` is missing or Gemini degrades; strict protection against SSRF, prompt injection, and reserved/colliding alias suggestions; testable offline via dependency injection before `Gate 5`.
- **Trade-offs / Risks**: Two-phase reservation means a sudden worker crash between `Tx 1` and `Tx 2` could leave a `'pending'` row counting toward that UTC day's quota (acceptable bias toward budget safety; stale `'pending'` rows expire at UTC midnight automatically because quotas filter `utc_date = today`).
- **Reversibility**: Swapping Gemini models (`gemini-3.5-flash-lite` -> `gemini-4-hydrogen`) or adding another provider requires only a new `LLMClient` implementation without modifying views, serializers, or `AIUsageLog`.

---
*Last updated: 2026-11-30*
