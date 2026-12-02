# Entity-Relationship Diagram (ERD) — Trimrr

> **Database Engine**: PostgreSQL 17 (no SQLite fallback)
> **Isolated Local DB Names**: `app_trimrr_dev` (development), `app_trimrr_test` (pytest explicit `TEST.NAME`; Django default `test_app_trimrr_dev` if omitted)
> **Remote Isolation**: Leave the remote Render `DATABASE_URL` in `.env` untouched during local development and test runs.

## Relationships Overview

```mermaid
erDiagram
    AUTH_USER ||--o{ ACCOUNTS_APIKEY : "issues"
    AUTH_USER ||--o{ ACCOUNTS_PASSWORDRESETTOKEN : "requests reset"
    AUTH_USER |o--o{ CORE_SHORTENEDLINK : "owns (nullable for guest links)"
    AUTH_USER ||--o{ CORE_MONTHLYLINKUSAGE : "tracks monthly quota"
    CORE_SHORTENEDLINK ||--o{ ANALYTICS_CLICKEVENT : "records"
    AUTH_USER |o--o{ CORE_AIUSAGELOG : "attributes quota usage"
    AUTH_USER ||--o| PAYMENTS_SUBSCRIPTION : "holds"
    AUTH_USER ||--o{ PAYMENTS_PAYMENTTRANSACTION : "initiates"
    AUTH_USER |o--o{ TOKEN_BLACKLIST_OUTSTANDINGTOKEN : "issued JWT"
    TOKEN_BLACKLIST_OUTSTANDINGTOKEN ||--o| TOKEN_BLACKLIST_BLACKLISTEDTOKEN : "revokes"

    AUTH_USER {
        bigint id PK
        varchar username UK
        varchar email "CI partial unique index"
        varchar password
        varchar first_name
        varchar last_name
        boolean is_active
        timestamptz date_joined
    }
    ACCOUNTS_APIKEY {
        bigint id PK
        bigint owner_id FK
        varchar name
        varchar prefix UK
        varchar key_hash UK
        boolean is_active
        timestamptz created_at
        timestamptz last_used_at
        timestamptz revoked_at
    }
    ACCOUNTS_PASSWORDRESETTOKEN {
        bigint id PK
        bigint user_id FK
        varchar token_hash UK
        timestamptz expires_at
        timestamptz used_at
        timestamptz created_at
    }
    CORE_SHORTENEDLINK {
        bigint id PK
        bigint owner_id FK "NULL for guest links"
        varchar original_url
        varchar short_code UK
        varchar custom_alias UK
        varchar title
        timestamptz created_at
        timestamptz updated_at
        timestamptz expires_at
        boolean is_active
    }
    CORE_MONTHLYLINKUSAGE {
        bigint id PK
        bigint user_id FK
        date utc_month "First day of UTC month"
        integer created_count
        timestamptz updated_at
    }
    ANALYTICS_CLICKEVENT {
        bigint id PK
        bigint link_id FK
        timestamptz timestamp
        inet ip_address
        text user_agent
        varchar device
        varchar browser
        varchar referrer
        varchar country "legacy nullable (deferred)"
        varchar city "legacy nullable (deferred)"
    }
    CORE_AIUSAGELOG {
        bigint id PK
        bigint user_id FK "NULL on user delete"
        date utc_date
        varchar model
        integer prompt_tokens
        integer output_tokens
        integer total_tokens
        integer latency_ms
        boolean fallback_used
        varchar status
        timestamptz created_at
    }
    PAYMENTS_SUBSCRIPTION {
        bigint id PK
        bigint user_id FK,UK
        varchar plan
        varchar razorpay_customer_id
        boolean is_active
        timestamptz current_period_start
        timestamptz current_period_end
        timestamptz updated_at
    }
    PAYMENTS_PAYMENTTRANSACTION {
        bigint id PK
        bigint user_id FK
        varchar razorpay_order_id UK
        varchar razorpay_payment_id "partial unique"
        varchar razorpay_signature
        numeric amount
        varchar status
        timestamptz paid_at
        timestamptz created_at
        timestamptz updated_at
    }
    TOKEN_BLACKLIST_OUTSTANDINGTOKEN {
        bigint id PK
        bigint user_id FK
        varchar jti UK
        text token
        timestamptz created_at
        timestamptz expires_at
    }
    TOKEN_BLACKLIST_BLACKLISTEDTOKEN {
        bigint id PK
        bigint token_id FK,UK
        timestamptz blacklisted_at
    }
```

### Auth & Social Identity Tables (`django-allauth`)
`django-allauth` maintains `account_emailaddress`, `account_emailconfirmation`, `socialaccount_socialapp`, `socialaccount_socialaccount`, and `socialaccount_socialtoken`, each referencing `auth_user(id)` with `ON DELETE CASCADE`. Profile email updates via `/dashboard/settings/` or `PUT /api/auth/profile/` must synchronize the primary `account_emailaddress` row alongside `auth_user.email`.

## Cardinality & Cascading Rules

| Parent | Child | Relationship | `ON DELETE` Policy | Rationale |
|---|---|---|---|---|
| `auth_user` | `accounts_apikey` | `1:N` | `CASCADE` | Revokes and removes all developer credentials immediately on confirmed account deletion (`REQ-12`). |
| `auth_user` | `accounts_passwordresettoken` | `1:N` | `CASCADE` | Deletes unused or historical password reset tokens immediately when an account is deleted (`REQ-11`, `REQ-12`). |
| `auth_user` | `core_shortenedlink` | `1:N` (optional parent) | `CASCADE` | `owner_id` is nullable for anonymous guest links on `/` (`REQ-01`); owned links cascade-delete when a user deletes their account (`REQ-12`). |
| `auth_user` | `core_monthlylinkusage` | `1:N` | `CASCADE` | Enforces immutable UTC monthly link creation counters per user (`REQ-06`); deleted only on full account deletion (`REQ-12`). |
| `core_shortenedlink` | `analytics_clickevent` | `1:N` | `CASCADE` | Click telemetry belongs strictly to its target link; deleting a link removes its click history cleanly. |
| `auth_user` | `core_aiusagelog` | `1:N` (optional parent) | `SET NULL` | Severs user linkage on account deletion while preserving anonymous aggregate token, latency, and fallback telemetry (`NFR-06`, zero PII stored). |
| `auth_user` | `payments_subscription` | `1:1` | `CASCADE` | Subscription tier state has no meaning without its owning user (`REQ-07`, `REQ-12`). |
| `auth_user` | `payments_paymenttransaction` | `1:N` | `CASCADE` | Satisfies `REQ-12` confirmed account deletion cascade cleanup while keeping transaction uniqueness on `razorpay_order_id` and `razorpay_payment_id`. |
| `auth_user` | `token_blacklist_outstandingtoken` | `1:N` (optional parent) | `SET NULL` (SimpleJWT default) + explicit pre-delete purge | SimpleJWT defaults to `SET NULL`; account deletion view explicitly deletes `OutstandingToken` rows for the user before `user.delete()` so raw JWT strings are not retained. |
| `token_blacklist_outstandingtoken` | `token_blacklist_blacklistedtoken` | `1:1` | `CASCADE` | Removing an expired or purged outstanding token automatically cleans up its blacklist marker. |

---
*Last updated: 2026-11-30*
