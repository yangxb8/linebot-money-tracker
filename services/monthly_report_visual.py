"""LLM restyle + number validation + fallback for monthly report images."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Callable, Optional, Sequence, Set

from services.gemini_client import GeminiClient
from services.monthly_report_fact_pack import ReportFactPack
from services.usage_metering import llm_operation_scope

logger = logging.getLogger(__name__)


@dataclass
class VisualResult:
    png_bytes: bytes
    source: str  # 'llm' | 'fallback'
    model: Optional[str] = None
    validation_ok: bool = False


def build_restyle_prompt(fact_pack: ReportFactPack, insight_text: str) -> str:
    persona = fact_pack.persona or {}
    amounts = fact_pack.key_amounts()
    amount_list = ', '.join(str(a) for a in amounts)
    labels = []
    if fact_pack.has_any_budget and fact_pack.total:
        labels.append(fact_pack.chart_chrome.get('total') or 'Total')
    for cat in fact_pack.categories:
        labels.append(str(cat.get('name') or ''))
    label_list = ', '.join(x for x in labels if x)
    return (
        'Restyle this household monthly budget report image for LINE mobile. '
        'Keep it eye-catching and on-brand for a money-tracker bot, but preserve every '
        'numeral, yen amount, category label, period label, and title EXACTLY as in the '
        'reference image. Do not invent, omit, round, or rearrange the financial figures.\n'
        f'Language: {fact_pack.language}\n'
        f'Persona preset: {persona.get("preset")}\n'
        f'Emoji level: {persona.get("emoji_level")}\n'
        f'Custom style: {persona.get("custom_style") or "(none)"}\n'
        f'Overspend severity: {fact_pack.overspend_severity}\n'
        f'Top spend category: {(fact_pack.top_spend_category or {}).get("name")}\n'
        f'Locked amounts (must appear unchanged): {amount_list}\n'
        f'Locked labels: {label_list}\n'
        f'Insight text to keep readable: {insight_text[:500]}\n'
        'Primary visual remains budget vs actual (or spending summary if no budget).'
    )


def expected_amount_strings(fact_pack: ReportFactPack) -> Set[str]:
    out: Set[str] = set()
    for amount in fact_pack.key_amounts():
        out.add(str(amount))
        out.add(f'{amount:,}')
    return out


def amounts_found_in_text(text: str, expected: Sequence[int]) -> bool:
    """True when every expected whole-yen integer appears in extracted text."""
    if not expected:
        return True
    digits = re.findall(r'\d[\d,]*', text or '')
    found: Set[int] = set()
    for token in digits:
        try:
            found.add(int(token.replace(',', '')))
        except ValueError:
            continue
    return all(int(value) in found for value in expected)


async def validate_visual_numbers(
    fact_pack: ReportFactPack,
    png_bytes: bytes,
    gemini: Optional[GeminiClient] = None,
    *,
    extract_text: Optional[Callable[[], Any]] = None,
) -> bool:
    """Confirm key whole-yen figures are present in the image (vision or injected extract)."""
    expected = fact_pack.key_amounts()
    if not png_bytes or not png_bytes.startswith(b'\x89PNG'):
        return False
    if extract_text is not None:
        text = extract_text()
        if hasattr(text, '__await__'):
            text = await text  # type: ignore[misc]
        return amounts_found_in_text(str(text or ''), expected)

    if gemini is None:
        # Without a vision client we cannot verify LLM digits; treat as fail-closed.
        return False

    prompt = (
        'Read all yen amounts and integers visible in this monthly budget report image. '
        'Reply with plain text listing every number you see, separated by spaces. '
        'Do not invent numbers that are not drawn on the image.'
    )
    try:
        with llm_operation_scope('monthly_report_visual_validate'):
            text = await gemini.generate_reply_with_image(prompt, png_bytes, mime_type='image/png')
        return amounts_found_in_text(text or '', expected)
    except Exception:
        logger.exception('visual number validation failed')
        return False


async def generate_report_visual(
    *,
    fact_pack: ReportFactPack,
    base_png: bytes,
    insight_text: str,
    gemini: Optional[GeminiClient],
) -> VisualResult:
    """LLM-restyle base PNG with one retry; fall back to base on failure."""
    if not base_png:
        raise ValueError('base_png is required')

    if gemini is None:
        return VisualResult(png_bytes=base_png, source='fallback', validation_ok=False)

    prompt = build_restyle_prompt(fact_pack, insight_text)
    last_model: Optional[str] = None
    for attempt in range(2):
        try:
            with llm_operation_scope('monthly_report_visual'):
                strict = prompt
                if attempt > 0:
                    strict += (
                        '\nSTRICT RETRY: Do not change any digit or currency amount. '
                        'Preserve all labels character-for-character from the reference.'
                    )
                png, model = await gemini.generate_or_restyle_image(
                    prompt=strict,
                    reference_image_png=base_png,
                )
                last_model = model
            ok = await validate_visual_numbers(fact_pack, png, gemini=gemini)
            if ok:
                logger.info(
                    'monthly_report visual llm ok model=%s attempt=%d',
                    model,
                    attempt,
                )
                return VisualResult(
                    png_bytes=png,
                    source='llm',
                    model=model,
                    validation_ok=True,
                )
            logger.warning(
                'monthly_report visual validation failed model=%s attempt=%d',
                model,
                attempt,
            )
        except Exception:
            logger.exception('monthly_report visual generation failed attempt=%d', attempt)

    logger.info('monthly_report visual falling back to base png model=%s', last_model)
    return VisualResult(
        png_bytes=base_png,
        source='fallback',
        model=None,
        validation_ok=False,
    )
