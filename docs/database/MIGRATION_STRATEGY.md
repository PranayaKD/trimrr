# Database Migration Strategy — Trimrr

> **Database Engine**: PostgreSQL 17 (no SQLite fallback)
> **Isolated Local Targets**: `app_trimrr_dev` and `app_trimrr_test` (`127.0.0.1:5432`)

## 1. Brownfield Isolation & Pre-Flight Rules

- **Remote DB Guardrail**: `projects/trimrr/.env` currently defines a remote Render `DATABASE_URL`. Local development, `makemigrations`, `migrate`, and `pytest` must override `DATABASE_URL` / `DB_*` to point exclusively at local PostgreSQL 17 (`app_trimrr_dev` / `app_trimrr_test`).
- **Pre-Migration Backup (Live / Staging)**: Capture a custom-format dump before applying any brownfield migration:
  ```powershell
  & "C:\Program Files\PostgreSQL\17\bin\pg_dump.exe" -Fc -h 127.0.0.1 -U postgres -d app_trimrr_dev -f trimrr_pre_phase06.dump
  ```
- **Zero-Downtime Rules (PostgreSQL 17)**:
  - Add nullable columns (`paid_at`) or non-rewriting defaults (`db_default=Now()` on `updated_at`) so `ALTER TABLE ... ADD COLUMN` remains metadata-only.
  - Normalize legacy dirty rows (`custom_alias = ''` -> `NULL`, `razorpay_payment_id = ''` -> `NULL`, whitespace/mixed-case `auth_user.email`) before adding `CHECK` or `UNIQUE` constraints.
  - Build all new indexes on existing brownfield tables (`auth_user`, `core_shortenedlink`, `analytics_clickevent`, `payments_paymenttransaction`) using `CONCURRENTLY` inside `atomic = False` migration classes so read/write queries are never blocked.
  - When applying `CHECK` constraints onto large existing tables in production, add with `NOT VALID` followed by `ALTER TABLE ... VALIDATE CONSTRAINT ...` so full-table scans run under `SHARE UPDATE EXCLUSIVE` instead of `ACCESS EXCLUSIVE`.

---

## 2. Planned Brownfield Migration Sequence

Existing applied history: `core` (`0001`–`0004`), `analytics` (`0001`–`0002`), `payments` (`0001`), `accounts` (none), `allauth`, `auth`/`admin`/`contenttypes`/`sessions`.

| Step | App & Migration | Atomic | Operations & Data Hygiene | Lock / Downtime Impact |
|---|---|---|---|---|
| 1 | `token_blacklist` (`0001`–latest) | Yes | Built-in SimpleJWT migrations creating `token_blacklist_outstandingtoken` and `token_blacklist_blacklistedtoken` once `'rest_framework_simplejwt.token_blacklist'` is added to `INSTALLED_APPS`. | None (new empty tables) |
| 2 | `accounts/0001_initial` | Yes | Creates `APIKey` (`accounts_apikey`) with `prefix` unique, `key_hash` unique, `CHECK` constraints, and `idx_apikey_owner_act_crt`; creates `PasswordResetToken` (`accounts_passwordresettoken`) with `token_hash` unique, `CHECK` constraints, and `idx_pwdreset_user_used`. | None (new empty tables) |
| 3 | `accounts/0002_user_email_ci_unique` | **No** (`atomic = False`) | 1. `RunPython` pre-flight check: detect any case-insensitive duplicate non-empty `auth_user.email` rows and abort with non-PII IDs if present; normalize non-empty rows to `LOWER(BTRIM(email))`.<br>2. `RunSQL`: `CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS idx_auth_user_email_ci_unique ON auth_user (LOWER(email)) WHERE email <> '';` | Non-blocking concurrent index build |
| 4 | `core/0005_usage_logs_and_link_constraints` | Yes | 1. Create `AIUsageLog` (`core_aiusagelog`) + `idx_aiusage_user_utcdate` + `idx_aiusage_utcdate_status`.<br>2. Create `MonthlyLinkUsage` (`core_monthlylinkusage`) with `uq_core_monthlylinkusage_user_month` and `CHECK` constraints, then backfill per-user UTC month counts from existing `ShortenedLink` rows (`owner_id IS NOT NULL`) via `RunSQL` / `RunPython`.<br>3. `RunPython`: update `ShortenedLink` `custom_alias = ''` -> `NULL`.<br>4. Add `CheckConstraint` `chk_shortlink_custom_alias_nonempty` (`NOT VALID` + `VALIDATE` SQL for live DBs). | New tables; metadata-only or short validation lock on `core_shortenedlink` |
| 5 | `core/0006_shortenedlink_concurrent_indexes` | **No** (`atomic = False`) | `AddIndexConcurrently` for `idx_core_link_alias_active` `(custom_alias, is_active)`, `idx_core_link_owner_act_crt` `(owner, is_active, -created_at)`, and `idx_core_link_owner_created` `(owner, created_at)`. | Non-blocking concurrent index builds |
| 6 | `analytics/0003_clickevent_concurrent_indexes` | **No** (`atomic = False`) | `AddIndexConcurrently` for `idx_click_link_ts` `(link, -timestamp)` and `idx_click_ts` `(-timestamp)`. Note: `ClickEvent.referrer` is already `VARCHAR(2048)` in DB; truncation is enforced in `core/tasks.py` with zero DDL needed. | Non-blocking concurrent index builds |
| 7 | `payments/0002_payment_constraints_and_indexes` | Yes | 1. `RunPython`: coerce `razorpay_payment_id = ''` -> `NULL`.<br>2. Add `paid_at` (`NULL`), `updated_at` (`db_default=Now()`) on `Subscription` and `PaymentTransaction`.<br>3. Add `CHECK` constraints (`chk_subscription_plan`, `chk_payment_status`, `chk_payment_amount_pos`) and partial unique constraint `uq_payment_razorpay_payment_id`. | Short metadata lock; verify no existing `'paid'` rows violate `amount > 0` before applying |
| 8 | `payments/0003_paymenttransaction_concurrent_indexes` | **No** (`atomic = False`) | `AddIndexConcurrently` for `idx_payment_tx_user_created` `(user, -created_at)`. | Non-blocking concurrent index build |

