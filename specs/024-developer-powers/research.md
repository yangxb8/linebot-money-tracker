# Research: Developer Powers

**Feature**: 024-developer-powers  
**Date**: 2026-12-01

## R1 — Where to store the developer mark and self-tier

**Decision**: New backend-only table `line_user_profiles` keyed by `line_user_id`, with `is_developer boolean NOT NULL DEFAULT false` and `usage_tier text NOT NULL DEFAULT 'free'` (`free` | `paid`).

**Rationale**:
- No existing “LINE user profile” or role table; `line_auth_identities` only covers web-linked users and is the wrong place for bot-only senders who still need tier/developer semantics later.
- `user_usage_summary.tier` is overwritten on every metering upsert today with hardcoded `'free'`; it is a monthly aggregate, not a durable preference.
- A dedicated profile row makes DB-patch grant/revoke and seed trivial and keeps Settings + bot on one source of truth.

**Alternatives considered**:
- Column on `line_auth_identities` only — rejects bot-known users without web login; Settings would work but seed/tier for pure bot users is awkward.
- Reuse `user_usage_summary.tier` alone — clobbered by current write path; month-bucketed PK is a poor fit for a durable preference.
- Supabase Auth app_metadata / custom claim — requires Auth Admin API on every grant; harder to seed from SQL UNION; diverges from “DB patch” ops model in the spec.

## R2 — Seed set for “all current LINE users”

**Decision**: One-time migration `INSERT … SELECT DISTINCT line_user_id FROM (` UNION of durable LINE-id sources `) ON CONFLICT DO UPDATE SET is_developer = true` (or insert-only for new keys). Primary sources: `line_auth_identities`, `tenant_chat_members`, `user_usage_summary`, `user_language_preferences`, plus distinct senders from `expenses.logged_by_line_user_id` / `expenses.line_user_id` when present.

**Rationale**: Spec requires everyone already in product data to become a developer once; UNION maximizes coverage without inventing users. After seed, absence of a profile row (or `is_developer=false`) means non-developer.

**Alternatives considered**:
- Seed only `line_auth_identities` — misses group members who never opened the web app.
- Application script instead of SQL migration — less reproducible across environments; migration matches project norms.

## R3 — Making paid tier actually affect limits

**Decision**: Add `get_paid_tier_limits()` / `get_limits_for_tier(tier)` in `services/usage_config.py` with env vars `USAGE_TIER_PAID_MONTHLY_TOTAL`, `USAGE_TIER_PAID_RECEIPT_MONTHLY` (and reuse rate/payload caps unless paid-specific envs are set). Bot usage gates read `line_user_profiles.usage_tier` for the billed `line_user_id` (default `free` if no row). Stop forcing `'free'` on `user_usage_summary` writes; stamp the resolved profile tier instead.

**Rationale**: Today every gate calls `get_free_tier_limits()` and ignores DB tier. Paid must be distinguishable for developer testing (spec assumption). High paid defaults (e.g. 10_000 / 5_000) enable ops without implying a sold plan.

**Alternatives considered**:
- Unlimited paid (skip checks) — harder to regress-test limit UX; prefer finite high caps.
- Stripe/App Store billing — explicitly out of scope.

## R4 — Web authorization for backend-only tables

**Decision**: Developer API routes: (1) `supabase.auth.getUser()` session, (2) resolve `line_user_id` via existing identity helpers, (3) require `line_user_profiles.is_developer`, (4) for report ops `assertTenantAccess(tenant_type, tenant_id)`, (5) mutate with `createAdminClient()` (service role) because `monthly_report_artifacts` and usage tables revoke `authenticated`.

**Rationale**: Matches existing lockdown pattern (settings/cron use session or service role deliberately). Never expose service role to the browser; never open RLS write policies on report artifacts for all authenticated users.

**Alternatives considered**:
- SECURITY DEFINER RPCs only — viable, but admin-client pattern already used in web for privileged ops and is easier to unit-test with mocks.
- Relax RLS on `monthly_report_artifacts` for authenticated — widens trust boundary beyond developers incorrectly if policies are tenant-only without developer check.

## R5 — Monthly report delete semantics

**Decision**: Delete = remove Storage object at `storage_path` (if any) + delete `monthly_report_artifacts` row for `(tenant_type, tenant_id, period_start)`. Do **not** delete `monthly_report_tips`. Concurrent prepare: delete ready/failed rows always; if status was `preparing`, still delete the row so a later ask creates a fresh prepare (document race: a late `mark_ready` for a deleted id should no-op or fail closed — implement by updating/deleting by primary key and ignoring missing rows).

**Rationale**: Spec wants prepare-again behavior; tips are independent once-per-period UX markers. Leaving tip rows avoids re-spamming tips when ops only needed a visual regen.

**Alternatives considered**:
- Soft-delete / tombstone column — more complex; unique key still blocks re-prepare unless status reset; hard delete is clearer for v1.
- Bot chat command to delete — out of scope (web Settings only).

## R6 — Settings UI placement

**Decision**: Conditional fourth item on `SettingsMenu` linking to `/settings/developer`, visible only when `GET /api/developer/me` reports `isDeveloper: true`. Page hosts tier control + monthly report list/delete for the currently selected tenant (and/or accessible tenants via existing tenant switcher).

**Rationale**: Spec asks for a special Developer settings section; existing menu pattern is the lowest-friction gate. Using selected tenant reuses `TenantProvider` without a parallel ledger picker unless list UX needs it.

**Alternatives considered**:
- Always show disabled Developer card — forbidden by spec (no placeholders for non-devs).
- Separate top-level nav item — clutters non-dev chrome.

## R7 — Test strategy

**Decision**:
- Web: `*.functional.test.ts` for `/api/developer/*` (403 non-dev, 403 bad tenant, 200 delete/tier); SettingsMenu unit or light component test for conditional link if practical.
- Bot: pytest for `get_limits_for_tier`, limiter headroom when profile is paid, repository delete clearing artifact.
- No mandatory new Playwright path that requires a live developer seed; keep signed-in smoke auth-gated.

**Rationale**: Constitution + AGENTS.md require suite expansion; fastest reliable layers are web functional + bot unit for this feature’s surfaces.
