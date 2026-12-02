# Plan 1.3 Summary — Local PostgreSQL 17 Provisioning & Migration Verification

- **Executed**: 2026-11-30
- **Database Target**: Local PostgreSQL 17 (`127.0.0.1:5432`) -> `app_trimrr_dev` and `app_trimrr_test` (remote Render `.env` untouched)
- **Settings Used**: `trimrrsite.settings_local`

## Observed Command & Query Verification

1. **Database Provisioning**: Created `app_trimrr_dev` and `app_trimrr_test` on `127.0.0.1:5432`.
2. **`sqlmigrate` Inspection**:
   - `accounts 0002`: `CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS idx_auth_user_email_ci_unique ON auth_user (LOWER(email)) WHERE email <> '';`
   - `core 0005`: Created `core_aiusagelog`, `core_monthlylinkusage`, `uq_core_monthlylinkusage_user_month`, `CHECK` constraints, and `ALTER TABLE core_shortenedlink ADD CONSTRAINT chk_shortlink_custom_alias_nonempty ... NOT VALID` + `VALIDATE CONSTRAINT`.
   - `core 0006`, `analytics 0003`, `payments 0003`: Concurrent B-tree index builds (`atomic = False`).
   - `payments 0002`: Added `paid_at`, `updated_at`, `CHECK` constraints, and partial unique index `uq_payment_razorpay_payment_id`.
3. **Migrations (`manage.py migrate --settings=trimrrsite.settings_local`)**:
   - All migrations across `contenttypes`, `auth`, `account`, `accounts`, `admin`, `core`, `analytics`, `payments`, `sessions`, `socialaccount`, and `token_blacklist` applied cleanly (`OK`, exit code `0`).
4. **Drift Check (`manage.py makemigrations --check --dry-run`)**: `No changes detected`.
5. **Concurrent Index Validity (`pg_index`)**: `INVALID_INDEXES: []` (`0` invalid indexes).
6. **`EXPLAIN (ANALYZE, BUFFERS)` (Rolled-Back Transaction, `enable_seqscan = off`)**:
   - Redirect lookup: `Bitmap Heap Scan on core_shortenedlink` (`actual time=0.041..0.042`)
   - Monthly quota lock (`FOR UPDATE`): `Index Scan using uq_core_monthlylinkusage_user_month` (`0.008..0.009 ms`)
   - Dashboard active links: `Index Scan Backward using idx_core_link_owner_created` (`0.011..0.013 ms`)
   - Recent link clicks: `Index Scan using idx_click_link_ts` (`0.037..0.038 ms`)
   - AI daily UTC quota: `Index Scan using idx_aiusage_utcdate_status` (`0.043..0.044 ms`)
   - Password reset token lookup: `Index Scan` on `accounts_passwordresettoken.token_hash` (`0.010..0.011 ms`)
   - Case-insensitive email lookup: `Index Scan using idx_auth_user_email_ci_unique on auth_user` (`0.008..0.008 ms`)
