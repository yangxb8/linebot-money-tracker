# Contract: Supabase Schema Delta

**Feature**: 024-developer-powers  
**Migration**: `supabase/migrations/YYYYMMDDHHMMSS_line_user_profiles_developer.sql` (timestamp assigned at implement)

## Table: line_user_profiles

```sql
CREATE TABLE line_user_profiles (
    line_user_id text PRIMARY KEY,
    is_developer boolean NOT NULL DEFAULT false,
    usage_tier text NOT NULL DEFAULT 'free'
        CHECK (usage_tier IN ('free', 'paid')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX idx_line_user_profiles_developer
    ON line_user_profiles (is_developer)
    WHERE is_developer = true;
```

## Grants / RLS

- `REVOKE ALL ON line_user_profiles FROM anon, authenticated;`
- Grant DML to `service_role` only (backend-only lockdown, same family as usage + monthly report tables).
- No end-user RLS policies that allow self-update of `is_developer`.

## Seed (same migration)

```sql
INSERT INTO line_user_profiles (line_user_id, is_developer, usage_tier)
SELECT DISTINCT u.line_user_id, true, 'free'
FROM (
    SELECT line_user_id FROM line_auth_identities WHERE line_user_id IS NOT NULL
    UNION
    SELECT line_user_id FROM tenant_chat_members WHERE line_user_id IS NOT NULL
    UNION
    SELECT line_user_id FROM user_usage_summary WHERE line_user_id IS NOT NULL
    UNION
    SELECT line_user_id FROM user_language_preferences WHERE line_user_id IS NOT NULL
    UNION
    SELECT logged_by_line_user_id FROM expenses WHERE logged_by_line_user_id IS NOT NULL
    UNION
    SELECT line_user_id FROM expenses WHERE line_user_id IS NOT NULL
) AS u
ON CONFLICT (line_user_id) DO UPDATE
SET is_developer = true,
    updated_at = now();
```

(Exact column availability for `expenses` must match live schema at implement time; omit legs that do not exist.)

## Unchanged tables

- `monthly_report_artifacts` — no new columns; delete operation only.
- `user_usage_summary` — no schema change; write path stamps `tier` from profile.
