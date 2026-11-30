# Data Model: Developer Powers

**Feature**: 024-developer-powers

## Entities

### LineUserProfile (new)

| Field | Type | Rules |
| ----- | ---- | ----- |
| `line_user_id` | text PK | LINE user id; billing + developer identity |
| `is_developer` | boolean NOT NULL DEFAULT false | Gates Developer Settings and developer APIs; patch/seed only |
| `usage_tier` | text NOT NULL DEFAULT `'free'` | `free` \| `paid`; developer may change own value via Settings |
| `created_at` | timestamptz | Default now() |
| `updated_at` | timestamptz | Bumped on change |

**Relationships**:
- 1:1 with conceptual LINE user (same id used in `line_auth_identities`, `tenant_chat_members`, usage tables).
- Referenced by web session via `current_line_user_id()` → profile lookup.
- Bot billing resolution uses `line_user_id` → `usage_tier` for limit selection.

**Validation**:
- `usage_tier` ∈ {`free`, `paid`}
- Missing profile ⇒ treat as `is_developer=false`, `usage_tier=free` (no auto-insert on first bot message unless metering/profile helpers choose lazy create with defaults)

**State transitions**:
- `is_developer`: false ↔ true only via SQL/ops patch (UI never writes this column).
- `usage_tier`: free ↔ paid via developer Settings API for **self** only; non-developers never mutate.

### MonthlyReportArtifact (existing, delete path added)

Unchanged columns from feature 022. New operations:

| Operation | Effect |
| --------- | ------ |
| Developer delete | Remove Storage object if `storage_path` set; DELETE row for ledger+`period_start` |
| After delete | `get_artifact` → none; next bot ask enters prepare path |

Tips (`monthly_report_tips`) are **not** deleted with the artifact.

### UserUsageSummary (existing, tier stamp semantics)

| Change | Detail |
| ------ | ------ |
| Read path for limits | Prefer `line_user_profiles.usage_tier`, not summary.tier alone |
| Write path | When recording usage, set `tier` to the billed user’s profile tier (do not hardcode `free`) |

## Seed

Migration inserts one `line_user_profiles` row per distinct known `line_user_id` with `is_developer = true`, `usage_tier = 'free'`.

Sources (UNION DISTINCT): at minimum
- `line_auth_identities.line_user_id`
- `tenant_chat_members.line_user_id`
- `user_usage_summary.line_user_id`
- `user_language_preferences.line_user_id`
- `expenses.logged_by_line_user_id` / `expenses.line_user_id` where not null

Post-seed: new LINE users without a profile (or with default false) are non-developers until patched.

## Access / lockdown

- Table grants: **service_role** (and postgres) only; revoke from `anon` / `authenticated` (same pattern as other backend-only tables).
- Web reads/writes via admin client after session + developer (+ tenant) checks.
- Bot reads/writes via existing service-role Supabase client.

## ER (delta)

```text
line_user_profiles
  line_user_id PK
  is_developer
  usage_tier

line_auth_identities.line_user_id ──► profiles (logical)
tenant_chat_members.line_user_id ──► profiles (logical)
user_usage_summary.line_user_id ──► profiles.usage_tier (limit resolution)
monthly_report_artifacts ── delete by developer with can_access_tenant
```
