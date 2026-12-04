# Tasks: Async Report Worker

**Input**: Design documents from `/specs/025-async-report-worker/`

**Prerequisites**: plan.md (required), spec.md (required), research.md, data-model.md, contracts/, quickstart.md

**Tests**: Included — spec FR-011, constitution Test-First Delivery, and AGENTS.md test-suite expansion require pytest unit coverage plus `tests/functional/bot/` journey updates for durable prepare / ask-again / coalesce / stale recovery / same-turn ready.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
- Include exact file paths in descriptions

## Path Conventions

- Bot services under `services/`; FastAPI entry `main.py`; tests under `tests/` and `tests/functional/bot/`
- Spec artifacts under `specs/025-async-report-worker/`

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Env contracts, dependency stubs, and module skeletons for jobs/Tasks

- [X] T001 Document Cloud Tasks / worker env vars (`CLOUD_TASKS_*`, `REPORT_WORKER_URL`, `WORKER_OIDC_AUDIENCE`, `REPORT_WORKER_SHARED_SECRET`) in `.env.example` and cross-link `specs/025-async-report-worker/quickstart.md`
- [X] T002 [P] Add `google-cloud-tasks` (or chosen client) to `requirements.txt` with version pin consistent with other Google libs
- [X] T003 [P] Create stub `services/cloud_tasks_client.py` with `create_http_task(...)` raising `NotConfigured` when env incomplete
- [X] T004 [P] Create stub `services/monthly_report_jobs.py` with `EnqueueResult` dataclass, `task_name_for_prepare(...)`, and `AsyncJobExecutor` protocol signatures per `contracts/cloud-tasks-enqueue.md`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared prepare extraction, executor implementations, worker auth + route registration — required before story wiring

**⚠️ CRITICAL**: No user-story ask-path refactor until this phase is complete

- [X] T005 Extract shared `run_monthly_report_prepare(...)` from `services/monthly_report.py` `_prepare_artifact` so webhook polling and worker call the same function (keep existing snapshot → fact pack → insight → visual → `mark_ready` / `mark_failed` behavior)
- [X] T006 Implement `InlineExecutor` in `services/monthly_report_jobs.py` that schedules/awaits `run_monthly_report_prepare` when Cloud Tasks is unset (local + tests)
- [X] T007 Implement `CloudTasksExecutor` in `services/monthly_report_jobs.py` using `services/cloud_tasks_client.py` with idempotent task names and ALREADY_EXISTS → coalesced per `contracts/cloud-tasks-enqueue.md`
- [X] T008 Implement `enqueue_monthly_report_prepare(...)` selector (Tasks if configured else Inline) returning `EnqueueResult` in `services/monthly_report_jobs.py`
- [X] T009 [P] Add worker auth helpers (OIDC verify + optional shared-secret fallback) in `services/report_worker_auth.py` (or adjacent module) per `contracts/worker-http.md`
- [X] T010 Register `POST /internal/jobs/monthly-report-prepare` in `main.py` calling auth → `run_monthly_report_prepare` with JSON body schema from `contracts/worker-http.md` (401/400/200/503 mapping)
- [X] T011 [P] Add optional artifact metadata helpers (`prepare_job_name` / `prepare_enqueued_at` or document `updated_at`-only stale) in `services/monthly_report_repository.py` + migration under `supabase/migrations/` if columns are added per `data-model.md`

**Checkpoint**: Enqueue + worker route + shared prepare exist; ask-path can be switched off `asyncio.shield`

---

## Phase 3: User Story 1 - Long report prep finishes after chat reply (Priority: P1) 🎯 MVP

**Goal**: Slow monthly-report asks enqueue a durable job; preparation completes without the webhook process staying alive; ask-again delivers the image

**Independent Test**: First slow ask → preparing text; after simulated worker completion → second ask delivers image; no reliance on shielded in-process task after return

