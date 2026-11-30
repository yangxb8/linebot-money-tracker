# Contract: Usage Tier Resolution

**Feature**: 024-developer-powers  
**Modules**: `services/usage_config.py`, `services/usage_limiter.py`, `services/usage_repository.py`

## Effective tier

For a billed `line_user_id`:

1. Read `line_user_profiles.usage_tier` via service-role client (memory store in unit tests).
2. If no row or null/invalid → treat as `free`.
3. Resolve limits with `get_limits_for_tier(tier)`.

Developer Settings `PUT /api/developer/tier` is the only product write path for `usage_tier` (ops may also SQL-patch).

## Limit functions

| Function | Behavior |
| -------- | -------- |
| `get_free_tier_limits()` | Existing env defaults (`USAGE_TIER_FREE_*`, shared rate/payload envs) |
| `get_paid_tier_limits()` | New: `USAGE_TIER_PAID_MONTHLY_TOTAL` (default high, e.g. 10000), `USAGE_TIER_PAID_RECEIPT_MONTHLY` (e.g. 5000); rate/payload may reuse free envs or paid overrides if defined |
| `get_limits_for_tier(tier)` | `paid` → paid limits; anything else → free |

## Call sites that MUST use profile tier

- `has_quota_headroom` / inbound prepare usage checks
- Rate-limit evaluation that currently pulls free caps (keep same structure; swap limit source)
- `record_llm_usage` / summary upsert: set `user_usage_summary.tier` to the **resolved profile tier**, never hardcode `'free'`

## Non-goals

- Changing another user’s tier
- Payment provider integration
- Changing group pooling rules (still charge asking member’s billing identity; paid only helps when that identity is the developer on paid)

## Test observables

- Profile `usage_tier=paid` ⇒ headroom uses paid monthly caps.
- Profile `usage_tier=free` or missing ⇒ free caps.
- After developer sets paid via API, next bot gate sees paid without restart (read-through; no long TTL cache).
