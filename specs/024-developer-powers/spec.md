# Feature Specification: Developer Powers

**Feature Branch**: `cursor/developer-powers-fbed`

**Created**: 2026-12-01

**Status**: Draft

**Input**: User description: "i need a developer user type to have some super power i can think of below - add a special setting developer in settings to configure those - can delete monthly report that I created for me or my group - can change tier like free, paid for self - developer only configured via db patch, add all current line users as developers"

## Dependencies

- Reuses existing web **Settings** navigation and tenant selection (personal and group/shared ledgers the signed-in user can access).
- Reuses monthly expense report artifacts for personal and group/room ledgers (feature 022); deletion is a new developer-only capability on top of that store.
- Reuses the existing per-LINE-user usage/billing identity and free-tier metering concepts (feature 007); this feature introduces a developer-only way to switch the user’s effective tier between free and paid for testing and ops.
- Reuses LINE Login / dashboard identity so the signed-in person maps to a LINE user who may or may not be marked as a developer.

## Out of Scope (this feature)

- A public “become a developer” or invite flow in the product UI (grant/revoke is DB-patch only)
- Granting or changing **other people’s** tiers (only the signed-in developer’s own tier)
- Deleting expenses, budgets, categories, wish-list items, or other ledger data via developer tools
- A full paid subscription / billing / payment product (this feature only lets developers **force** free vs paid for themselves so paid-tier behavior can be exercised)
- Exposing developer tools inside the LINE bot chat (web Settings only in v1)
- Audit log / admin console for listing all developers (ops use DB inspection)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Developer sees a dedicated Settings section (Priority: P1)

A person signed into the web dashboard who is marked as a **developer** opens Settings and sees a distinct **Developer** section that non-developers never see. That section is the single place to use developer-only controls for this feature (tier switch and monthly-report deletion). A normal signed-in user who is not a developer sees the usual Settings items only—no empty developer placeholders, no disabled “coming soon” developer cards.

**Why this priority**: Discovery and access control for every other developer power hang on this gated surface.

**Independent Test**: Sign in as a developer and confirm Settings shows the Developer section; sign in as a non-developer and confirm it is absent.

**Acceptance Scenarios**:

1. **Given** a signed-in user marked as a developer, **When** they open Settings, **Then** they see a clearly labeled Developer section alongside existing settings entries.
2. **Given** a signed-in user who is not a developer, **When** they open Settings, **Then** they do not see the Developer section or any developer-only controls.
3. **Given** a developer, **When** they open the Developer section, **Then** they can reach the tier control and the monthly-report deletion control described in later stories.

---

### User Story 2 - Developer deletes a monthly report for a ledger they use (Priority: P1)

A developer needs to clear a monthly report that was generated for their **personal** ledger or for a **group/shared** ledger they participate in (for example after a bad generation, style change testing, or to force a fresh prepare). From the Developer settings area they choose an accessible ledger and a report period that has a stored report, confirm deletion, and the system removes that report so a later “monthly report” ask prepares again instead of reusing the deleted artifact.

**Why this priority**: Regenerating monthly reports safely is the primary operational superpower called out by the requester.

**Independent Test**: As a developer, delete an existing personal-ledger report and confirm a subsequent monthly-report request treats that period as not ready; repeat for a group ledger the developer belongs to; as a non-developer, confirm no delete control exists.

**Acceptance Scenarios**:

1. **Given** a developer with a stored monthly report for their personal ledger period P, **When** they delete that report from Developer settings, **Then** the report for that personal ledger and period is gone and asking the bot for that period’s report starts preparation again (does not resend the deleted image as if it were still ready).
2. **Given** a developer who is a member of group ledger G with a stored report for period P, **When** they delete G’s report for P from Developer settings, **Then** that group report is removed for the shared ledger (any member asking later gets a fresh prepare path).
3. **Given** a developer, **When** they attempt to delete a report for a ledger they cannot access, **Then** the system refuses and does not delete anything.
4. **Given** a non-developer, **When** they use Settings or any dashboard path, **Then** they have no way to delete monthly reports.
5. **Given** a developer selects a ledger/period with no stored report, **When** they try to delete, **Then** the system clearly indicates there is nothing to delete (no silent success).