### Tests for User Story 1

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [X] T012 [P] [US1] Add failing unit tests in `tests/test_monthly_report_jobs.py` for task naming, enqueue→`EnqueueResult`, and InlineExecutor invoking prepare
- [X] T013 [P] [US1] Add failing unit tests in `tests/test_monthly_report_request.py` for ask path: enqueue + poll timeout → preparing reply; no `asyncio.shield` background continuation after return
- [X] T014 [P] [US1] Extend failing functional coverage in `tests/functional/bot/test_monthly_report_journey.py` for preparing → (worker/inline completes) → ask-again delivers image

### Implementation for User Story 1

- [X] T015 [US1] Refactor `handle_monthly_report_ask` in `services/monthly_report.py` to `upsert_preparing` → `enqueue_monthly_report_prepare` → poll artifact ≤ `SAME_TURN_BUDGET_SECONDS` → deliver or preparing/ask-again; **remove** post-return `asyncio.shield` prepare continuation
- [X] T016 [US1] Ensure worker route path marks ready/failed via shared prepare and logs task/artifact ids in `main.py` / `services/monthly_report.py`
- [X] T017 [US1] Run `python -m pytest -q tests/test_monthly_report_jobs.py tests/test_monthly_report_request.py tests/functional/bot/test_monthly_report_journey.py` until US1 tests green

**Checkpoint**: MVP — durable slow-path prepare works with ask-again delivery

---

## Phase 4: User Story 2 - Fast path still feels instant (Priority: P1)

**Goal**: Ready reports and fast prepares still deliver in the same turn without forcing a second ask

**Independent Test**: Ready fingerprint match → same-turn image; prepare finishing within poll budget → same-turn image

### Tests for User Story 2

- [X] T018 [P] [US2] Add failing tests in `tests/test_monthly_report_request.py` asserting ready artifact short-circuits without enqueue; fast InlineExecutor completion within budget delivers image same-turn
- [X] T019 [P] [US2] Assert functional journey still same-turn delivers when prepare is instant in `tests/functional/bot/test_monthly_report_journey.py`

### Implementation for User Story 2

- [X] T020 [US2] Keep ready+fingerprint short-circuit before enqueue in `services/monthly_report.py`
- [X] T021 [US2] Tune poll loop (sleep interval / early exit on ready|failed) in `services/monthly_report.py` so sub-budget completes deliver same-turn without extra user ask
- [X] T022 [US2] Run targeted pytest for US2 cases until green

**Checkpoint**: No regression on warm/fast monthly-report asks

---

## Phase 5: User Story 3 - Failed or abandoned jobs do not trap the user (Priority: P2)

**Goal**: Failures and stale `preparing` rows are recoverable on the next ask

**Independent Test**: Failed artifact → re-ask starts new prepare; `preparing` older than threshold → restart rather than endless in-progress

### Tests for User Story 3

- [X] T023 [P] [US3] Add failing tests in `tests/test_monthly_report_request.py` for stale preparing restart (`PREPARING_STALE_SECONDS`) and failed → re-enqueue path
- [X] T024 [P] [US3] Add failing tests for worker hard-failure → `mark_failed` and 200 failed ack (no infinite Tasks poison) in `tests/test_monthly_report_jobs.py` or `tests/test_report_worker_route.py`

### Implementation for User Story 3

- [X] T025 [US3] Implement `_is_preparing_stale` / restart behavior in `services/monthly_report.py` + parse `updated_at` on `ArtifactRecord` in `services/monthly_report_repository.py` if missing on branch
- [X] T026 [US3] Map prepare exceptions to `mark_failed` + worker HTTP 200 failed vs 503 transient per `contracts/worker-http.md` in worker handler
- [X] T027 [US3] Handle missing artifact mid-flight as noop 200 in worker handler (`main.py`)
- [X] T028 [US3] Run US3 pytest until green

**Checkpoint**: Users recover from fail/stale without manual DB edits

---

## Phase 6: User Story 4 - Duplicate asks do not multiply work (Priority: P2)

**Goal**: Concurrent asks for the same ledger/period coalesce onto one preparation

**Independent Test**: Two enqueues with same task name → second coalesced; only one successful ready artifact

### Tests for User Story 4

