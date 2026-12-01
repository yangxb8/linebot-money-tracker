# Data Model: Monthly Report Visual Redesign

**Feature**: 023-monthly-report-visual

## Relationship to 022

Reuses `monthly_report_artifacts`, `monthly_report_tips`, and Storage bucket `monthly-reports`. This feature **enriches** what is stored at prepare time; it does not introduce a second artifact row per period.

```text
tenant
  └── monthly_report_artifacts
        ├── snapshot_json / fact_pack (enriched)
        ├── insight_text
        ├── storage_path → PNG (LLM visual or base fallback)
        └── visual provenance (source, model, pipeline_version)
```

## Entity: Report Fact Pack (derived; stored in artifact JSON)

Authoritative prepare-time payload. Built by script before any image LLM call.

| Field | Type | Notes |
| ----- | ---- | ----- |
| schema_version | string | e.g. `fact_pack_v1` |
| language | string | Resolved reply language (`ja` / `en` / …) |
| period | object | `period_start`, `period_end`, `label` (localized display string) |
| title | string | Localized report title |
| has_any_budget | bool | |
| currency | string | `JPY` |
| total | object \| null | `limit`, `spent`, `remaining`, `pace_ratio` as numbers; plus `limit_display` / `spent_display` / `remaining_display` formatted strings |
| categories | array | ≤3 worst-variance rows: `category_node_id`, `name` (localized human), `level`, numeric amounts + display strings, `overshoot`, `ahead`, `pace_ratio` |
| spending_total | number | Used when no budget |
| spending_total_display | string | |
| overspend_severity | string | `none` \| `caution` \| `high` |
| top_spend_category | object \| null | `id`, `name` (localized) |
| insight_facts | array[string] | Deterministic bullet facts for insight LLM / templates |
| persona | object | `preset`, `emoji_level`, `custom_style` (trimmed), other style inputs needed for fingerprint |
| chart_chrome | object | Localized strings: budget_vs_actual, insights_heading, spend_only, etc. |

**Validation rules**:
- Every amount shown to users MUST have both numeric (int/float yen) and display string derived from the numeric value (no independent LLM formatting).
- `categories[].name` MUST NOT equal a UUID / UUID prefix when a category display name exists in DB.
- `language` MUST match the language used for `title`, `period.label`, `chart_chrome`, and category names selection.

## Entity: monthly_report_artifacts (additive fields)

Prefer storing new data inside jsonb to avoid a heavy migration. If columns are added:

| Column / JSON key | Type | Notes |
| ----------------- | ---- | ----- |
| snapshot_json | jsonb | MAY embed `fact_pack` key **or** be replaced by fact-pack-shaped document with backward-compatible chart fields |
| visual_source | text \| jsonb key | `llm` \| `fallback` when `ready` |
| visual_model | text \| jsonb key | Model id used for successful LLM visual; null on fallback |
| visual_pipeline_version | text \| jsonb key | e.g. `report_visual_v1` — included in style fingerprint |

**Constraints**:
- When `status=ready`, PNG at `storage_path` MUST reflect either validated LLM visual or base fallback built from the same fact pack.
- Refresh still keyed by `data_fingerprint` + `style_fingerprint` (style now includes pipeline version + persona/language/emoji/custom style).

## Entity: Visual Generation Attempt (ephemeral)

Not necessarily persisted as rows; may appear in logs only.

| Field | Notes |
| ----- | ----- |
| attempt_index | 0 or 1 |
| model | Image model id |
| validation_ok | bool |
| failure_reason | quota / timeout / validation / empty_image |

## Localization rules for category names

| Reply language | Preferred fields (in order) |
| -------------- | --------------------------- |
| `ja` | `name_ja`, `code`, optional `name_en`, generic label |
| `en` | optional `name_en`, `name_ja`, `code`, generic label |
| other / zh | `name_ja`, optional `name_en`, `code`, generic label |

Note: live `category_nodes` has **`name_ja` + `code` only** (no `name_en` column). Lookups must not `select name_en` or PostgREST fails and labels fall back to the generic i18n string.

Never present raw `category_nodes.id` as the user-visible bar label.
