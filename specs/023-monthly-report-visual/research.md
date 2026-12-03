# Research: Monthly Report Visual Redesign

**Feature**: 023-monthly-report-visual  
**Date**: 2026-12-01

## Decision 1: Root cause of mojibake and UUID labels

**Decision**: Treat production failures as two independent bugs in the current Pillow path:
1. **Mojibake / tofu**: `monthly_report_render._font()` loads DejaVuSans / LiberationSans / default bitmap fonts, which lack CJK coverage → Japanese period/insight glyphs render as empty boxes.
2. **UUID-looking labels**: Snapshot `_category_name` falls back to `node_id` when Supabase client is missing or lookup fails; renderer also truncates labels to 10 chars (`str(cat.get('name') or 'Cat')[:10]`), which turns UUIDs into fragments like `44796e1e-a`. Additionally, names always prefer `name_ja` even when reply language is English.

**Rationale**: Matches the user’s sample image (JP period mojibake + UUID bar labels + English chart chrome).

**Alternatives considered**:
- Blame only the LLM insight text — rejected; template Japanese also tofu’s under DejaVu.
- Blame Storage/encoding — rejected; PNG is RGB raster; issue is glyph coverage at draw time.

---

## Decision 2: Scripted Fact Pack as number authority

**Decision**: Introduce `ReportFactPack` built entirely in Python from the existing budget snapshot + period + localized strings + persona context. All ¥ amounts, limits, remaining, category spent/limit, severity flags, and display labels live here. Insight LLM (text) and image LLM both **consume** the pack; neither invents arithmetic.

**Rationale**: Spec FR-004/FR-005; household budget trust requires deterministic math.

**Alternatives considered**:
- Let the image model compute totals from raw expense lists — rejected; non-deterministic and hard to validate.
- Store only raw snapshot_json and re-derive at render — acceptable today, but an explicit fact pack makes localization + formatting + validation one contract.

---

## Decision 3: Final visual = LLM restyle of a scripted base PNG (not pure text→image)

**Decision**: Pipeline:
1. Render a **base PNG** with Pillow using a **CJK-capable font stack** (Noto / WenQuanYi Micro Hei / Droid Sans Fallback, then Latin fonts).
2. Call Gemini **native image** models (`generate_content` with image output; multimodal input = base PNG + persona/style prompt) to produce the **final** eye-catching image.
3. Prompt MUST instruct: preserve all numerals, currency amounts, category names, and period text exactly; restyle layout/illustration/mood to match persona, emoji level, custom style, overspend severity, top-spend theme.
4. On validation failure or API failure: **superseded by 025** — discard the report (artifact `failed`); no fallback image. User asks again.

**Rationale**: Satisfies “final image by LLM” and “numbers by script.” Restyling a base image keeps digits under script control far better than freehand text→image. Gemini Imagen `generate_images` is shut down / legacy; use Nano Banana-class models (`gemini-*-flash-image` / `gemini-*-pro-image`) via `generate_content`.

**Alternatives considered**:
- Pure text→image from fact pack JSON — rejected as primary; high digit hallucination risk.
- LLM background only + always composite script text on top — strong number safety, but weaker “final image by LLM” story; keep as optional hardening if validation proves weak.
- External design SaaS — rejected; extra vendor and secrets.

---

## Decision 4: Number validation before mark_ready

**Decision**: After LLM visual returns bytes, run a **validation** step that confirms key whole-yen figures from the fact pack appear in the image (vision extract of amounts, or equivalent structured check). Allow one retry with a stricter “do not change any digits” prompt. If still failing → discard the report (no fallback image; superseded by 025). Compare amounts by absolute value (negative `remaining` renders as unsigned digits).

**Rationale**: Spec edge case “beautiful art but wrong numbers.”

**Alternatives considered**:
- Trust the model — rejected.
- Pixel-diff against base — too brittle for restyle.
- Always overlay script glyphs after LLM — valid backup if vision validation is flaky; document as follow-up lever.

---

## Decision 5: Language-aware labels and chrome

**Decision**:
- Resolve reply language exactly as other bot replies (`context.reply_language` / tenant settings stack).
- Category display: prefer language-specific name field (`name_ja` for `ja`, `name_en` for `en`, etc.), then other available names, then a generic i18n “Category” label—**never** raw UUID as primary label when any name exists; if only id exists, use short stable non-UUID-looking fallback like “Category” + optional short code, not `id[:10]`.
- Chart chrome (“Budget vs Actual”, “Insights”, title) MUST go through i18n templates (today hard-coded English in renderer).
- Truncation for labels MUST be character-aware and long enough for Japanese words (avoid 10-byte UUID-style cuts).

**Rationale**: Spec FR-001–FR-003; fixes English users seeing Japanese-only names and everyone seeing ID fragments.

**Alternatives considered**:
- Always Japanese on image — rejected; conflicts with bot reply-language settings.
- Transliterate via LLM — unnecessary when DB already has bilingual names.

---

## Decision 6: Keep 022 orchestration; extend artifact jsonb / provenance

**Decision**: Do not change tip/ask/same-turn/ask-again semantics. Store fact pack (or enriched snapshot) in existing `snapshot_json` (or additive `fact_pack_json` if clarity warrants a column). Persist `visual_source` (`llm` | `fallback`) and optional `visual_model` in artifact metadata (jsonb or columns). Bump `style_fingerprint` inputs to include visual pipeline version so persona refreshes still invalidate.

**Rationale**: Spec User Story 4; minimize migration risk.

**Alternatives considered**:
- New artifact table — rejected; one report per period already modeled.
- Cron pre-render — rejected; lazy prepare stays.

---

## Decision 7: Metering, models, and latency

**Decision**:
- Add metered operation `monthly_report_visual` (separate from `monthly_report_insight`).
- **Do not reuse** `GEMINI_GENERAL_MODEL_FALLBACK_CHAIN` (`gemini-3.5-flash`, lite, etc.) — those are **text** models and cannot produce the report image.
- Dedicated **image** model chain (env-overridable), quality-first because reports are monthly/low frequency:

  1. `gemini-3-pro-image` (**Nano Banana Pro**) — primary. Best fit for complex instructions, brand/persona consistency, and high-fidelity text on infographic-style assets.
  2. `gemini-nano-banana-2.1` — strong efficient fallback (improved text/infographic quality vs older flash-image).
  3. `gemini-3.1-flash-image` — prior workhorse fallback if 2.1 unavailable.
  4. `gemini-2.5-flash-image` — legacy last resort.

- Prefer **2K** (or highest supported that stays LINE-friendly after optional downscale) when the primary Pro/2.1 path succeeds; always keep the scripted CJK base PNG as the reliability fallback if all image models fail or number validation fails.
- Keep `SAME_TURN_BUDGET_SECONDS ≈ 8`; Pro often exceeds this → **ask-again is expected and acceptable** for monthly reports. Base-only path must stay fast for fallback and for tests.

**Rationale**: Monthly cadence means quality > shaving seconds. Google positions Pro for professional assets / high-fidelity text; 2.1 is the current efficient default with better text than older flash-image. Text flash models are irrelevant for this step.

**Alternatives considered**:
- Flash-image-only chain (plan draft) — rejected for primary; weaker text fidelity for yen labels / JP-EN chrome vs Pro.
- `gemini-3.1-flash-lite-image` only — rejected as primary; speed/cost model, not optimized for multi-reference restyle quality.
- Raise same-turn budget to 20s — deferred; prefer ask-again over long silent webhook waits.
- Always background image LLM — possible later optimization; not required for v1 of this redesign.