---

## 3. Migration Verification Checklist (Phase 06 Gate)

Execute each step using `C:\Users\dashp\skyler\Scripts\python.exe` against isolated `app_trimrr_dev` (never chain PowerShell commands with `&&` or `||`):

- [ ] **Inspect generated SQL** before applying:
  ```powershell
  C:\Users\dashp\skyler\Scripts\python.exe manage.py sqlmigrate accounts 0001
  C:\Users\dashp\skyler\Scripts\python.exe manage.py sqlmigrate accounts 0002
  C:\Users\dashp\skyler\Scripts\python.exe manage.py sqlmigrate core 0005
  C:\Users\dashp\skyler\Scripts\python.exe manage.py sqlmigrate core 0006
  C:\Users\dashp\skyler\Scripts\python.exe manage.py sqlmigrate analytics 0003
  C:\Users\dashp\skyler\Scripts\python.exe manage.py sqlmigrate payments 0002
  C:\Users\dashp\skyler\Scripts\python.exe manage.py sqlmigrate payments 0003
  ```
- [ ] **Confirm plan & zero model drift**:
  ```powershell
  C:\Users\dashp\skyler\Scripts\python.exe manage.py migrate --plan
  C:\Users\dashp\skyler\Scripts\python.exe manage.py makemigrations --check --dry-run
  ```
- [ ] **Verify concurrent index validity** after migration in `psql` (ensure zero `indisvalid = false` rows from interrupted concurrent builds):
  ```sql
  SELECT indexrelid::regclass, indisvalid FROM pg_index WHERE NOT indisvalid;
  ```
- [ ] **Verify query plans** with `EXPLAIN (ANALYZE, BUFFERS)` on realistic seeded rows in `app_trimrr_dev` for:
  1. Redirect lookup `(short_code = $1 OR custom_alias = $1) AND is_active = TRUE`
  2. Monthly link quota lock/lookup (`user_id = $1 AND utc_month = $2`) on `core_monthlylinkusage`
  3. Dashboard/My Links active list (`owner_id = $1 AND is_active = TRUE ORDER BY created_at DESC`)
  4. Recent link clicks (`link_id = $1 ORDER BY timestamp DESC LIMIT 20`)
  5. AI daily UTC quota count (`user_id = $1 AND utc_date = $2`)
  6. Password reset token lookup (`token_hash = $1`) and user active-token invalidation (`user_id = $1 AND used_at IS NULL`)
  7. Case-insensitive email lookup (`LOWER(email) = $1`)

---

## 4. Explicit Rollback Plan

### Per-App Reverse Migrations
Run in reverse dependency order against local `app_trimrr_dev` (or staging after halting app writes):

```powershell
C:\Users\dashp\skyler\Scripts\python.exe manage.py migrate payments 0001
C:\Users\dashp\skyler\Scripts\python.exe manage.py migrate analytics 0002
C:\Users\dashp\skyler\Scripts\python.exe manage.py migrate core 0004
C:\Users\dashp\skyler\Scripts\python.exe manage.py migrate accounts zero
```

- **Concurrent Index Failure Recovery**: If a `CREATE INDEX CONCURRENTLY` migration fails mid-build and leaves an `INVALID` index in PostgreSQL, drop the invalid index outside a transaction before retrying or rolling back:
  ```sql
  DROP INDEX CONCURRENTLY IF EXISTS idx_auth_user_email_ci_unique;
  ```
- **Data-Loss Warning (`accounts/0001`, `core/0005`)**: Reversing `accounts 0001` drops `accounts_apikey` and `accounts_passwordresettoken`, and reversing `core 0005` drops `core_aiusagelog` and `core_monthlylinkusage`. In production after traffic writes to those tables, prefer a forward-fix migration or full backup restore rather than destructive table drops.

### Brownfield `rest_framework_simplejwt.token_blacklist` Rollback
Rolling back `token_blacklist` drops `token_blacklist_blacklistedtoken` and `token_blacklist_outstandingtoken` and deletes all refresh revocation records. Never run `migrate token_blacklist zero` while application code still enables `'rest_framework_simplejwt.token_blacklist'` or `BLACKLIST_AFTER_ROTATION = True`, or refresh/logout calls will raise `ProgrammingError` on missing tables.

1. Deploy application config with `'rest_framework_simplejwt.token_blacklist'` removed from `INSTALLED_APPS` and `BLACKLIST_AFTER_ROTATION = False` (or restore full pre-migration code + DB snapshot).
2. Then reverse the `token_blacklist` schema:
   ```powershell
   C:\Users\dashp\skyler\Scripts\python.exe manage.py migrate token_blacklist zero
   ```

### Full Snapshot Restore Checkpoint
If a brownfield rollback cannot be executed cleanly via reverse migrations:
```powershell
& "C:\Program Files\PostgreSQL\17\bin\pg_restore.exe" --clean --if-exists -h 127.0.0.1 -U postgres -d app_trimrr_dev trimrr_pre_phase06.dump
```

---
*Last updated: 2026-11-30*
