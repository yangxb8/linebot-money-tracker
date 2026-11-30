# Contract: Developer Settings API

**Feature**: 024-developer-powers  
**Surface**: Next.js App Router under `web/src/app/api/developer/`

All routes require a signed-in dashboard session. Developer-gated routes additionally require `line_user_profiles.is_developer = true` for the session’s LINE user. Missing profile ⇒ not a developer.

## GET `/api/developer/me`

Returns the signed-in user’s developer profile summary (safe for SettingsMenu gating).

**200**

```json
{
  "lineUserId": "Uxxxxxxxx",
  "isDeveloper": true,
  "usageTier": "free"
}
```

**401** — not signed in  
**200 with `isDeveloper: false`** — signed in but not a developer (do not 403; menu uses this to hide the link)

Notes:
- Non-developers may call this endpoint; it must not leak other users’ data.
- Does not create a profile row as a side effect of GET (absence ⇒ false/free).

## PUT `/api/developer/tier`

Sets **own** `usage_tier` only.

**Request**

```json
{ "usageTier": "paid" }
```

**200**

```json
{ "lineUserId": "Uxxxxxxxx", "usageTier": "paid" }
```

**400** — invalid tier  
**401** — not signed in  
**403** — not a developer  
**Upsert**: If developer has no profile row yet (edge), create with `is_developer=true` only when already verified developer via prior patch — prefer requiring an existing developer row; if seed always created rows for known users, upsert with `is_developer` unchanged / true.

Must never accept a body field that sets `isDeveloper`.

## GET `/api/developer/monthly-reports`

Lists stored monthly report artifacts for one accessible ledger.

**Query**: `tenantType`, `tenantId` (required)

**200**

```json
{
  "tenantType": "user",
  "tenantId": "Uxxxxxxxx",
  "reports": [
    {
      "periodStart": "2026-11-01",
      "periodEnd": "2026-11-30",
      "status": "ready",
      "preparedAt": "2026-12-01T00:00:00.000Z"
    }
  ]
}
```

**401** / **403** (not developer or cannot access tenant)

## DELETE `/api/developer/monthly-reports`

Deletes one artifact for an accessible ledger/period.

**Request**

```json
{
  "tenantType": "group",
  "tenantId": "Cxxxxxxxx",
  "periodStart": "2026-11-01"
}
```

**200**

```json
{ "deleted": true, "tenantType": "group", "tenantId": "Cxxxxxxxx", "periodStart": "2026-11-01" }
```

**404** — no artifact for that key (`deleted` must not be silent-true)  
**401** / **403** — auth / developer / tenant access failures

Side effects: remove Storage object when present; remove DB row; leave tips intact. See [monthly-report-delete.md](./monthly-report-delete.md).

## UI contract

- `SettingsMenu` shows Developer entry iff `isDeveloper === true`.
- `/settings/developer` redirects or shows not-found/forbidden UX if opened by non-developer (defense in depth; rely on API 403 for mutations).
- Tier control: free | paid.
- Report delete: confirm destructive action; refresh list after success.
