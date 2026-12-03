# System Architecture

Guide for new engineers: what this system is, how the LINE bot and web dashboard fit together, and the design choices that keep them coherent.

**Related docs:** [root README](../README.md) (quick start) · [local setup](../specs/003-local-dev-setup/quickstart.md) · [web dashboard](../specs/009-expense-web-dashboard/quickstart.md) · [AGENTS.md](../AGENTS.md) (Cloud/agent gotchas) · [constitution](../.specify/memory/constitution.md)

**Maintenance:** Agents and humans must update this document in the same PR when a change impacts architecture (deployables, auth/RLS, schema/tenant model, primary flows, or design decisions). See [`.cursor/rules/architecture-docs.mdc`](../.cursor/rules/architecture-docs.mdc) and AGENTS.md “Architecture doc sync.”

---

## 1. System overview

**linebot-money-tracker** is a household expense tracker with two user surfaces and one shared backend:

| Surface | Stack | Role |
| ------- | ----- | ---- |
| **LINE bot** | Python 3.11+, FastAPI, LINE Messaging API, Gemini | Fast capture: text, receipt photos, reply-edits, wish-list proposals, monthly report images |
| **Web dashboard** | Next.js 15 (App Router), React 19, Vercel | Browse/edit expenses, budgets, categories, settings, wish list, periodic expenses |
| **Shared backend** | Supabase (Postgres + Auth + RLS + Edge Functions) | Source of truth for ledgers, auth identity bridge, cron |

Users log spending in LINE (or the console harness). Confirmations become **reply anchors** so quoted replies can edit, categorize, delete, or confirm wish-list adds. The web app is the management surface for the same tenant-scoped data.

### High-level features

- **Expense capture** — free-form text and receipt images → structured line items with amount, date, merchant, category
- **Reply edits** — quote the bot confirmation to change amount/category/date, soft-delete, restore, or bulk-recategorize
- **Wish list** — “want to buy” proposals with budget-impact preview; confirm in chat or manage/execute in the web app
- **Monthly expense report** — dedicated `monthly_report` intent returns one PNG (budget vs actual + commentary) for a fiscal period; lazy prepare with same-turn delivery or ask-again; once-per-conversation new-period tip (text only)
- **Multi-tenant ledgers** — personal (`user`) and shared (`group` / `room`) ledgers with membership
- **Categories & memory** — two-level tenant taxonomy (lazy-copied from templates); merchant/item memory improves future categorization
- **Budgets & pace** — monthly total / L1 / L2 budgets; bot always warns on overspend; optional per-category pace-ahead (too-fast) warnings (default off); wish-list remaining budget always shown
- **Periodic expenses** — scheduled recurring charges materialized into `expenses` via cron/Edge Function
- **Bot behavior settings** — reply language, persona, emoji level, confirmation detail (set in web, honored in bot)
- **Developer powers** — DB-patch-only per-LINE-user `is_developer` mark; Settings → Developer (gated) can delete monthly report artifacts for accessible ledgers and set **own** usage tier `free`/`paid` for metering tests (no billing product)
- **LLM metering** — free/paid tier quotas (effective tier from `line_user_profiles`), rate limits, and group quota pooling
- **Dashboard auth** — LINE Login / LIFF → Supabase Auth session → RLS-scoped data access

---

## 2. How to read the architecture

For onboarding, prefer this order:

1. **Container diagram** (this section) — who talks to whom
2. **Auth model** (§3) — why bot and web use different credentials
3. **Data model** (§4) — tenant key and core tables
4. **Sequence diagrams** (§5) — expense log, reply-edit, web login
5. **Design decisions** (§6) — why it is shaped this way

Mermaid renders in GitHub and most Markdown previews. Spec Kit feature folders under `specs/` hold deeper plans per feature.

### 2.1 Container diagram (system at a glance)

