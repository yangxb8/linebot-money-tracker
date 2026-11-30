"""Unit tests for ReportFactPack builder."""

from __future__ import annotations

from datetime import date

from services.bot_persona import PersonaConfig
from services.monthly_report_fact_pack import build_report_fact_pack, format_yen
from services.monthly_report_period import ReportPeriod


def _period(label: str = '2026年10月') -> ReportPeriod:
    return ReportPeriod(
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        fiscal_start_day=1,
        label=label,
    )


def test_format_yen_deterministic():
    assert format_yen(1503) == '¥1,503'
    assert format_yen(600000) == '¥600,000'


def test_fact_pack_localizes_english_chrome_and_amounts():
    snapshot = {
        'has_any_budget': True,
        'total': {'limit': 100000, 'spent': 90000, 'remaining': 10000, 'pace_ratio': 0.9},
        'categories': [
            {
                'category_node_id': 'food',
                'name': 'Food',
                'limit': 30000,
                'spent': 40000,
                'remaining': -10000,
            }
        ],
        'top_spend_category': {'id': 'food', 'name': 'Food'},
        'overspend_severity': 'caution',
    }
    pack = build_report_fact_pack(
        snapshot=snapshot,
        period=_period('Oct 2026'),
        language='en',
        persona=PersonaConfig(preset='judy_hopps_cute_firm', emoji_level=1, custom_text=''),
    )
    assert pack.language == 'en'
    assert pack.title == 'Monthly Report'
    assert 'Budget' in pack.chart_chrome['budget_vs_actual']
    assert pack.total['spent_display'] == '¥90,000'
    assert pack.categories[0]['name'] == 'Food'
    assert 90000 in pack.key_amounts()
    assert 100000 in pack.key_amounts()
    assert not any(
        str(c['name']).startswith('44796e1e') or len(str(c.get('category_node_id') or '')) == 36
        and c['name'] == c.get('category_node_id')
        for c in pack.categories
    )


def test_fact_pack_japanese_title_and_no_uuid_label():
    snapshot = {
        'has_any_budget': True,
        'total': {'limit': 600000, 'spent': 1503, 'remaining': 598497, 'pace_ratio': 0.1},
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
    }
    pack = build_report_fact_pack(
        snapshot=snapshot,
        period=_period(),
        language='ja',
        persona=PersonaConfig(preset='judy_hopps_cute_firm', emoji_level=2, custom_text='元気'),
    )
    assert pack.title == '月次レポート'
    assert pack.categories[0]['name'] == '食費'
    assert pack.persona['custom_style'] == '元気'
    assert pack.key_amounts()[0] == 1503


def test_fact_pack_rebuild_stable_numbers():
    snapshot = {
        'has_any_budget': False,
        'spending_total': 12345,
        'categories': [],
        'overspend_severity': 'none',
    }
    a = build_report_fact_pack(snapshot=snapshot, period=_period('Oct'), language='en')
    b = build_report_fact_pack(snapshot=snapshot, period=_period('Oct'), language='en')
    assert a.key_amounts() == b.key_amounts() == [12345]
    assert a.spending_total_display == b.spending_total_display == '¥12,345'
