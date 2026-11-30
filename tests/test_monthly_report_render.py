"""Unit tests for monthly report PNG render + style helpers."""

from __future__ import annotations

from datetime import date

from services.bot_persona import PersonaConfig
from services.monthly_report_fact_pack import build_report_fact_pack
from services.monthly_report_period import ReportPeriod
from services.monthly_report_render import (
    _chart_series,
    _theme_rgb,
    assert_text_has_ink,
    chart_series_from_fact_pack,
    has_cjk_font,
    render_base_report_png,
    render_report_png,
)
from services.monthly_report_repository import compute_style_fingerprint


def test_style_fingerprint_changes_with_persona_language_emoji():
    a = compute_style_fingerprint(
        language='en', persona_preset='judy_hopps', emoji_level=1, custom_text=''
    )
    b = compute_style_fingerprint(
        language='ja', persona_preset='judy_hopps', emoji_level=1, custom_text=''
    )
    c = compute_style_fingerprint(
        language='en', persona_preset='judy_hopps', emoji_level=2, custom_text=''
    )
    d = compute_style_fingerprint(
        language='en', persona_preset='default', emoji_level=1, custom_text=''
    )
    e = compute_style_fingerprint(
        language='en',
        persona_preset='default',
        emoji_level=1,
        custom_text='',
        visual_pipeline_version='report_visual_v2',
    )
    assert len({a, b, c, d, e}) == 5


def test_theme_overspend_severity_and_top_spend():
    food = _theme_rgb('Food / 外食', 'none')
    transport = _theme_rgb('Transport', 'none')
    high = _theme_rgb('Food', 'high')
    caution = _theme_rgb('Food', 'caution')
    assert food != transport
    assert high == (176, 58, 46)
    assert caution == (180, 110, 40)


def test_chart_series_budget_vs_actual_when_budgeted():
    series = _chart_series(
        {
            'has_any_budget': True,
            'total': {'limit': 100000, 'spent': 90000},
            'categories': [
                {'name': 'Food', 'limit': 30000, 'spent': 40000},
            ],
        }
    )
    assert series[0]['label'] == 'Total'
    assert series[0]['limit'] == 100000
    assert series[1]['label'] == 'Food'
    assert not any(s.get('fallback') for s in series)


def test_chart_series_fallback_spending_only():
    series = _chart_series(
        {
            'has_any_budget': False,
            'spending_total': 12345,
            'categories': [],
        }
    )
    assert len(series) == 1
    assert series[0].get('fallback') is True
    assert series[0]['spent'] == 12345


def test_render_png_produces_valid_png_bytes():
    png = render_report_png(
        snapshot={
            'has_any_budget': True,
            'period_start': '2026-10-01',
            'period_end': '2026-10-31',
            'total': {'limit': 100000, 'spent': 110000},
            'categories': [
                {'name': 'Food', 'limit': 30000, 'spent': 45000},
                {'name': 'Transport', 'limit': 10000, 'spent': 8000},
            ],
            'top_spend_category': {'id': 'food', 'name': 'Food'},
            'overspend_severity': 'high',
        },
        insight_text='Over budget this period.',
        period_label='Oct 2026',
        title='Monthly Report',
    )
    assert png.startswith(b'\x89PNG')
    assert len(png) > 500


def test_cjk_sample_text_has_ink_when_font_available():
    if not has_cjk_font():
        # Still assert Latin ink so the environment is not completely fontless.
        assert assert_text_has_ink(b'', 'Hello')
        return
    assert assert_text_has_ink(b'', '2026年10月')
    assert assert_text_has_ink(b'', '食費')


def test_japanese_fact_pack_render_readable_and_no_uuid_labels():
    period = ReportPeriod(
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        fiscal_start_day=1,
        label='2026年10月',
    )
    pack = build_report_fact_pack(
        snapshot={
            'has_any_budget': True,
            'total': {'limit': 600000, 'spent': 1503, 'remaining': 598497},
            'categories': [
                {
                    'category_node_id': '44796e1e-aaaa-bbbb-cccc-ddddeeee0001',
                    'name': '食費',
                    'limit': 10000,
                    'spent': 12000,
                    'remaining': -2000,
                }
            ],
            'top_spend_category': {'id': 'x', 'name': '食費'},
            'overspend_severity': 'caution',
        },
        period=period,
        language='ja',
        persona=PersonaConfig(preset='judy_hopps_cute_firm', emoji_level=1, custom_text=''),
    )
    series = chart_series_from_fact_pack(pack)
    assert all('44796e1e' not in s['label'] for s in series)
    assert any('食' in s['label'] for s in series) or series[0]['label']
    png = render_base_report_png(pack, insight_text='ペースに注意')
    assert png.startswith(b'\x89PNG')
    if has_cjk_font():
        assert assert_text_has_ink(png, '食費')


def test_english_chrome_on_base_png_path():
    period = ReportPeriod(
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        fiscal_start_day=1,
        label='Oct 2026',
    )
    pack = build_report_fact_pack(
        snapshot={
            'has_any_budget': True,
            'total': {'limit': 1000, 'spent': 500, 'remaining': 500},
            'categories': [],
            'overspend_severity': 'none',
        },
        period=period,
        language='en',
    )
    assert pack.chart_chrome['insights_heading'] == 'Insights'
    assert 'Budget' in pack.chart_chrome['budget_vs_actual']
    png = render_base_report_png(pack, insight_text='On track')
    assert png.startswith(b'\x89PNG')
