"""compare_svc_export — split from compare_service (behavior unchanged)
"""
import base64
import csv
import os
import uuid
import zipfile
from datetime import datetime
from typing import Any, Dict, List, Optional
import numpy as np
from scipy import stats as sci_stats
from sqlalchemy.orm import Session
from models.mysql.compare import (
    ComparisonTask,
    FigureTemplate,
    RepresentativeImage,
    StatisticalTestResult,
    VisualizationResult,
)
from models.mysql.image import Image, ImageQuality, ImageScale
from models.mysql.statistics import (
    GroupStatistics,
    ImageStatistics,
    MeasurementObject,
    StatisticsTask,
)
from services.stats_service import _groups_dict_has_members, _resolve_groups_dict
from services.research_group_service import apply_comparison_task_scope, ensure_user_can_access_comparison_task
import config
from utils.chart_locale import ChartLocale
from utils.errors import BizError, ERR_STATS_NO_DATA
from utils.image_io import absolute_media_path, sync_media_to_minio, to_media_url
from utils.log_util import get_logger

from services.compare_svc_charts import aggregate_comparison_data, compute_comparison_stats
from services.compare_svc_common import JOURNAL_PALETTE, _configure_matplotlib_cn, _level_display_label, _method_display_label, _metric_display_label, _p_to_label, _resolve_group_config_for_stats, _safe_export_name, logger
from services.compare_svc_tasks import _collect_values, _unit_values_for_task, list_task_targets, list_tests

TEST_EXPORT_HEADERS_ZH = [
    "Metric", "Class", "Group A", "Group B", "Method", "Statistic", "Raw p", "Adjusted p", "Adjust method",
    "Family size", "Stat unit", "Effect size", "Significance", "n(A)", "n(B)",
]
TEST_EXPORT_HEADERS_EN = [
    "metric_name", "class_name", "group_a", "group_b", "method", "statistic",
    "p_value", "adjusted_p_value", "adjust_method", "family_size", "stat_unit",
    "effect_size", "significance", "n_a", "n_b",
]


def _p_text(p: Any) -> str:
    """p-value text for PDF: empty is "-", < 1e-15 is "< 1e-15", otherwise 2-digit scientific notation"""
    from services.stats_core import p_display
    v = p_display(p)
    if v is None:
        return "-"
    return v if isinstance(v, str) else f"{float(v):.2e}"


def _test_export_row(r: StatisticalTestResult, lang: str = "zh") -> List[Any]:
    """Export row of a test result: raw p, adjusted p, adjust method, family size, stat unit, n

    The method column holds the display name (Welch t-test); p < 1e-15 is written as "< 1e-15"

    Args:
        r: test result row
        lang: zh (Excel) / en (CSV)
    """
    from services.stats_core import method_label, p_display
    return [
        r.metric_name, r.class_name or "", r.group_a, r.group_b, method_label(r.method, lang),
        r.statistic, p_display(r.p_value), p_display(r.adjusted_p_value), r.adjust_method or "",
        r.family_size, r.stat_unit or "", r.effect_size, r.significance_label,
        r.sample_count_a, r.sample_count_b,
    ]


def _append_method_sheet(wb: Any, db: Session, cmp_task: ComparisonTask) -> None:
    """Method description sheet (stat unit, summary method, tests and adjustment, inclusion rules, scale bar source of each image)"""
    from services.stats_svc_export import statistics_method_lines
    ws = wb.create_sheet("Method description")
    ws.append(["Item", "Content"])
    for k, v in statistics_method_lines(db, cmp_task.statistics_task_id, cmp_task=cmp_task):
        ws.append([k, v])


def _stored_stats(db: Session, comparison_task_id: str, metric: str) -> Dict[str, Any]:
    """Exports and figures use the same stored test results saved when the task was created; nothing is recomputed"""
    rows = (db.query(StatisticalTestResult)
            .filter(StatisticalTestResult.comparison_task_id == comparison_task_id,
                    StatisticalTestResult.metric_name == metric)
            .all())
    classes = [r.class_name for r in rows]
    first_cls = classes[0] if classes else None
    pairwise = [{
        "method": r.method, "group_a": r.group_a, "group_b": r.group_b,
        "statistic": r.statistic, "p_value": r.p_value,
        "adjusted_p_value": r.adjusted_p_value if r.adjusted_p_value is not None else r.p_value,
        "label": r.significance_label, "stat_unit": r.stat_unit,
    } for r in rows if r.group_b and r.class_name == first_cls]
    return {"pairwise": pairwise, "class_name": first_cls}


