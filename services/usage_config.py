"""Environment-driven free/paid usage limits."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    return int(str(raw).strip())


@dataclass(frozen=True)
class UsageTierLimits:
    tier: str
    monthly_total: int
    monthly_receipt_analyses: int
    rate_per_minute: int
    rate_per_day: int
    max_text_words: int
    max_image_bytes: int


LIFETIME_BUCKET = 'lifetime'


def get_free_tier_limits() -> UsageTierLimits:
    return UsageTierLimits(
        tier='free',
        monthly_total=_int_env('USAGE_TIER_FREE_MONTHLY_TOTAL', 300),
        monthly_receipt_analyses=_int_env('USAGE_TIER_FREE_RECEIPT_MONTHLY', 100),
        rate_per_minute=_int_env('USAGE_RATE_LIMIT_PER_MINUTE', 10),
        rate_per_day=_int_env('USAGE_RATE_LIMIT_PER_DAY', 100),
        max_text_words=_int_env('USAGE_MAX_TEXT_WORDS', 1000),
        max_image_bytes=_int_env('USAGE_MAX_IMAGE_BYTES', 10 * 1024 * 1024),
    )


def get_paid_tier_limits() -> UsageTierLimits:
    """High defaults for developer/ops testing (not a sold billing plan)."""
    free = get_free_tier_limits()
    return UsageTierLimits(
        tier='paid',
        monthly_total=_int_env('USAGE_TIER_PAID_MONTHLY_TOTAL', 10000),
        monthly_receipt_analyses=_int_env('USAGE_TIER_PAID_RECEIPT_MONTHLY', 5000),
        rate_per_minute=_int_env('USAGE_TIER_PAID_RATE_LIMIT_PER_MINUTE', free.rate_per_minute),
        rate_per_day=_int_env('USAGE_TIER_PAID_RATE_LIMIT_PER_DAY', free.rate_per_day),
        max_text_words=_int_env('USAGE_TIER_PAID_MAX_TEXT_WORDS', free.max_text_words),
        max_image_bytes=_int_env('USAGE_TIER_PAID_MAX_IMAGE_BYTES', free.max_image_bytes),
    )


def get_limits_for_tier(tier: str) -> UsageTierLimits:
    normalized = str(tier or 'free').strip().lower()
    if normalized == 'paid':
        return get_paid_tier_limits()
    return get_free_tier_limits()