```mermaid
flowchart TB
  subgraph Users
    U[LINE user]
    B[Browser / LIFF]
  end

  subgraph LINE["LINE Platform"]
    MSG[Messaging API]
    LOGIN[LINE Login / LIFF]
  end

  subgraph Bot["LINE Bot — Cloud Run"]
    API["FastAPI main.py\nPOST /callback"]
    SVC["services/\nmessage_handler, intent,\ncategorize, reply_edit,\nmonthly_report, …"]
    GEM_WRAP["MeteredGeminiClient"]
    LOCAL["local_run.py\nconsole harness"]
  end

  subgraph Web["Web Dashboard — Vercel"]
    NEXT["Next.js App Router\npages + Route Handlers"]
    MW["Middleware\nsession refresh"]
    ADMIN["Admin client\nservice role — auth bridge / cron /\ndeveloper profile + report delete"]
  end

  subgraph AI["Google"]
    GEMINI[Gemini API]
  end

  subgraph Supa["Supabase — household"]
    PG[(Postgres + RLS)]
    AUTH[Supabase Auth]
    STORE["Storage\nmonthly-reports (private)"]
    EDGE["Edge Function\nprocess-periodic-expenses"]
    CRON[pg_cron]
  end

  U --> MSG
  MSG -->|webhook X-Line-Signature| API
  API --> SVC
  SVC --> GEM_WRAP
  GEM_WRAP --> GEMINI
  SVC -->|service role| PG
  SVC -->|PNG upload / signed URL| STORE
  API -->|reply text + ImageMessage| MSG
  LOCAL --> SVC

  B --> LOGIN
  B --> NEXT
  LOGIN -->|OAuth / ID token| NEXT
  NEXT --> MW
  NEXT -->|anon + user JWT| PG
  NEXT --> AUTH
  ADMIN -->|service role| AUTH
  ADMIN -->|service role| PG
  CRON --> EDGE
  EDGE -->|service role| PG
```

### 2.2 Logical components (bot vs web)

```mermaid
flowchart LR
  subgraph BotRuntime["Bot process"]
    WH[Webhook / local_run]
    MH[message_handler]
    AI[ai_assist / intent / categorize]
    RE[reply_edit / wish_list]
    MR[monthly_report\nperiod / snapshot / render]
    REPO[expense / confirmation /\nusage / report repositories]
    WH --> MH
    MH --> AI
    MH --> RE
    MH --> MR
    MH --> REPO
  end

  subgraph WebRuntime["Web process"]
    UI[App pages]
    RH[API route handlers]
    TEN[TenantProvider]
    UI --> RH
    UI --> TEN
    RH --> SB[(Supabase client)]
  end

  REPO --> DB[(Postgres)]
  SB --> DB
```

---

## 3. Authentication and authorization

Two different trust models share the same Postgres data.

### 3.1 LINE bot (Messaging API)

| Concern | Mechanism |
| ------- | --------- |
| **Inbound authenticity** | `X-Line-Signature` verified with `LINE_CHANNEL_SECRET` via LINE `WebhookParser` |
| **Outbound** | `LINE_CHANNEL_ACCESS_TOKEN` for replies and content fetch |
| **Database** | **Service role** only (`SUPABASE_SERVICE_ROLE_KEY`) — bypasses RLS |
| **User identity** | LINE `userId` / `groupId` / `roomId` from the event source → `TenantContext` |

The bot never uses the anon key. It is a trusted backend: it must enforce its own tenant scoping in application code when writing rows.

### 3.2 Web dashboard (LINE Login → Supabase Auth)

```mermaid
sequenceDiagram
  participant Browser
  participant Next as Next.js API
  participant LINE as LINE Login
  participant Admin as Supabase Admin<br/>service role
  participant Auth as Supabase Auth
  participant PG as Postgres RLS

  Browser->>Next: GET /api/auth/line/login
  Next->>LINE: OAuth authorize
  LINE->>Next: callback + code
  Next->>LINE: exchange code, verify ID token
  Note over Next: profile.sub = LINE user id
  Next->>Admin: create/find auth user<br/>email line-{id}@users.line.local
  Next->>Admin: upsert line_auth_identities
  Next->>Auth: magic-link OTP → SSR cookies
  Browser->>Next: authenticated page / API
  Next->>PG: anon client + user JWT
  PG->>PG: current_line_user_id()<br/>can_access_tenant(...)
```

Important constraints:

- **LINE Login and Messaging API must be under the same LINE provider** so `profile.sub` matches webhook `userId`s.
- Browser data access uses the **anon key + user session**; RLS is the authorization boundary.
- **Service role** on the web side is limited to server routes that need it: auth bridge, periodic cron helper — never shipped to the client.

### 3.3 RLS access model

Central helper: `can_access_tenant(tenant_type, tenant_id)`

- Personal: `tenant_type = 'user'` and `tenant_id = current_line_user_id()`
- Shared: membership row in `tenant_chat_members` for that group/room

