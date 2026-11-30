# Tasks: Monthly Report Visual Redesign

**Input**: Design documents from `/specs/023-monthly-report-visual/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/

**Tests**: Included — FR-011, constitution Test-First Delivery, and AGENTS.md test-suite expansion require unit + `tests/functional/bot/` coverage for this user-facing redesign.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

- Bot services live under `services/` at repository root; tests under `tests/`
- Spec artifacts under `specs/023-monthly-report-visual/`

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Scaffold modules, i18n keys, and runtime font readiness for the visual redesign

- [X] T001 Create stub modules `services/monthly_report_fact_pack.py` and `services/monthly_report_visual.py` with public function signatures matching `specs/023-monthly-report-visual/contracts/`
- [X] T002 [P] Add localized chart-chrome i18n keys (`monthly_report_chart_budget_vs_actual`, `monthly_report_insights_heading`, `monthly_report_chart_spend`, generic category label) for `ja` / `en` / `zh` in `services/confirmation_i18n.py` (and persona variants in `services/persona_i18n.py` if required by project convention)
- [X] T003 [P] Ensure Cloud Run / container image installs a CJK-capable font package (e.g. `fonts-wqy-microhei` or Noto CJK) in the bot Dockerfile or equivalent deploy image definition; document the font path assumption in `specs/023-monthly-report-visual/quickstart.md` if paths differ by environment

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Authoritative Fact Pack + language-aware category names that every story consumes

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [X] T004 Implement language-aware `_category_name(..., language)` in `services/monthly_report_snapshot.py` using `name_ja` / `name_en` preference order from `specs/023-monthly-report-visual/data-model.md`; never return raw UUID/id as the primary label when any display name or generic i18n label is available
- [X] T005 Implement `ReportFactPack` dataclass + `build_report_fact_pack(...)` in `services/monthly_report_fact_pack.py` per `contracts/report-fact-pack.md` (localized title/period/chrome, numeric + display amounts, ≤3 categories, persona + severity fields, `schema_version`)
- [X] T006 [P] Extend `compute_style_fingerprint` (and callers) in `services/monthly_report_repository.py` / `services/monthly_report.py` to include `visual_pipeline_version` (e.g. `report_visual_v1`) so persona/language refreshes still invalidate correctly after the redesign
- [X] T007 [P] Write failing unit tests for fact-pack localization and non-UUID labels in `tests/test_monthly_report_fact_pack.py` and language preference cases in `tests/test_monthly_report_snapshot.py`

**Checkpoint**: Fact pack can be built from a fixture snapshot with correct language labels and yen display strings — user stories can proceed

---

## Phase 3: User Story 1 - Readable localized report text (Priority: P1) 🎯 MVP

**Goal**: Base report PNG shows fully readable text in the resolved reply language with human category names (no tofu/mojibake, no UUID fragments)

**Independent Test**: Render a Japanese fact pack to PNG and confirm period/category/insight glyphs are readable; repeat for English chrome + English category names

### Tests for User Story 1

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T008 [P] [US1] Extend `tests/test_monthly_report_render.py` with CJK glyph coverage assertions (Japanese sample strings must render with non-empty ink / no tofu) and assertions that labels are not UUID prefixes
- [X] T009 [P] [US1] Add unit cases that English `chart_chrome` / title strings appear when `language='en'` in `tests/test_monthly_report_render.py`

### Implementation for User Story 1

- [X] T010 [US1] Replace DejaVu-only `_font()` with CJK-first font resolver in `services/monthly_report_render.py` (Noto / WenQuanYi / Droid Sans Fallback, then Latin fonts)
- [X] T011 [US1] Refactor `render_report_png` / add `render_base_report_png(fact_pack, insight_text=...)` in `services/monthly_report_render.py` to draw only Fact Pack strings (localized title, period, category names, chart chrome, insights) and stop hard-coding English chrome / `[:10]` UUID-style truncation
- [X] T012 [US1] Thread reply `language` into snapshot category naming + fact-pack build call sites preparing for prepare wiring (helpers used by US1 tests) in `services/monthly_report_snapshot.py` and `services/monthly_report_fact_pack.py`
- [X] T013 [US1] Run `python3 -m pytest -q tests/test_monthly_report_render.py tests/test_monthly_report_fact_pack.py tests/test_monthly_report_snapshot.py` and fix until US1 tests are green

**Checkpoint**: Base PNG alone is readable and language-correct — MVP visual quality fix without LLM

---

## Phase 4: User Story 2 - Deterministic numbers from scripted fact pack (Priority: P1)

**Goal**: Every amount on the delivered image matches scripted Fact Pack whole-yen figures; LLM never owns arithmetic

**Independent Test**: Fixed expense/budget fixture → fact pack amounts equal ledger math; base (and later LLM) image key figures match the pack

### Tests for User Story 2

- [X] T014 [P] [US2] Add fact-pack numeric invariant tests in `tests/test_monthly_report_fact_pack.py` (display strings are pure functions of numeric fields; rebuild is stable)
- [X] T015 [P] [US2] Add render/visual helper tests in `tests/test_monthly_report_render.py` (and/or `tests/test_monthly_report_visual.py`) that extract or assert expected total/category yen integers from the base PNG path / validation helper against the fact pack

### Implementation for User Story 2

- [X] T016 [US2] Implement yen formatting helpers and `insight_facts` generation inside `services/monthly_report_fact_pack.py` so insights and charts share one numeric source
- [X] T017 [US2] Update `services/monthly_report_insights.py` to ground template/LLM insight prompts on the Fact Pack (names + amounts + insight_facts); keep template fallback; do not invent numbers
- [X] T018 [US2] Implement `validate_visual_numbers(fact_pack, png_bytes) -> bool` (or equivalent) in `services/monthly_report_visual.py` comparing key whole-yen figures to the image (vision extract stub-friendly for tests)
- [X] T019 [US2] Run `python3 -m pytest -q tests/test_monthly_report_fact_pack.py tests/test_monthly_report_render.py tests/test_monthly_report_visual.py` for US2 number-authority coverage

**Checkpoint**: Numbers are script-authoritative end-to-end on the base path; validation helper ready for LLM path

---

## Phase 5: User Story 3 - Eye-catching LLM visual matched to bot persona (Priority: P1)

**Goal**: Final image primarily from Gemini native image restyle of the base PNG, persona-aware, with retry + base fallback

**Independent Test**: Mock Gemini success → `visual_source=llm` and persona prompt inputs present; mock fail/validation fail → `visual_source=fallback` with base bytes

### Tests for User Story 3

- [X] T020 [P] [US3] Write `tests/test_monthly_report_visual.py` covering LLM success, validation failure → retry → fallback, and API error → fallback (Gemini mocked)
- [X] T021 [P] [US3] Add unit coverage that persona preset / emoji level / custom style / severity are included in the restyle prompt builder in `tests/test_monthly_report_visual.py`

### Implementation for User Story 3

- [X] T022 [US3] Add `generate_or_restyle_image(...)` (native `generate_content` image modalities + dedicated image model chain `gemini-3-pro-image` → `gemini-nano-banana-2.1` → `gemini-3.1-flash-image` → `gemini-2.5-flash-image`, env-overridable; do not reuse text flash chain) to `services/gemini_client.py`
- [X] T023 [US3] Implement `generate_report_visual(...)` in `services/monthly_report_visual.py` per `contracts/report-visual-pipeline.md` (metered `monthly_report_visual`, base PNG reference, locked fact list, one retry, fallback)
- [X] T024 [P] [US3] Register/meter operation `monthly_report_visual` in `services/usage_config.py` / `services/usage_metering.py` (and any operation allow-lists) alongside existing `monthly_report_insight`
- [X] T025 [US3] Persist `visual_source` / `visual_model` / pipeline version with artifact JSON in `services/monthly_report_repository.py` `mark_ready` (jsonb evolution preferred)
- [X] T026 [US3] Run `python3 -m pytest -q tests/test_monthly_report_visual.py` and fix until green

**Checkpoint**: Visual pipeline returns LLM or fallback PNG with provenance; persona inputs steer prompts

---

## Phase 6: User Story 4 - Preserve existing ask / prepare / tip experience (Priority: P2)

**Goal**: Wire new pipeline into prepare without regressing lazy prepare, same-turn/ask-again, tip, or delivery contracts

**Independent Test**: Existing functional monthly-report journey scenarios stay green; prepare uses fact pack + visual pipeline; no expense/wish side effects

### Tests for User Story 4

- [X] T027 [P] [US4] Update `tests/functional/bot/test_monthly_report_journey.py` to mock the new visual path (LLM + fallback) while asserting same-turn / preparing / tip / no ledger side effects still hold
- [X] T028 [P] [US4] Extend request/unit coverage in `tests/test_monthly_report_request.py` (and tip tests if needed) so prepare stores fact-pack-shaped snapshot metadata and delivers image bytes from the visual pipeline

### Implementation for User Story 4

- [X] T029 [US4] Rewire `_prepare_artifact` in `services/monthly_report.py` to: build snapshot → fact pack → insight → base PNG → `generate_report_visual` → upload/mark_ready with provenance (keep same-turn budget / tip / ask paths unchanged)
- [X] T030 [US4] Confirm `local_run.py` still prints `[monthly_report] image_path=...` for both LLM and fallback outcomes (adjust only if payload shape changes)
- [X] T031 [US4] Run `python3 -m pytest -q tests/functional/bot/test_monthly_report_journey.py tests/test_monthly_report_request.py tests/test_monthly_report_tip.py` and fix regressions

**Checkpoint**: Production ask flow unchanged; image content comes from the new pipeline

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Architecture docs, full suite, quickstart alignment

- [X] T032 [P] Update `docs/ARCHITECTURE.md` monthly-report flow (§5.2) and design-decision table for scripted fact pack + LLM restyle + CJK base fallback (architecture-docs gate)
- [X] T033 [P] Refresh `specs/023-monthly-report-visual/quickstart.md` with final env/font/model notes matching the implementation
- [X] T034 Run full bot suite `python3 -m pytest -q` and fix any fallout from the redesign
- [X] T035 Manual smoke via `python3 local_run.py --text "monthly report"` (and a Japanese ask) when `GEMINI_API_KEY` is available; save sample PNG under `/opt/cursor/artifacts/` for PR evidence

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — start immediately
- **Foundational (Phase 2)**: Depends on Setup — **BLOCKS** all user stories
- **US1 (Phase 3)**: Depends on Foundational — MVP readable base image
- **US2 (Phase 4)**: Depends on Foundational; strongest after US1 render exists (validation/render amount tests)
- **US3 (Phase 5)**: Depends on US1 base renderer + US2 validation helper
- **US4 (Phase 6)**: Depends on US1–US3 pipeline pieces to wire into prepare
- **Polish (Phase 7)**: Depends on US4 completion

### User Story Dependencies

- **US1 (P1)**: After Foundational — independently delivers readable localized base PNG
- **US2 (P1)**: After Foundational (+ US1 render for image assertions) — number authority + validation
- **US3 (P1)**: After US1 + US2 helpers — LLM visual + fallback
- **US4 (P2)**: After US3 — orchestration wiring + functional regression

### Within Each User Story

- Tests MUST be written and FAIL before implementation
- Helpers/models before services before prepare wiring
- Story complete before moving to the next priority where dependent

### Parallel Opportunities

- T002 / T003 in Setup
- T006 / T007 in Foundational (after T004–T005 interfaces exist)
- T008 / T009 (US1 tests); T014 / T015 (US2 tests); T020 / T021 (US3 tests); T027 / T028 (US4 tests)
- T024 metering can proceed beside T022–T023 once operation name is fixed
- T032 / T033 documentation in Polish

---

## Parallel Example: User Story 1

```bash
# Launch US1 tests together:
Task: "Extend tests/test_monthly_report_render.py with CJK glyph coverage"
Task: "Add English chrome cases in tests/test_monthly_report_render.py"

