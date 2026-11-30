# Tasks: Developer Powers

**Input**: Design documents from `/specs/024-developer-powers/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/, quickstart.md

**Tests**: Included — constitution Test-First Delivery and AGENTS.md test-suite expansion require web `*.functional.test.ts` plus pytest coverage for developer gate, report delete, and tier resolution.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

- Web app under `web/`; bot services under `services/`; migrations under `supabase/migrations/`
- Spec artifacts under `specs/024-developer-powers/`

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Scaffold web/bot modules, types, and i18n keys for Developer Settings

- [X] T001 Create `web/src/lib/developer/types.ts` with `DeveloperProfile`, `UsageTier` (`free` | `paid`), and monthly-report list item types matching `contracts/developer-settings-api.md`
- [X] T002 [P] Add stub `web/src/lib/developer/server.ts` and `web/src/lib/developer/client.ts` exporting `requireDeveloper` / `fetchDeveloperMe` / `setDeveloperTier` / monthly-report helpers (signatures only)
- [X] T003 [P] Add Developer Settings i18n keys (menu label/hint, page title, tier labels, delete confirm/empty states) for `ja` / `en` / `zh` in `web/src/lib/i18n/messages.ts`
- [X] T004 [P] Create stub `services/line_user_profile_repository.py` with `get_profile`, `upsert_usage_tier`, `is_developer` helpers (in-memory test store pattern consistent with other repositories)

---

## Phase 2: Foundational (Blocking Prerequisites) — US4 seed + profile store

**Purpose**: `line_user_profiles` table, one-time developer seed, and shared auth helpers every story needs

**⚠️ CRITICAL**: No user story UI/API work can begin until this phase is complete

**Maps to**: User Story 4 (DB-patch-only grant + seed existing LINE users)

- [X] T005 Add migration `supabase/migrations/YYYYMMDDHHMMSS_line_user_profiles_developer.sql` creating `line_user_profiles` (`line_user_id`, `is_developer`, `usage_tier`, timestamps, CHECK on tier) per `contracts/supabase-schema-delta.md` and `data-model.md`
- [X] T006 Extend the same migration with REVOKE from `anon`/`authenticated`, service_role grants, and UNION DISTINCT seed setting `is_developer=true` for known LINE users (`line_auth_identities`, `tenant_chat_members`, `user_usage_summary`, `user_language_preferences`, expenses sender columns as available)
- [X] T007 Implement profile repository read/write against Supabase + memory store in `services/line_user_profile_repository.py` (default missing row ⇒ not developer, `usage_tier=free`)
- [X] T008 Implement `requireSettingsUser`-style helpers in `web/src/lib/developer/server.ts`: resolve session LINE user, load profile via admin client, `requireDeveloper()` for mutating routes, `getDeveloperMe()` for gate
- [X] T009 [P] Document ops grant/revoke SQL in `specs/024-developer-powers/quickstart.md` matching the live table (if drift from draft)

**Checkpoint**: Profiles table exists; seeded users are developers; web/bot can read `is_developer` / `usage_tier` — story work can proceed

---

## Phase 3: User Story 1 - Developer Settings section (Priority: P1) 🎯 MVP

**Goal**: Signed-in developers see Settings → Developer; non-developers never see it

**Independent Test**: Mock developer `GET /api/developer/me` → menu shows Developer; non-developer → hidden; `/settings/developer` reachable for developers

### Tests for User Story 1

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T010 [P] [US1] Add failing functional tests for `GET /api/developer/me` in `web/src/app/api/developer/me/me.functional.test.ts` (200 with `isDeveloper` true/false; 401 unauthenticated)
- [X] T011 [P] [US1] Add failing SettingsMenu / developer gate test (or thin component test) asserting Developer link renders only when `isDeveloper` in `web/src/components/settings/SettingsMenu.test.tsx` (or adjacent `*.test.tsx`)

### Implementation for User Story 1

- [X] T012 [US1] Implement `GET` handler in `web/src/app/api/developer/me/route.ts` per `contracts/developer-settings-api.md`
- [X] T013 [US1] Wire conditional Developer item in `web/src/components/settings/SettingsMenu.tsx` using `web/src/lib/developer/client.ts` (`fetchDeveloperMe`)
- [X] T014 [US1] Add page shell `web/src/app/(app)/settings/developer/page.tsx` + `web/src/components/settings/DeveloperSettings.tsx` (placeholder panels; deny/redirect UX if not developer)
- [X] T015 [P] [US1] Add AppShell / drawer title key for `/settings/developer` in `web/src/components/AppShell.tsx` (and related nav helpers if needed)
- [X] T016 [US1] Run `cd web && npm test` for US1 developer gate tests and fix until green

**Checkpoint**: MVP — developers discover Developer Settings; non-developers cannot see the entry

---

## Phase 4: User Story 2 - Delete monthly report (Priority: P1)

**Goal**: Developers delete stored monthly reports for accessible personal/group ledgers so the next ask prepares again

**Independent Test**: Delete ready artifact via API → repository `get_artifact` is none → bot ask path would prepare; non-dev / wrong tenant → 403; missing period → 404

### Tests for User Story 2

- [X] T017 [P] [US2] Add failing unit tests for `delete_artifact` in `tests/test_monthly_report_repository.py` (removes memory/storage path; tips untouched; missing → not found)
- [X] T018 [P] [US2] Add failing functional tests for list/delete in `web/src/app/api/developer/monthly-reports/monthly-reports.functional.test.ts` (200 delete, 404 empty, 403 non-dev, 403 inaccessible tenant)

### Implementation for User Story 2

- [X] T019 [US2] Implement `delete_artifact(tenant_type, tenant_id, period_start)` (+ Storage `.remove`) in `services/monthly_report_repository.py` per `contracts/monthly-report-delete.md`
- [X] T020 [US2] Implement list + delete helpers in `web/src/lib/developer/server.ts` using admin client after `requireDeveloper` + `assertTenantAccess`
- [X] T021 [US2] Implement `GET`/`DELETE` in `web/src/app/api/developer/monthly-reports/route.ts` per `contracts/developer-settings-api.md`
- [X] T022 [US2] Build report list + confirm-delete UI for selected tenant in `web/src/components/settings/DeveloperSettings.tsx` (empty state when no reports)
- [X] T023 [US2] Run `python3 -m pytest -q tests/test_monthly_report_repository.py` and `cd web && npm test` for US2 coverage until green

**Checkpoint**: Developers can clear a ledger/period report; prepare-again path is unblocked

---

## Phase 5: User Story 3 - Self free/paid tier (Priority: P2)

**Goal**: Developers set own usage tier; bot metering honors paid vs free limits; others unaffected

**Independent Test**: Set paid via API → limiter uses paid caps; set free → free caps; non-dev PUT → 403

### Tests for User Story 3

- [X] T024 [P] [US3] Add failing tests for `get_paid_tier_limits` / `get_limits_for_tier` in `tests/test_usage_config.py`
- [X] T025 [P] [US3] Add failing tests that profile `usage_tier=paid` changes headroom in `tests/test_usage_limiter.py` (and profile stamp on summary if covered in `tests/test_usage_repository.py`)
- [X] T026 [P] [US3] Add failing functional tests for `PUT /api/developer/tier` in `web/src/app/api/developer/tier/tier.functional.test.ts` (200 self update, 400 bad tier, 403 non-dev, never accepts `isDeveloper` body field)

### Implementation for User Story 3

- [X] T027 [US3] Add `get_paid_tier_limits` + `get_limits_for_tier` and paid env vars in `services/usage_config.py` per `contracts/usage-tier-resolution.md`; document defaults in `.env.example` and/or `web/.env.example` as appropriate
- [X] T028 [US3] Thread profile tier into `services/usage_limiter.py` and stop hardcoding free in `services/usage_repository.py` summary stamps (read/write via `line_user_profile_repository`)
- [X] T029 [US3] Implement `PUT` in `web/src/app/api/developer/tier/route.ts` (self-only) + client helper in `web/src/lib/developer/client.ts`
- [X] T030 [US3] Add free/paid control to `web/src/components/settings/DeveloperSettings.tsx` wired to the tier API
- [X] T031 [US3] Run `python3 -m pytest -q tests/test_usage_config.py tests/test_usage_limiter.py` and `cd web && npm test` for US3 until green

**Checkpoint**: Developers can flip own tier; metering behavior follows selection

---

## Phase 6: User Story 4 - Verify patch-only grant semantics (Priority: P1)

**Goal**: Confirm no UI grants developer; seed/defaults match spec; revoke via SQL hides Developer section

**Independent Test**: No Settings control writes `is_developer`; new user without profile is non-dev; SQL revoke hides menu

### Tests / verification for User Story 4

- [X] T032 [P] [US4] Add assertion(s) that developer APIs and `DeveloperSettings` never expose grant/revoke of `isDeveloper` (functional or component test under `web/src/`)
- [X] T033 [US4] Add unit coverage that missing profile ⇒ not developer / free in `tests/test_line_user_profile_repository.py` (or extend existing profile tests)
- [X] T034 [US4] Cross-check migration seed SQL against live column names and note apply steps in `specs/024-developer-powers/quickstart.md`

**Checkpoint**: Grant model matches FR-002–FR-004 / US4 acceptance scenarios

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Architecture docs, env contracts, and full-suite confidence

- [X] T035 [P] Update `docs/ARCHITECTURE.md` for developer mark, Settings → Developer, self-tier, report delete, and trust boundary (session + developer + tenant + service role)
- [X] T036 [P] Add/adjust paid-tier env documentation in root `.env.example` (and bot deploy docs if present) for `USAGE_TIER_PAID_*`
- [X] T037 [P] Ensure SettingsMenu / Developer copy has no grant-role controls; spot-check i18n keys in `web/src/lib/i18n/messages.ts`
- [X] T038 Run full verification: `python3 -m pytest -q`, `cd web && npm test`, and `cd web && npx playwright test` (auth smoke still green)
- [X] T039 Walk `specs/024-developer-powers/quickstart.md` scenarios and fix doc drift

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — start immediately
- **Foundational (Phase 2)**: Depends on Setup — **BLOCKS** all user stories (schema + seed + shared auth)
- **US1 (Phase 3)**: After Foundational — MVP Settings gate
- **US2 (Phase 4)**: After Foundational; UI integrates into US1 Developer page (can start APIs in parallel with US1 UI polish)
- **US3 (Phase 5)**: After Foundational; tier UI shares Developer page with US1/US2
- **US4 (Phase 6)**: Mostly verified by Foundational + negative tests; run after US1 APIs exist
- **Polish (Phase 7)**: After desired stories complete

### User Story Dependencies

- **US1 (P1)**: After Phase 2 only — MVP
- **US2 (P1)**: After Phase 2; reuses Developer page from US1 (page shell can be minimal)
- **US3 (P2)**: After Phase 2; independent of US2 APIs
- **US4 (P1)**: Seed in Phase 2; verification tasks after US1 gate exists

### Parallel Opportunities

- T001–T004 (setup stubs/i18n) in parallel
- T010–T011 (US1 tests) in parallel; T017–T018 (US2 tests); T024–T026 (US3 tests)
- After Phase 2: US2 repository delete (T019) can proceed in parallel with US1 menu/page (T013–T014)
- US3 bot metering (T027–T028) can proceed in parallel with US2 web delete UI
- T035–T037 polish docs in parallel

---

## Parallel Example: User Story 1

```bash
# Tests first:
Task: "Functional tests for GET /api/developer/me in web/src/app/api/developer/me/me.functional.test.ts"
Task: "SettingsMenu developer gate test in web/src/components/settings/SettingsMenu.test.tsx"

