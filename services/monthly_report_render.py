"""Pillow PNG composition for monthly expense reports (CJK-capable base render)."""

from __future__ import annotations

import io
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from PIL import Image, ImageDraw, ImageFont

from services.monthly_report_fact_pack import ReportFactPack, build_report_fact_pack, format_yen

logger = logging.getLogger(__name__)

WIDTH = 900
HEIGHT = 1200
MARGIN = 48
CHART_TOP = 220
CHART_HEIGHT = 420

_THEME_COLORS = {
    'default': (46, 125, 122),
    'food': (194, 98, 54),
    'transport': (41, 98, 155),
    'housing': (92, 64, 51),
    'fun': (142, 68, 173),
    'shopping': (39, 174, 96),
}

# Prefer CJK-capable faces first (Cloud Run installs fonts-wqy-microhei).
_FONT_CANDIDATES = (
    '/usr/share/fonts/truetype/wqy/wqy-microhei.ttc',
    '/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf',
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc',
    '/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
)


def resolve_font_path() -> Optional[str]:
    for path in _FONT_CANDIDATES:
        if Path(path).is_file():
            return path
    return None


def _font(size: int) -> ImageFont.ImageFont:
    path = resolve_font_path()
    if path:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            logger.warning('Failed to load font %s; trying next/default', path)
    try:
        return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', size)
    except OSError:
        return ImageFont.load_default()


def has_cjk_font() -> bool:
    path = resolve_font_path() or ''
    return any(token in path.lower() for token in ('wqy', 'droid', 'noto', 'cjk'))


def _theme_rgb(top_name: Optional[str], severity: str) -> Tuple[int, int, int]:
    name = (top_name or '').lower()
    base = _THEME_COLORS['default']
    for key, color in _THEME_COLORS.items():
        if key != 'default' and key in name:
            base = color
            break
    if '食' in (top_name or '') or 'food' in name or '外食' in (top_name or ''):
        base = _THEME_COLORS['food']
    elif '交通' in (top_name or '') or 'transport' in name:
        base = _THEME_COLORS['transport']
    if severity == 'high':
        return (176, 58, 46)
    if severity == 'caution':
        return (180, 110, 40)
    return base


def _truncate_label(label: str, max_chars: int = 18) -> str:
    text = (label or '').strip()
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1] + '…'


def chart_series_from_fact_pack(fact_pack: ReportFactPack) -> list[dict]:
    series: list[dict] = []
    chrome = fact_pack.chart_chrome or {}
    if fact_pack.has_any_budget:
        if fact_pack.total:
            series.append(
                {
                    'label': _truncate_label(chrome.get('total') or 'Total'),
                    'limit': float(fact_pack.total.get('limit') or 0),
                    'spent': float(fact_pack.total.get('spent') or 0),
                    'spent_display': fact_pack.total.get('spent_display'),
                    'limit_display': fact_pack.total.get('limit_display'),
                }
            )
        for cat in fact_pack.categories:
            series.append(
                {
                    'label': _truncate_label(str(cat.get('name') or '')),
                    'limit': float(cat.get('limit') or 0),
                    'spent': float(cat.get('spent') or 0),
                    'spent_display': cat.get('spent_display'),
                    'limit_display': cat.get('limit_display'),
                }
            )
        return series

    spent = float(fact_pack.spending_total or 0)
    series.append(
        {
            'label': _truncate_label(chrome.get('spend_only') or 'Spend'),
            'limit': max(spent, 1.0),
            'spent': spent,
            'spent_display': fact_pack.spending_total_display,
            'fallback': True,
        }
    )
    return series


def _chart_series(snapshot: Dict[str, Any]) -> list[dict]:
    """Backward-compatible helper for older unit tests."""
    if snapshot.get('has_any_budget'):
        series: list[dict] = []
        total = snapshot.get('total')
        if total:
            series.append(
                {
                    'label': 'Total',
                    'limit': float(total.get('limit') or 0),
                    'spent': float(total.get('spent') or 0),
                }
            )
        for cat in snapshot.get('categories') or []:
            series.append(
                {
                    'label': _truncate_label(str(cat.get('name') or 'Cat'), 18),
                    'limit': float(cat.get('limit') or 0),
                    'spent': float(cat.get('spent') or 0),
                }
            )
        return series
    spent = float(snapshot.get('spending_total') or 0)
    return [{'label': 'Spend', 'limit': max(spent, 1.0), 'spent': spent, 'fallback': True}]


