# Research: Async Report Worker

**Feature**: `025-async-report-worker`  
**Date**: 2026-12-02

## 1. Durable queue vs in-process shielded task

**Decision**: Use **Google Cloud Tasks** HTTP targets against the existing Cloud Run bot service for production monthly-report preparation. Stop relying on `asyncio.create_task` + `asyncio.shield` after the webhook returns.

**Rationale**: Spec 022 deferred Cloud Tasks; production then hit stuck `preparing` when Cloud Run CPU-throttled / scaled to zero after the ~8s same-turn reply. Cloud Tasks retries and survives instance death; work is billed per task execution, not warm always-on CPU.

**Alternatives considered**:
- Keep `--no-cpu-throttling` + in-process background — works but costs idle CPU; rejected as long-term default.
- Pub/Sub push — viable; Cloud Tasks better for one-shot named idempotent tasks with schedule/retry.
- Separate worker Cloud Run service — cleaner isolation later; v1 keeps one service + internal route to reduce deploy surface.
- Supabase Edge Function worker — wrong runtime for existing Python prepare pipeline / Gemini client.

## 2. Same-turn delivery with a durable worker

**Decision**: **Enqueue-first, then poll** the artifact for up to `SAME_TURN_BUDGET_SECONDS` (~8s). If status becomes `ready`, deliver in-turn; else reply preparing/ask-again. Do **not** run a second parallel in-process full prepare that races the worker.

**Rationale**: Single writer to the artifact avoids double Gemini spend and mark_ready races (FR-006). Polling is simple and matches ask-again UX (FR-002).

**Alternatives considered**:
- Inline prepare with 8s timeout *and* enqueue on timeout — duplicates work if both continue.
- Always ask-again (never same-turn) — simpler but regresses SC-003 / User Story 2.
- Hold webhook open until job finishes (up to minutes) — breaks LINE reply latency / constitution Performance & Reliability.

## 3. Job identity and coalescing

**Decision**: Idempotent Cloud Tasks **task name** derived from `tenant_type`, `tenant_id`, `period_start`, and `artifact_id` (or data/style fingerprint suffix when re-prepare). Creating a task with the same name while one exists is a no-op / ALREADY_EXISTS → treat as coalesce. Artifact row remains source of truth for user-facing status.

**Rationale**: FR-006 without a heavy new job table for v1. Artifact already has preparing/ready/failed.

**Alternatives considered**:
- New `async_jobs` table as source of truth — useful later for multi-job-types/UI; optional additive column on artifact (`prepare_job_name`, `prepare_started_at`) is enough for v1 observability.
- Ignore duplicates and always enqueue — wastes quota and can interleave mark_ready.

## 4. Worker authentication

**Decision**: Cloud Tasks OIDC token to the Cloud Run service account; FastAPI worker route verifies OIDC audience/email (or shared HMAC secret as local/dev fallback only). Route is **not** LINE-signature authenticated and must not be publicly useful without the token.

**Rationale**: Trust boundary: webhook = LINE signature; worker = Tasks OIDC. Matches constitution secrets/security constraints.

**Alternatives considered**:
- Unauthenticated internal URL — unsafe on Cloud Run public HTTPS.
- Only VPC / ingress internal — good hardening later; OIDC is the v1 gate.

## 5. Local / test harness

**Decision**: When Cloud Tasks env is unset, use an **inline executor** (await prepare in-thread/async with same prepare function) for `local_run.py` and unit/functional tests. Tests mock the enqueue/dispatch boundary; functional journey still covers preparing → ask-again → ready.

**Rationale**: Spec assumption: local may run without production queue. Keeps pytest key-free with mocks.

## 6. Stale preparing and failures

**Decision**: Keep a **stale-preparing restart** threshold (~90s) as a safety net if a task is lost. Worker `mark_failed` on unrecoverable errors; next ask re-enqueues. Cloud Tasks retry policy for transient 5xx/timeouts with capped attempts.

**Rationale**: FR-007 / User Story 3. Stale restart alone was the interim fix; worker is primary, stale is backup.

## 7. CPU throttling ops

**Decision**: After worker is production default for slow prepares, **re-enable Cloud Run CPU throttling** (remove always-allocated CPU) unless another feature needs it. Document in ARCHITECTURE.

**Rationale**: Spec assumption and cost note from 2026-12 ops incident.

## 8. Architecture doc

**Decision**: Same implementation PR MUST update `docs/ARCHITECTURE.md` §5.2 sequence (enqueue → worker → ask-again) and §7.2 deploy notes (Cloud Tasks + worker auth; CPU throttling restored).

**Rationale**: New trust boundary + deployable interaction; architecture-docs gate.
