# Quickstart: Monthly Report Visual Redesign

**Feature**: 023-monthly-report-visual

## Prerequisites

- Same as monthly report 022: `GEMINI_API_KEY` for live harness; `SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY` to persist artifacts.
- Image restyle uses a dedicated Gemini **native image** chain (same API key), quality-first for monthly cadence:
  `gemini-3-pro-image` → `gemini-nano-banana-2.1` → `gemini-3.1-flash-image` → `gemini-2.5-flash-image`
  (not the text `gemini-3.5-flash` chain). Pro often exceeds the ~8s same-turn budget → ask-again is normal.
  If image models are unavailable or number validation fails, the report is **discarded** (artifact `failed`, `visual_failed`); no fallback image is delivered and the user can ask again.
- Host fonts: ensure a CJK-capable face is installed in runtime images (e.g. `fonts-wqy-microhei` / Noto CJK). DejaVu-only environments will fail the render unit tests.

## Local ask (console)

```bash
# Default = previous completed fiscal period
python3 local_run.py --text "monthly report"

# Japanese phrasing
python3 local_run.py --text "月次レポート"

# Group ledger
python3 local_run.py --group-id <group_id> --text "monthly report"
```

Harness prints `[monthly_report] image_path=...` when an image is produced. Open the PNG and verify:

1. No tofu/mojibake on period or insights.
2. Category labels are human names in the reply language (not UUID fragments).
3. Total/category ¥ amounts match the ledger for that period.
4. Look/feel reflects Settings → LINE bot behavior (persona / emoji / custom style) when LLM visual succeeds.

## Force / observe fallback

- With image model mocked to fail in tests, `generate_report_visual` raises `ReportVisualError` and the artifact is marked `failed` (no image stored).
- Manually: if image generation errors in logs, confirm prepare still reaches `ready` with base art.

## Automated tests

```bash
python3 -m pytest -q tests/test_monthly_report_fact_pack.py tests/test_monthly_report_render.py tests/test_monthly_report_visual.py tests/test_monthly_report_snapshot.py
python3 -m pytest -q tests/functional/bot/test_monthly_report_journey.py
python3 -m pytest -q   # full bot suite before PR
```

## Persona / language checks

1. In web Settings, set reply language to Japanese and a playful persona → ask for report → image JP + playful mood.
2. Switch reply language to English (and English category names where configured) → refresh ask → English chrome/labels, numbers unchanged for same period data.
3. Overspend a category budget → confirm caution cues without unreadable text.

## Non-goals for manual QA

- Do not expect a web dashboard report page.
- Do not expect unsolicited image push; tip remains text-only on new-period first message.