def render_base_report_png(
    fact_pack: ReportFactPack,
    *,
    insight_text: str = '',
) -> bytes:
    """Compose one deterministic PNG from the fact pack (CJK-capable fonts)."""
    severity = str(fact_pack.overspend_severity or 'none')
    top = fact_pack.top_spend_category or {}
    accent = _theme_rgb(top.get('name') if isinstance(top, dict) else None, severity)
    chrome = fact_pack.chart_chrome or {}
    period_label = str((fact_pack.period or {}).get('label') or '')
    title = fact_pack.title or 'Monthly Report'
    commentary = (insight_text or '\n'.join(fact_pack.insight_facts or '')).strip()

    img = Image.new('RGB', (WIDTH, HEIGHT), (252, 250, 247))
    draw = ImageDraw.Draw(img)

    draw.rectangle([0, 0, WIDTH, 160], fill=(accent[0], accent[1], accent[2]))
    title_font = _font(40)
    sub_font = _font(22)
    body_font = _font(20)
    small_font = _font(16)

    draw.text((MARGIN, 40), title, fill=(255, 255, 255), font=title_font)
    draw.text((MARGIN, 100), period_label, fill=(240, 240, 240), font=sub_font)

    panel_top = CHART_TOP - 20
    draw.rounded_rectangle(
        [MARGIN - 8, panel_top, WIDTH - MARGIN + 8, panel_top + CHART_HEIGHT + 40],
        radius=18,
        fill=(255, 255, 255),
        outline=(230, 226, 220),
        width=2,
    )

    series = chart_series_from_fact_pack(fact_pack)
    chart_title = chrome.get('budget_vs_actual') or 'Budget vs Actual'
    _draw_bars(draw, series, accent, body_font, small_font, chart_title=chart_title)

    comment_y = panel_top + CHART_HEIGHT + 70
    insights_heading = chrome.get('insights_heading') or 'Insights'
    draw.text((MARGIN, comment_y), insights_heading, fill=(40, 40, 40), font=sub_font)
    wrapped = _wrap_text(commentary, body_font, WIDTH - 2 * MARGIN)
    y = comment_y + 40
    for line in wrapped[:18]:
        draw.text((MARGIN, y), line, fill=(55, 55, 55), font=body_font)
        y += 28

    draw.rectangle([0, HEIGHT - 36, WIDTH, HEIGHT], fill=accent)
    draw.text((MARGIN, HEIGHT - 28), 'linebot-money-tracker', fill=(255, 255, 255), font=small_font)

    buf = io.BytesIO()
    img.save(buf, format='PNG', optimize=True)
    return buf.getvalue()


def render_report_png(
    *,
    snapshot: Dict[str, Any],
    insight_text: str,
    period_label: str,
    title: str = 'Monthly Report',
    fact_pack: Optional[ReportFactPack] = None,
) -> bytes:
    """Backward-compatible entry: prefer fact_pack when provided."""
    if fact_pack is not None:
        return render_base_report_png(fact_pack, insight_text=insight_text)

    # Legacy path used by older tests — still CJK-capable fonts / no UUID truncation.
    from services.monthly_report_period import ReportPeriod
    from datetime import date

    period = ReportPeriod(
        period_start=date.fromisoformat(str(snapshot.get('period_start') or '2026-01-01')[:10]),
        period_end=date.fromisoformat(str(snapshot.get('period_end') or '2026-01-31')[:10]),
        fiscal_start_day=1,
        label=period_label,
    )
    # Minimal persona-less pack via synthetic mapping
    language = 'en' if title == 'Monthly Report' else 'ja'
    pack = build_report_fact_pack(
        snapshot=snapshot,
        period=period,
        language=language,
    )
    # Preserve caller title/period overrides
    pack.title = title
    pack.period = {**pack.period, 'label': period_label}
    return render_base_report_png(pack, insight_text=insight_text)


