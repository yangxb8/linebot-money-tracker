# Contract: Enqueue monthly report prepare

## Purpose

Define how the LINE ask path schedules durable preparation without starting a second conflicting job.

## Executor API (in-process)

```text
enqueue_monthly_report_prepare(
  artifact_id: str,
  tenant_type: str,
  tenant_id: str,
  period_start: date,
  period_end: date,
  data_fingerprint: str,
  style_fingerprint: str,
  language: str,
) -> EnqueueResult
```

`EnqueueResult`:
- `enqueued: bool` — true if a new task was created
- `coalesced: bool` — true if an equivalent in-flight task already existed
- `task_name: str` — idempotency key
- `mode: "cloud_tasks" | "inline"` — which executor ran

## Task name

```text
mr-prepare__{tenant_type}__{tenant_id}__{period_start}__{artifact_id}
```

Sanitize IDs to Tasks-allowed charset (replace unsafe chars). Max length per GCP Tasks limits; hash suffix if needed.

## Cloud Tasks create

- **Queue**: env `CLOUD_TASKS_QUEUE` in `CLOUD_TASKS_LOCATION` / project
- **HTTP method**: POST
- **URL**: `REPORT_WORKER_URL` (absolute HTTPS to `/internal/jobs/monthly-report-prepare`)
- **OIDC**: service account `CLOUD_TASKS_OIDC_SERVICE_ACCOUNT`, audience `WORKER_OIDC_AUDIENCE` (typically the Cloud Run URL)
- **Body**: JSON matching [worker-http.md](./worker-http.md) request schema
- **Dedup**: create with `name` = full task resource path ending in task name; on ALREADY_EXISTS → `coalesced=true`

## Inline mode

When Tasks env incomplete: call shared prepare function asynchronously or await under test harness; still return a synthetic `task_name`. Production Cloud Run MUST configure Tasks (fail closed on enqueue if misconfigured in prod — log error + mark_failed or leave preparing with stale restart).

## Ask-path sequencing

1. `upsert_preparing`
2. `enqueue_monthly_report_prepare`
3. Poll `get_artifact` until `ready`/`failed` or `SAME_TURN_BUDGET_SECONDS` elapsed
4. Reply deliver / preparing / failed text accordingly

## Non-goals

- Guaranteed delivery of LINE image without a later ask
- Cancelling an in-flight Tasks job from the chat UX (v1)
