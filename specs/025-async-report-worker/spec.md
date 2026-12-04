# Feature Specification: Async Report Worker

**Feature Branch**: `025-async-report-worker`

**Created**: 2026-12-02

**Status**: Draft

**Input**: User description: "create the Real async worker to handle long-lasting request like you mention, we need report generation there."

## Dependencies

- Builds on monthly expense report ask / lazy prepare / ask-again delivery (022) and visual fact-pack pipeline (023).
- Reuses existing ledger/tenant context, artifact readiness model (`preparing` / `ready` / failed), fingerprint refresh rules, and LINE monthly-report request category.
- Reuses developer delete-report tooling (024) so operators can clear artifacts; worker must tolerate delete-and-reask.

## Out of Scope (this feature)

- Changing what the monthly report image contains (charts, persona art, numbers) — content rules stay as in 022/023
- Unsolicited push of the finished report image into the chat when the job completes (v1 keeps ask-again / same-turn delivery semantics)
- Moving all bot work off the chat webhook (expense logging, wish list, tips remain on the interactive path)
- A general-purpose public job API for third parties
- Guaranteeing same-turn image delivery for every report (worker path is for work that outlives a normal chat reply)
- Web dashboard UI to monitor or cancel jobs (ops via existing logs / developer delete is enough for v1)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Long report prep finishes even after the chat reply (Priority: P1)

A user asks for a monthly report when generation needs more time than a normal conversational reply. The bot still answers quickly that preparation is underway (or delivers immediately if already ready). The heavy preparation continues as a **durable background job** that does not depend on the chat reply process staying alive. When the user asks again after the job succeeds, they receive the same single summary image they would have gotten from a healthy prepare today.

**Why this priority**: Today, in-process “continue after reply” can die when the chat process idles or scales down, leaving users stuck on “still preparing.” Durable completion is the core fix.

**Independent Test**: Trigger a first slow monthly-report ask; confirm a quick preparing / ask-again reply; wait past the point where an in-process background task would have been killed; ask again and receive a ready report image (or a clear failure) without needing operators to clear a stuck preparing state by hand.

**Acceptance Scenarios**:

1. **Given** no ready report for ledger L and period M and preparation needs more time than a normal reply, **When** the user first asks for that monthly report, **Then** the bot replies promptly that it is preparing and that they should ask again (and does not claim the image was already sent).
2. **Given** that first ask started preparation, **When** the chat reply finishes and the interactive session ends, **Then** preparation for L/M continues to completion (ready or failed) without requiring the original chat turn to stay open.
3. **Given** preparation for L/M has finished successfully via the background job, **When** the user asks for the monthly report again, **Then** the bot delivers the one summary image for L/M.
4. **Given** preparation for L/M is still running on the background job, **When** the user asks again, **Then** the bot says preparation is still in progress and invites them to ask again soon (no partial/broken image).

---

### User Story 2 - Fast path still feels instant (Priority: P1)

When the report is already ready (fingerprints match) or preparation finishes within the normal reply window, the user still gets the image in that same turn. Introducing the async worker MUST NOT force every ask through a mandatory second message when the report can be delivered immediately.

**Why this priority**: Same-turn delivery for warm/ready reports is existing product behavior users rely on; the worker is for the slow path, not a regression of the happy path.

**Independent Test**: Ask for a period that is already ready and confirm one-turn image delivery; ask for a period that can finish quickly enough for a normal reply and confirm same-turn delivery is still possible.

**Acceptance Scenarios**:

1. **Given** a ready report for L/M with unchanged data/style fingerprints, **When** the user asks for the monthly report, **Then** the bot delivers the image in that same turn without starting a new long job.
2. **Given** preparation can finish within the normal reply window, **When** the user first asks, **Then** the bot may still deliver the image in the same turn (worker or inline path is invisible to the user).

---

### User Story 3 - Failed or abandoned jobs do not trap the user (Priority: P2)

If background preparation fails, or a previous preparing state was abandoned before this feature, the next clear monthly-report ask starts a fresh preparation (or explains a transient failure) instead of looping forever on “still preparing.” Users and developers can recover without manual database edits in the common case.

**Why this priority**: Stuck preparing was the painful failure mode; recovery is required for trust even if less common than the happy path.

**Independent Test**: Simulate a failed background prepare and confirm a later ask can start again and eventually deliver or clearly fail; confirm a long-stuck preparing state is not treated as permanently in-progress forever.

**Acceptance Scenarios**:

1. **Given** background preparation for L/M failed, **When** the user asks for the monthly report again, **Then** the bot does not claim the report is ready with a broken image, and either starts a new preparation or gives a clear failure / try-again message.
2. **Given** an artifact has been marked preparing for longer than a reasonable in-flight window with no progress, **When** the user asks again, **Then** the system treats that state as recoverable (restart or fail-and-retry) rather than endless in-progress.
3. **Given** a developer deleted the report artifact for L/M, **When** a member asks for the monthly report again, **Then** preparation can start fresh via the async path.

---

### User Story 4 - Duplicate asks do not multiply work (Priority: P2)

