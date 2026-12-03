# Implementation Plan: Async Report Worker

**Branch**: `025-async-report-worker` | **Date**: 2026-12-02 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/025-async-report-worker/spec.md`

## Summary

Move long monthly-report preparation off the LINE webhook’s in-process background task onto a **durable Cloud Tasks → Cloud Run worker** path. The chat turn still answers within ~8s (same-turn image if the job finishes in time, else preparing/ask-again). Duplicate asks coalesce; failed/stale preparing can restart. Local/tests use an inline executor when Tasks is unset. Retire production reliance on `--no-cpu-throttling` once this path ships.

## Technical Context

**Language/Version**: Python 3.11+ (FastAPI LINE bot on Cloud Run)

**Primary Dependencies**: Existing `services/monthly_report*.py` prepare pipeline; `google-cloud-tasks` (or REST) client; Cloud Run OIDC verification for worker route; Supabase artifact repository + Storage

**Storage**: Existing `monthly_report_artifacts` (+ Storage `monthly-reports`); optional additive columns for job name / prepare timestamps — no new user-facing tables required for v1

**Testing**: `pytest` unit tests for enqueue coalesce, poll/same-turn, stale restart, worker auth reject; `tests/functional/bot/` journey preparing → ask-again → ready with mocked Tasks/executor; expand suite per AGENTS.md / constitution

**Target Platform**: Cloud Run bot (`line-bot`) + Cloud Tasks queue in the same GCP project; local console harness without Tasks

**Project Type**: Bot backend reliability / async job infrastructure (first consumer: monthly report)

**Performance Goals**:
- LINE reply path stays within existing ~8s same-turn budget (no unbounded wait)
- Worker may run tens of seconds to a few minutes for Gemini image restyle
- Duplicate asks for same ledger/period do not start parallel full prepares

**Constraints**:
- No unsolicited LINE image push on job complete (022/025)
- Worker endpoint must not accept anonymous public calls
- Single active preparation per ledger + period
- Must update `docs/ARCHITECTURE.md` in the same implementation PR
- Gemini metering / persona / i18n behavior unchanged inside prepare

**Scale/Scope**: Household LINE usage; one job type (`monthly_report_prepare`) in v1; one Tasks queue; one internal FastAPI route

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Compliance |
| --------- | ---------- |
| Code Quality & Maintainability | Extract enqueue + worker dispatch beside existing prepare; avoid duplicating snapshot/visual pipeline |
| Test-First Delivery | Unit + functional coverage for durable complete, coalesce, failure/stale, same-turn ready; suite expansion mandatory |
| User Experience Consistency | Preserve preparing / ask-again / same-turn copy via existing i18n keys |
| Performance & Reliability | Webhook stays bounded; durable job absorbs Gemini latency; retries + stale safety net |
| Observability & Feedback | Log enqueue, task name, worker start/end, mark_ready/fail; Sentry on worker failures |

**Gate**: PASS (pre-design)

**Post-design re-check**: PASS — adds Cloud Tasks + authenticated worker route (documented trust boundary); no change to report image product rules; architecture doc update required at implement.

## Architecture

```text
LINE webhook (/callback)
  → handle_monthly_report_ask
       → ready? deliver
       → preparing (fresh)? reply in-progress
       → preparing (stale)? treat as restartable
       → upsert_preparing
       → enqueue Cloud Task (idempotent name)  ──┐
       → poll artifact ≤ SAME_TURN_BUDGET         │
            ├─ ready → deliver image              │
            └─ else → preparing / ask-again text  │
                                                  ▼
Cloud Tasks queue (monthly-report-prepare)
  → POST /internal/jobs/monthly-report-prepare  (OIDC)
       → verify token
       → run existing prepare pipeline (_prepare_artifact)
       → mark_ready | mark_failed

Local / tests: AsyncJobExecutor inline (no Tasks) shares prepare function
```

## Project Structure

### Documentation (this feature)

```text
specs/025-async-report-worker/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── cloud-tasks-enqueue.md
│   └── worker-http.md
└── tasks.md                 # /speckit-tasks (not this command)
```

### Source Code (repository root)

```text
services/
├── monthly_report.py              # ask orchestration: enqueue + poll; remove shield-after-return
├── monthly_report_jobs.py         # NEW: task naming, enqueue, coalesce, executor protocol
├── monthly_report_repository.py   # optional job metadata columns; stale helpers
├── cloud_tasks_client.py          # NEW: thin Tasks create_task wrapper (env-gated)
main.py                            # register POST /internal/jobs/monthly-report-prepare
tests/
├── test_monthly_report_jobs.py
├── test_monthly_report_request.py  # update for enqueue/poll
└── functional/bot/test_monthly_report_journey.py
docs/ARCHITECTURE.md               # §5.2 + §7.2
.env.example                       # Tasks + worker auth env vars
```

**Structure Decision**: Extend the existing Python bot deployable; no new frontend surface. Queue is GCP Cloud Tasks; worker is an internal route on the same Cloud Run service.

## Complexity Tracking

| Violation | Why Needed | Simpler Alternative Rejected Because |
| --------- | ---------- | ------------------------------------ |
| Extra infra (Cloud Tasks) | Durable prepare after webhook return | In-process shield dies under CPU throttle / scale-to-zero; always-on CPU is a cost foot-gun |
| Internal worker HTTP route | Tasks needs an HTTP target | Separate microservice doubles deploy/ops for v1 household scale |

## Phase 0 / Phase 1 outputs

- [research.md](./research.md)
- [data-model.md](./data-model.md)
- [contracts/cloud-tasks-enqueue.md](./contracts/cloud-tasks-enqueue.md)
- [contracts/worker-http.md](./contracts/worker-http.md)
- [quickstart.md](./quickstart.md)

## Implementation notes (for `/speckit-tasks`)

1. Introduce `AsyncJobExecutor` protocol: `enqueue_monthly_report_prepare(...)` + `CloudTasksExecutor` / `InlineExecutor`.
2. Refactor `handle_monthly_report_ask` to upsert → enqueue → poll ≤8s → deliver or preparing text; delete `asyncio.shield` continuation after return.
3. Implement worker route calling shared `_prepare_artifact` (or extracted `run_monthly_report_prepare`).
4. Add stale-preparing restart if not already on main; align threshold with Tasks retry window.
5. Env: `CLOUD_TASKS_LOCATION`, `CLOUD_TASKS_QUEUE`, `CLOUD_TASKS_SERVICE_ACCOUNT`, `WORKER_OIDC_AUDIENCE` / `REPORT_WORKER_URL`, optional `REPORT_WORKER_SHARED_SECRET` for local.
6. Expand pytest + functional bot journey; update ARCHITECTURE; plan CPU-throttling restore in deploy notes.
7. Do not implement unsolicited LINE push.