# Then implement font resolver + fact-pack-driven render sequentially (same file):
Task: "CJK font resolver in services/monthly_report_render.py"
Task: "render_base_report_png(fact_pack) in services/monthly_report_render.py"
```

## Parallel Example: User Story 3

```bash
# Tests in parallel:
Task: "tests/test_monthly_report_visual.py success/fallback cases"
Task: "persona prompt coverage in tests/test_monthly_report_visual.py"

# Implementation (mostly different files):
Task: "generate_or_restyle_image in services/gemini_client.py"
Task: "meter monthly_report_visual in services/usage_config.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup
2. Complete Phase 2: Foundational (fact pack + localized names)
3. Complete Phase 3: US1 CJK readable base PNG
4. **STOP and VALIDATE**: Japanese/English base images readable with human labels
5. Demo base PNG via harness even before LLM restyle

### Incremental Delivery

1. Setup + Foundational → Fact pack ready
2. US1 → Readable localized reports (fixes the reported mojibake)
3. US2 → Hard number authority + validation
4. US3 → Persona LLM visuals with safe fallback
5. US4 → Wire prepare + functional suite green
6. Polish → ARCHITECTURE.md + full pytest + sample artifact

### Parallel Team Strategy

1. Team completes Setup + Foundational together
2. After Foundational:
   - Dev A: US1 render/fonts
   - Dev B: US2 fact-pack invariants + validation helper (coordinate on shared test fixtures)
3. After US1+US2: US3 LLM visual, then US4 wiring

---

## Notes

- [P] tasks = different files, no dependencies on incomplete work
- Suggested MVP = **US1** (readable localized base image); ship US2–US4 before calling the redesign complete
- Do not change 022 tip / same-turn semantics in US4 except to call the new visual pipeline
- Architecture-doc update (T032) is mandatory in the implementation PR
- Total tasks: **35** (T001–T035)
