"""Per-LINE-user developer mark and durable usage tier."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Optional

from services.supabase_client import get_supabase_client, is_supabase_configured

logger = logging.getLogger(__name__)

VALID_TIERS = frozenset({'free', 'paid'})

_MEMORY_PROFILES: Dict[str, Dict[str, object]] = {}


@dataclass(frozen=True)
class LineUserProfile:
    line_user_id: str
    is_developer: bool
    usage_tier: str


def clear_memory_store() -> None:
    """Test helper."""
    _MEMORY_PROFILES.clear()


def _normalize_tier(raw: object) -> str:
    tier = str(raw or 'free').strip().lower()
    return tier if tier in VALID_TIERS else 'free'


def _row_to_profile(line_user_id: str, row: Optional[Dict[str, object]]) -> LineUserProfile:
    if not row:
        return LineUserProfile(line_user_id=line_user_id, is_developer=False, usage_tier='free')
    return LineUserProfile(
        line_user_id=line_user_id,
        is_developer=bool(row.get('is_developer')),
        usage_tier=_normalize_tier(row.get('usage_tier')),
    )


def get_profile(line_user_id: str) -> LineUserProfile:
    if not line_user_id:
        return LineUserProfile(line_user_id='', is_developer=False, usage_tier='free')

    mem = _MEMORY_PROFILES.get(line_user_id)
    if mem is not None:
        return _row_to_profile(line_user_id, mem)

    if not is_supabase_configured():
        return _row_to_profile(line_user_id, None)

    try:
        client = get_supabase_client()
        response = (
            client.table('line_user_profiles')
            .select('line_user_id,is_developer,usage_tier')
            .eq('line_user_id', line_user_id)
            .maybe_single()
            .execute()
        )
        return _row_to_profile(line_user_id, response.data)
    except Exception:
        logger.exception('get_profile failed for user=%s', line_user_id)
        return _row_to_profile(line_user_id, None)


def is_developer(line_user_id: str) -> bool:
    return get_profile(line_user_id).is_developer


def get_usage_tier(line_user_id: str) -> str:
    return get_profile(line_user_id).usage_tier


def upsert_usage_tier(line_user_id: str, usage_tier: str) -> LineUserProfile:
    tier = _normalize_tier(usage_tier)
    if tier not in VALID_TIERS:
        raise ValueError('invalid_usage_tier')

    existing = get_profile(line_user_id)
    row = {
        'line_user_id': line_user_id,
        'is_developer': existing.is_developer,
        'usage_tier': tier,
        'updated_at': datetime.now(timezone.utc).isoformat(),
    }
    # Preserve developer flag from DB if memory was empty defaults
    if line_user_id in _MEMORY_PROFILES:
        row['is_developer'] = bool(_MEMORY_PROFILES[line_user_id].get('is_developer'))
    elif existing.is_developer:
        row['is_developer'] = True

    _MEMORY_PROFILES[line_user_id] = {
        'line_user_id': line_user_id,
        'is_developer': row['is_developer'],
        'usage_tier': tier,
    }

    if is_supabase_configured():
        try:
            client = get_supabase_client()
            # Do not allow this path to flip is_developer; only update tier.
            current = (
                client.table('line_user_profiles')
                .select('is_developer')
                .eq('line_user_id', line_user_id)
                .maybe_single()
                .execute()
            )
            data = getattr(current, 'data', None) if current is not None else None
            is_dev = bool((data or {}).get('is_developer')) if data else False
            client.table('line_user_profiles').upsert(
                {
                    'line_user_id': line_user_id,
                    'is_developer': is_dev,
                    'usage_tier': tier,
                    'updated_at': datetime.now(timezone.utc).isoformat(),
                },
                on_conflict='line_user_id',
            ).execute()
            row['is_developer'] = is_dev
            _MEMORY_PROFILES[line_user_id]['is_developer'] = is_dev
        except Exception:
            logger.exception('upsert_usage_tier failed for user=%s', line_user_id)
            raise

    return _row_to_profile(line_user_id, row)


def set_memory_profile(
    line_user_id: str,
    *,
    is_developer: bool = False,
    usage_tier: str = 'free',
) -> LineUserProfile:
    """Test helper to seed in-memory profiles without Supabase."""
    tier = _normalize_tier(usage_tier)
    _MEMORY_PROFILES[line_user_id] = {
        'line_user_id': line_user_id,
        'is_developer': bool(is_developer),
        'usage_tier': tier,
    }
    return get_profile(line_user_id)