---

### User Story 3 - Developer switches their own free/paid tier (Priority: P2)

A developer opens the Developer settings section and sets their **own** usage tier to **free** or **paid**. The change applies only to that developer’s LINE-user billing identity (not to other users). After switching to paid, subsequent usage checks for that person follow paid-tier rules; switching back to free restores free-tier rules. Non-developers cannot change tier and continue under the normal free-tier product behavior.

**Why this priority**: Needed to exercise paid-tier limits without a billing product, but secondary to report deletion and the gated settings surface.

**Independent Test**: As a developer, set tier to paid and confirm usage behavior follows paid rules; set back to free and confirm free rules return; as a non-developer, confirm no tier control and free behavior unchanged.

**Acceptance Scenarios**:

1. **Given** a developer currently on free, **When** they set their tier to paid in Developer settings, **Then** their own subsequent usage limiting follows paid-tier rules.
2. **Given** a developer currently on paid, **When** they set their tier to free, **Then** their own subsequent usage limiting follows free-tier rules again.
3. **Given** a developer changes their own tier, **When** another user’s usage is evaluated, **Then** that other user’s tier is unaffected.
4. **Given** a non-developer, **When** they use Settings, **Then** they see no control to change free/paid tier.

---

### User Story 4 - Developers are granted only by data patch; seed existing LINE users (Priority: P1)

Product operators mark people as developers by patching stored data—not through any in-app signup or Settings toggle that grants the role. Shipping this feature includes a one-time seed that marks **all currently known LINE users** in the product data as developers so today’s operators can use the new tools immediately. After that seed, any new LINE user is **not** a developer unless an operator patches them in. There is no Settings control to grant or revoke developer status.

**Why this priority**: Without a correct grant model and seed, the Settings section and powers cannot be used by the people who need them, and must not be self-service for everyone later.

**Independent Test**: After the seed, every previously known LINE user can open Developer settings; a newly created LINE user without a patch cannot; attempting to grant developer via UI finds no such control.

**Acceptance Scenarios**:

1. **Given** the feature’s one-time seed has run, **When** each LINE user who already existed in product data before the seed signs in, **Then** they are treated as a developer (Developer settings visible).
2. **Given** a LINE user who first appears only after the seed, **When** they sign in with no operator patch, **Then** they are not a developer.
3. **Given** any signed-in user, **When** they browse Settings, **Then** they cannot grant or revoke developer status for themselves or others through the UI.
4. **Given** an operator removes a user’s developer mark via data patch, **When** that user next uses Settings, **Then** the Developer section is hidden and developer actions are denied.

---

### Edge Cases