| Data | Web (authenticated) | Bot (service role) |
| ---- | ------------------- | ------------------ |
| `expenses`, categories, budgets, settings, wish list, periodic schedules | RLS via `can_access_tenant` | Full access; app scopes writes |
| `line_auth_identities` | Select own row | N/A / admin bridge |
| Confirmation anchors, inbound messages, reply audits, LLM usage, category memory | **Denied** (backend-only lock-down) | Service role CRUD |
| `line_user_profiles` | **Denied** (backend-only); web reads/writes only via Route Handlers + service role after session + `is_developer` checks | Service role CRUD |
| `monthly_report_artifacts` | **Denied** to browser JWT; developers delete via `/api/developer/monthly-reports` (session + developer + `can_access_tenant` + service role) | Service role CRUD |

Soft-delete is the delete model for expenses (`deleted_at`); web “delete” is an update under RLS. Developer mark is never writable from Settings UI (SQL/ops patch only).

### 3.4 Tenant switching (web)

After login, the dashboard loads the personal tenant plus group/room tenants from membership. The selected tenant is stored in `localStorage` (`TenantProvider`). All list/mutation APIs are tenant-scoped.

---

## 4. Data structure

### 4.1 Tenant key

Canonical ledger identity:

```text
(tenant_type, tenant_id)
  user  + <LINE user id>
  group + <LINE group id>
  room  + <LINE room id>
```

Attribution (who sent the message) is separate: `logged_by_line_user_id` / expense `line_user_id` fields. Shared ledgers still record the individual sender.

### 4.2 Entity relationship (core)

```mermaid
erDiagram
  auth_users ||--|| line_auth_identities : "auth_user_id"
  line_auth_identities ||--o{ tenant_chat_members : "line_user_id"
  tenant_chats ||--o{ tenant_chat_members : "(tenant_type, tenant_id)"

  category_nodes ||--o{ category_nodes : "parent_id"
  category_nodes ||--o{ expenses : "category_*_id"
  category_nodes ||--o{ monthly_budgets : "category_node_id"

  tenant_settings ||--|| tenant_chats : "same tenant key optional"

  expenses }o--|| tenant_chats : "(tenant_type, tenant_id)"
  expenses }o--o| periodic_expense_schedules : "periodic_schedule_id"
  expenses }o--o| wish_list_items : "wish_list_item_id"
  wish_list_items }o--o| expenses : "executed_expense_id"

  confirmation_messages ||--o{ confirmation_pending : "bot message anchor"
  expenses ||--o{ confirmation_messages : "item snapshots"

  category_merchant_memory }o--|| tenant_chats : "tenant scoped"
  category_item_memory }o--|| tenant_chats : "tenant scoped"
  llm_usage_events }o--|| line_auth_identities : "billed LINE user"
```

### 4.3 Table groups

**Identity & tenancy**

- `line_auth_identities` — maps Supabase `auth.users` ↔ LINE user id
- `line_user_profiles` — per LINE user `is_developer` + durable `usage_tier` (`free`|`paid`); backend-only
- `tenant_chats` / `tenant_chat_members` — shared ledger metadata and membership (also used for usage pooling)

**Ledger**

- `expenses` — line items; unique on `(tenant_type, tenant_id, source_message_id, line_item_index)`; soft-delete; optional links to periodic schedules and wish-list items
- `v_expenses_enriched` — view joining category names (`security_invoker` so RLS still applies)
- `category_nodes` — taxonomy; template rows (`tenant_*` null) lazy-copied per tenant; optional `pace_warning_enabled` (default false) gates LINE **and** web dashboard/budget pace-ahead UI per category (over-budget alerts always fire)
- `monthly_budgets` — `budget_level` in `total` | `l1` | `l2`
- `tenant_settings` — fiscal month start, bot persona, reply language, confirmation detail

**Wish list & schedules**

- `wish_list_items` — `active` | `executed`; web execute creates an expense
- `periodic_expense_schedules` — recurrence + `next_run_date`; cron materializes expenses

**Bot-only (no web RLS access)**

- Confirmation / inbound / processed-reply tables — reply-edit and retry anchors
- `llm_usage_events`, `user_usage_summary`, `llm_message_windows` — metering (`user_usage_summary.tier` stamped from profile tier on write)
- `category_merchant_memory`, `category_item_memory` — categorization learning
- `monthly_report_artifacts` — lazy-prepared PNG metadata + fingerprints + snapshot JSON (status `preparing` | `ready` | `failed`); developer delete removes row + Storage object (tips kept)
- `monthly_report_tips` — once-per-conversation tip marker keyed by `(tenant, tip_period_start)`
- Storage bucket `monthly-reports` (private) — report PNGs; LINE receives short-lived signed HTTPS URLs

