# Implementation Plan: Developer Powers

**Branch**: `cursor/developer-powers-fbed` | **Date**: 2026-12-01 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/024-developer-powers/spec.md`

## Summary

Add a per-LINE-user **developer** capability (DB-patch only, seeded for all currently known LINE users) that unlocks a web **Settings → Developer** section. Developers can (1) delete monthly report artifacts for ledgers they can access so the bot prepare path runs again, and (2) set their own effective usage tier to **free** or **paid** so metering honors paid limits without a billing product. Non-developers never see or invoke these controls.

## Technical Context

**Language/Version**: TypeScript/React (Next.js web under `web/`); Python 3.11+ (bot usage limiter); SQL (Supabase Postgres + Storage)

**Primary Dependencies**: Existing web settings stack (`SettingsMenu`, `requireSettingsUser`, tenant access helpers), Supabase admin client for backend-only tables, `monthly_report_repository` / Storage bucket `monthly-reports`, `usage_config` / `usage_limiter` / `usage_repository`

**Storage**: Supabase Postgres — new `line_user_profiles` (`line_user_id`, `is_developer`, `usage_tier`); existing `monthly_report_artifacts` + Storage objects; `user_usage_summary.tier` stamped from profile on metering writes

**Testing**: Web vitest functional tests for developer gate + APIs; Python pytest for paid/free limit resolution and report delete → prepare-again; optional bot functional coverage that paid tier changes headroom. Playwright: smoke that developer link stays behind auth (no live developer seed required in e2e if mocked). Expand suites per AGENTS.md / constitution.

**Target Platform**: Vercel Next.js dashboard + Cloud Run LINE bot + Supabase

**Project Type**: Web settings surface + shared Supabase backend + bot metering behavior change

**Performance Goals**:
- Developer Settings page loads profile + report list in &lt;2s under normal dashboard conditions
- Report delete completes (DB row + Storage object) before UI confirms success
- Tier switch affects the next inbound bot usage check (no multi-minute cache)

**Constraints**:
- No UI to grant/revoke developer; seed once; new users default non-developer
- Self-tier only; no changing other users’ tiers
- Report delete only for accessible ledgers; expense data untouched
- `monthly_report_artifacts` / `user_usage_summary` remain backend-only — web mutates via service-role after session + capability checks
- Paid is ops/testing tier (env-configured caps), not payment checkout
- Must update `docs/ARCHITECTURE.md` in the same implementation PR

**Scale/Scope**: Household operators; one Developer settings page; two mutating APIs; one migration+seed; bot reads profile tier on each usage gate

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Compliance |
| --------- | ---------- |
| Code Quality & Maintainability | New thin web lib + page; reuse settings auth and tenant access; bot changes localized to usage_config/limiter/repository + monthly_report_repository delete |
| Test-First Delivery | Web functional tests for gate/APIs; pytest for tier resolution + delete semantics; suite expansion required in implement PR |
| User Experience Consistency | Developer section hidden for non-devs; clear empty/delete confirm; tier control only free/paid |
| Performance & Reliability | Delete removes Storage + row; mid-prepare delete leaves prepare-again path; tier read on each gate |
| Observability & Feedback | Log developer actions (delete report, set tier) with line_user_id + ledger keys; API error codes for 403/404 |

**Gate**: PASS (pre- and post-design)

**Post-design re-check**: PASS — additive `line_user_profiles`; no new deployable; trust boundary documented (session + is_developer + tenant access + service role); architecture doc update required at implement time.

## Architecture

```text
LINE Login session
   │
   ▼
Settings hub
   ├─ existing items (always)
   └─ Developer item  ◄── only if line_user_profiles.is_developer
         │
         ▼
   /settings/developer
         ├─ GET  /api/developer/me          → { isDeveloper, usageTier }
         ├─ PUT  /api/developer/tier        → set own usage_tier free|paid
         ├─ GET  /api/developer/monthly-reports?tenant_type&tenant_id
         └─ DELETE /api/developer/monthly-reports  → delete artifact (+ Storage)

Bot inbound usage gate
   │
   ▼
resolve billing line_user_id
   → read line_user_profiles.usage_tier (default free)
   → get_limits_for_tier(tier)
   → has_quota_headroom / rate checks
```

## Project Structure

### Documentation (this feature)

```text
specs/024-developer-powers/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── developer-settings-api.md
│   ├── usage-tier-resolution.md
│   ├── monthly-report-delete.md
│   └── supabase-schema-delta.md
├── checklists/
│   └── requirements.md
└── tasks.md                 # /speckit-tasks (not created here)
```

### Source Code (repository root)

```text
supabase/migrations/YYYYMMDDHHMMSS_line_user_profiles_developer.sql
  # line_user_profiles + seed UNION of known line_user_id → is_developer=true
  # backend-only grants (service_role); optional SECURITY DEFINER read helpers

web/
├── src/app/(app)/settings/developer/page.tsx
├── src/components/settings/DeveloperSettings.tsx
├── src/components/settings/SettingsMenu.tsx          # conditional Developer link
├── src/app/api/developer/me/route.ts
├── src/app/api/developer/tier/route.ts
├── src/app/api/developer/monthly-reports/route.ts
├── src/lib/developer/
│   ├── server.ts          # requireDeveloper, profile read/write
│   ├── types.ts
│   └── client.ts
├── src/lib/i18n/messages.ts
└── src/app/api/developer/**/*.functional.test.ts

services/
├── usage_config.py              # get_paid_tier_limits + get_limits_for_tier
├── usage_limiter.py             # resolve limits from profile tier
├── usage_repository.py          # read/write profile tier; stop forcing free on stamp
├── line_user_profile_repository.py   # optional thin module
└── monthly_report_repository.py      # delete_artifact (+ storage remove)

tests/
├── test_usage_config.py         # paid vs free caps
├── test_usage_limiter.py        # profile tier affects headroom
└── test_monthly_report_repository.py  # delete clears ready artifact

docs/ARCHITECTURE.md             # developer mark, settings path, tier, report delete
```

**Structure Decision**: Extend existing monorepo (Next.js `web/` + Python bot services + Supabase migrations). No new deployable runtime.

## Implementation Approach

1. **Schema + seed**: Create `line_user_profiles`; seed distinct known `line_user_id` values with `is_developer=true`, `usage_tier='free'`; default for new inserts/absence = non-developer + free.
2. **Bot metering**: Add paid env caps; resolve effective tier from profile; use `get_limits_for_tier` everywhere free was hardcoded; stamp summary `tier` from profile.
3. **Report delete**: Repository delete (row + Storage + in-memory test store); web DELETE API with session + developer + `assertTenantAccess`.
4. **Developer Settings UI**: Gate menu item via `/api/developer/me`; page for tier radio/select + report list/delete for selected/accessible tenant.
5. **Tests + docs**: Functional/unit coverage; update `docs/ARCHITECTURE.md` and env examples for paid caps.

## Complexity Tracking

> No constitution violations requiring justification.
