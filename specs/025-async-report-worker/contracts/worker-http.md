# Contract: Monthly report prepare worker HTTP

## Endpoint

`POST /internal/jobs/monthly-report-prepare`

Not registered for LINE clients. Must not be confused with `/callback`.

## Authentication

1. **Production**: Validate Google OIDC Bearer token from Cloud Tasks:
   - Issuer Google accounts
   - Audience = `WORKER_OIDC_AUDIENCE`
   - Email = expected Tasks invoker SA (optional allow-list env)
2. **Local/dev fallback** (only when explicitly enabled): header `X-Report-Worker-Secret` matching `REPORT_WORKER_SHARED_SECRET`
3. Missing/invalid auth → **401** (no prepare side effects)

## Request JSON

```json
{
  "job_type": "monthly_report_prepare",
  "artifact_id": "uuid",
  "tenant_type": "user|group|room",
  "tenant_id": "string",
  "period_start": "YYYY-MM-DD",
  "period_end": "YYYY-MM-DD",
  "data_fingerprint": "hex",
  "style_fingerprint": "hex",
  "language": "ja|en|zh|..."
}
```

Unknown `job_type` → **400**.

## Behavior

1. Load artifact by tenant + period (or id). If missing (deleted) → **200** with `{ "status": "noop_missing" }` (ack Tasks; do not retry forever).
2. If artifact already `ready` with matching fingerprints → **200** `{ "status": "already_ready" }`.
3. Otherwise run the shared monthly-report prepare pipeline (snapshot → fact pack → insight → base PNG → visual → Storage → `mark_ready`).
4. On hard failure after retries inside prepare → `mark_failed` → **200** `{ "status": "failed", "error_code": "..." }` so Tasks does not infinite-retry poison messages (transient infra errors may still return **503** to allow Tasks retry).

## Response

| HTTP | Meaning |
| ---- | ------- |
| 200 | Handled (ready / failed / noop / already_ready) |
| 401 | Auth failed |
| 400 | Bad payload |
| 503 | Transient; Tasks should retry |

## Timeouts

Cloud Tasks dispatch deadline and Cloud Run request timeout MUST exceed worst-case prepare (Gemini image chain + validation), e.g. ≥ 300s aligned with current Cloud Run `timeoutSeconds`.

## Observability

Log `artifact_id`, `task` name if present in headers (`X-CloudTasks-TaskName`), tenant keys, final status. Capture exceptions to Sentry with worker route tag.