# Then implementation:
Task: "Implement GET web/src/app/api/developer/me/route.ts"
Task: "Conditional Developer link in web/src/components/settings/SettingsMenu.tsx"
Task: "Developer page shell in web/src/app/(app)/settings/developer/page.tsx"
```

---

## Parallel Example: User Story 2 + 3 after foundation

```bash
# Parallel tracks:
Task: "delete_artifact in services/monthly_report_repository.py"
Task: "get_paid_tier_limits in services/usage_config.py"
Task: "US2 functional tests in web/src/app/api/developer/monthly-reports/monthly-reports.functional.test.ts"
Task: "US3 functional tests in web/src/app/api/developer/tier/tier.functional.test.ts"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1 Setup
2. Complete Phase 2 Foundational (migration + seed + `requireDeveloper`)
3. Complete Phase 3 US1 (me API + Settings gate + page shell)
4. **STOP and VALIDATE**: Developer vs non-developer menu visibility
5. Demo gated Settings entry

### Incremental Delivery

1. Setup + Foundational → profiles + seed ready
2. US1 → Developer Settings visible (MVP)
3. US2 → Report delete usable
4. US3 → Self tier free/paid
5. US4 verification + Polish (`docs/ARCHITECTURE.md`, full suites)

### Suggested MVP scope

**US1 only** (plus Foundational seed/profile): Settings → Developer visible exclusively to developers.

---

## Notes

- [P] tasks = different files, no incomplete-task dependencies
- Never add UI to set `is_developer` (FR-015 / US4)
- Apply migration to the target Supabase project before live quickstart checks
- Update `docs/ARCHITECTURE.md` in the same implementation PR (architecture-docs gate)
- Commit after each task or logical group
