# Implementation Plan: Monthly Report Visual Redesign

**Branch**: `cursor/monthly-report-visual-b797` | **Date**: 2026-12-01 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `specs/023-monthly-report-visual/spec.md`

## Summary

Upgrade the shipping monthly-report **image pipeline** (feature 022) so every on-image string is readable in the conversation’s resolved reply language, category labels are human names (never UUID fragments), and the final visual is an **eye-catching LLM-generated** composition that matches bot persona settings—while **all amounts remain script-authoritative**. Keep 022 ask/prepare/tip/Storage orchestration unchanged.

**Approach**: Script builds a localized **Fact Pack** → script renders a CJK-capable **base PNG** (deterministic chart + numbers) → Gemini **native image model** restyles that base into the final persona-matched image (must preserve glyphs/numbers) → validate key figures → on failure retry once then deliver the base PNG. Meter image generation; expand bot unit + functional tests.

## Technical Context

**Language/Version**: Python 3.11+ (LINE bot at repo root)

**Primary Dependencies**: Existing monthly-report modules (`services/monthly_report*.py`), Pillow (CJK font stack), `google-genai` Gemini **native image** models via `generate_content` / multimodal restyle — dedicated chain starting at **`gemini-3-pro-image`** then `gemini-nano-banana-2.1` → `gemini-3.1-flash-image` → `gemini-2.5-flash-image` (not the text `GEMINI_GENERAL_MODEL_FALLBACK_CHAIN`), persona/i18n (`resolve_tenant_reply_language`, `resolve_persona_for_tenant`, `confirmation_i18n.t`), usage metering (`llm_operation_scope`)

**Storage**: Existing `monthly_report_artifacts` + `monthly-reports` bucket; extend stored JSON with fact-pack / visual provenance fields (additive migration if columns needed; prefer jsonb evolution inside `snapshot_json` when possible)

**Testing**: `pytest` unit tests for fact pack localization, font rendering (no tofu), number validation helpers, fallback path; `tests/functional/bot/` journey updates mocking image LLM; no new web e2e

**Target Platform**: LINE webhook + `local_run.py` + Supabase (unchanged delivery)

**Project Type**: Chat bot + shared Supabase backend

**Performance Goals**:
- Prefer same-turn when LLM restyle finishes inside existing ~8s budget; expect more ask-again when image models are slow (orchestration already supports this)
- Fallback base PNG alone MUST complete well under the same-turn budget
- After `ready`, follow-up ask still &lt;10s perceived wait (signed URL path)

**Constraints**:
- Whole-yen amounts MUST NOT be invented by the LLM
- On-image language = resolved reply language (group → personal fallback already in product)
- Must not regress 022 tip / lazy prepare / fingerprint refresh
- All user-facing copy through i18n/persona stack
- Test-suite expansion mandatory
- Architecture doc update required (monthly-report prepare diagram + design decision)

**Scale/Scope**: Household tenants; one artifact per ledger/period; typically one LLM visual attempt (+ one retry) per prepare

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle | Compliance |
| --------- | ---------- |
| Code Quality & Maintainability | New focused modules (`fact_pack`, `visual`, font helpers); reuse snapshot/period/repo; no parallel budget math |
| Test-First Delivery | Unit + functional coverage for localization, fact-pack authority, LLM success/fallback before wiring as default path |
| User Experience Consistency | Same ask/prepare UX; captions + image language via existing reply-language resolution; clearer readable reports |
| Performance & Reliability | Same-turn budget retained; ask-again on slow image LLM; mandatory scripted fallback; never broken image |
| Observability & Feedback | Log visual_source (`llm` \| `fallback`), validation pass/fail, model id, prepare timings |

**Gate**: PASS (pre- and post-design)

**Post-design re-check**: PASS — additive fact-pack/visual pipeline inside existing artifact; trust boundary unchanged (service role + signed URLs); architecture doc must note LLM visual + deterministic overlay/base.

## Architecture