Schema history lives in `supabase/migrations/`. Prefer reading recent migrations and the feature plans under `specs/` over assuming the original 004 schema is complete.

---

## 5. Key data flows

### 5.1 Text expense logging (LINE)

```mermaid
sequenceDiagram
  participant U as User
  participant L as LINE
  participant B as FastAPI bot
  participant G as Gemini
  participant DB as Supabase

  U->>L: "Lunch 1200 yen"
  L->>B: POST /callback (signed)
  B->>B: resolve TenantContext + persona/language
  B->>DB: save inbound message (optional)
  B->>B: usage_limiter pre-check
  alt deterministic parse succeeds
    B->>B: text expense parser
  else need AI
    B->>G: intent + structured parse
    G-->>B: JSON expense items
  end
  B->>B: categorize (memory → Gemini fallback)
  B->>DB: upsert expenses (idempotent key)
  B->>L: confirmation reply
  B->>DB: store confirmation anchor + item snapshots
```

Image path is the same after image fetch + preprocess + Gemini vision (+ optional validation retry). Wish-list phrases branch before expense persistence and create a **pending confirmation** instead of expenses. Monthly-report phrases/intent branch before expense/wish persistence and never insert ledger rows.

### 5.2 Monthly expense report (LINE image)

```mermaid
sequenceDiagram
  participant U as User
  participant B as Bot webhook
  participant Q as Cloud Tasks / Inline
  participant W as Worker POST /internal/jobs/...
  participant DB as Supabase
  participant S as Storage monthly-reports

  U->>B: "monthly report" / "レポート"
  B->>B: resolve fiscal period (default previous completed)
  B->>DB: load artifact by tenant + period_start
  alt ready and fingerprints match
    B->>S: signed URL (or harness local PNG)
    B->>U: caption TextMessage + ImageMessage
  else preparing fresh (not stale)
    B->>U: in-progress text (no re-enqueue)
  else missing, failed, fingerprint stale, or preparing stale (~90s)
    B->>DB: upsert preparing
    B->>Q: enqueue monthly_report_prepare (idempotent task name)
    B->>DB: poll artifact ≤ ~8s
    alt ready within budget
      B->>S: signed URL
      B->>U: caption + ImageMessage
    else still preparing
      B->>U: preparing—ask again (no LINE push on complete)
    end
    Q->>W: OIDC (or shared-secret local)
    W->>W: snapshot → fact pack → insight → CJK base PNG → Gemini restyle
    W->>S: upload PNG
    W->>DB: mark ready or failed
  end
  U->>B: ask again (if needed)
  B->>DB: load ready artifact
  B->>U: caption + ImageMessage
```

Prepare is durable via Cloud Tasks in production (`REPORT_WORKER_URL` + OIDC); local/tests use `InlineExecutor` when Tasks env is unset. Stale `preparing` rows (`updated_at` older than ~90s) restart on the next ask. No unsolicited push when the worker finishes.

New fiscal period tip: on the first non-report message of a conversation for the current period, append text-only `monthly_report_tip` once (group/room: once for the shared ledger). Tip does not start prepare.

### 5.3 Reply edit / wish confirm

```mermaid
sequenceDiagram
  participant U as User
  participant B as Bot
  participant DB as Supabase

  U->>B: quote confirmation + "3800円" / "yes"
  B->>DB: lookup confirmation by bot_message_id
  B->>DB: mark reply processed (idempotent)
  alt expense edit
    B->>DB: update / soft-delete / restore expenses
    B->>DB: audit reply edit
  else wish_list_add pending
    B->>DB: insert wish_list_items
  end
  B->>U: updated confirmation or ack
```

### 5.4 Web expense / settings path

```mermaid
flowchart TD
  A[Browser authenticated] --> B[Select tenant]
  B --> C[Route Handler e.g. /api/expenses]
  C --> D[Supabase SSR client + JWT]
  D --> E{RLS can_access_tenant?}
  E -->|yes| F[Return / mutate rows]
  E -->|no| G[Empty / error]
  B --> H[Settings → tenant_settings]
  H --> I[Bot reads settings on next message]
  A --> J[GET /api/developer/me]
  J --> K{is_developer?}
  K -->|yes| L[Settings → Developer]
  K -->|no| M[Hide Developer entry]
  L --> N[Self tier / delete monthly report via admin client]
```

