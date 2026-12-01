"""Tests for budget pace evaluation and reply prepending."""

from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

from services.budget_pace import (
    BudgetLevelCandidate,
    build_level_candidates,
    compute_budget_health,
    evaluate_pace_warnings,
    expense_rows_from_enriched,
    find_applicable_budget_candidate,
    find_lowest_ahead_warning,
    fiscal_period_start_for_date,
    maybe_prepend_budget_pace_warning,
    should_emit_pace_ahead_warning,
)
from services.message_context import MessageContext
from services.tenant_context import TenantContext


class TestComputeBudgetHealth(unittest.TestCase):
    def test_neutral_when_no_limit(self):
        health = compute_budget_health(5000, None, 10, 30)
        self.assertFalse(health.is_ahead)
        self.assertIsNone(health.pace_ratio)

    def test_on_pace_on_day_1_within_one_day_allotment(self):
        health = compute_budget_health(1000, 50000, 1, 30)
        self.assertFalse(health.is_ahead)
        self.assertIsNotNone(health.pace_ratio)
        self.assertAlmostEqual(health.time_pct, 1 / 30)

    def test_ahead_on_day_1_with_front_loaded_spend(self):
        # Fixed costs often post on fiscal start day.
        health = compute_budget_health(169516, 180000, 1, 31)
        self.assertTrue(health.is_ahead)
        self.assertGreater(health.pace_ratio, 1.25)

    def test_neutral_before_period_starts(self):
        health = compute_budget_health(5000, 50000, 0, 30)
        self.assertFalse(health.is_ahead)
        self.assertIsNone(health.pace_ratio)

    def test_good_when_under_pace(self):
        health = compute_budget_health(10000, 50000, 15, 30)
        self.assertFalse(health.is_ahead)

    def test_bad_when_far_over_pace(self):
        health = compute_budget_health(35000, 50000, 7, 30)
        self.assertTrue(health.is_ahead)

    def test_handles_over_100_percent_spent(self):
        health = compute_budget_health(60000, 50000, 20, 30)
        self.assertTrue(health.is_ahead)