If several members (or the same user) ask while one preparation job for L/M is already running, the system does not run redundant full preparations that fight each other. Users still get consistent in-progress or ready replies.

**Why this priority**: Group chats often get repeated asks; wasted duplicate jobs burn cost and can corrupt readiness.

**Independent Test**: Fire two monthly-report asks for the same L/M while the first job is running; confirm only one logical preparation completes and both asks get coherent in-progress or ready outcomes.

**Acceptance Scenarios**:

1. **Given** preparation for L/M is already in flight, **When** another ask for the same L/M arrives, **Then** the system does not start a second conflicting full preparation for the same artifact.
2. **Given** two asks during in-flight preparation, **When** the job finishes successfully, **Then** a subsequent ask delivers one consistent ready report for L/M.

---

### Edge Cases

- What happens when generation fails midway (model/quota/storage error)? Job ends as failed; user can ask again to retry.
- What happens if the user asks for a different period while another period’s job is running? Each ledger+period prepares independently; replies refer to the period being asked.
- What happens if expenses/budgets change after a job was queued but before it finishes? Fingerprint rules from the existing report feature still decide whether the finished artifact is acceptable or must refresh on a later ask.
- What happens if the interactive reply path and the worker both try to finish the same artifact? Exactly one successful ready outcome; no double-send requirement in v1 (ask-again still applies if the first turn already answered with preparing).
- How does local console harness behave? Local/dev can still prepare without the production queue when the queue is unavailable, as long as behavior is documented for developers (see Assumptions).

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST run monthly-report preparation that outlives the chat reply as a durable background job, so completion does not require the original conversational turn to remain active.
- **FR-002**: System MUST preserve existing monthly-report user-facing modes: deliver image same-turn when ready in time; otherwise acknowledge preparing and require ask-again for delivery of the image.
- **FR-003**: System MUST NOT send an unsolicited report image solely because a background job finished (v1).
- **FR-004**: When a user asks and a matching report is already ready, System MUST deliver it without enqueueing unnecessary new preparation.
- **FR-005**: System MUST record preparation progress in the existing report artifact lifecycle (`preparing` → `ready` or failed) so ask-again replies remain accurate.
- **FR-006**: System MUST ensure at most one active preparation job per ledger + report period at a time (duplicate asks coalesce onto the in-flight work).
- **FR-007**: System MUST allow a new preparation after failure, after developer delete, or after a preparing state that is no longer reasonably considered in-flight.
- **FR-008**: Background preparation MUST produce the same class of successful output as today’s report pipeline: one summary image stored for delivery, with insight/commentary and visual provenance consistent with current report rules.
- **FR-009**: Interactive chat handling MUST remain responsive: starting or checking a long report job MUST NOT force the user into an unbounded silent wait on the first reply.
- **FR-010**: System MUST support monthly-report generation as the first (v1) job type on the async worker; the design MUST leave room for additional long-running bot jobs later without changing the monthly-report ask UX.
- **FR-011**: Automated tests MUST cover: enqueue/coalesce on ask, ask-again while in flight, ready delivery after durable completion, failure/retry or stale-preparing recovery, and same-turn ready path without requiring a second ask.

### Key Entities

- **Report preparation job**: A durable unit of work to prepare one monthly report for a ledger and period; has identity, status (queued / running / succeeded / failed), and linkage to the report artifact.
- **Monthly report artifact**: Existing per-ledger, per-period report record (preparing / ready / failed) used for ask-again delivery and fingerprint refresh.
- **Ask context**: The LINE conversation + ledger + requested period that triggered preparation or delivery (not stored as a full chat transcript for v1 beyond what artifacts already need).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: After a slow first monthly-report ask, at least 95% of preparations that start successfully reach a terminal state (ready or failed) without requiring the original chat turn to stay open.
- **SC-002**: Users stuck in “still preparing” with no progress for more than 2 minutes can recover on the next ask (restart or clear failure) without manual database edits in the common case.
- **SC-003**: Ready-report asks still deliver the image in a single conversational turn at least as often as before this feature for unchanged data (no forced extra ask).
- **SC-004**: Duplicate asks for the same ledger/period while a job is running do not produce multiple successful competing ready artifacts for that period.
- **SC-005**: Support/ops incidents of “report preparing forever” drop materially after rollout (target: no recurring stuck-preparing reports for healthy environments in a two-week observation window).

## Assumptions

- Monthly report remains ask-driven; the new-period text tip from 022 is unchanged and does not start the worker.
- v1 job type is monthly report only; naming/structure should not preclude later job types (e.g. other heavy image or batch work).
- Same-turn delivery budget remains a short conversational window; anything slower uses preparing + ask-again.
- Failure messages stay user-friendly and persona/i18n consistent with existing bot copy patterns.
- Production uses a managed durable queue/worker appropriate to the existing bot host; local console may run preparation inline when that queue is not configured.
- Existing `--no-cpu-throttling` workaround for in-process background prepare can be retired once the durable worker path is the production default for slow prepares (ops decision at implement/deploy time).
- Fingerprint and visual fallback rules from 022/023 still apply inside the job; this feature moves *where* long prep runs, not *what* the report means.