### 5.5 Periodic expenses

`pg_cron` → Supabase Edge Function `process-periodic-expenses` (service role) → due `periodic_expense_schedules` → insert `expenses` → advance `next_run_date`. The web app can also expose a protected cron route for operational flexibility.

### 5.6 Console harness (no LINE)

`local_run.py` builds a synthetic LINE user/message id, optionally `--group-id` / `--room-id`, and calls the same `services/` handlers. Persistence and metering require Supabase env vars; Gemini is always required for the running harness. When a monthly report image is produced, the harness prints `[monthly_report] image_path=...` (local PNG) instead of sending LINE `ImageMessage`.

---

## 6. Key design decisions

| Decision | Rationale |
| -------- | --------- |
| **Two deployables, one database** | Chat latency and LINE SDK fit Python/FastAPI; dashboard UX fits Next.js/Vercel. Shared Postgres keeps one ledger. |
| **Service role in bot; RLS in web** | Bot is a single trusted worker with LINE-proven identity. Browser must not hold privileged keys; RLS encodes membership. |
| **LLM emits JSON only; app persists** | Gemini never talks SQL. Validation, taxonomy mapping, and idempotent upserts stay in application code. |
| **`(tenant_type, tenant_id)` everywhere** | Group/room shared ledgers without overloading personal `line_user_id` as the ledger key. |
| **Confirmation message anchors** | LINE has no built-in “edit this expense” UI; quoting the bot message is the interaction model. |
| **Idempotent expense keys** | Retries and duplicate webhooks must not double-count: unique on tenant + source message + line index. |
| **Lazy-copy category taxonomy** | Tenants start from shared templates; first edit copies nodes and remaps expenses by category code. |
| **Budgets aggregated on read** | Avoid denormalized counters that drift; `get_budget_summary` (and bot pace logic) compute from expenses. |
| **Pace-ahead opt-in per category** | Overspend always shown (LINE + web). “Spending too fast” only when `category_nodes.pace_warning_enabled` is on (default off) — LINE bot replies and web dashboard/budget badges. Total budget has no pace-ahead toggle — overspend only. |
| **Wish list ≠ expense until execute/confirm** | Intent to buy is a separate lifecycle; budget impact is hypothetical until purchase. |
| **Monthly report = lazy artifact + LINE image** | Reports are prepared on ask (not cron), fingerprinted for refresh, stored in private Storage, and delivered as caption + `ImageMessage` (signed URL). Same-turn wait ~8s then ask-again; tip is text-only and does not prepare. |
| **Monthly report numbers scripted; visual LLM** | A localized Fact Pack owns whole-yen amounts and labels. Pillow renders a CJK-capable base PNG; Gemini native image models (`gemini-3-pro-image` first) restyle for persona. Validate digits (absolute values) after restyle; on API/validation failure the artifact is marked `failed` and discarded—no fallback image—so the user can ask again. Never invent totals. |
| **Persona/i18n via settings + contextvars** | Web configures behavior; bot resolves effective settings (shared ledger → personal fallback → defaults) and scopes persona for the request. |
| **Metered Gemini wrapper** | Quotas and pooling live next to the LLM client so every call path is covered. Effective limits come from `line_user_profiles.usage_tier` (`free`/`paid`); paid is ops/testing, not App Store billing. |
| **Developer mark is DB-patch only** | `is_developer` is never grantable in UI. Seeded once for known LINE users; new users default non-developer. Developer Settings can delete accessible monthly reports and set **own** tier only. |
| **Backend-only tables locked from JWT roles** | Confirmation/usage/memory/profile/report-artifact tables are bot infrastructure (or privileged web bridges), not open dashboard tables. |
| **Spec Kit + constitution** | Features are specified/planned/tasked under `specs/`; test-suite expansion is required for user-facing work. |
| **Functional tests mock externals** | CI runs pytest / vitest / Playwright without mutating the live household ledger. |

---

## 7. Other important aspects

### 7.1 Repository layout

```text
/
  main.py              # FastAPI LINE webhook
  local_run.py         # Console harness (same services/)
  services/            # Bot business logic
  tests/               # Unit + tests/functional/bot
  supabase/migrations/ # Schema source of truth
  supabase/functions/  # Edge Functions (periodic expenses)
  web/                 # Next.js dashboard (Vercel root)
  specs/               # Spec Kit feature specs, plans, quickstarts
  docs/ARCHITECTURE.md # This document
```