class TestLowestAheadSelection(unittest.TestCase):
    def _candidate(self, level, node_id, limit, spent, name):
        return BudgetLevelCandidate(
            level=level,
            category_node_id=node_id,
            limit=Decimal(limit),
            spent=Decimal(spent),
            display_name=name,
        )

    def _enabled(self, *node_ids):
        return {node_id: True for node_id in node_ids if node_id}

    def test_warns_l2_when_all_levels_ahead(self):
        candidates = [
            self._candidate('l2', 'l2-id', 10000, 9000, '外食'),
            self._candidate('l1', 'l1-id', 50000, 45000, '食費'),
            self._candidate('total', None, 100000, 90000, '総予算'),
        ]
        warning = find_lowest_ahead_warning(
            candidates,
            elapsed_days=10,
            days_in_month=30,
            language='ja',
            pace_warning_enabled_by_node=self._enabled('l2-id', 'l1-id'),
        )
        self.assertIsNotNone(warning)
        self.assertEqual(warning.level, 'l2')

    def test_skips_pace_ahead_when_category_opt_in_off(self):
        candidates = [
            self._candidate('l2', 'l2-id', 10000, 9000, '外食'),
            self._candidate('l1', 'l1-id', 50000, 10000, '食費'),
        ]
        warning = find_lowest_ahead_warning(
            candidates,
            elapsed_days=10,
            days_in_month=30,
            language='ja',
            pace_warning_enabled_by_node={},
        )
        self.assertIsNone(warning)

    def test_cascades_to_enabled_parent_when_l2_opt_in_off(self):
        candidates = [
            self._candidate('l2', 'l2-id', 10000, 9000, '外食'),
            self._candidate('l1', 'l1-id', 50000, 45000, '食費'),
        ]
        warning = find_lowest_ahead_warning(
            candidates,
            elapsed_days=10,
            days_in_month=30,
            language='ja',
            pace_warning_enabled_by_node={'l1-id': True},
        )
        self.assertIsNotNone(warning)
        self.assertEqual(warning.level, 'l1')

    def test_total_pace_ahead_alone_does_not_warn(self):
        candidates = [self._candidate('total', None, 100000, 90000, '総予算')]
        warning = find_lowest_ahead_warning(
            candidates,
            elapsed_days=10,
            days_in_month=30,
            language='ja',
        )
        self.assertIsNone(warning)

    def test_total_overspend_always_warns(self):
        candidates = [self._candidate('total', None, 100000, 110000, '総予算')]
        warning = find_lowest_ahead_warning(
            candidates,
            elapsed_days=20,
            days_in_month=30,
            language='ja',
        )
        self.assertIsNotNone(warning)
        self.assertEqual(warning.level, 'total')
        self.assertTrue(warning.is_over_budget)

    def test_category_overspend_warns_even_when_opt_in_off(self):
        candidates = [self._candidate('l2', 'l2-id', 50000, 60000, '外食')]
        warning = find_lowest_ahead_warning(
            candidates,
            elapsed_days=20,
            days_in_month=30,
            language='ja',
            pace_warning_enabled_by_node={'l2-id': False},
        )
        self.assertIsNotNone(warning)
        self.assertTrue(warning.is_over_budget)

    def test_warns_l1_when_l2_on_pace(self):
        candidates = [
            self._candidate('l2', 'l2-id', 10000, 2000, '外食'),
            self._candidate('l1', 'l1-id', 50000, 45000, '食費'),
        ]
        warning = find_lowest_ahead_warning(
            candidates,
            elapsed_days=10,
            days_in_month=30,
            language='ja',
            pace_warning_enabled_by_node=self._enabled('l2-id', 'l1-id'),
        )
        self.assertIsNotNone(warning)
        self.assertEqual(warning.level, 'l1')

    def test_no_warning_when_on_pace(self):
        candidates = [self._candidate('l2', 'l2-id', 50000, 10000, '外食')]
        warning = find_lowest_ahead_warning(
            candidates,
            elapsed_days=15,
            days_in_month=30,
            language='ja',
            pace_warning_enabled_by_node=self._enabled('l2-id'),
        )
        self.assertIsNone(warning)

    def test_warns_on_day_1_when_front_loaded_ahead(self):
        candidates = [self._candidate('l1', 'l1-id', 180000, 169516, '固定')]
        warning = find_lowest_ahead_warning(
            candidates,
            elapsed_days=1,
            days_in_month=31,
            language='ja',
            pace_warning_enabled_by_node=self._enabled('l1-id'),
        )
        self.assertIsNotNone(warning)
        self.assertEqual(warning.level, 'l1')

    def test_no_warning_on_day_1_when_within_one_day_allotment(self):
        candidates = [self._candidate('l2', 'l2-id', 50000, 1000, '外食')]
        warning = find_lowest_ahead_warning(
            candidates,
            elapsed_days=1,
            days_in_month=30,
            language='ja',
            pace_warning_enabled_by_node=self._enabled('l2-id'),
        )
        self.assertIsNone(warning)

    def test_over_budget_shows_overrun_amount_and_pct(self):
        candidates = [self._candidate('l2', 'l2-id', 50000, 60000, '外食')]
        warning = find_lowest_ahead_warning(candidates, elapsed_days=20, days_in_month=30, language='ja')
        self.assertIsNotNone(warning)
        assert warning is not None
        self.assertTrue(warning.is_over_budget)
        self.assertEqual(warning.over_amount, 10000)
        self.assertEqual(warning.spent_pct, 120)
        self.assertIn('¥10,000', warning.text)
        self.assertIn('120%', warning.text)
        self.assertNotIn('¥0', warning.text)

    def test_tight_budget_shows_remaining_not_zero_daily(self):
        candidates = [self._candidate('l2', 'l2-id', 10000, 9985, '外食')]
        warning = find_lowest_ahead_warning(
            candidates,
            elapsed_days=10,
            days_in_month=30,
            language='en',
            pace_warning_enabled_by_node=self._enabled('l2-id'),
        )
        self.assertIsNotNone(warning)
        assert warning is not None
        self.assertFalse(warning.is_over_budget)
        self.assertEqual(warning.daily_allowance, 0)
        self.assertIn('Only ¥15', warning.text)
        self.assertNotIn('¥0/day', warning.text)


class TestShouldEmitPaceAheadWarning(unittest.TestCase):
    def test_overspend_always(self):
        self.assertTrue(
            should_emit_pace_ahead_warning(
                level='l2',
                category_node_id='x',
                is_over_budget=True,
                is_ahead=True,
                pace_warning_enabled_by_node={'x': False},
            )
        )

    def test_pace_requires_opt_in(self):
        self.assertFalse(
            should_emit_pace_ahead_warning(
                level='l2',
                category_node_id='x',
                is_over_budget=False,
                is_ahead=True,
                pace_warning_enabled_by_node={},
            )
        )
        self.assertTrue(
            should_emit_pace_ahead_warning(
                level='l2',
                category_node_id='x',
                is_over_budget=False,
                is_ahead=True,
                pace_warning_enabled_by_node={'x': True},
            )
        )


