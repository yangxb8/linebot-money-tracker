"""Unit tests for budget comparison snapshot construction."""

from __future__ import annotations

from datetime import date
from unittest.mock import patch

from services.monthly_report_period import ReportPeriod
from services.monthly_report_snapshot import (
    MAX_WORST_VARIANCE,
    _category_name,
    _pick_localized_name,
    build_budget_snapshot,
)
from services.tenant_context import TenantContext


def _period() -> ReportPeriod:
    return ReportPeriod(
        period_start=date(2026, 10, 1),
        period_end=date(2026, 10, 31),
        fiscal_start_day=1,
        label='Oct 2026',
    )


def test_includes_total_and_worst_variance_ranking():
    summary = {
        'has_any_limit': True,
        'elapsed_days': 20,
        'days_in_month': 31,
        'budgets': [
            {'budget_level': 'total', 'category_node_id': None, 'amount': 100000},
            {'budget_level': 'l1', 'category_node_id': 'food', 'amount': 30000},
            {'budget_level': 'l1', 'category_node_id': 'transport', 'amount': 10000},
            {'budget_level': 'l1', 'category_node_id': 'fun', 'amount': 5000},
            {'budget_level': 'l1', 'category_node_id': 'housing', 'amount': 40000},
        ],
        'spent_by_bucket': {
            'total': 0,  # residual exclusive bucket (unused for report total)
            'l1:food': 45000,  # over by 15k
            'l1:transport': 12000,  # over by 2k
            'l1:fun': 8000,  # over by 3k
            'l1:housing': 30000,  # under
        },
        'total_spent_all': 95000,
    }
    with patch(
        'services.monthly_report_snapshot.fetch_budget_summary', return_value=summary
    ), patch(
        'services.monthly_report_snapshot.is_supabase_configured', return_value=False
    ):
        snap = build_budget_snapshot(TenantContext.personal('U1'), _period())

    assert snap['has_any_budget'] is True
    assert snap['total']['spent'] == 95000
    assert snap['spending_total'] == 95000
    assert snap['total']['limit'] == 100000
    cats = snap['categories']
    assert len(cats) <= MAX_WORST_VARIANCE
    assert cats[0]['category_node_id'] == 'food'
    assert [c['variance_rank'] for c in cats] == list(range(1, len(cats) + 1))


def test_total_spent_uses_period_total_not_residual_bucket():
    """Hero total must be all period spend, not exclusive residual 'total' bucket."""
    summary = {
        'has_any_limit': True,
        'elapsed_days': 30,
        'days_in_month': 31,
        'budgets': [
            {'budget_level': 'total', 'category_node_id': None, 'amount': 500000},
            {'budget_level': 'l1', 'category_node_id': 'food', 'amount': 100000},
            {'budget_level': 'l2', 'category_node_id': 'lunch', 'amount': 40000},
        ],
        'spent_by_bucket': {
            'total': 1503,  # residual only
            'l1:food': 400000,
            'l2:lunch': 203536,
        },
        'total_spent_all': 605039,
    }
    with patch(
        'services.monthly_report_snapshot.fetch_budget_summary', return_value=summary
    ), patch(
        'services.monthly_report_snapshot.is_supabase_configured', return_value=False
    ):
        snap = build_budget_snapshot(TenantContext.personal('U1'), _period())

    assert snap['total']['spent'] == 605039
    assert snap['spending_total'] == 605039
    assert snap['total']['remaining'] == 500000 - 605039


def test_no_budget_fallback():
    with patch(
        'services.monthly_report_snapshot.fetch_budget_summary',
        return_value={'has_any_limit': False, 'budgets': []},
    ), patch(
        'services.monthly_report_snapshot.is_supabase_configured', return_value=False
    ):
        snap = build_budget_snapshot(TenantContext.personal('U1'), _period())

    assert snap['has_any_budget'] is False
    assert snap['total'] is None
    assert snap['categories'] == []
    assert 'spending_total' in snap
    assert snap['overspend_severity'] == 'none'


def test_overspend_severity_high_when_total_over():
    summary = {
        'has_any_limit': True,
        'elapsed_days': 10,
        'days_in_month': 31,
        'budgets': [
            {'budget_level': 'total', 'category_node_id': None, 'amount': 50000},
        ],
        'spent_by_bucket': {'total': 0},
        'total_spent_all': 60000,
    }
    with patch(
        'services.monthly_report_snapshot.fetch_budget_summary', return_value=summary
    ), patch(
        'services.monthly_report_snapshot.is_supabase_configured', return_value=False
    ):
        snap = build_budget_snapshot(TenantContext.personal('U1'), _period())
    assert snap['overspend_severity'] == 'high'


def test_pick_localized_name_prefers_language():
    row = {'name_ja': '食費', 'name_en': 'Food', 'code': 'food'}
    assert _pick_localized_name(row, 'ja') == '食費'
    assert _pick_localized_name(row, 'en') == 'Food'
    # Schema reality: name_ja + code only
    assert _pick_localized_name({'name_ja': '食費', 'code': 'food'}, 'en') == '食費'
    assert _pick_localized_name({'name_ja': '食費', 'code': 'food'}, 'ja') == '食費'


def test_category_name_never_returns_uuid_when_client_missing():
    uuid = '44796e1e-aaaa-bbbb-cccc-ddddeeee0001'
    assert _category_name(None, uuid, language='ja') == 'カテゴリ'
    assert _category_name(None, 'food', language='en') == 'food'


def test_category_name_uses_db_row_language():
    client = type('C', (), {})()
    selected: list[str] = []

    class _Resp:
        data = {'name_ja': '交通', 'code': 'transport'}

    class _Exec:
        def execute(self):
            return _Resp()

    class _Eq:
        def eq(self, *_a, **_k):
            return self

        def maybe_single(self):
            return _Exec()

    class _Select:
        def select(self, cols, *_a, **_k):
            selected.append(cols)
            return _Eq()

    client.table = lambda *_a, **_k: _Select()
    assert _category_name(client, 'node-1', language='en') == '交通'
    assert _category_name(client, 'node-1', language='ja') == '交通'
    assert selected
    assert 'name_en' not in selected[0]
    assert 'name_ja' in selected[0]
    assert 'code' in selected[0]