### 7.2 Deployment & environments

| Component | Host | Notes |
| --------- | ---- | ----- |
| Bot | Cloud Run (Docker) | Public HTTPS for LINE `/callback` (signature auth). Internal worker `POST /internal/jobs/monthly-report-prepare` requires OIDC (Cloud Tasks) or optional shared secret for local |
| Cloud Tasks | GCP queue | Durable monthly-report prepare; enqueue from webhook, HTTP target = bot worker URL |
| Web | Vercel (`web/` as project root) | Needs public Supabase URL/anon key + server secrets |
| DB | Supabase project `household` | Migrations applied via Supabase; do not ad-hoc-edit production without migrations |

Env contracts: root `.env.example` (includes `CLOUD_TASKS_*`, `REPORT_WORKER_URL`, `WORKER_OIDC_AUDIENCE`, optional `REPORT_WORKER_SHARED_SECRET`), `web/.env.example`, `specs/003-local-dev-setup/contracts/environment-variables.md`, and `specs/025-async-report-worker/quickstart.md`.

After the async worker is verified in production, restore Cloud Run **CPU throttling** (request-only CPU). Always-allocated CPU was an interim workaround so shielded in-process prepares could finish after the webhook returned; Tasks + worker replace that need.

### 7.3 LLM and reliability boundaries

- Model fallback chain and retries live in `gemini_client.py`; metering in `metered_gemini.py`. The chain prefers currently available Flash models (`gemini-3.5-flash` → `gemini-2.5-flash` → lite variants). On **429 quota**, **503 high-demand / retryable 5xx**, or **404 model-not-found**, the client advances to the next model after short same-model retries (503) or immediately (429/404). Dead/preview model IDs are kept out of the chain so a mid-chain 404 cannot abort before later fallbacks.
- Pre-LLM guards: payload size, per-minute/day rates, monthly total and receipt quotas, group donor pooling.
- Receipt images: preprocess → Gemini vision JSON parse → validate item sum vs LLM `total` (retry once on mismatch).
- Fail-open when Supabase is unset: parsing and replies still work; persistence/metering skip — used by key-free unit tests.

### 7.4 Observability

- Structured logging in the bot; optional Sentry (`SENTRY_DSN`) for ERROR+ issues (project `line-bot`).
- Web dashboard: optional `@sentry/nextjs` via `NEXT_PUBLIC_SENTRY_DSN` (project `line-bot-web`) — client/server/edge init, Session Replay, user feedback widget, tracing; source maps upload when `SENTRY_AUTH_TOKEN` is set at build time.
- Usage events/summaries support product metering and debugging quota denials.

### 7.5 Internationalization & persona

All user-facing bot copy should go through `confirmation_i18n.t()` inside `persona_scope(...)`. Do not use raw message-language detection alone for outbound language — resolve via `resolve_tenant_reply_language` / effective bot settings (see AGENTS.md).

### 7.6 Testing expectations

| Suite | Command | Purpose |
| ----- | ------- | ------- |
| Bot unit + functional | `python3 -m pytest -q` | Pipeline, reply-edit, wish list, monthly report (mocked) |
| Web unit/functional | `cd web && npm test` | API/UI logic |
| Web e2e | `cd web && npx playwright test` | Auth gate + signed-in smoke |

New user-facing features must extend these suites. Never point automated tests at the live household ledger for mutations.

### 7.7 Spec-driven delivery

Active feature context is in `.specify/feature.json` (not necessarily the git branch name). Plans and quickstarts under `specs/NNN-*` are the detailed design record; this document is the cross-cutting map.

---

## 8. Suggested onboarding path

1. Skim this document (containers + auth + tenant key).
2. Run `python3 -m pytest -q` and `cd web && npm test` to see what is covered.
3. Trace one console expense: `python3 local_run.py --text "Lunch 1200 yen"` (needs `GEMINI_API_KEY`).
4. Read `services/message_handler.py` and `services/tenant_context.py`.
5. Read `web/src/lib/line/session.ts` and `web/src/components/TenantProvider.tsx`.
6. Open recent migrations for expenses, RLS, wish list, and backend-only lockdown.
7. Pick one feature folder in `specs/` related to your task and read its `plan.md` + `quickstart.md`.
