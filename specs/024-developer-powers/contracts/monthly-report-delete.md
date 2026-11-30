# Contract: Monthly Report Delete

**Feature**: 024-developer-powers  
**Modules**: `services/monthly_report_repository.py`; web `DELETE /api/developer/monthly-reports`

## Preconditions

Caller is a developer and `can_access_tenant(tenant_type, tenant_id)` for the target ledger.

## Delete algorithm

Given `(tenant_type, tenant_id, period_start)`:

1. `get_artifact(...)` — if none, return not-found (web: 404).
2. If `storage_path` present, remove object from bucket `monthly-reports` (ignore already-missing object).
3. DELETE the `monthly_report_artifacts` row (match ledger + `period_start` or by `id`).
4. Clear any in-memory test store entry for that key.
5. Do **not** delete `monthly_report_tips` rows.

## Postconditions

- Subsequent `get_artifact` for that ledger/period returns none.
- Bot monthly-report ask for that period enters prepare path (same as first ask).
- Expense / budget / tip data unchanged.

## Concurrency

- Deleting `ready` / `failed`: straightforward.
- Deleting `preparing`: remove row; a late `mark_ready` for a missing id must not recreate a zombie without a new prepare upsert (fail closed / no-op on missing PK).
- Prefer unique key `(tenant_type, tenant_id, period_start)` so a new prepare upsert creates a fresh row after delete.

## Authorization matrix

| Actor | Personal ledger | Member group ledger | Non-member ledger |
| ----- | --------------- | ------------------- | ----------------- |
| Developer | allow | allow | deny |
| Non-developer | deny | deny | deny |