def export_comparison_excel(db: Session, comparison_task_id: str) -> str:
    """Export the Excel workbook of a comparison task (significance tests + raw grouped data)

    Args:
        db: Session
        comparison_task_id: comparison task ID

    Returns:
        file path relative to data/
    """
    from openpyxl import Workbook

    cmp_task = db.query(ComparisonTask).filter(
        ComparisonTask.comparison_task_id == comparison_task_id).first()
    if not cmp_task:
        raise BizError(ERR_STATS_NO_DATA, "Comparison task does not exist", http_status=404)

    wb = Workbook()
    ws_default = wb.active
    wb.remove(ws_default)

    ws_test = wb.create_sheet("Significance tests")
    ws_test.append(TEST_EXPORT_HEADERS_ZH)
    test_rows = (db.query(StatisticalTestResult)
                 .filter(StatisticalTestResult.comparison_task_id == comparison_task_id)
                 .all())
    for r in test_rows:
        ws_test.append(_test_export_row(r))
    _append_method_sheet(wb, db, cmp_task)

    ws_data = wb.create_sheet("Raw grouped data")
    ws_data.append(["Target class", "Metric", "Group", "Level", "Value"])
    metrics: List[str] = list(cmp_task.metric_config or [])
    level = cmp_task.data_level or "image"

    from services.stats_core import UNIT_LABELS_ZH

    def _append_raw_rows(sheet, rows: List[Dict[str, Any]]):
        """The level column holds the actual stat unit, not the requested data_level"""
        for row in rows:
            unit = row.get("level") or level
            sheet.append([
                row.get("target_code") or "",
                row.get("metric") or "",
                row.get("group") or "",
                ", ".join(UNIT_LABELS_ZH.get(u, u) for u in str(unit).split(", ")),
                row.get("value"),
            ])

    # Summary sheet: aggregated over the first target of the task, keeping compatibility with existing download habits
    for metric in metrics:
        agg = aggregate_comparison_data(
            db, comparison_task_id, metric=metric, level=level)
        _append_raw_rows(ws_data, list(agg.get("raw_rows") or []))

    # Per-target sheets: one worksheet per class_name target (based on aggregate raw_rows)
    targets = list_task_targets(db, comparison_task_id)
    for target in targets:
        target_code = target.get("code")
        if not target_code:
            continue
        sheet_name = f"Target_{str(target_code)[:24]}"
        ws_target = wb.create_sheet(sheet_name)
        ws_target.append(["Target class", "Metric", "Group", "Level", "Value"])
        for metric in metrics:
            agg = aggregate_comparison_data(
                db,
                comparison_task_id,
                metric=metric,
                level=level,
                target_code=target_code,
            )
            _append_raw_rows(ws_target, list(agg.get("raw_rows") or []))

    rel = os.path.join("exports", comparison_task_id,
                       f"compare_{comparison_task_id}.xlsx")
    abs_path = absolute_media_path(rel)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    wb.save(abs_path)
    sync_media_to_minio(rel)
    return rel

