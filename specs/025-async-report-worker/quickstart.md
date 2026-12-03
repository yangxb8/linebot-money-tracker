# Quickstart: Async Report Worker

**Feature**: `025-async-report-worker`

## Local (inline executor)

No Cloud Tasks required.

```powershell
cd c:\Users\shaoy\dev\linebot-money-tracker
# Ensure GEMINI_API_KEY (+ Supabase if persisting artifacts)
python local_run.py --text "monthly report"
# Slow path: first reply may be preparing; run again:
python local_run.py --text "monthly report"
```

With Supabase configured, confirm `monthly_report_artifacts.status` moves `preparing` → `ready` (or `failed`) without leaving forever-preparing rows after a completed run.

## Unit / functional tests

```powershell
python -m pytest -q tests/test_monthly_report_jobs.py tests/test_monthly_report_request.py
python -m pytest -q tests/functional/bot/test_monthly_report_journey.py
```

Mocks: Tasks client / executor; Gemini; Supabase as in existing monthly-report tests.

## Production wiring (GCP)

1. Create Cloud Tasks queue (e.g. `monthly-report-prepare`) in the bot project/region.
2. Grant the Cloud Run runtime SA permission to enqueue tasks; grant Tasks SA `run.invoker` on the bot service.
3. Set env on Cloud Run (names per `.env.example`):
   - `CLOUD_TASKS_PROJECT` (or rely on `GOOGLE_CLOUD_PROJECT` / ADC default)
   - `CLOUD_TASKS_LOCATION`, `CLOUD_TASKS_QUEUE`
   - `CLOUD_TASKS_OIDC_SERVICE_ACCOUNT`
   - `REPORT_WORKER_URL` = `https://<service-url>/internal/jobs/monthly-report-prepare`
   - `WORKER_OIDC_AUDIENCE` = Cloud Run service URL (or configured audience)
   - Optional local-only: `REPORT_WORKER_SHARED_SECRET` + header `X-Report-Worker-Secret`
4. Deploy bot revision including worker route.
5. After verification, restore **CPU throttling** on Cloud Run (remove always-allocated CPU) and confirm slow reports still complete via Tasks.
6. Smoke: ask monthly report in LINE → preparing → wait → ask again → image. Check logs for enqueue + worker `already_ready`/`ready`.

## Ops checks

- Stuck preparing > ~90s: next ask should restart (stale) or show failure after worker `mark_failed`.
- Developer Settings → delete report still allows re-ask prepare.
- Sentry: worker 401s (auth misconfig) vs prepare/Gemini errors.
