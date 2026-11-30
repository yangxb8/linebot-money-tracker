# Contract: Report Visual Pipeline

**Feature**: 023-monthly-report-visual  
**Type**: Internal Python API

## Modules

| Module | Responsibility |
| ------ | -------------- |
| `services/monthly_report_render.py` | Deterministic **base PNG** from Fact Pack (CJK fonts) |
| `services/monthly_report_visual.py` | LLM restyle + validate + fallback selection |
| `services/gemini_client.py` | Low-level image generate/restyle helper |

## Base render

```text
render_base_report_png(fact_pack: ReportFactPack) -> bytes  # PNG
```

### Requirements

- Font resolver MUST try CJK-capable faces before DejaVu/default (e.g. Noto Sans CJK / WenQuanYi Micro Hei / Droid Sans Fallback).
- All drawn strings come from the fact pack (`title`, period label, category names, chrome, insight text passed in or from pack).
- Primary chart remains budget vs actual (total + ≤3 categories) or spending-summary fallback.
- MUST complete quickly (no network). Suitable as user-visible fallback.

## LLM visual

```text
async def generate_report_visual(
    *,
    fact_pack: ReportFactPack,
    base_png: bytes,
    insight_text: str,
    gemini: GeminiClient,
) -> VisualResult
```

`VisualResult`:

| Field | Meaning |
| ----- | ------- |
| `png_bytes` | Final image to upload |
| `source` | `llm` or `fallback` |
| `model` | Model id when `source=llm` |
| `validation_ok` | True when LLM path accepted |

### Behavior

1. Metered under `llm_operation_scope('monthly_report_visual')`.
2. Call Gemini native image model with multimodal contents: **base PNG** + style/persona prompt + locked fact list (amounts + labels).
3. Prompt MUST require preserving every digit/amount and category label from the base/fact pack; allow stylistic restyle only.
4. Validate key whole-yen figures from the fact pack against the returned image (vision extract or equivalent).
5. On failure: one stricter retry; then return `source=fallback` with `base_png`.
6. NEVER return empty/corrupt bytes; NEVER mark ready with unvalidated LLM bytes when validation failed.

## Gemini client addition

```text
async def generate_or_restyle_image(
    *,
    prompt: str,
    reference_image_png: bytes | None,
    models: Sequence[str] | None = None,
) -> bytes
```

- Uses `google.genai` `generate_content` with image response parts (not legacy `generate_images` / Imagen).
- Dedicated image model fallback chain (env-overridable), quality-first for monthly reports:
  `gemini-3-pro-image` → `gemini-nano-banana-2.1` → `gemini-3.1-flash-image` → `gemini-2.5-flash-image`.
  MUST NOT reuse `GEMINI_GENERAL_MODEL_FALLBACK_CHAIN` (text-only models).
- Raises typed errors for quota / empty image so visual layer can fall back.

## Prepare wiring contract

Inside existing prepare (pseudo):

```text
fact_pack = build_report_fact_pack(...)
insight = await generate_insight_text(..., grounded_by=fact_pack)
base = render_base_report_png(fact_pack, insight_text=insight)
visual = await generate_report_visual(fact_pack=fact_pack, base_png=base, insight_text=insight, gemini=...)
upload visual.png_bytes
persist snapshot/fact_pack + visual_source + visual_model
mark_ready
```

Ask/tip/same-turn timing contracts from 022 remain unchanged.

## Test contract

| Case | Expect |
| ---- | ------ |
| Japanese fact pack → base PNG | No tofu for sample JP strings; labels readable |
| English language | English chrome + English category names when present |
| Mock LLM success + validation pass | `source=llm`, uploaded bytes from mock |
| Mock LLM fail / validation fail | `source=fallback`, bytes == base |
| Functional ask | Still delivers image or preparing text; no expense side effects |