def export_comparison_csv(db: Session, comparison_task_id: str) -> str:
    """Export the significance test CSV of a comparison task

    Args:
        db: Session
        comparison_task_id: comparison task ID

    Returns:
        file path relative to data/
    """
    cmp_task = db.query(ComparisonTask).filter(
        ComparisonTask.comparison_task_id == comparison_task_id).first()
    if not cmp_task:
        raise BizError(ERR_STATS_NO_DATA, "Comparison task does not exist", http_status=404)

    rel = os.path.join("exports", comparison_task_id,
                       f"compare_{comparison_task_id}.csv")
    abs_path = absolute_media_path(rel)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    test_rows = (db.query(StatisticalTestResult)
                 .filter(StatisticalTestResult.comparison_task_id == comparison_task_id)
                 .all())
    with open(abs_path, "w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.writer(fp)
        writer.writerow(TEST_EXPORT_HEADERS_EN)
        for r in test_rows:
            writer.writerow(_test_export_row(r, lang="en"))
    sync_media_to_minio(rel)
    return rel

def _draw_group_comparison(ax: Any, group_values: Dict[str, List[float]], metric: str,
                           stats: Optional[Dict[str, Any]] = None,
                           title_suffix: str = "") -> None:
    """Draw a publication-quality between-group comparison figure for PNG/PDF."""
    categories = [g for g, vals in group_values.items() if vals]
    if not categories:
        return
    metric_label = _metric_display_label(metric)
    x = np.arange(len(categories))
    arrays = [np.asarray(group_values[g], dtype=float) for g in categories]
    means = np.asarray([float(a.mean()) for a in arrays], dtype=float)
    sds = np.asarray([float(a.std(ddof=1)) if a.size > 1 else 0.0 for a in arrays], dtype=float)
    colors = [JOURNAL_PALETTE[i % len(JOURNAL_PALETTE)] for i in range(len(categories))]

    ax.bar(x, means, yerr=sds, capsize=4, width=0.56,
           color=colors, alpha=0.42, edgecolor=colors, linewidth=1.4,
           label="Mean ± SD")
    for i, arr in enumerate(arrays):
        if not arr.size:
            continue
        jitter = np.linspace(-0.16, 0.16, arr.size) if arr.size > 1 else np.array([0.0])
        ax.scatter(np.full(arr.size, x[i]) + jitter, arr, s=26,
                   color=colors[i], edgecolor="white", linewidth=0.45,
                   alpha=0.82, zorder=3, label=categories[i])

    ax.set_title(f"{metric_label} group comparison{title_suffix}", fontsize=13, fontweight="bold", pad=12)
    ax.set_xlabel("Experiment group", fontsize=11)
    ax.set_ylabel(metric_label, fontsize=11)
    ax.set_xticks(x)
    ax.set_xticklabels(categories, rotation=18, ha="right")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", linestyle="--", alpha=0.28)
    ax.set_axisbelow(True)

    pairwise = (stats or {}).get("pairwise") or []
    sig = next((p for p in pairwise if p.get("label") != "ns"), pairwise[0] if pairwise else None)
    if sig and sig.get("group_a") in categories and sig.get("group_b") in categories:
        ia = categories.index(sig.get("group_a"))
        ib = categories.index(sig.get("group_b"))
        y_vals = np.concatenate(arrays) if arrays else np.asarray([0.0])
        ymin = float(np.min(y_vals))
        ymax = float(np.max(y_vals))
        span = max(ymax - ymin, abs(ymax) * 0.12, 1.0)
        y = ymax + span * 0.12
        h = span * 0.05
        label = sig.get("label") or _p_to_label(float(sig.get("adjusted_p_value", sig.get("p_value", 1))))
        p_val = sig.get("adjusted_p_value", sig.get("p_value"))
        ax.plot([ia, ia, ib, ib], [y, y + h, y + h, y], color="#111827", linewidth=1.2)
        ax.text((ia + ib) / 2, y + h * 1.35, label, ha="center", va="bottom",
                fontsize=12, fontweight="bold", color="#111827")
        if p_val is not None:
            ax.text((ia + ib) / 2, y + h * 2.8, f"p={float(p_val):.2e}",
                    ha="center", va="bottom", fontsize=8.5, color="#4b5563")
        ax.set_ylim(top=y + h * 4.6)

    handles, labels = ax.get_legend_handles_labels()
    dedup: Dict[str, Any] = {}
    for handle, label in zip(handles, labels):
        if label not in dedup:
            dedup[label] = handle
    if len(dedup) > 1:
        ax.legend(dedup.values(), dedup.keys(), loc="upper left",
                  bbox_to_anchor=(1.02, 1.0), borderaxespad=0, frameon=False, fontsize=8)

def _draw_group_boxplot(ax: Any, group_values: Dict[str, List[float]], metric: str,
                        stats: Optional[Dict[str, Any]] = None,
                        title_suffix: str = "") -> None:
    """Draw a box plot for PDF/PNG (X axis strictly aligned with the group labels)"""
    categories = [g for g, vals in group_values.items() if vals]
    if not categories:
        return
    metric_label = _metric_display_label(metric)
    box_data = [group_values[g] for g in categories]
    bp = ax.boxplot(
        box_data,
        labels=categories,
        patch_artist=True,
        medianprops={"color": "#111827", "linewidth": 1.2},
        whiskerprops={"color": "#6b7280"},
        capprops={"color": "#6b7280"},
    )
    for patch, color in zip(bp["boxes"], JOURNAL_PALETTE):
        patch.set_facecolor(color)
        patch.set_alpha(0.26)
        patch.set_edgecolor(color)
    for i, vals in enumerate(box_data):
        arr = np.asarray(vals, dtype=float)
        jitter = np.linspace(-0.12, 0.12, arr.size) if arr.size > 1 else np.array([0.0])
        ax.scatter(
            np.full(arr.size, i + 1) + jitter, arr, s=20,
            color=JOURNAL_PALETTE[i % len(JOURNAL_PALETTE)],
            edgecolor="white", linewidth=0.35, alpha=0.78,
        )
    ax.set_title(f"{metric_label} box plot{title_suffix}", fontsize=13, fontweight="bold", pad=12)
    ax.set_xlabel("Experiment group", fontsize=11)
    ax.set_ylabel(metric_label, fontsize=11)
    ax.tick_params(axis="x", rotation=20)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", linestyle="--", alpha=0.28)
    ax.set_axisbelow(True)

    pairwise = (stats or {}).get("pairwise") or []
    sig = next((p for p in pairwise if p.get("label") != "ns"), pairwise[0] if pairwise else None)
    if sig and sig.get("group_a") in categories and sig.get("group_b") in categories:
        ia = categories.index(sig.get("group_a"))
        ib = categories.index(sig.get("group_b"))
        y_vals = np.concatenate([np.asarray(v, dtype=float) for v in box_data if len(v)])
        ymax = float(np.max(y_vals)) if y_vals.size else 0.0
        ymin = float(np.min(y_vals)) if y_vals.size else 0.0
        span = max(ymax - ymin, abs(ymax) * 0.12, 1.0)
        y = ymax + span * 0.12
        h = span * 0.05
        label = sig.get("label") or _p_to_label(float(sig.get("adjusted_p_value", sig.get("p_value", 1))))
        ax.plot([ia + 1, ia + 1, ib + 1, ib + 1], [y, y + h, y + h, y],
                color="#111827", linewidth=1.2)
        ax.text((ia + ib + 2) / 2, y + h * 1.35, label, ha="center", va="bottom",
                fontsize=12, fontweight="bold", color="#111827")
        ax.set_ylim(top=y + h * 4.2)

def _register_pdf_cn_font() -> str:
    """Register a reportlab CJK font (cached)"""
    global _PDF_CN_FONT
    if _PDF_CN_FONT:
        return _PDF_CN_FONT
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    candidates = [
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    ]
    for path in candidates:
        if not os.path.exists(path):
            continue
        try:
            pdfmetrics.registerFont(TTFont("EMviewCN", path))
            _PDF_CN_FONT = "EMviewCN"
            return _PDF_CN_FONT
        except Exception as exc:
            logger.warning("reportlab CJK font registration failed %s: %s", path, exc)
    _PDF_CN_FONT = "Helvetica"
    return _PDF_CN_FONT

def _comparison_report_meta(db: Session, cmp_task: ComparisonTask) -> Dict[str, Any]:
    """Comparison report metadata (cover and summary pages)"""
    groups = list((cmp_task.group_config or {}).keys())
    metrics = list(cmp_task.metric_config or [])
    return {
        "comparison_task_id": cmp_task.comparison_task_id,
        "statistics_task_id": cmp_task.statistics_task_id or "",
        "task_name": cmp_task.task_name or "",
        "statistical_method": _method_display_label(cmp_task.statistical_method),
        "data_level": _actual_level_label(db, cmp_task),
        "metrics": metrics,
        "metric_labels": [_metric_display_label(m) for m in metrics],
        "groups": groups,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "project_id": cmp_task.project_id or "",
        "stat_unit": _stored_unit_label(db, cmp_task.comparison_task_id),
        "adjust_method": (cmp_task.filter_config or {}).get("adjust_method") or "holm",
    }


def _actual_level_label(db: Session, cmp_task: ComparisonTask) -> str:
    """Data level display: the actual stat unit; the requested value is shown in parentheses when it differs from the requested data_level"""
    actual = _stored_unit_label(db, cmp_task.comparison_task_id)
    requested = _level_display_label(cmp_task.data_level)
    if not actual:
        return requested
    same = actual.strip().lower() == requested.strip().lower().removesuffix(" level")
    return actual if same else f"{actual} (requested: {requested})"


def _stored_unit_codes(db: Session, comparison_task_id: str) -> List[str]:
    """Stat unit codes in the stored test results (replicate / image / object, sorted and de-duplicated)

    The list API returns the codes too, so the front end can display them by language.
    """
    return sorted({r[0] for r in db.query(StatisticalTestResult.stat_unit)
                   .filter(StatisticalTestResult.comparison_task_id == comparison_task_id).all() if r[0]})


def _stored_unit_label(db: Session, comparison_task_id: str) -> str:
    """Stat unit in the stored test results (display name)"""
    from services.stats_core import UNIT_LABELS_ZH
    units = {r[0] for r in db.query(StatisticalTestResult.stat_unit)
             .filter(StatisticalTestResult.comparison_task_id == comparison_task_id).all() if r[0]}
    return ", ".join(UNIT_LABELS_ZH.get(u, u) for u in sorted(units))

def _fig_to_png_bytes(fig: Any) -> bytes:
    """matplotlib figure → PNG bytes"""
    import io

    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=220, bbox_inches="tight", facecolor="white")
    buf.seek(0)
    return buf.getvalue()

