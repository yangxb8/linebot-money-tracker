"""Authoritative localized fact pack for monthly report visuals."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence

from services.bot_persona import PersonaConfig, get_active_persona
from services.confirmation_i18n import t
from services.monthly_report_period import ReportPeriod

SCHEMA_VERSION = 'fact_pack_v1'
# Bump when snapshot/fact semantics change so cached artifacts regenerate.
VISUAL_PIPELINE_VERSION = 'report_visual_v2'


def format_yen(amount: float | int) -> str:
    return f'¥{int(round(float(amount))):,}'


@dataclass
class ReportFactPack:
    schema_version: str
    language: str
    period: Dict[str, Any]
    title: str
    has_any_budget: bool
    currency: str
    total: Optional[Dict[str, Any]]
    categories: List[Dict[str, Any]]
    spending_total: float
    spending_total_display: str
    overspend_severity: str
    top_spend_category: Optional[Dict[str, Any]]
    insight_facts: List[str]
    persona: Dict[str, Any]
    chart_chrome: Dict[str, str]
    visual_pipeline_version: str = VISUAL_PIPELINE_VERSION

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def key_amounts(self) -> List[int]:
        """Whole-yen figures that must appear correctly on the image."""
        amounts: List[int] = []
        if self.has_any_budget and self.total:
            for key in ('spent', 'limit', 'remaining'):
                if self.total.get(key) is not None:
                    amounts.append(int(round(float(self.total[key]))))
            for cat in self.categories:
                for key in ('spent', 'limit'):
                    if cat.get(key) is not None:
                        amounts.append(int(round(float(cat[key]))))
        else:
            amounts.append(int(round(float(self.spending_total))))
        # Deduplicate while preserving order
        seen = set()
        out: List[int] = []
        for value in amounts:
            if value in seen:
                continue
            seen.add(value)
            out.append(value)
        return out


def _amount_block(limit: float, spent: float, remaining: Optional[float] = None) -> Dict[str, Any]:
    rem = float(remaining) if remaining is not None else float(limit) - float(spent)
    return {
        'limit': float(limit),
        'spent': float(spent),
        'remaining': rem,
        'limit_display': format_yen(limit),
        'spent_display': format_yen(spent),
        'remaining_display': format_yen(rem),
    }


def build_report_fact_pack(
    *,
    snapshot: Mapping[str, Any],
    period: ReportPeriod,
    language: str,
    persona: Optional[PersonaConfig] = None,
) -> ReportFactPack:
    active = persona or get_active_persona()
    lang = language or 'ja'
    title = t(lang, 'monthly_report_title')
    chrome = {
        'budget_vs_actual': t(lang, 'monthly_report_chart_budget_vs_actual'),
        'insights_heading': t(lang, 'monthly_report_insights_heading'),
        'spend_only': t(lang, 'monthly_report_chart_spend'),
        'total': t(lang, 'monthly_report_chart_total'),
    }
    period_label = period.label
    period_payload = {
        'period_start': period.period_start.isoformat(),
        'period_end': period.period_end.isoformat(),
        'label': period_label,
    }

    has_budget = bool(snapshot.get('has_any_budget'))
    categories_out: List[Dict[str, Any]] = []
    total_out: Optional[Dict[str, Any]] = None
    insight_facts: List[str] = []

    if has_budget:
        total = snapshot.get('total') or {}
        if total:
            block = _amount_block(
                float(total.get('limit') or 0),
                float(total.get('spent') or 0),
                float(total['remaining']) if total.get('remaining') is not None else None,
            )
            block['pace_ratio'] = total.get('pace_ratio')
            total_out = block
            insight_facts.append(
                t(
                    lang,
                    'monthly_report_insight_total',
                    spent=f'{int(block["spent"]):,}',
                    limit=f'{int(block["limit"]):,}',
                    remaining=f'{int(block["remaining"]):,}',
                )
            )
        for cat in snapshot.get('categories') or []:
            block = _amount_block(
                float(cat.get('limit') or 0),
                float(cat.get('spent') or 0),
                float(cat['remaining']) if cat.get('remaining') is not None else None,
            )
            categories_out.append(
                {
                    'category_node_id': cat.get('category_node_id'),
                    'name': str(cat.get('name') or t(lang, 'monthly_report_category_generic')),
                    'level': cat.get('level'),
                    'pace_ratio': cat.get('pace_ratio'),
                    'variance_rank': cat.get('variance_rank'),
                    **block,
                }
            )
        if categories_out:
            names = ', '.join(c['name'] for c in categories_out[:3])
            insight_facts.append(t(lang, 'monthly_report_insight_drivers', names=names))
    spending_total = float(snapshot.get('spending_total') or (total_out or {}).get('spent') or 0)
    if not has_budget:
        insight_facts.append(
            t(
                lang,
                'monthly_report_insight_no_budget',
                period=period_label,
                spent=f'{int(spending_total):,}',
            )
        )

    top = snapshot.get('top_spend_category')
    top_out = None
    if isinstance(top, Mapping) and top:
        top_out = {
            'id': top.get('id') or top.get('category_node_id'),
            'name': str(top.get('name') or t(lang, 'monthly_report_category_generic')),
        }

    return ReportFactPack(
        schema_version=SCHEMA_VERSION,
        language=lang,
        period=period_payload,
        title=title,
        has_any_budget=has_budget,
        currency=str(snapshot.get('currency') or 'JPY'),
        total=total_out,
        categories=categories_out,
        spending_total=spending_total,
        spending_total_display=format_yen(spending_total),
        overspend_severity=str(snapshot.get('overspend_severity') or 'none'),
        top_spend_category=top_out,
        insight_facts=insight_facts,
        persona={
            'preset': active.preset,
            'emoji_level': int(active.emoji_level),
            'custom_style': (active.custom_text or '')[:200],
        },
        chart_chrome=chrome,
    )


def fact_pack_from_mapping(data: Mapping[str, Any]) -> ReportFactPack:
    """Rebuild a ReportFactPack from persisted JSON (best-effort)."""
    return ReportFactPack(
        schema_version=str(data.get('schema_version') or SCHEMA_VERSION),
        language=str(data.get('language') or 'ja'),
        period=dict(data.get('period') or {}),
        title=str(data.get('title') or ''),
        has_any_budget=bool(data.get('has_any_budget')),
        currency=str(data.get('currency') or 'JPY'),
        total=data.get('total'),
        categories=list(data.get('categories') or []),
        spending_total=float(data.get('spending_total') or 0),
        spending_total_display=str(data.get('spending_total_display') or format_yen(0)),
        overspend_severity=str(data.get('overspend_severity') or 'none'),
        top_spend_category=data.get('top_spend_category'),
        insight_facts=list(data.get('insight_facts') or []),
        persona=dict(data.get('persona') or {}),
        chart_chrome=dict(data.get('chart_chrome') or {}),
        visual_pipeline_version=str(data.get('visual_pipeline_version') or VISUAL_PIPELINE_VERSION),
    )