class TestBuildLevelCandidates(unittest.TestCase):
    def test_skips_undefined_levels(self):
        budgets = [
            {'budget_level': 'l2', 'category_node_id': 'l2-id', 'amount': 10000},
            {'budget_level': 'total', 'category_node_id': None, 'amount': 100000},
        ]
        expense = {
            'assigned_level': 2,
            'category_node_id': 'l2-id',
            'category_l1_id': 'l1-id',
        }
        candidates = build_level_candidates(
            expense,
            budgets,
            {'l2:l2-id': 5000, 'total': 20000},
            {'l2-id': '外食'},
            'ja',
        )
        levels = [c.level for c in candidates]
        self.assertEqual(levels, ['l2', 'total'])


class TestFindApplicableBudgetCandidate(unittest.TestCase):
    def test_uses_l1_when_l2_budget_missing(self):
        budgets = [
            {'budget_level': 'l1', 'category_node_id': 'l1-id', 'amount': 50000},
            {'budget_level': 'total', 'category_node_id': None, 'amount': 100000},
        ]
        expense = {
            'assigned_level': 2,
            'category_node_id': 'l2-id',
            'category_l1_id': 'l1-id',
        }
        candidate = find_applicable_budget_candidate(
            expense,
            budgets,
            {'l1:l1-id': 20000, 'total': 25000},
            {'l2-id': '电子游戏', 'l1-id': '休闲'},
            'zh',
        )
        self.assertIsNotNone(candidate)
        assert candidate is not None
        self.assertEqual(candidate.level, 'l1')
        self.assertEqual(candidate.display_name, '休闲')


class TestFiscalPeriodStart(unittest.TestCase):
    def test_calendar_month(self):
        self.assertEqual(
            fiscal_period_start_for_date(date(2026, 6, 15), 1),
            date(2026, 6, 1),
        )

    def test_custom_fiscal_start(self):
        self.assertEqual(
            fiscal_period_start_for_date(date(2026, 6, 10), 25),
            date(2026, 5, 25),
        )


class TestMaybePrependBudgetPaceWarning(unittest.IsolatedAsyncioTestCase):
    async def test_prepends_when_ahead(self):
        warning = find_lowest_ahead_warning(
            [
                BudgetLevelCandidate('l2', 'l2-id', Decimal(10000), Decimal(9000), '外食'),
            ],
            elapsed_days=10,
            days_in_month=30,
            language='ja',
            pace_warning_enabled_by_node={'l2-id': True},
        )
        with patch('services.budget_pace.evaluate_pace_warnings', return_value=[warning]):
            result = await maybe_prepend_budget_pace_warning(
                '検出した支出:',
                expense_rows=[{'assigned_level': 2}],
                tenant=TenantContext.personal('u1'),
                language='ja',
            )
        self.assertTrue(result.startswith('⚠️'))
        self.assertIn('\n\n検出した支出:', result)

    async def test_unchanged_when_no_warnings(self):
        with patch('services.budget_pace.evaluate_pace_warnings', return_value=[]):
            result = await maybe_prepend_budget_pace_warning(
                '検出した支出:',
                expense_rows=[{'assigned_level': 2}],
                tenant=TenantContext.personal('u1'),
                language='ja',
            )
        self.assertEqual(result, '検出した支出:')

    async def test_llm_fallback_on_failure(self):
        warning = find_lowest_ahead_warning(
            [
                BudgetLevelCandidate('l2', 'l2-id', Decimal(10000), Decimal(9000), '外食'),
            ],
            elapsed_days=10,
            days_in_month=30,
            language='ja',
            pace_warning_enabled_by_node={'l2-id': True},
        )
        gemini = MagicMock()
        gemini.generate_reply = AsyncMock(side_effect=RuntimeError('llm down'))
        with patch('services.budget_pace.evaluate_pace_warnings', return_value=[warning]):
            result = await maybe_prepend_budget_pace_warning(
                'Body',
                expense_rows=[{'assigned_level': 2}],
                tenant=TenantContext.personal('u1'),
                language='ja',
                gemini=gemini,
            )
        self.assertIn('⚠️', result)
        self.assertIn('Body', result)

    async def test_returns_body_on_evaluation_error(self):
        with patch('services.budget_pace.evaluate_pace_warnings', side_effect=RuntimeError('rpc fail')):
            result = await maybe_prepend_budget_pace_warning(
                'Body',
                expense_rows=[{'assigned_level': 2}],
                tenant=TenantContext.personal('u1'),
                language='ja',
            )
        self.assertEqual(result, 'Body')