def _render_professional_compare_pdf(
    abs_path: str,
    meta: Dict[str, Any],
    figures: List[Dict[str, Any]],
    stats_rows: Optional[List[Dict[str, Any]]] = None,
) -> int:
    """Generate a publication-quality between-group comparison PDF report (cover + summary + figure layout)"""
    import io

    from reportlab.lib.pagesizes import landscape, A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas as rl_canvas

    cn_font = _register_pdf_cn_font()
    page_w, page_h = landscape(A4)
    c = rl_canvas.Canvas(abs_path, pagesize=landscape(A4))
    page_count = 0
    margin = 48
    text_color = (0.07, 0.09, 0.15)
    muted = (0.42, 0.45, 0.50)

    def draw_text(x: float, y: float, text: str, *, size: int = 11,
                  bold: bool = False, color: tuple = text_color) -> None:
        c.setFillColorRGB(*color)
        font = cn_font if cn_font != "Helvetica" else ("Helvetica-Bold" if bold else "Helvetica")
        if bold and cn_font == "Helvetica":
            c.setFont("Helvetica-Bold", size)
        else:
            c.setFont(font, size)
        c.drawString(x, y, (text or "")[:200])

    # ----- Cover -----
    draw_text(margin, page_h - 72, "iView", size=14, bold=True)
    draw_text(margin, page_h - 108, "Between-group comparison report", size=22, bold=True)
    draw_text(margin, page_h - 132, "Group Comparison Analysis Report", size=12, color=muted)
    y = page_h - 180
    cover_lines = [
        ("Comparison task", meta.get("comparison_task_id") or ""),
        ("Statistics task", meta.get("statistics_task_id") or ""),
        ("Test method", meta.get("statistical_method") or ""),
        ("Data level", meta.get("data_level") or ""),
        ("Stat unit", meta.get("stat_unit") or ""),
        ("Multiple-comparison adjustment", meta.get("adjust_method") or ""),
        ("Compared metrics", ", ".join(meta.get("metric_labels") or meta.get("metrics") or [])),
        ("Experiment groups", ", ".join(meta.get("groups") or [])),
        ("Generated at", meta.get("generated_at") or ""),
    ]
    for label, value in cover_lines:
        draw_text(margin, y, f"{label}: {value}", size=11)
        y -= 22
    c.setStrokeColorRGB(0.85, 0.88, 0.92)
    c.line(margin, 56, page_w - margin, 56)
    draw_text(margin, 40, "iView · Electron Microscopy Image Platform", size=9, color=muted)
    c.showPage()
    page_count += 1

    # ----- Significance test summary -----
    rows = stats_rows or []
    draw_text(margin, page_h - 56, "Significance test summary", size=16, bold=True)
    if not rows:
        draw_text(margin, page_h - 92, "No significance test results.", size=11, color=muted)
    else:
        table_top = page_h - 88
        col_x = [margin, margin + 110, margin + 210, margin + 310, margin + 400,
                 margin + 470, margin + 560, margin + 630]
        headers = ["Metric", "Group A", "Group B", "Method", "Raw p", "Adjusted p", "Significance", "n(A/B)"]
        c.setFillColorRGB(0.95, 0.96, 0.98)
        c.rect(margin, table_top - 18, page_w - 2 * margin, 20, fill=1, stroke=0)
        for i, h in enumerate(headers):
            draw_text(col_x[i], table_top - 14, h, size=10, bold=True)
        y_row = table_top - 36
        max_rows = 14
        for row in rows[:max_rows]:
            vals = [
                _metric_display_label(str(row.get("metric_name") or "")),
                str(row.get("group_a") or ""),
                str(row.get("group_b") or ""),
                _method_display_label(row.get("method")),
                _p_text(row.get("p_value")),
                _p_text(row.get("adjusted_p_value")),
                str(row.get("significance") or row.get("label") or "ns"),
                f"{row.get('n_a') or '-'}/{row.get('n_b') or '-'}",
            ]
            for i, cell in enumerate(vals):
                draw_text(col_x[i], y_row, cell, size=9)
            y_row -= 18
            if y_row < 72:
                draw_text(margin, 56, f"({len(rows)} rows in total, showing the first {max_rows})", size=9, color=muted)
                break
    c.showPage()
    page_count += 1

    # ----- Figure pages -----
    for idx, item in enumerate(figures, start=1):
        title = (item.get("title") or f"Figure {idx}").strip()
        caption = (item.get("caption") or "").strip()
        raw = item.get("png_bytes") or item.get("data_base64")
        if not raw:
            continue
        try:
            if isinstance(raw, str):
                img_data = _decode_b64_payload(raw)
            else:
                img_data = raw
            img = ImageReader(io.BytesIO(img_data))
            iw, ih = img.getSize()
        except Exception as exc:
            logger.warning("Skipping invalid report figure %s: %s", title, exc)
            continue

        draw_text(margin, page_h - 48, f"Figure {idx}  {title}", size=13, bold=True)
        if caption:
            draw_text(margin, page_h - 68, caption, size=9, color=muted)

        title_block = 80 if caption else 64
        avail_w = page_w - 2 * margin
        avail_h = page_h - margin - title_block
        scale = min(avail_w / max(iw, 1), avail_h / max(ih, 1), 1.0)
        dw, dh = iw * scale, ih * scale
        x0 = margin + (avail_w - dw) / 2
        y0 = margin + (avail_h - dh) / 2
        c.setFillColorRGB(1, 1, 1)
        c.rect(margin - 4, y0 - 4, dw + 8, dh + 8, fill=1, stroke=0)
        c.drawImage(img, x0, y0, width=dw, height=dh)
        c.setStrokeColorRGB(0.88, 0.90, 0.94)
        c.line(margin, 36, page_w - margin, 36)
        draw_text(margin, 22, meta.get("comparison_task_id") or "", size=8, color=muted)
        draw_text(page_w - margin - 60, 22, f"Page {page_count + 1}", size=8, color=muted)
        c.showPage()
        page_count += 1

    c.save()
    return page_count