```text
monthly_report.prepare (022 orchestration unchanged)
   │
   ├─ build_budget_snapshot(...)          # existing math
   ├─ build_report_fact_pack(...)         # NEW: localized labels + formatted ¥ + persona ctx
   ├─ generate_insight_text(...)          # keep; feed from fact pack
   ├─ render_base_report_png(fact_pack)   # NEW/upgrade: CJK fonts, human labels, deterministic bars
   ├─ generate_llm_report_visual(...)     # NEW: Gemini image restyle of base PNG + persona prompt
   │     ├─ validate_visual_numbers(...)  # NEW: extract/compare key ¥ figures vs fact pack
   │     ├─ retry once on fail
   │     └─ else use base PNG
   └─ upload Storage + mark_ready(visual_source, fact_pack/snapshot)
```

### Why base-then-restyle (not text-only image gen)

Pure text→image often redraws digits incorrectly. A scripted base PNG makes numbers **pixel-deterministic**; the LLM’s job is eye-catching persona styling while preserving the data plane. Fallback is simply the base image.

## Project Structure

### Documentation (this feature)

```text
specs/023-monthly-report-visual/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── report-fact-pack.md
│   └── report-visual-pipeline.md
├── checklists/
│   └── requirements.md
└── tasks.md                 # /speckit-tasks (not created here)
```

### Source Code (repository root)

```text
services/
├── monthly_report.py                 # wire fact pack + visual pipeline in prepare
├── monthly_report_snapshot.py        # localize category names by reply language; never emit raw UUID labels
├── monthly_report_fact_pack.py       # NEW: FactPack dataclass / builder
├── monthly_report_insights.py        # consume fact pack / localized names
├── monthly_report_render.py          # CJK font resolver + deterministic base PNG
├── monthly_report_visual.py          # NEW: Gemini image restyle + validation + fallback
├── gemini_client.py                  # add generate_image / restyle_image helpers + model chain
├── usage_metering / usage_config     # meter monthly_report_visual (and keep insight op)
docs/ARCHITECTURE.md                  # update monthly-report flow + design decision

tests/
├── test_monthly_report_fact_pack.py
├── test_monthly_report_render.py      # extend: CJK glyphs, no UUID labels
├── test_monthly_report_visual.py      # mock Gemini image; validation; fallback
├── test_monthly_report_snapshot.py    # language-aware names
└── functional/bot/
    └── test_monthly_report_journey.py # mock visual path; assert delivery still works
```

**Structure Decision**: Extend existing bot modules; no web package changes; schema additive only if provenance cannot live in jsonb.

## Implementation Approach

1. **Fact pack + localization**: Build `ReportFactPack` from snapshot + reply language + persona; fix `_category_name` to pick `name_ja` / `name_en` (and other available locales) by language; format period labels via i18n.
2. **CJK base renderer**: Replace DejaVu-only font loader with Noto/WenQuanYi/Droid fallback chain; render deterministic chart using fact-pack labels; unit-test that sample Japanese strings have non-empty ink / no `.notdef` boxes.
3. **Gemini visual client**: Add image generation/restyle API on `GeminiClient` (native image model chain); prompt locks numbers/labels from fact pack; pass base PNG as reference image.
4. **Validate + fallback**: Check key integers appear in model output (vision extract or mandated overlay policy); retry once; else store/deliver base PNG with `visual_source=fallback`.
5. **Wire prepare + metering + ARCHITECTURE.md**: Swap prepare composition; style fingerprint includes visual pipeline version; document flow change.
6. **Tests + quickstart**: Expand unit/functional coverage; document `local_run.py --text "monthly report"` expectations for LLM vs fallback.

## Complexity Tracking

| Aspect | Risk | Mitigation |
| ------ | ---- | ---------- |
| LLM redraws wrong numbers | High | Base PNG + restyle instructions; validation; fallback |
| Image model latency &gt; 8s | Medium | Existing ask-again; fast base path always available |
| Missing CJK fonts in prod image | High | Explicit font package/path deps; fail test if only DejaVu |
| Category name still ID | Medium | Language-aware lookup + generic label fallback; assert in tests |

## Architecture documentation gate

This change alters a primary user-facing data flow (monthly report image production) and a documented design decision (Pillow-only compose → scripted base + LLM visual). **MUST** update `docs/ARCHITECTURE.md` in the same implementation PR (flow §5.2 + design-decision table).