class TestFetchBudgetSummaryLazyCopy(unittest.TestCase):
    @patch(
        'services.budget_pace._build_spent_by_bucket',
        return_value=({}, Decimal('0')),
    )
    @patch('services.budget_pace._fetch_fiscal_start_day', return_value=24)
    @patch('services.budget_pace.is_supabase_configured', return_value=True)
    @patch('services.budget_pace.get_supabase_client')
    def test_calls_lazy_copy_before_reading_budgets(
        self,
        get_client,
        _configured,
        _fiscal_day,
        _spent,
    ):
        from services.budget_pace import fetch_budget_summary

        rpc_execute = MagicMock()
        rpc_execute.execute.return_value = MagicMock(data=True)
        table_execute = MagicMock()
        table_execute.execute.return_value = MagicMock(
            data=[{'budget_level': 'total', 'category_node_id': None, 'amount': 100000}]
        )
        table_chain = MagicMock()
        table_chain.select.return_value = table_chain
        table_chain.eq.return_value = table_chain
        table_chain.execute.return_value = table_execute.execute.return_value

        client = MagicMock()
        client.rpc.return_value = rpc_execute
        client.table.return_value = table_chain
        get_client.return_value = client

        summary = fetch_budget_summary(
            TenantContext.personal('u1'),
            date(2026, 7, 24),
            'JPY',
        )

        client.rpc.assert_called_once_with(
            'lazy_copy_monthly_budgets',
            {
                'p_tenant_type': 'user',
                'p_tenant_id': 'u1',
                'p_budget_month': '2026-07-24',
                'p_currency': 'JPY',
            },
        )
        self.assertTrue(summary['has_any_limit'])
        self.assertEqual(summary['budgets'][0]['amount'], 100000)

    @patch(
        'services.budget_pace._build_spent_by_bucket',
        return_value=({}, Decimal('0')),
    )
    @patch('services.budget_pace._fetch_fiscal_start_day', return_value=1)
    @patch('services.budget_pace.is_supabase_configured', return_value=True)
    @patch('services.budget_pace.get_supabase_client')
    def test_continues_when_lazy_copy_rpc_fails(
        self,
        get_client,
        _configured,
        _fiscal_day,
        _spent,
    ):
        from services.budget_pace import fetch_budget_summary

        rpc_execute = MagicMock()
        rpc_execute.execute.side_effect = RuntimeError('rpc down')
        table_chain = MagicMock()
        table_chain.select.return_value = table_chain
        table_chain.eq.return_value = table_chain
        table_chain.execute.return_value = MagicMock(data=[])

        client = MagicMock()
        client.rpc.return_value = rpc_execute
        client.table.return_value = table_chain
        get_client.return_value = client

        summary = fetch_budget_summary(
            TenantContext.personal('u1'),
            date(2026, 7, 1),
            'JPY',
        )
        self.assertIsNotNone(summary)
        self.assertFalse(summary['has_any_limit'])