- What happens if a developer deletes a report while another member is mid-prepare for the same ledger/period? The delete wins for stored ready/failed artifacts; an in-flight prepare must not leave a “ready” artifact that ignores the delete—after delete, the next ask must be allowed to prepare cleanly (or clearly report failure and allow retry).
- What if the developer has access to many group ledgers? The delete UI must let them pick among ledgers they can access (or the currently selected tenant) without listing ledgers they cannot access.
- What if tier is switched mid-month after heavy free-tier usage? Paid rules apply going forward for that user; historical usage counts remain, but limit evaluation uses the new tier’s caps.
- What if a user’s developer mark is removed while they still have Developer settings open? Subsequent developer actions must fail authorization; refresh/navigation hides the section.
- What if a group report is deleted by one developer member? Other members simply experience “no ready report” / prepare-again behavior—no special notification required in v1.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST support a per-LINE-user **developer** mark that gates all developer-only capabilities in this feature.
- **FR-002**: System MUST allow operators to grant or revoke the developer mark only by patching stored data (no end-user UI to assign the role).
- **FR-003**: Shipping MUST include a one-time seed that marks every LINE user already present in product data at seed time as a developer.
- **FR-004**: After the seed, newly appearing LINE users MUST default to non-developer until an operator patches them.
- **FR-005**: Web Settings MUST show a Developer section if and only if the signed-in user is a developer.
- **FR-006**: Non-developers MUST NOT see developer controls and MUST NOT be able to invoke developer actions through the dashboard.
- **FR-007**: A developer MUST be able to delete a stored monthly report for their personal ledger for a chosen period.
- **FR-008**: A developer MUST be able to delete a stored monthly report for a group/shared ledger they can access for a chosen period.
- **FR-009**: After a successful delete, a subsequent monthly-report request for that ledger and period MUST behave as if no ready report exists (prepare path again).
- **FR-010**: The system MUST refuse monthly-report deletion for ledgers the developer cannot access.
- **FR-011**: A developer MUST be able to set their own effective usage tier to **free** or **paid** from Developer settings.
- **FR-012**: Tier changes made by a developer MUST apply only to that developer’s own billing identity, not to other users.
- **FR-013**: When a developer’s tier is paid, usage limiting for that person MUST follow paid-tier rules; when free, free-tier rules.
- **FR-014**: Non-developers MUST remain on normal free-tier product behavior with no self-serve tier switch.
- **FR-015**: Developer settings MUST NOT provide a control to grant or revoke the developer mark.

### Key Entities

- **Developer mark**: Per LINE user capability flag (developer vs not); assigned only by data patch / seed; drives Settings visibility and authorization for developer actions.
- **Usage tier (self)**: The developer’s own free vs paid setting that controls how their usage is limited; independent of other users; not a payment subscription record.
- **Monthly report artifact**: Stored monthly report for a ledger (personal or group/room) and period; deletable by a developer who can access that ledger.
- **Accessible ledger**: Personal ledger of the signed-in LINE user, or a group/room ledger they are allowed to use in the dashboard/bot today.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of seeded pre-existing LINE users can open Settings and see the Developer section on first sign-in after the feature ships (without any UI grant step).
- **SC-002**: In manual or automated checks, a non-developer never sees the Developer section and cannot complete a monthly-report delete or tier change (0 successful unauthorized actions).
- **SC-003**: A developer can delete a personal monthly report and, on the next monthly-report ask for that period, receive prepare-again behavior rather than the old image in under one normal ask cycle.
- **SC-004**: A developer can delete a group ledger monthly report they can access and any member’s later ask for that period follows prepare-again behavior.
- **SC-005**: A developer can switch own tier free → paid and paid → free, and a verification check shows usage limiting follows the selected tier within the next usage attempt after the change.
- **SC-006**: A newly appearing LINE user (after seed) does not see Developer settings until an operator patches them (0 false developer grants by default).

## Assumptions

- “Developer” is a **product capability flag on the LINE user**, not a separate login account or a rename of existing dashboard sign-in roles.
- “All current LINE users” means every distinct LINE user id already known in product data at seed time (identities, memberships, and other durable LINE-user records the product already keeps)—not anonymous strangers with no prior footprint.
- Developer tools live only under web **Settings → Developer** in v1 (not bot commands).
- Deleting a monthly report means removing the stored report for that ledger/period so the normal lazy prepare flow runs again; expense data for the month is untouched.
- “Reports I created for me or my group” is interpreted as reports for ledgers the developer can access (personal + member groups), because monthly reports are ledger-scoped shared artifacts rather than privately owned files per requester.
- Paid tier in this feature means **effective usage-limit tier for testing/ops**, not checkout, invoices, or App Store / Play billing.
- Paid-tier limit values may be configured by operators (environment/config) even if no customer-facing paid plan is sold yet; if no distinct paid caps exist yet, paid MUST still be distinguishable from free for developers (e.g. higher or unlimited caps suitable for testing).
- Group usage pooling continues to charge the asking member’s billing identity; a developer on paid only relaxes **their own** limits when they are the billed user.
- No in-app confirmation beyond a clear destructive confirm for report delete is required for tier switches.
- Revoking developer via DB patch is supported operationally; this feature does not build a revoke UI.