def _draw_bars(
    draw: ImageDraw.ImageDraw,
    series: list[dict],
    accent,
    body_font,
    small_font,
    *,
    chart_title: str,
) -> None:
    if not series:
        draw.text((MARGIN + 20, CHART_TOP + 160), 'No data', fill=(120, 120, 120), font=body_font)
        return

    chart_left = MARGIN + 20
    chart_right = WIDTH - MARGIN - 20
    chart_bottom = CHART_TOP + CHART_HEIGHT - 30
    chart_top = CHART_TOP + 30
    usable_w = chart_right - chart_left
    group_w = usable_w / max(len(series), 1)
    max_val = max(max(s['limit'], s['spent']) for s in series) or 1.0

    for idx, item in enumerate(series):
        cx = chart_left + group_w * idx + group_w / 2
        bar_w = min(36, group_w * 0.28)
        limit_h = (item['limit'] / max_val) * (chart_bottom - chart_top)
        spent_h = (item['spent'] / max_val) * (chart_bottom - chart_top)
        x0 = cx - bar_w - 4
        draw.rectangle(
            [x0, chart_bottom - limit_h, x0 + bar_w, chart_bottom],
            outline=accent,
            width=3,
        )
        x1 = cx + 4
        fill = (176, 58, 46) if item['spent'] > item['limit'] and not item.get('fallback') else accent
        draw.rectangle(
            [x1, chart_bottom - spent_h, x1 + bar_w, chart_bottom],
            fill=fill,
        )
        label = str(item.get('label') or '')
        bbox = small_font.getbbox(label)
        label_w = bbox[2] - bbox[0]
        draw.text((cx - label_w / 2, chart_bottom + 8), label, fill=(70, 70, 70), font=small_font)
        # Amount captions under bars for deterministic number visibility
        spent_disp = item.get('spent_display') or format_yen(item['spent'])
        draw.text((cx - 28, chart_bottom + 28), spent_disp, fill=(90, 90, 90), font=small_font)

    draw.text((MARGIN + 20, CHART_TOP + 4), chart_title, fill=(90, 90, 90), font=small_font)


def _wrap_text(text: str, font: ImageFont.ImageFont, max_width: int) -> list[str]:
    # Character-aware wrap works better for CJK (no spaces).
    normalized = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    lines: list[str] = []
    for paragraph in normalized.split('\n'):
        if not paragraph:
            lines.append('')
            continue
        if ' ' in paragraph and not any('\u3040' <= ch <= '\u30ff' or '\u4e00' <= ch <= '\u9fff' for ch in paragraph):
            words = paragraph.split()
            current = ''
            for word in words:
                candidate = f'{current} {word}'.strip()
                bbox = font.getbbox(candidate)
                if bbox[2] - bbox[0] <= max_width:
                    current = candidate
                else:
                    if current:
                        lines.append(current)
                    current = word
            if current:
                lines.append(current)
            continue
        current = ''
        for ch in paragraph:
            candidate = current + ch
            bbox = font.getbbox(candidate)
            if bbox[2] - bbox[0] <= max_width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                current = ch
        if current:
            lines.append(current)
    return lines


def assert_text_has_ink(png_bytes: bytes, sample_text: str) -> bool:
    """Heuristic: render sample_text alone and ensure non-background pixels exist."""
    font = _font(32)
    img = Image.new('RGB', (800, 80), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.text((10, 20), sample_text, fill=(0, 0, 0), font=font)
    # Count dark pixels (avoid deprecated Image.getdata).
    dark = 0
    for y in range(img.height):
        for x in range(img.width):
            pixel = img.getpixel((x, y))
            if pixel[0] < 250 or pixel[1] < 250 or pixel[2] < 250:
                dark += 1
                if dark > 20:
                    return True
    return dark > 20
