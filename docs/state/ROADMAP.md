# ROADMAP.md — Trimrr

> **Current Phase**: `12 — Completed Build / Awaiting Gate 8 External Deployment Decision`

## Must-Haves (From SPEC.md & REQUIREMENTS.md)
- [x] Fix existing redirect, registration, analytics, deletion quota, contact mail, and 404 bugs (`REQ-01`–`REQ-13`)
- [x] Enforce SSRF, trusted proxy `X-Forwarded-For`, private IP rejection, Razorpay HMAC/webhook idempotency, and `.env` isolation (`NFR-01`)
- [x] Eliminate SQLite fallback and pin isolated PostgreSQL 17 test/dev settings (`ADR-002`)
- [x] Extract business logic into clean services/selectors with constant query counts / N+1 prevention (`ADR-001`, `NFR-02`)
- [x] Complete HTMX removal (`htmx.org`, `hx-*`, `HX-Request`) replaced by single `alpinejs@3.14.8`, `animejs@3.2.2`, and vanilla `fetch()` JSON endpoints (`REQ-09`, `ADR-003`)
- [x] Implement `POST /api/links/ai-suggest/` with Google Gemini `google-genai >= 3.5.0` (`3.6.1`), Pydantic schema validation, SSRF-safe metadata fetch, daily quotas, non-PII `AIUsageLog`, deterministic fallback, and offline eval suite (`REQ-15`, `NFR-06`, `ADR-004`)
- [x] Achieve empirical Gate 4/5/6/7 passes against real local PostgreSQL 17 and produce Gate 8 infrastructure & Phase 11–12 documentation (`GATES.md`)

## Implementation Phases

### Milestone 01 (Phase 06): Foundation, Settings Isolation & PostgreSQL 17 Schema
- **Status**: `COMPLETE` (`01-01-PLAN.md`, `01-02-PLAN.md`, `01-03-PLAN.md`)
- **Gate / Verification**: PostgreSQL 17 databases migrated cleanly; `EXPLAIN` and `pg_index` checks verified.

### Milestone 02 (Phase 06): Core Domain Services, Auth, Billing & REST APIs
- **Status**: `COMPLETE` (`02-01-PLAN.md`–`02-04-PLAN.md`)
- **Gate / Verification**: Domain service boundaries, API endpoints, and thin views wired (`manage.py check`: `0` issues).

### Milestone 03 (Phase 06): HTMX-Free Frontend & Auth Templates (`ADR-003`)
- **Status**: `COMPLETE` (`03-01-PLAN.md`, `03-02-PLAN.md`)
- **Gate / Verification**: All 25 templates compile cleanly via Django template engine with zero HTMX or duplicate Alpine scripts.

### Milestone 04 (Phase 07): AI Smart Alias & Title Suggestions (`Gate 5`)
- **Status**: `COMPLETE` (`04-01-PLAN.md`, `04-02-PLAN.md`)
- **Gate / Verification**: `24 passed, 1 skipped` live-guarded Gemini eval in `AI_EVAL_REPORT.md` (`Gate 5 PASS [OFFLINE]`).

### Milestone 05 (Phases 08–12): Verification, Security/Code Review, Deployment & Documentation
- **Status**: `COMPLETE (Local) / Awaiting Gate 8 User Approval` (`05-01-PLAN.md`–`05-04-PLAN.md`)
- **Gate / Verification**: `Gate 4 PASS` (`79 passed, 1 skipped`, `81%` cov), `Gate 6 PASS` (`SECURITY_REVIEW.md`), `Gate 7 APPROVE` (`CODE_REVIEW.md`), `Gate 8` local checks complete (`DEPLOYMENT_GUIDE.md`, `RUNBOOK.md`, `KNOWN_LIMITATIONS.md`, `README.md`, `RESUME_AND_INTERVIEW.md`).

## Execution Wave Graph

| Wave | Plans | Assigned Agent(s) | Status |
|---|---|---|---|
| Wave 1 | `01-01-PLAN.md`, `01-02-PLAN.md` | `backend-engineer`, `database-engineer` | `DONE` |
| Wave 2 | `01-03-PLAN.md` | `database-engineer` | `DONE` |
| Wave 3 | `02-01-PLAN.md`, `02-02-PLAN.md`, `02-03-PLAN.md` | `backend-engineer` x3 | `DONE` |
| Wave 4 | `02-04-PLAN.md` | `backend-engineer` | `DONE` |
| Wave 5 | `03-01-PLAN.md`, `03-02-PLAN.md` | `backend-engineer` | `DONE` |
| Wave 6 | `04-01-PLAN.md` | `ai-engineer` | `DONE` |
| Wave 7 | `04-02-PLAN.md` | `ai-engineer` | `DONE` |
| Wave 8 | `05-01-PLAN.md` | `qa-engineer` | `DONE` |
| Wave 9 | `05-02-PLAN.md` | `security-engineer`, `independent-code-reviewer` | `DONE` |
| Wave 10 | `05-03-PLAN.md` | `devops-engineer` | `DONE` |
| Wave 11 | `05-04-PLAN.md` | `technical-writer` | `DONE` |

---
*Last updated: 2026-12-01*
