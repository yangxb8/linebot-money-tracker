# Quickstart: Developer Powers

**Feature**: 024-developer-powers

## Prerequisites

- Web: `cd web && npm install`; `web/.env.local` from `web/.env.example` with Supabase + LINE Login vars (see `specs/009-expense-web-dashboard/quickstart.md`).
- Apply migration `supabase/migrations/20261201120000_line_user_profiles_developer.sql` (creates/seeds `line_user_profiles`). Household project already has this applied via MCP when implementing 024.
- Bot metering tests: no live keys required for pytest; `local_run.py` still needs `GEMINI_API_KEY` for live chat.

## Verify developer gate (web)

1. Sign in as a LINE user that was included in the seed (`is_developer=true`).
2. Open `http://localhost:3000/settings` — **Developer** entry visible.
3. Open `/settings/developer` — see tier control + monthly report tools.
4. SQL-patch that user to `is_developer=false`, refresh — Developer entry gone; `/api/developer/tier` returns 403.

## Change own tier

1. As developer, set tier to **paid** on Developer settings; confirm UI shows paid.
2. Optional live check: exhaust free-tier headroom with `local_run.py` as that LINE user on free, then set paid and confirm requests succeed under paid caps (requires Supabase persistence + usage metering env).
3. Switch back to **free**.

Pytest (preferred for CI): profile fixture `usage_tier=paid` → limiter uses paid caps.

## Delete a monthly report

1. Produce a ready report: `python3 local_run.py --text "monthly report"` (with Supabase keys) for a personal or group ledger.
2. In Developer settings, select that ledger/period → delete → confirm.
3. Ask again via bot/harness — expect prepare path (not instant resend of the deleted image).

## Ops: grant/revoke developer

```sql
-- grant
INSERT INTO line_user_profiles (line_user_id, is_developer, usage_tier)
VALUES ('U_LINE_USER_ID', true, 'free')
ON CONFLICT (line_user_id) DO UPDATE
SET is_developer = true, updated_at = now();

-- revoke
UPDATE line_user_profiles
SET is_developer = false, updated_at = now()
WHERE line_user_id = 'U_LINE_USER_ID';
```

No Settings UI for grant/revoke.

## Automated checks

```bash
python3 -m pytest -q tests/test_usage_config.py tests/test_usage_limiter.py
# plus monthly report delete unit tests when added

cd web && npm test
# developer API functional tests under src/app/api/developer/
```

## Env (paid caps)

Optional overrides (defaults are high testing caps documented in implement PR / `.env.example`):

- `USAGE_TIER_PAID_MONTHLY_TOTAL`
- `USAGE_TIER_PAID_RECEIPT_MONTHLY`