def export_comparison_charts_png(db: Session, comparison_task_id: str) -> str:
    """Export publication-quality statistics figures of a comparison task as PNG (packed into a ZIP, dual-written to MinIO)

    Args:
        db: Session
        comparison_task_id: comparison task ID

    Returns:
        ZIP path relative to data/
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    _configure_matplotlib_cn()

    cmp_task = db.query(ComparisonTask).filter(
        ComparisonTask.comparison_task_id == comparison_task_id).first()
    if not cmp_task:
        raise BizError(ERR_STATS_NO_DATA, "Comparison task does not exist", http_status=404)

    group_cfg: Dict[str, List[str]] = _resolve_group_config_for_stats(
        db, cmp_task.statistics_task_id, cmp_task.group_config or {}
    )
    metrics: List[str] = list(cmp_task.metric_config or [])
    level = cmp_task.data_level or "image"
    stats_task_id = cmp_task.statistics_task_id

    charts_dir_rel = os.path.join("exports", comparison_task_id, "charts")
    charts_dir_abs = absolute_media_path(charts_dir_rel)
    os.makedirs(charts_dir_abs, exist_ok=True)
    png_rels: List[str] = []

    for metric in metrics:
        stats = _stored_stats(db, comparison_task_id, metric)
        group_values = _unit_values_for_task(
            db, cmp_task, metric, level, target_code=stats["class_name"])["groups"]
        if not any(group_values.values()):
            continue
        safe_metric = _safe_export_name(metric)
        categories = [g for g, vals in group_values.items() if vals]
        if not categories:
            continue

        fig, ax = plt.subplots(figsize=(9.2, 5.4))
        _draw_group_comparison(ax, group_values, metric, stats=stats)
        bar_rel = os.path.join(charts_dir_rel, f"{safe_metric}_bar.png")
        fig.savefig(absolute_media_path(bar_rel), dpi=220, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        sync_media_to_minio(bar_rel)
        png_rels.append(bar_rel)

        box_data = [group_values[g] for g in categories]
        fig, ax = plt.subplots(figsize=(9.2, 5.4))
        _draw_group_boxplot(ax, group_values, metric, stats=stats)
        box_rel = os.path.join(charts_dir_rel, f"{safe_metric}_box.png")
        fig.savefig(absolute_media_path(box_rel), dpi=220, bbox_inches="tight", facecolor="white")
        plt.close(fig)
        sync_media_to_minio(box_rel)
        png_rels.append(box_rel)

    if not png_rels:
        raise BizError(ERR_STATS_NO_DATA, "No chart data to export", http_status=400)

    zip_rel = os.path.join("exports", comparison_task_id,
                           f"compare_{comparison_task_id}_charts.zip")
    zip_abs = absolute_media_path(zip_rel)
    with zipfile.ZipFile(zip_abs, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in png_rels:
            zf.write(absolute_media_path(rel), os.path.basename(rel))
    sync_media_to_minio(zip_rel)
    return zip_rel

def _decode_b64_payload(raw: str, *, max_bytes: Optional[int] = None) -> bytes:
    raw = (raw or "").strip()
    if "," in raw:
        raw = raw.split(",", 1)[-1]
    limit = max_bytes or int(getattr(config, "GALLERY_PDF_MAX_IMAGE_BYTES", 8 * 1024 * 1024))
    est = max(0, (len(raw) * 3) // 4)
    if est > limit:
        raise BizError(ERR_STATS_NO_DATA, f"A single figure's base64 exceeds the {limit // (1024 * 1024)}MB limit", http_status=400)
    data = base64.b64decode(raw, validate=True)
    if len(data) > limit:
        raise BizError(ERR_STATS_NO_DATA, f"A single figure exceeds the {limit // (1024 * 1024)}MB limit after decoding", http_status=400)
    return data

def _pil_on_white(img) -> "Image.Image":
    from PIL import Image

    if img.mode == "RGBA":
        bg = Image.new("RGB", img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[3])
        return bg
    return img.convert("RGB")

def _export_gallery_pdf_vector(abs_path: str, images: List[Dict[str, Any]]) -> int:
    """Bind SVG vector figures into a PDF (reportlab + svglib)"""
    import io

    from reportlab.graphics import renderPDF
    from reportlab.lib.pagesizes import landscape, A4
    from reportlab.pdfgen import canvas as rl_canvas
    from svglib.svglib import svg2rlg

    page_w, page_h = landscape(A4)
    c = rl_canvas.Canvas(abs_path, pagesize=landscape(A4))
    page_count = 0
    for item in images:
        title = (item.get("title") or "chart").strip()
        raw_b64 = (item.get("data_base64") or "").strip()
        if not raw_b64:
            continue
        fmt = (item.get("format") or "png").lower()
        try:
            if fmt == "svg":
                drawing = svg2rlg(io.BytesIO(_decode_b64_payload(raw_b64)))
                if not drawing:
                    continue
                margin = 48
                title_h = 28
                avail_w = page_w - 2 * margin
                avail_h = page_h - 2 * margin - title_h
                sx = avail_w / max(float(drawing.width), 1.0)
                sy = avail_h / max(float(drawing.height), 1.0)
                scale = min(sx, sy, 1.0)
                drawing.width = float(drawing.width) * scale
                drawing.height = float(drawing.height) * scale
                drawing.scale(scale, scale)
                c.setFillColorRGB(0.07, 0.09, 0.15)
                c.setFont("Helvetica", 12)
                c.drawString(margin, page_h - 36, title[:160])
                renderPDF.draw(drawing, c, margin, margin)
                c.showPage()
                page_count += 1
            else:
                from PIL import Image
                from reportlab.lib.utils import ImageReader

                img = _pil_on_white(Image.open(io.BytesIO(_decode_b64_payload(raw_b64))))
                iw, ih = img.size
                margin = 48
                title_h = 28
                avail_w = page_w - 2 * margin
                avail_h = page_h - 2 * margin - title_h
                scale = min(avail_w / iw, avail_h / ih, 1.0)
                dw, dh = iw * scale, ih * scale
                x0 = margin + (avail_w - dw) / 2
                y0 = margin + (avail_h - dh) / 2
                c.setFillColorRGB(1, 1, 1)
                c.rect(0, 0, page_w, page_h, fill=1, stroke=0)
                c.setFillColorRGB(0.07, 0.09, 0.15)
                c.setFont("Helvetica", 12)
                c.drawString(margin, page_h - 36, title[:160])
                c.drawImage(ImageReader(img), x0, y0, width=dw, height=dh)
                c.showPage()
                page_count += 1
        except Exception as exc:
            logger.warning("Skipping invalid figure %s: %s", title, exc)
    c.save()
    return page_count

def _export_gallery_pdf_raster(abs_path: str, images: List[Dict[str, Any]]) -> int:
    """Bind PNG raster figures on a white background into a PDF"""
    import io

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    from PIL import Image

    _configure_matplotlib_cn()
    page_count = 0
    with PdfPages(abs_path) as pdf:
        for item in images:
            title = (item.get("title") or "chart").strip()
            raw_b64 = (item.get("data_base64") or "").strip()
            if not raw_b64:
                continue
            try:
                img = _pil_on_white(
                    Image.open(io.BytesIO(_decode_b64_payload(raw_b64))))
            except Exception as exc:
                logger.warning("Skipping invalid figure %s: %s", title, exc)
                continue
            fig = plt.figure(figsize=(11.69, 8.27), facecolor="white")
            ax = fig.add_axes([0.04, 0.06, 0.92, 0.86])
            ax.set_facecolor("white")
            ax.imshow(img)
            ax.axis("off")
            fig.suptitle(title, fontsize=13, fontweight="bold",
                         color="#111827", y=0.98)
            pdf.savefig(fig, bbox_inches="tight", facecolor="white", edgecolor="white")
            plt.close(fig)
            page_count += 1
    return page_count

def export_gallery_pdf_from_images(
    db: Session,
    comparison_task_id: str,
    images: List[Dict[str, Any]],
    filename: Optional[str] = None,
) -> str:
    """Bind SVG/PNG (base64) exported from front-end Plotly into a publication-quality PDF report"""
    max_images = int(getattr(config, "GALLERY_PDF_MAX_IMAGES", 40))
    if len(images) > max_images:
        raise BizError(
            ERR_STATS_NO_DATA,
            f"At most {max_images} figures can be exported at once, currently {len(images)} selected",
            http_status=400,
        )
    if not images:
        raise BizError(ERR_STATS_NO_DATA, "No figures to export", http_status=400)

    cmp_task = db.query(ComparisonTask).filter(
        ComparisonTask.comparison_task_id == comparison_task_id
    ).first()
    if not cmp_task:
        raise BizError(ERR_STATS_NO_DATA, "Comparison task does not exist", http_status=404)

    safe_name = (filename or f"gallery_{comparison_task_id}.pdf").strip()
    if not safe_name.lower().endswith(".pdf"):
        safe_name += ".pdf"
    rel = os.path.join("exports", comparison_task_id, safe_name)
    abs_path = absolute_media_path(rel)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)

    meta = _comparison_report_meta(db, cmp_task)
    stats_rows = list_tests(db, comparison_task_id)
    figures: List[Dict[str, Any]] = []
    import io
    for item in images:
        title = (item.get("title") or "chart").strip()
        raw_b64 = (item.get("data_base64") or "").strip()
        if not raw_b64:
            continue
        fmt = (item.get("format") or "png").lower()
        png_bytes: Optional[bytes] = None
        if fmt == "svg":
            try:
                from reportlab.graphics import renderPM
                from svglib.svglib import svg2rlg

                drawing = svg2rlg(io.BytesIO(_decode_b64_payload(raw_b64)))
                if drawing:
                    png_bytes = renderPM.drawToString(drawing, fmt="PNG")
            except Exception as exc:
                logger.warning("SVG to PNG conversion failed, trying raster fallback: %s", exc)
        if png_bytes is None:
            try:
                from PIL import Image
                img = _pil_on_white(
                    Image.open(io.BytesIO(_decode_b64_payload(raw_b64))))
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                png_bytes = buf.getvalue()
            except Exception as exc:
                logger.warning("Skipping invalid figure %s: %s", title, exc)
                continue
        figures.append({
            "title": title,
            "caption": "Figure collection export - Plotly rendering",
            "png_bytes": png_bytes,
        })

    if not figures:
        raise BizError(ERR_STATS_NO_DATA, "No valid figures to write to the PDF", http_status=400)

    page_count = _render_professional_compare_pdf(abs_path, meta, figures, stats_rows)
    if page_count < 1:
        raise BizError(ERR_STATS_NO_DATA, "PDF report generation failed", http_status=500)

    sync_media_to_minio(rel)
    return rel

def export_comparison_pdf(db: Session, comparison_task_id: str) -> str:
    """Export the publication-quality PDF report of a comparison task (cover + test summary + bar/box plots)"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    _configure_matplotlib_cn()

    cmp_task = db.query(ComparisonTask).filter(
        ComparisonTask.comparison_task_id == comparison_task_id).first()
    if not cmp_task:
        raise BizError(ERR_STATS_NO_DATA, "Comparison task does not exist", http_status=404)

    group_cfg: Dict[str, List[str]] = _resolve_group_config_for_stats(
        db, cmp_task.statistics_task_id, cmp_task.group_config or {}
    )
    metrics: List[str] = list(cmp_task.metric_config or [])
    level = cmp_task.data_level or "image"
    stats_task_id = cmp_task.statistics_task_id
    meta = _comparison_report_meta(db, cmp_task)
    stats_rows = list_tests(db, comparison_task_id)

    rel = os.path.join("exports", comparison_task_id,
                       f"compare_{comparison_task_id}.pdf")
    abs_path = absolute_media_path(rel)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)

    figures: List[Dict[str, Any]] = []
    for metric in metrics:
        stats = _stored_stats(db, comparison_task_id, metric)
        group_values = _unit_values_for_task(
            db, cmp_task, metric, level, target_code=stats["class_name"])["groups"]
        if not any(group_values.values()):
            continue
        metric_label = _metric_display_label(metric)

        fig, ax = plt.subplots(figsize=(10.5, 6.4))
        _draw_group_comparison(ax, group_values, metric, stats=stats)
        figures.append({
            "title": f"{metric_label} group comparison (mean ± SD)",
            "caption": "Dot-bar plot - with between-group significance annotation",
            "png_bytes": _fig_to_png_bytes(fig),
        })
        plt.close(fig)

        fig, ax = plt.subplots(figsize=(10.5, 6.4))
        _draw_group_boxplot(ax, group_values, metric, stats=stats)
        figures.append({
            "title": f"{metric_label} box plot",
            "caption": "Box plot - outliers and between-group distribution",
            "png_bytes": _fig_to_png_bytes(fig),
        })
        plt.close(fig)

    if not figures:
        raise BizError(ERR_STATS_NO_DATA, "No chart data to export", http_status=400)

    page_count = _render_professional_compare_pdf(abs_path, meta, figures, stats_rows)
    if page_count < 1:
        raise BizError(ERR_STATS_NO_DATA, "PDF report generation failed", http_status=500)

    sync_media_to_minio(rel)
    return rel

def export_comparison_chart_json(db: Session, comparison_task_id: str) -> str:
    """Export the ECharts/Plotly configuration JSON of the saved charts of a comparison task"""
    rows = (db.query(VisualizationResult)
            .filter(VisualizationResult.comparison_task_id == comparison_task_id)
            .all())
    if not rows:
        raise BizError(ERR_STATS_NO_DATA, "No chart configuration to export", http_status=400)
    import json
    payload = [
        {
            "visualization_id": r.visualization_id,
            "metric_name": r.metric_name,
            "chart_type": r.chart_type,
            "chart_engine": r.chart_engine,
            "chart_config": r.chart_config,
        }
        for r in rows
    ]
    rel = os.path.join("exports", comparison_task_id,
                       f"compare_{comparison_task_id}_charts.json")
    abs_path = absolute_media_path(rel)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    with open(abs_path, "w", encoding="utf-8") as fp:
        json.dump(payload, fp, ensure_ascii=False, indent=2)
    sync_media_to_minio(rel)
    return rel