- [X] T029 [P] [US4] Add failing tests in `tests/test_monthly_report_jobs.py` for ALREADY_EXISTS / coalesce (`enqueued=false`, `coalesced=true`) and single prepare invocation under double ask
- [X] T030 [P] [US4] Add failing request-level test that in-flight preparing (fresh) returns in-progress without second enqueue storm in `tests/test_monthly_report_request.py`

### Implementation for User Story 4

- [X] T031 [US4] Enforce idempotent Cloud Tasks names + coalesce handling in `services/cloud_tasks_client.py` / `CloudTasksExecutor`
- [X] T032 [US4] Keep fresh `preparing` short-circuit (in-progress reply, no re-enqueue) in `services/monthly_report.py` while stale still restarts
- [X] T033 [US4] Run US4 pytest until green

**Checkpoint**: Group double-asks do not double Gemini prepare cost

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Docs, ops, and full-suite confidence

- [X] T034 [P] Update `docs/ARCHITECTURE.md` §5.2 sequence (enqueue → worker → ask-again) and §7.2 deploy notes (Cloud Tasks, worker OIDC, restore CPU throttling after rollout)
- [X] T035 [P] Refresh `.cursor/rules/specify-rules.mdc` / `specs/025-async-report-worker/quickstart.md` with final env names and smoke steps if they drifted during implement
- [X] T036 Remove dead shield/background-only code paths and ensure no unsolicited LINE push on job complete in `services/monthly_report.py`
- [X] T037 Run full bot verification `python -m pytest -q` (include `tests/functional/bot/`) and fix regressions
- [X] T038 [P] Note production checklist: create Tasks queue, IAM `run.invoker`, deploy env, smoke LINE ask×2, then re-enable Cloud Run CPU throttling (ops; document outcome in PR description)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies
- **Foundational (Phase 2)**: Depends on Setup — **blocks all user stories**
- **US1 (Phase 3)**: Depends on Foundational — MVP
- **US2 (Phase 4)**: Depends on US1 ask-path refactor (same file) — prioritize after US1
- **US3 (Phase 5)**: Depends on Foundational; integrates with ask-path from US1
- **US4 (Phase 6)**: Depends on CloudTasksExecutor from Foundational + ask-path short-circuit
- **Polish (Phase 7)**: After desired stories complete

### User Story Dependencies

- **US1 (P1)**: After Foundational — no dependency on US2–4
- **US2 (P1)**: Builds on US1 enqueue/poll loop
- **US3 (P2)**: Can start after Foundational; best after US1 exists for restart semantics
- **US4 (P2)**: Can start after Foundational executor coalesce; ask-path short-circuit after US1

### Parallel Opportunities

- T001–T004 setup stubs in parallel
- T009 auth helpers parallel with T006–T008 once T005 extract lands
- Per-story test tasks marked [P] before their implementation
- T034 / T035 / T038 polish docs in parallel

---

## Parallel Example: User Story 1

```text
# After Foundational, launch US1 tests together:
Task: tests/test_monthly_report_jobs.py enqueue/inline failing tests
Task: tests/test_monthly_report_request.py poll-timeout preparing failing tests
Task: tests/functional/bot/test_monthly_report_journey.py preparing→ready failing tests

# Then implement ask-path refactor + worker logging; re-run pytest
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Phase 1 Setup  
2. Phase 2 Foundational  
3. Phase 3 US1 (durable prepare + ask-again)  
4. **STOP and VALIDATE** with functional journey  
5. Deploy/smoke before US2–4 polish if needed

### Incremental Delivery

1. Setup + Foundational → executors + worker route  
2. US1 → durable slow path (MVP)  
3. US2 → protect same-turn UX  
4. US3 → stale/fail recovery  
5. US4 → coalesce  
6. Polish → ARCHITECTURE + CPU throttling restore + full pytest

### Suggested MVP scope

**US1 only** (Phases 1–3): enough to stop forever-`preparing` in production once Tasks is wired.

---

## Notes

- [P] = different files, no incomplete dependencies
- Do **not** implement unsolicited image push
- Prefer InlineExecutor in CI; mock Cloud Tasks client unit tests for coalesce
- Commit after each story checkpoint when possible
