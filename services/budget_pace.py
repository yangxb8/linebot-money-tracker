"""Budget pace evaluation and LINE reply prepending."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Literal, Optional, Sequence
from zoneinfo import ZoneInfo

from services.budget_pace_i18n import format_pace_warning_template, total_budget_label
from services.supabase_client import get_supabase_client, is_supabase_configured
from services.tenant_context import TenantContext

logger = logging.getLogger(__name__)

JST = ZoneInfo('Asia/Tokyo')
BudgetLevel = Literal['l2', 'l1', 'total']


@dataclass(frozen=True)
class HealthResult:
    spent_pct: Optional[float]
    time_pct: float
    pace_ratio: Optional[float]
    is_ahead: bool


@dataclass(frozen=True)
class BudgetLevelCandidate:
    level: BudgetLevel
    category_node_id: Optional[str]
    limit: Decimal
    spent: Decimal
    display_name: str


@dataclass(frozen=True)
class PaceWarning:
    level: BudgetLevel
    category_node_id: Optional[str]
    display_name: str
    daily_allowance: int
    remaining: Decimal
    limit: Decimal
    spent: Decimal
    days_remaining: int
    text: str
    source: Literal['llm', 'template'] = 'template'

    @property
    def over_amount(self) -> int:
        return int(max(self.spent - self.limit, Decimal('0')))

    @property
    def spent_pct(self) -> int:
        if self.limit <= 0:
            return 0
        return int(round(float(self.spent / self.limit) * 100))

    @property
    def is_over_budget(self) -> bool:
        return self.spent > self.limit


def _warning_bucket_key(warning: PaceWarning, *, currency: str) -> tuple:
    return (warning.level, warning.category_node_id, currency)


def compute_budget_health(
    spent: float,
    limit: Optional[float],
    elapsed_days: int,
    days_in_month: int,
) -> HealthResult:
    # Floor time at one day of the period so day-1 front-loaded spend
    # (e.g. rent on fiscal start) can still be judged ahead of pace.
    time_pct = (
        min(1.0, max(1.0 / days_in_month, max(0.0, elapsed_days) / days_in_month))
        if days_in_month > 0
        else 0.0
    )

    if limit is None or limit <= 0:
        return HealthResult(spent_pct=None, time_pct=time_pct, pace_ratio=None, is_ahead=False)

    spent_pct = spent / limit

    if elapsed_days <= 0 or time_pct <= 0:
        return HealthResult(spent_pct=spent_pct, time_pct=time_pct, pace_ratio=None, is_ahead=False)

    pace_ratio = spent_pct / time_pct
    return HealthResult(
        spent_pct=spent_pct,
        time_pct=time_pct,
        pace_ratio=pace_ratio,
        is_ahead=pace_ratio > 1,
    )


def fiscal_period_start_for_date(expense_date: date, fiscal_start_day: int = 1) -> date:
    if expense_date.day >= fiscal_start_day:
        year, month = expense_date.year, expense_date.month
    elif expense_date.month == 1:
        year, month = expense_date.year - 1, 12
    else:
        year, month = expense_date.year, expense_date.month - 1
    return date(year, month, fiscal_start_day)


def resolve_budget_month_for_tenant(tenant: TenantContext, as_of_date: date) -> date:
    """Return the fiscal-period start date for *as_of_date* on this tenant."""
    fiscal_start_day = 1
    if is_supabase_configured():
        try:
            fiscal_start_day = _fetch_fiscal_start_day(get_supabase_client(), tenant)
        except Exception:
            pass
    return fiscal_period_start_for_date(as_of_date, fiscal_start_day)


def fiscal_period_end(budget_month: date) -> date:
  from datetime import timedelta
  if budget_month.month == 12:
      next_start = date(budget_month.year + 1, 1, budget_month.day)
  else:
      next_start = date(budget_month.year, budget_month.month + 1, budget_month.day)
  return next_start - timedelta(days=1)


def _fetch_fiscal_start_day(client: Any, tenant: TenantContext) -> int:
    try:
        response = (
            client.table('tenant_settings')
            .select('fiscal_start_day')
            .eq('tenant_type', tenant.tenant_type)
            .eq('tenant_id', tenant.tenant_id)
            .maybe_single()
            .execute()
        )
        if response.data and response.data.get('fiscal_start_day') is not None:
            return int(response.data['fiscal_start_day'])
    except Exception:
        logger.warning('fetch fiscal_start_day failed; defaulting to 1', exc_info=True)
    return 1


def _has_budget(budgets: Sequence[Dict[str, Any]], level: BudgetLevel, category_node_id: Optional[str]) -> bool:
    for row in budgets:
        if row.get('budget_level') != level:
            continue
        row_node = row.get('category_node_id')
        if level == 'total':
            if row_node is None:
                return True
        elif row_node == category_node_id:
            return True
    return False


def _limit_for(budgets: Sequence[Dict[str, Any]], level: BudgetLevel, category_node_id: Optional[str]) -> Optional[Decimal]:
    for row in budgets:
        if row.get('budget_level') != level:
            continue
        row_node = row.get('category_node_id')
        if level == 'total':
            if row_node is None:
                return Decimal(str(row['amount']))
        elif row_node == category_node_id:
            return Decimal(str(row['amount']))
    return None


def _bucket_spent(spent_by_bucket: Dict[str, Any], level: BudgetLevel, category_node_id: Optional[str]) -> Decimal:
    if level == 'total':
        key = 'total'
    else:
        key = f'{level}:{category_node_id}'
    value = spent_by_bucket.get(key, 0)
    return Decimal(str(value))


def build_level_candidates(
    expense_row: Dict[str, Any],
    budgets: Sequence[Dict[str, Any]],
    spent_by_bucket: Dict[str, Any],
    category_names: Dict[str, str],
    language: str,
) -> List[BudgetLevelCandidate]:
    assigned_level = int(expense_row['assigned_level'])
    category_node_id = str(expense_row['category_node_id'])
    category_l1_id = str(expense_row['category_l1_id'])
    candidates: List[BudgetLevelCandidate] = []

    if assigned_level == 2 and _has_budget(budgets, 'l2', category_node_id):
        limit = _limit_for(budgets, 'l2', category_node_id)
        if limit is not None:
            candidates.append(
                BudgetLevelCandidate(
                    level='l2',
                    category_node_id=category_node_id,
                    limit=limit,
                    spent=_bucket_spent(spent_by_bucket, 'l2', category_node_id),
                    display_name=category_names.get(category_node_id, category_node_id),
                )
            )

    l1_node_id = category_l1_id if assigned_level == 2 else category_node_id
    if _has_budget(budgets, 'l1', l1_node_id):
        limit = _limit_for(budgets, 'l1', l1_node_id)
        if limit is not None:
            candidates.append(
                BudgetLevelCandidate(
                    level='l1',
                    category_node_id=l1_node_id,
                    limit=limit,
                    spent=_bucket_spent(spent_by_bucket, 'l1', l1_node_id),
                    display_name=category_names.get(l1_node_id, l1_node_id),
                )
            )

    if _has_budget(budgets, 'total', None):
        limit = _limit_for(budgets, 'total', None)
        if limit is not None:
            candidates.append(
                BudgetLevelCandidate(
                    level='total',
                    category_node_id=None,
                    limit=limit,
                    spent=_bucket_spent(spent_by_bucket, 'total', None),
                    display_name=total_budget_label(language),
                )
            )

    return candidates


def find_applicable_budget_candidate(
    expense_row: Dict[str, Any],
    budgets: Sequence[Dict[str, Any]],
    spent_by_bucket: Dict[str, Any],
    category_names: Dict[str, str],
    language: str,
) -> Optional[BudgetLevelCandidate]:
    """Return the budget level where spending is tracked (L2 → L1 → total cascade)."""
    candidates = build_level_candidates(
        expense_row,
        budgets,
        spent_by_bucket,
        category_names,
        language,
    )
    if not candidates:
        return None

    bucket = _resolve_spending_bucket(
        int(expense_row['assigned_level']),
        str(expense_row['category_node_id']),
        str(expense_row['category_l1_id']),
        budgets,
    )
    if bucket == 'unbudgeted':
        return None

    for candidate in candidates:
        if bucket == 'total' and candidate.level == 'total':
            return candidate
        if bucket.startswith('l1:') and candidate.level == 'l1':
            return candidate
        if bucket.startswith('l2:') and candidate.level == 'l2':
            return candidate

    return candidates[0]


def should_emit_pace_ahead_warning(
    *,
    level: BudgetLevel,
    category_node_id: Optional[str],
    is_over_budget: bool,
    is_ahead: bool,
    pace_warning_enabled_by_node: Optional[Dict[str, bool]] = None,
) -> bool:
    """Overspend always warns; pace-ahead only when the category opts in (default off).

    Total budget has no category toggle, so pace-ahead alone never warns at total —
    only overspend does.
    """
    if is_over_budget:
        return True
    if not is_ahead:
        return False
    if level == 'total' or not category_node_id:
        return False
    flags = pace_warning_enabled_by_node or {}
    return bool(flags.get(category_node_id, False))


def find_lowest_ahead_warning(
    candidates: Sequence[BudgetLevelCandidate],
    *,
    elapsed_days: int,
    days_in_month: int,
    language: str,
    pace_warning_enabled_by_node: Optional[Dict[str, bool]] = None,
) -> Optional[PaceWarning]:
    days_remaining = max(days_in_month - elapsed_days, 0)
    if days_remaining <= 0:
        return None

    for candidate in candidates:
        health = compute_budget_health(
            float(candidate.spent),
            float(candidate.limit),
            elapsed_days,
            days_in_month,
        )
        is_over_budget = candidate.spent > candidate.limit
        if not should_emit_pace_ahead_warning(
            level=candidate.level,
            category_node_id=candidate.category_node_id,
            is_over_budget=is_over_budget,
            is_ahead=health.is_ahead,
            pace_warning_enabled_by_node=pace_warning_enabled_by_node,
        ):
            continue

        remaining = max(candidate.limit - candidate.spent, Decimal('0'))
        daily_allowance = (
            int(remaining // days_remaining) if days_remaining > 0 else 0
        )
        text = format_pace_warning_template(
            level=candidate.level,
            display_name=candidate.display_name,
            daily_allowance=daily_allowance,
            days_remaining=days_remaining,
            remaining=float(remaining),
            limit=float(candidate.limit),
            spent=float(candidate.spent),
            language=language,
        )
        return PaceWarning(
            level=candidate.level,
            category_node_id=candidate.category_node_id,
            display_name=candidate.display_name,
            daily_allowance=daily_allowance,
            remaining=remaining,
            limit=candidate.limit,
            spent=candidate.spent,
            days_remaining=days_remaining,
            text=text,
            source='template',
        )
    return None


def fetch_category_display_names(
    tenant: TenantContext,
    node_ids: Sequence[str],
) -> Dict[str, str]:
    meta = fetch_category_warning_meta(tenant, node_ids)
    return {node_id: info['name'] for node_id, info in meta.items()}


def fetch_category_warning_meta(
    tenant: TenantContext,
    node_ids: Sequence[str],
) -> Dict[str, Dict[str, Any]]:
    """Return display name + pace_warning_enabled for each category node."""
    if not node_ids or not is_supabase_configured():
        return {}
    try:
        client = get_supabase_client()
        response = (
            client.table('category_nodes')
            .select('id, name_ja, code, pace_warning_enabled')
            .eq('tenant_type', tenant.tenant_type)
            .eq('tenant_id', tenant.tenant_id)
            .in_('id', list(set(node_ids)))
            .execute()
        )
        meta: Dict[str, Dict[str, Any]] = {}
        for row in response.data or []:
            node_id = str(row['id'])
            meta[node_id] = {
                'name': str(row.get('name_ja') or row.get('code') or node_id),
                'pace_warning_enabled': bool(row.get('pace_warning_enabled', False)),
            }
        return meta
    except Exception:
        logger.warning('fetch_category_warning_meta failed', exc_info=True)
        return {}


def pace_warning_flags_from_meta(meta: Dict[str, Dict[str, Any]]) -> Dict[str, bool]:
    return {
        node_id: bool(info.get('pace_warning_enabled', False))
        for node_id, info in meta.items()
    }


def _resolve_spending_bucket(
    assigned_level: int,
    category_node_id: str,
    category_l1_id: str,
    budgets: Sequence[Dict[str, Any]],
) -> str:
    if assigned_level == 2 and _has_budget(budgets, 'l2', category_node_id):
        return f'l2:{category_node_id}'
    if _has_budget(budgets, 'l1', category_l1_id):
        return f'l1:{category_l1_id}'
    if _has_budget(budgets, 'total', None):
        return 'total'
    return 'unbudgeted'


def _build_spent_by_bucket(
    client: Any,
    tenant: TenantContext,
    budget_month: date,
    month_end: date,
    currency: str,
    budgets: Sequence[Dict[str, Any]],
) -> tuple[Dict[str, Decimal], Decimal]:
    """Return exclusive pace buckets plus period-wide total spend.

    Exclusive buckets attribute each expense to at most one of l2/l1/total for
    category pace meters. ``total_spent_all`` sums every non-deleted expense in
    the period (matches web ``total_spent_all`` / dashboard total meter).
    """
    response = (
        client.table('expenses')
        .select('assigned_level, category_node_id, category_l1_id, amount')
        .eq('tenant_type', tenant.tenant_type)
        .eq('tenant_id', tenant.tenant_id)
        .eq('currency', currency)
        .is_('deleted_at', 'null')
        .gte('expense_date', budget_month.isoformat())
        .lte('expense_date', month_end.isoformat())
        .execute()
    )
    totals: Dict[str, Decimal] = {}
    total_spent_all = Decimal('0')
    for row in response.data or []:
        amount = Decimal(str(row['amount']))
        total_spent_all += amount
        bucket = _resolve_spending_bucket(
            int(row['assigned_level']),
            str(row['category_node_id']),
            str(row['category_l1_id']),
            budgets,
        )
        if bucket == 'unbudgeted':
            continue
        totals[bucket] = totals.get(bucket, Decimal('0')) + amount
    return totals, total_spent_all


def fetch_budget_summary(
    tenant: TenantContext,
    budget_month: date,
    currency: str = 'JPY',
) -> Optional[Dict[str, Any]]:
    if not is_supabase_configured():
        return None

    try:
        client = get_supabase_client()
        fiscal_start_day = _fetch_fiscal_start_day(client, tenant)
        month_end = fiscal_period_end(budget_month)
        days_in_month = (month_end - budget_month).days + 1

        today = datetime.now(JST).date()
        if today < budget_month:
            elapsed_days = 0
        elif today > month_end:
            elapsed_days = days_in_month
        else:
            elapsed_days = max(1, (today - budget_month).days + 1)

        currency_code = currency.upper()[:3]
        try:
            client.rpc(
                'lazy_copy_monthly_budgets',
                {
                    'p_tenant_type': tenant.tenant_type,
                    'p_tenant_id': tenant.tenant_id,
                    'p_budget_month': budget_month.isoformat(),
                    'p_currency': currency_code,
                },
            ).execute()
        except Exception:
            logger.exception('lazy_copy_monthly_budgets failed; continuing without copy')

        budget_response = (
            client.table('monthly_budgets')
            .select('budget_level, category_node_id, amount')
            .eq('tenant_type', tenant.tenant_type)
            .eq('tenant_id', tenant.tenant_id)
            .eq('budget_month', budget_month.isoformat())
            .eq('currency', currency_code)
            .execute()
        )
        budgets = budget_response.data or []
        has_any_limit = len(budgets) > 0
        spent_by_bucket, total_spent_all = _build_spent_by_bucket(
            client,
            tenant,
            budget_month,
            month_end,
            currency_code,
            budgets,
        )

        return {
            'budget_month': budget_month.isoformat(),
            'fiscal_start_day': fiscal_start_day,
            'days_in_month': days_in_month,
            'elapsed_days': elapsed_days,
            'currency': currency_code,
            'has_any_limit': has_any_limit,
            'budgets': budgets,
            'spent_by_bucket': {k: float(v) for k, v in spent_by_bucket.items()},
            'total_spent_all': float(total_spent_all),
        }
    except Exception:
        logger.exception('fetch_budget_summary failed')
        return None


def _path_key(expense_row: Dict[str, Any]) -> tuple:
    expense_date = expense_row.get('expense_date')
    if isinstance(expense_date, str):
        expense_date = date.fromisoformat(expense_date[:10])
    elif not isinstance(expense_date, date):
        expense_date = datetime.now(JST).date()
    return (
        int(expense_row['assigned_level']),
        str(expense_row['category_node_id']),
        str(expense_row['category_l1_id']),
        expense_date.isoformat()[:7],
        str(expense_row.get('currency', 'JPY')).upper()[:3],
    )


def evaluate_pace_warnings(
    expense_rows: Sequence[Dict[str, Any]],
    tenant: TenantContext,
    *,
    language: str,
) -> List[PaceWarning]:
    if not expense_rows:
        return []

    unique_rows: Dict[tuple, Dict[str, Any]] = {}
    for row in expense_rows:
        unique_rows[_path_key(row)] = row

    warnings: List[PaceWarning] = []
    seen_buckets: set[tuple] = set()
    summaries: Dict[tuple, Dict[str, Any]] = {}

    for row in unique_rows.values():
        expense_date = row.get('expense_date')
        if isinstance(expense_date, str):
            expense_date = date.fromisoformat(expense_date[:10])
        elif not isinstance(expense_date, date):
            expense_date = datetime.now(JST).date()

        currency = str(row.get('currency', 'JPY')).upper()[:3]
        fiscal_start_day = 1
        if is_supabase_configured():
            try:
                fiscal_start_day = _fetch_fiscal_start_day(get_supabase_client(), tenant)
            except Exception:
                pass
        budget_month = fiscal_period_start_for_date(expense_date, fiscal_start_day)
        summary_key = (budget_month.isoformat(), currency)
        if summary_key not in summaries:
            summaries[summary_key] = fetch_budget_summary(tenant, budget_month, currency) or {}

        summary = summaries[summary_key]
        if not summary.get('has_any_limit'):
            continue

        node_ids = [str(row['category_node_id']), str(row['category_l1_id'])]
        category_meta = fetch_category_warning_meta(tenant, node_ids)
        category_names = {
            node_id: str(info.get('name') or node_id)
            for node_id, info in category_meta.items()
        }
        pace_flags = pace_warning_flags_from_meta(category_meta)

        candidates = build_level_candidates(
            row,
            summary.get('budgets', []),
            summary.get('spent_by_bucket', {}),
            category_names,
            language,
        )
        warning = find_lowest_ahead_warning(
            candidates,
            elapsed_days=int(summary.get('elapsed_days', 0)),
            days_in_month=int(summary.get('days_in_month', 0)),
            language=language,
            pace_warning_enabled_by_node=pace_flags,
        )
        if warning is not None:
            bucket_key = _warning_bucket_key(warning, currency=currency)
            if bucket_key in seen_buckets:
                continue
            seen_buckets.add(bucket_key)
            warnings.append(warning)

    return warnings


def format_pace_warnings(warnings: Sequence[PaceWarning]) -> str:
    return '\n'.join(w.text for w in warnings)


async def _format_warnings_with_llm(
    warnings: Sequence[PaceWarning],
    *,
    language: str,
    gemini: Any,
    tenant: TenantContext,
) -> List[PaceWarning]:
    from services.bot_persona import resolve_persona_for_tenant
    from services.budget_pace_prompt import build_budget_pace_prompt
    from services.usage_metering import llm_operation_scope

    persona = resolve_persona_for_tenant(tenant)
    formatted: List[PaceWarning] = []
    for warning in warnings:
        try:
            prompt = build_budget_pace_prompt(
                language=language,
                level=warning.level,
                display_name=warning.display_name,
                remaining=float(warning.remaining),
                limit=float(warning.limit),
                spent=float(warning.spent),
                over_amount=warning.over_amount,
                spent_pct=warning.spent_pct,
                is_over_budget=warning.is_over_budget,
                days_remaining=warning.days_remaining,
                daily_allowance=warning.daily_allowance,
                persona=persona,
            )
            with llm_operation_scope('budget_pace'):
                text = (await gemini.generate_reply(prompt)).strip()
            if text:
                formatted.append(
                    PaceWarning(
                        level=warning.level,
                        category_node_id=warning.category_node_id,
                        display_name=warning.display_name,
                        daily_allowance=warning.daily_allowance,
                        remaining=warning.remaining,
                        limit=warning.limit,
                        spent=warning.spent,
                        days_remaining=warning.days_remaining,
                        text=text,
                        source='llm',
                    )
                )
            else:
                formatted.append(warning)
        except Exception:
            logger.warning('LLM budget pace warning failed; using template', exc_info=True)
            formatted.append(warning)
    return formatted


async def maybe_prepend_budget_pace_warning(
    body: str,
    *,
    expense_rows: Sequence[Dict[str, Any]],
    tenant: TenantContext,
    language: str,
    gemini: Any = None,
) -> str:
    if not body or not expense_rows:
        return body

    try:
        warnings = evaluate_pace_warnings(expense_rows, tenant, language=language)
        if not warnings:
            return body

        if gemini is not None:
            warnings = await _format_warnings_with_llm(
                warnings, language=language, gemini=gemini, tenant=tenant
            )

        warning_block = format_pace_warnings(warnings)
        if not warning_block:
            return body
        return f'{warning_block}\n\n{body}'
    except Exception:
        logger.exception('maybe_prepend_budget_pace_warning failed')
        return body


def expense_rows_from_enriched(
    items: Sequence[Dict[str, Any]],
    context: Any,
) -> List[Dict[str, Any]]:
    from services.category_taxonomy import resolve_code
    from services.expense_repository import expense_date_for_item

    rows: List[Dict[str, Any]] = []
    for item in items:
        code = item.get('category_guess_code')
        if not code:
            continue
        node = resolve_code(str(code), context.tenant)
        rows.append(
            {
                'assigned_level': node.level,
                'category_node_id': node.id,
                'category_l1_id': node.l1_id,
                'expense_date': expense_date_for_item(item),
                'currency': str(item.get('currency') or 'JPY').upper()[:3],
            }
        )
    return rows


def expense_row_from_insert_row(row: Any) -> Dict[str, Any]:
    return {
        'assigned_level': row.assigned_level,
        'category_node_id': row.category_node_id,
        'category_l1_id': row.category_l1_id,
        'expense_date': row.expense_date,
        'currency': row.currency,
    }


def expense_row_from_expense_row(row: Any) -> Dict[str, Any]:
    return {
        'assigned_level': row.assigned_level,
        'category_node_id': row.category_node_id,
        'category_l1_id': row.category_l1_id,
        'expense_date': row.expense_date,
        'currency': row.currency,
    }
