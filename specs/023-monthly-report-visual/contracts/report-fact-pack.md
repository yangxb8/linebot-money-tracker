# Contract: Report Fact Pack

**Feature**: 023-monthly-report-visual  
**Type**: Internal Python API

## Module

`services/monthly_report_fact_pack.py`

## Builder

```text
build_report_fact_pack(
    *,
    snapshot: dict,
    period: ReportPeriod,
    language: str,
    persona: PersonaSettings | equivalent,
) -> ReportFactPack
```

### Inputs

| Input | Requirement |
| ----- | ----------- |
| `snapshot` | Output of `build_budget_snapshot` (022) — numeric truth for spent/limit/pace |
| `period` | Fiscal `period_start` / `period_end` |
| `language` | Resolved reply language for this ask |
| `persona` | Active persona preset, emoji level, custom style text |

### Outputs

`ReportFactPack` (dataclass or typed dict) matching [data-model.md](../data-model.md):

- Localized `title`, `period.label`, `chart_chrome.*`
- Localized category `name`s (no UUID primary labels)
- Numeric amounts **and** yen display strings for every plotted series
- `insight_facts` suitable for template insight and for grounding the text insight LLM
- `persona` + `overspend_severity` + `top_spend_category` for visual prompting / fingerprint

### Invariants

1. Display strings for amounts MUST be pure functions of the numeric fields (e.g. `¥1,503` from `1503`).
2. Rebuilding the pack twice for the same snapshot/language/persona MUST yield equal numbers and stable label selection.
3. Builder MUST NOT call Gemini.

## Snapshot localization helper

`monthly_report_snapshot._category_name(client, node_id, language)` (or equivalent) MUST accept language and apply the preference table in data-model.md.

## Consumers

| Consumer | Use |
| -------- | --- |
| `monthly_report_insights` | Ground commentary; prefer fact-pack names/facts over raw snapshot |
| `monthly_report_render` | Base PNG labels + bars |
| `monthly_report_visual` | Prompt + validation expected amounts |
| `monthly_report_repository` | Persist into artifact JSON |
