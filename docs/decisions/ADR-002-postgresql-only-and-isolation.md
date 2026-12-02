# ADR-002: PostgreSQL 17 Only, Remote `.env` Isolation, and Immutable `MonthlyLinkUsage`

- **Date**: 2026-11-30
- **Status**: `ACCEPTED`
- **Owner**: `system-architect`

## Context
Trimrr's `.env` file currently sets `DATABASE_URL` to a remote Render PostgreSQL instance alongside `DEBUG=True`. Local Windows 11 hosts PostgreSQL 17 on `127.0.0.1:5432`. Meanwhile, `REQ-02` requires `DELETE /api/links/<identifier>/` to delete links cleanly, while `REQ-06` requires counting **all** links created by Free/expired-Pro users in the current UTC calendar month (maximum 15) even if links are later deactivated or deleted.

## Options Considered
1. **PostgreSQL 17 Exclusively + Dedicated Local Settings Isolation + `MonthlyLinkUsage` Table**:
   - Prohibit SQLite fallback everywhere (`app_trimrr_dev` for dev, `app_trimrr_test` for `pytest` via `trimrrsite/settings_local.py` and `trimrrsite/settings_test.py` pinned in `pytest.ini`).
   - Add `core_monthlylinkusage` (`user_id`, `utc_month`, `created_count`, `updated_at`) locked in order `Subscription` -> `MonthlyLinkUsage` (`select_for_update()`) on creation and never decremented on delete/deactivate.
2. **Allow SQLite for Local Dev/Tests**:
   - *Rejected*: Violates `SPEC.md` / `NFR-03` ("PostgreSQL 17 only, no SQLite fallback"), masks PostgreSQL `INET` blank-string coercion errors, expression indexes (`LOWER(email)`), partial unique indexes (`uq_payment_razorpay_payment_id`), `CREATE INDEX CONCURRENTLY`, and `SELECT ... FOR UPDATE` concurrency semantics.
3. **Soft-Delete Only (`is_deleted`) Without `MonthlyLinkUsage`**:
   - *Rejected*: Forces every link query, collision check, and GDPR/account cascade path to filter `is_deleted=False`, keeps deleted user URLs on disk after `DELETE /api/links/<identifier>/`, and still slows monthly counting on high-volume users.

## Decision
1. **PostgreSQL 17 Only & Explicit Settings Isolation**:
   - Configure `trimrrsite/settings.py` with `DEBUG = False` default, `TIME_ZONE = 'UTC'`, `USE_TZ = True`, `conn_max_age = 600`, and `conn_health_checks = True`.
   - Create `trimrrsite/settings_local.py` (`app_trimrr_dev`) and `trimrrsite/settings_test.py` (`app_trimrr_test`), setting `DJANGO_SETTINGS_MODULE = trimrrsite.settings_test` in `pytest.ini`. Both explicitly override `DATABASES['default']` to `127.0.0.1:5432` and ignore `.env`'s remote Render `DATABASE_URL`.
2. **Immutable `MonthlyLinkUsage` Quota Counter**:
   - Persist per-user UTC monthly counts in `core_monthlylinkusage` with `UNIQUE (user_id, utc_month)` (`CHECK (EXTRACT(DAY FROM utc_month) = 1)`).
   - Increment `created_count` inside `transaction.atomic()` for every authenticated link creation (Free and Pro alike, so mid-month Pro expirations count prior monthly links accurately) and never decrement when `DELETE /api/links/<identifier>/` removes a row or `POST /delete-link/<pk>/` sets `is_active = False`.
   - Enforce strict acyclic lock order across the system: `PaymentTransaction` -> `Subscription` -> (`MonthlyLinkUsage` | `AIUsageLog`).

## Consequences
- **Positive**: Local migrations and `pytest` never touch production Render data; `pytest` exercises real PostgreSQL `INET`, `CHECK`, partial unique, and `select_for_update()` locks; `DELETE /api/links/<identifier>/` removes deleted link data cleanly without enabling quota circumvention.
- **Trade-offs / Risks**: Requires local PostgreSQL 17 service running (`postgresql-x64-17`) with `app_trimrr_dev` / `app_trimrr_test` provisioned before running tests; brownfield migration `core/0005` must backfill `MonthlyLinkUsage` counts for existing authenticated links in the current UTC month.
- **Reversibility**: Settings isolation is purely configuration; `MonthlyLinkUsage` is additive (`core/0005`) and leaves `ShortenedLink` clean.

---
*Last updated: 2026-11-30*
