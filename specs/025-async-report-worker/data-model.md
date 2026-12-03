# Data Model: Async Report Worker

**Feature**: `025-async-report-worker`  
**Date**: 2026-12-02

## Entities

### Monthly report artifact (existing, extended)

Source of truth for user-facing readiness (unchanged product semantics).

| Field | Notes |
| ----- | ----- |
| id | UUID |
| tenant_type / tenant_id | Ledger key |
| period_start / period_end | Fiscal period |
| status | `preparing` \| `ready` \| `failed` (existing) |
| data_fingerprint / style_fingerprint | Refresh rules |
| storage_path / insight_text / snapshot_json | Ready payload |
| error_code | On failed |
| updated_at | Stale detection |
| prepare_job_name | **Optional new** text — last Cloud Tasks task name enqueued |
| prepare_enqueued_at | **Optional new** timestamptz — when job was enqueued |

**Validation**:
- At most one artifact row per `(tenant_type, tenant_id, period_start)` (existing uniqueness).
- `preparing` older than stale threshold without progress → restartable on next ask.

**Transitions**:

```text
(none) → preparing  (ask starts job)
preparing → ready   (worker success)
preparing → failed  (worker hard failure / exhausted retries)
failed|ready → preparing  (re-ask after fingerprint change, delete, or retry)
```

### Monthly report prepare job (logical)

Not necessarily a separate table in v1; represented by Cloud Tasks task + artifact fields.

| Attribute | Description |
| --------- | ----------- |
| job_type | `monthly_report_prepare` (v1 only; extensible string) |
| task_name | Idempotent Tasks name |
| artifact_id | Target artifact |
| tenant_type / tenant_id / period_start | Ledger + period |
| data_fingerprint / style_fingerprint | Copied into payload so worker prepares the intended version |
| language | Reply language for copy inside prepare |
| state | queued (Tasks) / running (worker entered) / terminal via artifact status |

**Coalesce rule**: Same `task_name` while in flight → no second full prepare.

### Ask context (ephemeral)

Webhook resolves period + fingerprints; not persisted beyond artifact/job payload. No chat transcript store for v1.

## Relationships

- One artifact ↔ zero or one active prepare job (coalesced).
- Worker updates only the artifact (and Storage) it was tasked with; ignores if artifact deleted mid-flight (log + exit success/no-op).

## Migration notes

Prefer additive nullable columns on `monthly_report_artifacts` if useful for ops; otherwise derive stale solely from `updated_at` + status. No RLS change: table remains backend/service-role oriented as today.
