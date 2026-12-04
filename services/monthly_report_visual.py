"""LLM restyle + number validation for monthly report images (no fallback image)."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any, Callable, Optional, Sequence, Set

from services.gemini_client import GeminiClient
from services.image_utils import detect_image_mime, ensure_png_bytes
from services.monthly_report_fact_pack import ReportFactPack
from services.usage_metering import llm_operation_scope

logger = logging.getLogger(__name__)


class ReportVisualError(RuntimeError):
    """LLM restyle failed or could not be validated; the report must be discarded."""


@dataclass
class VisualResult:
    png_bytes: bytes
    source: str = 'llm'
    model: Optional[str] = None
    validation_ok: bool = True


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


def missing_amounts_in_text(text: str, expected: Sequence[int]) -> list[int]:
    """
    Expected whole-yen figures not present in extracted text.

    Compared by absolute value: vision extracts digits without reliable signs, and
    overspend ``remaining`` is negative (e.g. -5039 is drawn as ▲5,039 / -¥5,039).
    """
    if not expected:
        return []
    digits = re.findall(r'\d[\d,]*', text or '')
    found: Set[int] = set()
    for token in digits:
        try:
            found.add(int(token.replace(',', '')))
        except ValueError:
            continue
    return [int(value) for value in expected if abs(int(value)) not in found]


def amounts_found_in_text(text: str, expected: Sequence[int]) -> bool:
    """True when every expected whole-yen integer appears in extracted text."""
    return not missing_amounts_in_text(text, expected)


async def find_missing_visual_amounts(
    fact_pack: ReportFactPack,
    png_bytes: bytes,
    gemini: Optional[GeminiClient] = None,
    *,
    extract_text: Optional[Callable[[], Any]] = None,
) -> Optional[list[int]]:
    """
    Whole-yen figures missing from the image, or ``None`` when validation could not run.

    ``[]`` means every key amount was found.
    """
    expected = fact_pack.key_amounts()
    mime = detect_image_mime(png_bytes or b'')
    if not png_bytes or mime is None:
        logger.warning(
            'visual validation skipped; unrecognized image bytes=%s magic=%s',
            len(png_bytes or b''),
            (png_bytes or b'')[:8].hex() if png_bytes else 'empty',
        )
        return None
    if extract_text is not None:
        text = extract_text()
        if hasattr(text, '__await__'):
            text = await text  # type: ignore[misc]
        return missing_amounts_in_text(str(text or ''), expected)

    if gemini is None:
        # Without a vision client we cannot verify LLM digits; fail closed.
        return None

    prompt = (
        'Read all yen amounts and integers visible in this monthly budget report image. '
        'Reply with plain text listing every number you see, separated by spaces. '
        'Negative amounts may be drawn with a minus sign or a triangle; still list the digits. '
        'Do not invent numbers that are not drawn on the image.'
    )
    try:
        with llm_operation_scope('monthly_report_visual_validate'):
            text = await gemini.generate_reply_with_image(prompt, png_bytes, mime_type=mime)
        return missing_amounts_in_text(text or '', expected)
    except Exception:
        logger.exception('visual number validation failed')
        return None


async def validate_visual_numbers(
    fact_pack: ReportFactPack,
    png_bytes: bytes,
    gemini: Optional[GeminiClient] = None,
    *,
    extract_text: Optional[Callable[[], Any]] = None,
) -> bool:
    """Confirm key whole-yen figures are present in the image (vision or injected extract)."""
    missing = await find_missing_visual_amounts(
        fact_pack,
        png_bytes,
        gemini,
        extract_text=extract_text,
    )
    return missing == []


async def generate_report_visual(
    *,
    fact_pack: ReportFactPack,
    base_png: bytes,
    insight_text: str,
    gemini: Optional[GeminiClient],
) -> VisualResult:
    """
    LLM-restyle the base PNG (reference only), validate amounts, retry once.

    Never returns the scripted base PNG as the deliverable. Raises
    ``ReportVisualError`` when the LLM path fails so the caller can discard the report.
    """
    if not base_png:
        raise ValueError('base_png is required')

    if gemini is None:
        raise ReportVisualError('Gemini client is required for report visual')

    prompt = build_restyle_prompt(fact_pack, insight_text)
    last_model: Optional[str] = None
    last_error: Optional[str] = None
    for attempt in range(2):
        try:
            with llm_operation_scope('monthly_report_visual'):
                strict = prompt
                if attempt > 0:
                    strict += (
                        '\nSTRICT RETRY: Do not change any digit or currency amount. '
                        'Preserve all labels character-for-character from the reference.'
                    )
                raw_image, model = await gemini.generate_or_restyle_image(
                    prompt=strict,
                    reference_image_png=base_png,
                )
                last_model = model
                raw_mime = detect_image_mime(raw_image)
                logger.info(
                    'monthly_report visual llm image model=%s attempt=%d bytes=%s mime=%s',
                    model,
                    attempt,
                    len(raw_image or b''),
                    raw_mime or 'unknown',
                )
                try:
                    png = ensure_png_bytes(raw_image)
                except Exception as convert_exc:
                    last_error = f'image_convert_failed: {convert_exc}'
                    logger.warning(
                        'monthly_report visual convert failed model=%s attempt=%d mime=%s: %s',
                        model,
                        attempt,
                        raw_mime or 'unknown',
                        convert_exc,
                    )
                    continue
            missing = await find_missing_visual_amounts(fact_pack, png, gemini=gemini)
            if missing == []:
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
            last_error = 'validation_unavailable' if missing is None else f'missing_amounts={missing}'
            logger.warning(
                'monthly_report visual validation failed model=%s attempt=%d %s',
                model,
                attempt,
                last_error,
            )
        except Exception as exc:
            last_error = f'{type(exc).__name__}: {exc}'
            logger.exception('monthly_report visual generation failed attempt=%d', attempt)

    logger.error(
        'monthly_report visual failed; discarding report model=%s last_error=%s',
        last_model,
        last_error,
    )
    raise ReportVisualError(last_error or 'visual generation failed')