class TestEvaluatePaceWarnings(unittest.TestCase):
    @patch('services.budget_pace.fetch_budget_summary')
    @patch(
        'services.budget_pace.fetch_category_warning_meta',
        return_value={'l2-id': {'name': '外食', 'pace_warning_enabled': True}},
    )
    def test_evaluates_with_mock_summary(self, _meta, fetch_summary):
        fetch_summary.return_value = {
            'has_any_limit': True,
            'elapsed_days': 10,
            'days_in_month': 30,
            'budgets': [{'budget_level': 'l2', 'category_node_id': 'l2-id', 'amount': 10000}],
            'spent_by_bucket': {'l2:l2-id': 9000},
        }
        rows = [
            {
                'assigned_level': 2,
                'category_node_id': 'l2-id',
                'category_l1_id': 'l1-id',
                'expense_date': date(2026, 6, 15),
                'currency': 'JPY',
            }
        ]
        warnings = evaluate_pace_warnings(rows, TenantContext.personal('u1'), language='ja')
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0].level, 'l2')

    @patch('services.budget_pace.fetch_budget_summary')
    @patch(
        'services.budget_pace.fetch_category_warning_meta',
        return_value={'l2-id': {'name': '外食', 'pace_warning_enabled': False}},
    )
    def test_skips_pace_ahead_when_disabled(self, _meta, fetch_summary):
        fetch_summary.return_value = {
            'has_any_limit': True,
            'elapsed_days': 10,
            'days_in_month': 30,
            'budgets': [{'budget_level': 'l2', 'category_node_id': 'l2-id', 'amount': 10000}],
            'spent_by_bucket': {'l2:l2-id': 9000},
        }
        rows = [
            {
                'assigned_level': 2,
                'category_node_id': 'l2-id',
                'category_l1_id': 'l1-id',
                'expense_date': date(2026, 6, 15),
                'currency': 'JPY',
            }
        ]
        warnings = evaluate_pace_warnings(rows, TenantContext.personal('u1'), language='ja')
        self.assertEqual(warnings, [])

    @patch('services.budget_pace.fetch_budget_summary')
    @patch(
        'services.budget_pace.fetch_category_warning_meta',
        return_value={
            'l2-a': {'name': '外食', 'pace_warning_enabled': False},
            'l2-b': {'name': '超市', 'pace_warning_enabled': False},
            'l1-id': {'name': '食費', 'pace_warning_enabled': True},
        },
    )
    def test_dedupes_same_l1_bucket_across_multiple_l2_paths(self, _meta, fetch_summary):
        fetch_summary.return_value = {
            'has_any_limit': True,
            'elapsed_days': 10,
            'days_in_month': 30,
            'budgets': [{'budget_level': 'l1', 'category_node_id': 'l1-id', 'amount': 50000}],
            'spent_by_bucket': {'l1:l1-id': 45000},
        }
        rows = [
            {
                'assigned_level': 2,
                'category_node_id': 'l2-a',
                'category_l1_id': 'l1-id',
                'expense_date': date(2026, 6, 15),
                'currency': 'JPY',
            },
            {
                'assigned_level': 2,
                'category_node_id': 'l2-b',
                'category_l1_id': 'l1-id',
                'expense_date': date(2026, 6, 15),
                'currency': 'JPY',
            },
        ]
        warnings = evaluate_pace_warnings(rows, TenantContext.personal('u1'), language='ja')
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0].level, 'l1')
        self.assertEqual(warnings[0].category_node_id, 'l1-id')

    @patch('services.budget_pace.fetch_budget_summary')
    @patch(
        'services.budget_pace.fetch_category_warning_meta',
        return_value={
            'l2-a': {'name': '外食', 'pace_warning_enabled': False},
            'l2-b': {'name': '交通', 'pace_warning_enabled': False},
            'l1-a': {'name': '食費', 'pace_warning_enabled': True},
            'l1-b': {'name': '交通費', 'pace_warning_enabled': True},
        },
    )
    def test_keeps_distinct_l1_buckets(self, _meta, fetch_summary):
        fetch_summary.return_value = {
            'has_any_limit': True,
            'elapsed_days': 10,
            'days_in_month': 30,
            'budgets': [
                {'budget_level': 'l1', 'category_node_id': 'l1-a', 'amount': 50000},
                {'budget_level': 'l1', 'category_node_id': 'l1-b', 'amount': 20000},
            ],
            'spent_by_bucket': {'l1:l1-a': 45000, 'l1:l1-b': 18000},
        }
        rows = [
            {
                'assigned_level': 2,
                'category_node_id': 'l2-a',
                'category_l1_id': 'l1-a',
                'expense_date': date(2026, 6, 15),
                'currency': 'JPY',
            },
            {
                'assigned_level': 2,
                'category_node_id': 'l2-b',
                'category_l1_id': 'l1-b',
                'expense_date': date(2026, 6, 15),
                'currency': 'JPY',
            },
        ]
        warnings = evaluate_pace_warnings(rows, TenantContext.personal('u1'), language='ja')
        self.assertEqual(len(warnings), 2)
        self.assertEqual({w.category_node_id for w in warnings}, {'l1-a', 'l1-b'})


class TestExpenseRowsFromEnriched(unittest.TestCase):
    def test_builds_rows_from_enriched_items(self):
        context = MessageContext(
            tenant=TenantContext.personal('u1'),
            source_message_id='msg-1',
            reply_language='ja',
        )
        rows = expense_rows_from_enriched(
            [
                {
                    'description': 'Lunch',
                    'amount': 1200,
                    'currency': 'JPY',
                    'category_guess_code': 'unknown',
                }
            ],
            context,
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['assigned_level'], 1)


if __name__ == '__main__':
    unittest.main()
