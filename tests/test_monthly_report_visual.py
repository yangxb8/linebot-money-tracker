"""Unit tests for LLM visual pipeline + number validation."""

from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from services.bot_persona import PersonaConfig
from services.monthly_report_fact_pack import build_report_fact_pack
from services.monthly_report_period import ReportPeriod
from services.monthly_report_render import render_base_report_png
from services.monthly_report_visual import (
    VisualResult,
    amounts_found_in_text,
    build_restyle_prompt,
    generate_report_visual,
    validate_visual_numbers,
)


def _pack():
    period = ReportPeriod(
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        fiscal_start_day=1,
        label='Oct 2026',
    )
    return build_report_fact_pack(
        snapshot={
            'has_any_budget': True,
            'total': {'limit': 100000, 'spent': 90000, 'remaining': 10000},
            'categories': [{'name': 'Food', 'limit': 30000, 'spent': 40000, 'remaining': -10000}],
            'top_spend_category': {'id': 'food', 'name': 'Food'},
            'overspend_severity': 'caution',
        },
        period=period,
        language='en',
        persona=PersonaConfig(preset='judy_hopps_cute_firm', emoji_level=2, custom_text='playful'),
    )


def test_amounts_found_in_text_requires_all_key_figures():
    assert amounts_found_in_text('spent 90000 of 100000 remaining 10000 and 40000', [90000, 100000, 10000, 40000])
    assert not amounts_found_in_text('only 90000', [90000, 100000])


def test_restyle_prompt_includes_persona_and_locked_amounts():
    prompt = build_restyle_prompt(_pack(), 'On track')
    assert 'judy_hopps_cute_firm' in prompt
    assert 'playful' in prompt
    assert '90000' in prompt or '90,000' in prompt
    assert 'Food' in prompt
    assert 'caution' in prompt


@pytest.mark.asyncio
async def test_validate_visual_numbers_with_extract_callback():
    pack = _pack()
    png = render_base_report_png(pack, insight_text='x')
    ok = await validate_visual_numbers(
        pack,
        png,
        extract_text=lambda: '90000 100000 10000 40000 30000',
    )
    assert ok is True
    bad = await validate_visual_numbers(
        pack,
        png,
        extract_text=lambda: '1 2 3',
    )
    assert bad is False


@pytest.mark.asyncio
async def test_generate_report_visual_llm_success():
    pack = _pack()
    base = render_base_report_png(pack, insight_text='ok')
    gemini = MagicMock()
    gemini.generate_or_restyle_image = AsyncMock(return_value=(base, 'gemini-3-pro-image'))
    with patch(
        'services.monthly_report_visual.validate_visual_numbers',
        AsyncMock(return_value=True),
    ):
        result = await generate_report_visual(
            fact_pack=pack,
            base_png=base,
            insight_text='ok',
            gemini=gemini,
        )
    assert isinstance(result, VisualResult)
    assert result.source == 'llm'
    assert result.model == 'gemini-3-pro-image'
    assert result.png_bytes == base


@pytest.mark.asyncio
async def test_generate_report_visual_falls_back_when_api_fails():
    pack = _pack()
    base = render_base_report_png(pack, insight_text='ok')
    gemini = MagicMock()
    gemini.generate_or_restyle_image = AsyncMock(side_effect=RuntimeError('boom'))
    result = await generate_report_visual(
        fact_pack=pack,
        base_png=base,
        insight_text='ok',
        gemini=gemini,
    )
    assert result.source == 'fallback'
    assert result.png_bytes == base


@pytest.mark.asyncio
async def test_generate_report_visual_falls_back_when_validation_fails():
    pack = _pack()
    base = render_base_report_png(pack, insight_text='ok')
    gemini = MagicMock()
    gemini.generate_or_restyle_image = AsyncMock(
        return_value=(b'\x89PNG' + b'x' * 40, 'gemini-3-pro-image')
    )
    with patch(
        'services.monthly_report_visual.validate_visual_numbers',
        AsyncMock(return_value=False),
    ):
        result = await generate_report_visual(
            fact_pack=pack,
            base_png=base,
            insight_text='ok',
            gemini=gemini,
        )
    assert result.source == 'fallback'
    assert result.png_bytes == base
    assert gemini.generate_or_restyle_image.await_count == 2
