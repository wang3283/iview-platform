"""compare_svc_charts — split from compare_service (behavior unchanged)"""
import contextvars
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

from services.compare_svc_common import JOURNAL_PALETTE, _chart_legend, _echarts_base_style, _journal_color, _metric_display_label, _p_to_label, logger
from services.compare_svc_tasks import _gather_group_values_for_task, _unit_values_for_task, list_task_targets

# Chart language of the current request (set at the aggregate / generate_chart entry, read by the chart builders)
_CHART_LANG: contextvars.ContextVar[str] = contextvars.ContextVar("compare_chart_lang", default="zh")


def _tr(zh: str, en: str) -> str:
    """Return the Chinese/English text by the current chart language"""
    return en if _CHART_LANG.get() == "en" else zh


def _metric_label_cur(metric: str) -> str:
    """Display name of the metric in the current chart language"""
    return _metric_display_label(metric, _CHART_LANG.get())

def _nice_ceil(value: float) -> float:
    """Round the axis maximum to the 1/2/2.5/5 x 10^k steps to avoid long decimals in axis labels."""
    if value <= 0:
        return value
    exp = np.floor(np.log10(value))
    base = 10 ** (exp - 1)
    for step in (1, 2, 2.5, 5, 10):
        cand = np.ceil(value / (base * step)) * base * step
        if cand <= value * 1.08:
            return float(round(cand, 10))
    return float(round(np.ceil(value / (10 ** exp)) * (10 ** exp), 10))


def _nice_step(raw: float) -> float:
    """Round the tick interval to the 1/2/2.5/5/10 x 10^k steps (rounded up so that about 5 ticks fit)"""
    if raw <= 0 or not np.isfinite(raw):
        return 0.0
    exp = np.floor(np.log10(raw))
    base = 10 ** exp
    for m in (1, 2, 2.5, 5, 10):
        if m * base >= raw:
            return float(round(m * base, 12))
    return float(round(10 * base, 12))


def _attach_stat_annotation(cfg: Dict[str, Any],
                            pairwise_stats: Optional[List[Dict[str, Any]]],
                            categories: List[str]) -> Dict[str, Any]:
    """Add significance marks inside the chart (category X-axis charts only; numeric X-axis charts such as density/ECDF/histogram only get a subtitle)."""
    if not pairwise_stats:
        return cfg
    x_axis = cfg.get("xAxis")
    x_first = x_axis[0] if isinstance(x_axis, list) and x_axis else x_axis
    category_x = isinstance(x_first, dict) and x_first.get("type") == "category"
    first = next((p for p in pairwise_stats if p.get("label") != "ns"), pairwise_stats[0])
    if not first:
        return cfg
    p_val = first.get("adjusted_p_value", first.get("p_value"))
    p = float(p_val) if p_val is not None else 1.0
    label = first.get("label") or _p_to_label(p)
    sub = f"{first.get('group_a')} vs {first.get('group_b')}: p={p:.2e} ({label})"
    title = cfg.get("title") or {}
    if isinstance(title, dict):
        title = dict(title)
        title["subtext"] = sub
        title["subtextStyle"] = {"fontSize": 11}
        title["itemGap"] = 4
        cfg["title"] = title
        # The subtitle occupies ~24-42px; shift the legend and plot area down to avoid overlapping the legend
        legend = cfg.get("legend")
        if isinstance(legend, dict) and legend.get("show", True) is not False:
            legend = dict(legend)
            legend["top"] = max(int(legend.get("top") or 0), 48)
            cfg["legend"] = legend
            min_grid_top = 82
        else:
            min_grid_top = 60
        grid = cfg.get("grid")
        if isinstance(grid, dict):
            grid = dict(grid)
            try:
                grid["top"] = max(int(grid.get("top") or 0), min_grid_top)
            except (TypeError, ValueError):
                grid["top"] = min_grid_top
            cfg["grid"] = grid
    ia = categories.index(first.get("group_a")) if first.get("group_a") in categories else -1
    ib = categories.index(first.get("group_b")) if first.get("group_b") in categories else -1
    if ia >= 0 and ib >= 0 and category_x:
        y_vals: List[float] = []
        for s in cfg.get("series") or []:
            if s.get("type") == "custom" and s.get("emKind") == "violin":
                for d in s.get("data") or []:
                    for pt in (d.get("polygon") or []) if isinstance(d, dict) else []:
                        if isinstance(pt, (list, tuple)) and len(pt) >= 2 and pt[1] is not None:
                            y_vals.append(float(pt[1]))
                continue
            if s.get("emKind") == "sem":
                # Error bar end points are included in the y-axis range
                for d in s.get("data") or []:
                    if isinstance(d, (list, tuple)) and len(d) >= 2 and d[1] is not None:
                        y_vals.append(float(d[1]))
                continue
            if s.get("type") not in ("bar", "boxplot", "scatter"):
                continue
            for d in s.get("data") or []:
                if isinstance(d, dict):
                    val = d.get("value")
                elif isinstance(d, list) and len(d) >= 2:
                    val = d[-1]
                else:
                    val = d
                try:
                    if isinstance(val, list):
                        y_vals.extend(float(x) for x in val if x is not None)
                    elif val is not None:
                        y_vals.append(float(val))
                except Exception:
                    continue
        ymax = max(y_vals) if y_vals else 1.0
        ymin = min(y_vals) if y_vals else 0.0
        span = max(ymax - ymin, abs(ymax) * 0.12, 1.0)
        mark_y = ymax + span * 0.16
        axis_max = ymax + span * 0.35
        series = list(cfg.get("series") or [])
        if series:
            # Attach significance to the box/bar/scatter series; attaching it to the custom violin distorts the outline
            mark_idx = 0
            for i, s in enumerate(series):
                if s.get("type") in ("boxplot", "bar", "scatter"):
                    mark_idx = i
                    break
            marked = dict(series[mark_idx])
            marked["markPoint"] = {
                "symbol": "circle",
                "symbolSize": 28,
                "label": {"formatter": label, "fontSize": 12, "fontWeight": 600, "color": "#1f2937"},
                "itemStyle": {"color": "#F0E442", "borderColor": "#E69F00", "borderWidth": 1},
                "data": [{"name": _tr("Significance", "Significance"), "coord": [(ia + ib) / 2, mark_y], "value": label}],
            }
            marked["markLine"] = {
                "symbol": ["none", "none"],
                "lineStyle": {"color": "#E69F00", "width": 1.4},
                "label": {"show": False},
                "data": [[{"coord": [ia, mark_y]}, {"coord": [ib, mark_y]}]],
            }
            series[mark_idx] = marked
            cfg["series"] = series
            y_axis = dict(cfg.get("yAxis") or {})
            # Round the axis maximum to a multiple of the tick interval and set interval explicitly,
            # otherwise the top tick (e.g. 2,700) would overlap the previous tick (2,500)
            zero_based = y_axis.get("scale") is False
            lo = min(0.0, ymin) if zero_based else ymin
            step = _nice_step((axis_max - lo) / 5.0) if axis_max > lo else 0.0
            if step > 0:
                y_axis["max"] = float(round(np.ceil(axis_max / step) * step, 10))
                y_axis["interval"] = step
                if not zero_based:
                    y_axis["min"] = float(round(np.floor(lo / step) * step, 10))
            else:
                y_axis["max"] = _nice_ceil(axis_max) if axis_max > 0 else axis_max
            cfg["yAxis"] = y_axis
    return cfg

def _density_xy_for_group(arr: np.ndarray, x_grid: np.ndarray) -> Optional[np.ndarray]:
    """Compute the probability density curve of a group of samples on a common x grid (including n=1 and zero variance)"""
    arr = np.asarray(arr, dtype=float)
    if arr.size == 0:
        return None
    if arr.size == 1 or float(np.ptp(arr)) == 0.0:
        x0 = float(arr[0])
        span = max(float(np.ptp(x_grid)), abs(x0) * 0.05, 1e-6)
        sigma = max(span * 0.015, 1e-6)
        y = np.exp(-0.5 * ((x_grid - x0) / sigma) ** 2)
        peak = float(y.max()) if y.size else 1.0
        return y / peak if peak > 0 else y
    try:
        kde = sci_stats.gaussian_kde(arr)
        return kde(x_grid)
    except Exception as exc:
        logger.warning("density kde fell back to histogram: %s", exc)
        bin_n = min(12, max(4, arr.size))
        counts, edges = np.histogram(arr, bins=bin_n)
        if len(edges) < 2:
            return None
        centers = (edges[:-1] + edges[1:]) / 2.0
        widths = np.diff(edges)
        dens = counts / (float(counts.sum()) * widths + 1e-12)
        return np.interp(x_grid, centers, dens, left=0.0, right=0.0)

def _groups_with_data(group_values: Dict[str, List[float]]) -> List[str]:
    """Return group names that have samples (original order kept)"""
    return [g for g, v in group_values.items() if v]

def _violin_kde_widths(arr: np.ndarray, y_grid: np.ndarray) -> np.ndarray:
    """Compute the KDE width at each y point (normalized to 0-1)"""
    if arr.size == 0:
        return np.zeros_like(y_grid, dtype=float)
    y = _density_xy_for_group(arr, y_grid)
    if y is None:
        return np.zeros_like(y_grid, dtype=float)
    peak = float(np.max(y)) if y.size else 0.0
    if peak <= 0:
        return np.zeros_like(y_grid, dtype=float)
    return y / peak

def _violin_polygon(vals: List[float], center_x: float,
                    max_half_width: float = 0.28) -> List[List[float]]:
    """Closed outline coordinates of a KDE violin (for an ECharts custom polygon)"""
    arr = np.asarray(vals, dtype=float)
    if arr.size == 0:
        return []
    lo, hi = float(arr.min()), float(arr.max())
    pad = max((hi - lo) * 0.12, abs(hi) * 0.03, abs(lo) * 0.03, 1e-6)
    # More sample points for a smoother outline
    # KDE is clipped to the data min/max (measures such as area cannot be negative; extending by pad at both ends would draw below 0);
    # pad extension is used only when all samples are identical (no range)
    if hi - lo > 1e-12:
        y_grid = np.linspace(lo, hi, 96)
    else:
        y_grid = np.linspace(lo - pad, hi + pad, 96)
    widths = _violin_kde_widths(arr, y_grid)
    # Taper both ends to avoid a rectangular look
    taper = np.clip(widths, 0.0, None)
    if taper.size >= 4:
        edge = max(2, taper.size // 24)
        ramp = np.linspace(0.15, 1.0, edge)
        taper[:edge] *= ramp
        taper[-edge:] *= ramp[::-1]
    right = [[center_x + float(w) * max_half_width, float(y)]
             for w, y in zip(taper, y_grid)]
    left = [[center_x - float(w) * max_half_width, float(y)]
            for w, y in zip(taper, y_grid)]
    return right + left[::-1]



def _build_echarts_violin_option(
    group_values: Dict[str, List[float]],
    metric_label: str,
    *,
    title: str,
    categories: Optional[List[str]] = None,
    pairwise_stats: Optional[List[Dict[str, Any]]] = None,
    title_suffix: str = "",
    show_points: bool = True,
    points_mode: str = "all",
    base: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Symmetric KDE violin (ECharts custom polygon) + thin box + median line; optional scatter.

    points_mode: all | outliers | none
    """
    raw_cats = list(categories) if categories is not None else list(group_values.keys())
    cats = [g for g in raw_cats if group_values.get(g)]
    if not cats:
        cats = list(raw_cats) or list(group_values.keys())
    sty = base or _echarts_base_style()
    n = max(len(cats), 1)
    # Widen when there are few groups, keep readable when there are many
    half_w = min(0.42, max(0.22, 0.92 / n))
    grid_top = 76 if len(cats) > 1 else 52

    violin_data: List[Dict[str, Any]] = []
    boxdata: List[List[float]] = []
    scatter_series: List[Dict[str, Any]] = []

    for idx, g in enumerate(cats):
        vals = [float(v) for v in (group_values.get(g) or [])]
        color = _journal_color(idx)
        if not vals:
            # ECharts boxplot uses '-' for empty slots so NaN does not break the axis
            boxdata.append('-')
            continue
        arr = np.asarray(vals, dtype=float)
        q1 = float(np.percentile(arr, 25))
        med = float(np.median(arr))
        q3 = float(np.percentile(arr, 75))
        # Box whiskers extend to 1.5 IQR so extreme values do not flatten the violin
        iqr = max(q3 - q1, 1e-12)
        whisker_lo = float(max(arr.min(), q1 - 1.5 * iqr))
        whisker_hi = float(min(arr.max(), q3 + 1.5 * iqr))
        boxdata.append([whisker_lo, q1, med, q3, whisker_hi])
        poly = _violin_polygon(vals, float(idx), max_half_width=half_w)
        if poly:
            med_half = half_w * 0.55
            violin_data.append({
                "name": g,
                "value": [idx, med],
                "polygon": poly,
                "medianLine": [
                    [idx - med_half, med],
                    [idx + med_half, med],
                ],
                "itemStyle": {
                    "color": color,
                    "opacity": 0.42,
                    "borderOpacity": 0.95,
                },
                "n": len(vals),
                "stats": {"q1": q1, "median": med, "q3": q3},
            })
        if show_points and points_mode != "none":
            pts = []
            if points_mode == "outliers":
                lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
                sel = [v for v in vals if v < lo or v > hi]
            else:
                sel = vals
            # Thin out when there are too many points to avoid a blur
            if points_mode == "all" and len(sel) > 120:
                step = max(1, len(sel) // 80)
                sel = sel[::step]
            for j, v in enumerate(sel):
                # Slight jitter, kept inside the violin
                jitter = ((j % 7) - 3) * 0.018
                pts.append([idx + jitter, float(v)])
            if pts:
                scatter_series.append({
                    "type": "scatter",
                    "name": g,
                    "data": pts,
                    "symbolSize": 4 if len(pts) > 40 else 5,
                    "itemStyle": {
                        "color": color,
                        "opacity": 0.55 if len(pts) > 40 else 0.75,
                        "borderColor": "#ffffff",
                        "borderWidth": 0.6,
                    },
                    "z": 4,
                    "tooltip": {
                        "formatter": f"{g}<br/>{metric_label}: {{c}}"
                    },
                })

    series: List[Dict[str, Any]] = [{
        "name": metric_label,
        "type": "custom",
        "emKind": "violin",
        # Do not clip when the outline touches the edge
        "clip": False,
        "data": violin_data,
        "z": 1,
        "silent": False,
        "tooltip": {
            "formatter": (
                "{b}<br/>n / Q1 / " + _tr("median", "median") + " / Q3<br/>"
                + _tr("See points or box", "See points or box")
            ),
        },
    }, {
        "name": _tr("Box", "Box"),
        "type": "boxplot",
        "data": boxdata,
        "boxWidth": ["6%", min(14, max(8, int(28 / n)))],
        "itemStyle": {
            "color": "rgba(255,255,255,0.72)",
            "borderColor": "#1f2937",
            "borderWidth": 1.4,
        },
        "emphasis": {
            "itemStyle": {"borderWidth": 1.8, "shadowBlur": 4, "shadowColor": "rgba(0,0,0,0.15)"},
        },
        "z": 3,
        "tooltip": {"formatter": "{b}<br/>min/Q1/" + _tr("median", "median") + "/Q3/max"},
    }]
    series.extend(scatter_series)

    cfg = {
        **sty,
        "title": {"text": f"{title}{title_suffix}", "top": 4, "left": "center"},
        "tooltip": {"trigger": "item", "confine": True},
        "legend": {
            **(_chart_legend([g for g in cats if group_values.get(g)]) or {}),
            # Hidden: group names are already on the X axis and the legend could only list groups with outliers
            "show": False,
            "type": "scroll",
            "top": 8,
        },
        "grid": {
            "top": grid_top,
            "left": 64,
            "right": 28,
            "bottom": 56,
            "containLabel": True,
        },
        "color": JOURNAL_PALETTE,
        "xAxis": {
            "type": "category",
            "data": cats,
            "name": _tr("Group", "Group"),
            "nameLocation": "middle",
            "nameGap": 32,
            "boundaryGap": True,
            "axisTick": {"alignWithLabel": True},
            "axisLabel": {"interval": 0, "hideOverlap": True},
        },
        "yAxis": {
            "type": "value",
            "name": metric_label,
            "nameLocation": "middle",
            "nameGap": 48,
            "scale": True,
            "splitNumber": 5,
        },
        "series": series,
    }
    return _attach_stat_annotation(cfg, pairwise_stats, cats)

def _build_all_targets_chart(
    by_target: Dict[str, Dict[str, List[float]]],
    metric: str,
    chart_type: str = "scatter_bar",
    target_meta: Optional[List[Dict[str, str]]] = None,
    pairwise_stats: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Comparison chart for multiple detected targets x experiment groups (bar / scatter bar)"""
    from utils.class_name_util import display_label_for_class

    targets = list(by_target.keys())
    label_map = {
        str(t.get("code")): (t.get("label") or display_label_for_class(t.get("code")))
        for t in (target_meta or []) if t.get("code")
    }
    target_labels = [
        label_map.get(t, display_label_for_class(t)) for t in targets
    ]
    groups = sorted({g for tv in by_target.values() for g in tv.keys()})
    groups_in_data = [
        g for g in groups
        if any((by_target.get(t) or {}).get(g) for t in targets)
    ]
    metric_label = _metric_label_cur(metric)
    base = _echarts_base_style()
    grid_top = 72 if len(groups) > 1 else 56
    n_groups = max(len(groups), 1)
    series: List[Dict[str, Any]] = []

    if chart_type == "scatter_bar":
        for gi, gname in enumerate(groups):
            bar_data = []
            scatter_pts = []
            group_offset = (gi - (n_groups - 1) / 2.0) * 0.22
            for ti, t in enumerate(targets):
                vals = (by_target.get(t) or {}).get(gname) or []
                if vals:
                    bar_data.append({
                        "value": float(np.mean(vals)),
                        "itemStyle": {"color": _journal_color(gi)},
                    })
                    for j, v in enumerate(vals):
                        jitter = (j - len(vals) / 2) * 0.05
                        scatter_pts.append([ti + group_offset + jitter, float(v)])
                else:
                    bar_data.append({"value": None})
            series.append({
                "type": "bar",
                "data": bar_data,
                "barMaxWidth": 22,
                "z": 1,
                "silent": True,
            })
            if scatter_pts:
                series.append({
                    "type": "scatter",
                    "name": gname,
                    "data": scatter_pts,
                    "symbolSize": 7,
                    "itemStyle": {"color": _journal_color(gi)},
                    "z": 3,
                })
    else:
        for gi, gname in enumerate(groups):
            bar_data = []
            for t in targets:
                vals = (by_target.get(t) or {}).get(gname) or []
                if vals:
                    bar_data.append({
                        "value": float(np.mean(vals)),
                        "itemStyle": {"color": _journal_color(gi)},
                    })
                else:
                    bar_data.append({"value": None})
            series.append({
                "name": gname,
                "type": "bar",
                "data": bar_data,
                "barMaxWidth": 36,
                "itemStyle": {"color": _journal_color(gi)},
            })

    cfg = {
        **base,
        "title": {"text": _tr(f"{metric_label} by target and group", f"{metric_label} by target and group"), "top": 4},
        "tooltip": {"trigger": "item" if chart_type == "scatter_bar" else "axis"},
        "legend": _chart_legend(groups_in_data),
        "grid": {"top": grid_top, "left": 56, "right": 24, "bottom": 48},
        "color": JOURNAL_PALETTE,
        "xAxis": {"type": "category", "data": target_labels, "name": _tr("Target", "Target")},
        "yAxis": {"type": "value", "name": metric_label},
        "series": series,
    }
    return _attach_stat_annotation(cfg, pairwise_stats, groups)

def _build_chart_config(group_values: Dict[str, List[float]], metric: str,
                        chart_type: str,
                        pairwise_stats: Optional[List[Dict[str, Any]]] = None,
                        target_label: str = "") -> Dict[str, Any]:
    """Generate ECharts / Plotly chart configuration (journal color scheme)

    Args:
        group_values: {group name: list of values}
        metric: metric name
        chart_type: bar / scatter_bar / scatter_violin / density / box / scatter / hist / all_targets
        pairwise_stats: significance test results (for annotation)
        target_label: display name of the target class
    """
    categories = list(group_values.keys())
    metric_label = _metric_label_cur(metric)
    title_suffix = f" · {target_label}" if target_label else ""
    base = _echarts_base_style()
    grid_top = 72 if len(categories) > 1 else 48

    if chart_type == "bar":
        means = [float(np.mean(v)) if v else 0.0 for v in group_values.values()]
        stds = [float(np.std(v, ddof=1)) if v and len(v) > 1 else 0.0
                for v in group_values.values()]
        cfg = {
            **base,
            "title": {"text": _tr(f"{metric_label} group mean", f"{metric_label} group mean") + title_suffix, "top": 4, "left": "center"},
            "tooltip": {"trigger": "axis", "confine": True},
            "legend": {"show": False},
            "grid": {"top": grid_top, "left": 64, "right": 28, "bottom": 52, "containLabel": True},
            "color": JOURNAL_PALETTE,
            "xAxis": {
                "type": "category",
                "data": categories,
                "name": _tr("Group", "Group"),
                "nameLocation": "middle",
                "nameGap": 32,
                "axisLabel": {"interval": 0, "hideOverlap": True},
            },
            "yAxis": {
                "type": "value",
                "name": metric_label,
                "nameLocation": "middle",
                "nameGap": 48,
                "scale": False,  # Bar chart y axis must include 0 (True would start bars at 0.6 and exaggerate group differences)
            },
            "series": [{
                "type": "bar",
                "data": [{
                    "value": m,
                    "itemStyle": {
                        "color": _journal_color(i),
                        "borderRadius": [4, 4, 0, 0],
                    },
                    # Include SD in the tooltip for readability
                    "sd": stds[i],
                } for i, m in enumerate(means)],
                "name": _tr("Mean", "Mean"),
                "barMaxWidth": 52,
                "itemStyle": {"opacity": 0.88},
                "emphasis": {"itemStyle": {"opacity": 1}},
            }],
        }
        return _attach_stat_annotation(cfg, pairwise_stats, categories)

    if chart_type == "scatter_bar":
        means = [float(np.mean(v)) if v else 0.0 for v in group_values.values()]
        scatter_series = []
        for idx, (gname, vals) in enumerate(group_values.items()):
            pts = []
            use_vals = vals
            if len(use_vals) > 150:
                step = max(1, len(use_vals) // 100)
                use_vals = use_vals[::step]
            for j, v in enumerate(use_vals):
                jitter = ((j % 9) - 4) * 0.035
                pts.append([idx + jitter, float(v)])
            scatter_series.append({
                "type": "scatter",
                "name": gname,
                "data": pts,
                "symbolSize": 6 if len(pts) < 60 else 4,
                "itemStyle": {
                    "color": _journal_color(idx),
                    "opacity": 0.8,
                    "borderColor": "#ffffff",
                    "borderWidth": 0.7,
                },
                "z": 3,
            })
        # Legend shows only experiment groups (scatter); bars are a translucent mean background
        return _attach_stat_annotation({
            **base,
            "title": {"text": _tr(f"{metric_label} scatter + bar", f"{metric_label} scatter + bar") + title_suffix, "top": 4, "left": "center"},
            "tooltip": {"trigger": "item", "confine": True},
            "legend": _chart_legend(categories),
            "grid": {"top": grid_top, "left": 64, "right": 28, "bottom": 52, "containLabel": True},
            "color": JOURNAL_PALETTE,
            "xAxis": {
                "type": "category",
                "data": categories,
                "name": _tr("Group", "Group"),
                "nameLocation": "middle",
                "nameGap": 32,
                "axisLabel": {"interval": 0, "hideOverlap": True},
            },
            "yAxis": {
                "type": "value",
                "name": metric_label,
                "nameLocation": "middle",
                "nameGap": 48,
                "scale": False,  # Bar chart y axis must include 0 (True would start bars at 0.6 and exaggerate group differences)
            },
            "series": [
                {
                    "type": "bar",
                    "data": [{
                        "value": m,
                        "itemStyle": {
                            "color": _journal_color(i),
                            "opacity": 0.28,
                            "borderRadius": [3, 3, 0, 0],
                        },
                    } for i, m in enumerate(means)],
                    "barMaxWidth": 44,
                    "z": 1,
                    "silent": True,
                },
                *scatter_series,
            ],
        }, pairwise_stats, categories)

    if chart_type == "scatter_violin":
        return _build_echarts_violin_option(
            group_values, metric_label,
            title=_tr(f"{metric_label} violin", f"{metric_label} violin"),
            categories=categories,
            pairwise_stats=pairwise_stats,
            title_suffix=title_suffix,
            show_points=True,
            # Only outliers are drawn by default for a cleaner outline; change to all for full scatter
            points_mode="outliers",
            base=base,
        )

    if chart_type == "density":
        all_vals = [float(v) for vals in group_values.values() for v in vals]
        traces = []
        density_legend = []
        if all_vals:
            glo_min, glo_max = min(all_vals), max(all_vals)
            span = glo_max - glo_min
            pad = max(span * 0.12, abs(glo_max) * 0.05, 1e-6)
            if span == 0:
                pad = max(abs(glo_min) * 0.1, 1e-4)
            lo = glo_min - pad
            # Non-negative measures such as area/length are not extrapolated below 0
            if glo_min >= 0:
                lo = max(0.0, lo)
            x_grid = np.linspace(lo, glo_max + pad, 80)
            for idx, (g, v) in enumerate(group_values.items()):
                if not v:
                    continue
                y = _density_xy_for_group(np.asarray(v, dtype=float), x_grid)
                if y is None:
                    continue
                density_legend.append(g)
                traces.append({
                    "type": "line",
                    "name": g,
                    "data": [[float(xi), float(yi)] for xi, yi in zip(x_grid, y)],
                    "smooth": True,
                    "showSymbol": False,
                    "lineStyle": {"width": 2, "color": _journal_color(idx)},
                    "areaStyle": {"color": _journal_color(idx), "opacity": 0.18},
                })
        return _attach_stat_annotation({
            **base,
            "title": {"text": _tr(f"{metric_label} density", f"{metric_label} density") + title_suffix, "top": 4},
            "tooltip": {"trigger": "axis"},
            "legend": _chart_legend(density_legend),
            "grid": {"top": grid_top, "left": 56, "right": 24, "bottom": 40},
            "color": JOURNAL_PALETTE,
            "xAxis": {
                "type": "value",
                "name": metric_label,
                **({"min": 0} if all_vals and min(all_vals) >= 0 else {}),
            },
            "yAxis": {"type": "value", "name": _tr("Density", "Density")},
            "series": traces,
        }, pairwise_stats, categories)

    if chart_type == "box":
        # ECharts box plot requires [min, Q1, median, Q3, max] for each group
        boxdata = []
        for idx, v in enumerate(group_values.values()):
            if not v:
                boxdata.append([0, 0, 0, 0, 0])
                continue
            arr = np.asarray(v)
            boxdata.append([float(arr.min()),
                            float(np.percentile(arr, 25)),
                            float(np.median(arr)),
                            float(np.percentile(arr, 75)),
                            float(arr.max())])
        return {
            **base,
            "title": {"text": _tr(f"{metric_label} box plot", f"{metric_label} box plot") + title_suffix, "top": 4},
            "tooltip": {"trigger": "item"},
            "legend": _chart_legend(categories),
            "grid": {"top": grid_top, "left": 56, "right": 24, "bottom": 40},
            "xAxis": {"type": "category", "data": categories, "name": _tr("Group", "Group")},
            "yAxis": {"type": "value", "name": metric_label},
            "series": [{
                "name": metric_label,
                "type": "boxplot",
                "data": boxdata,
                "itemStyle": {
                    "color": "rgba(0,114,178,0.3)",
                    "borderColor": "#0072B2",
                },
            }],
        }
    if chart_type == "scatter":
        data = []
        for idx, (g, vals) in enumerate(group_values.items()):
            for v in vals:
                data.append([idx, float(v)])
        return {
            "title": {"text": _tr(f"{_metric_label_cur(metric)} scatter", f"{_metric_label_cur(metric)} scatter")},
            "xAxis": {"type": "category", "data": categories},
            "yAxis": {"type": "value", "name": _metric_label_cur(metric)},
            "series": [{"type": "scatter", "data": data, "symbolSize": 8}],
        }
    if chart_type == "hist":
        # Simple histogram (all groups merged)
        all_vals = [v for vals in group_values.values() for v in vals]
        if not all_vals:
            return {"title": {"text": _tr("No data", "No data")}}
        hist, edges = np.histogram(all_vals, bins=20)
        return {
            "title": {"text": _tr(f"{_metric_label_cur(metric)} histogram", f"{_metric_label_cur(metric)} histogram")},
            "xAxis": {"type": "category",
                      "data": [f"{edges[i]:.2f}" for i in range(len(hist))]},
            "yAxis": {"type": "value", "name": _tr("Count", "Count")},
            "series": [{"type": "bar", "data": hist.tolist()}],
        }


    if chart_type == "heatmap":
        # Group x statistic (mean/median/sd/n) heatmap - ECharts
        groups = list(group_values.keys())
        stats_names = ["mean", "median", "sd", "n"]
        heat_data = []
        for yi, stat_name in enumerate(stats_names):
            for xi, g in enumerate(groups):
                arr = np.asarray(group_values[g], dtype=float) if group_values[g] else np.array([])
                if not arr.size:
                    v = 0.0
                elif stat_name == "mean":
                    v = float(arr.mean())
                elif stat_name == "median":
                    v = float(np.median(arr))
                elif stat_name == "sd":
                    v = float(arr.std(ddof=1)) if arr.size > 1 else 0.0
                else:
                    v = float(arr.size)
                heat_data.append([xi, yi, v])
        return {
            **base,
            "title": {"text": _tr(f"{metric_label} group heatmap", f"{metric_label} group heatmap") + title_suffix, "top": 4},
            "tooltip": {"position": "top"},
            "grid": {"top": grid_top, "left": 72, "right": 72, "bottom": 48},
            "xAxis": {
                "type": "category",
                "data": groups,
                "splitArea": {"show": True},
                "name": _tr("Group", "Group"),
            },
            "yAxis": {
                "type": "category",
                "data": stats_names,
                "splitArea": {"show": True},
            },
            "visualMap": {
                "min": min((d[2] for d in heat_data), default=0),
                "max": max((d[2] for d in heat_data), default=1) or 1,
                "calculable": True,
                "orient": "vertical",
                "right": 8,
                "top": "middle",
                "inRange": {"color": ["#f8fafc", "#7dd3fc", "#0369a1"]},
            },
            "series": [{
                "name": metric_label,
                "type": "heatmap",
                "data": heat_data,
                "label": {"show": True, "fontSize": 10},
                "emphasis": {
                    "itemStyle": {"shadowBlur": 6, "shadowColor": "rgba(0,0,0,0.2)"},
                },
            }],
        }

    if chart_type == "bar_sem":
        means = []
        series_err = []
        bar_data = []
        for idx, (gname, vals) in enumerate(group_values.items()):
            arr = np.asarray(vals, dtype=float) if vals else np.array([])
            n = int(arr.size)
            if n > 0:
                mean = float(np.mean(arr))
                sem = float(np.std(arr, ddof=1) / np.sqrt(n)) if n > 1 else 0.0
            else:
                mean, sem = None, 0.0
            means.append(mean)
            bar_data.append({
                "value": mean,
                "itemStyle": {"color": _journal_color(idx)},
            })
            if mean is not None and sem > 0:
                series_err.append({
                    "type": "line",
                    "name": f"{gname}_sem",
                    "emKind": "sem",
                    "data": [[gname, mean - sem], [gname, mean + sem]],
                    "symbol": "circle",
                    "symbolSize": 5,
                    "showSymbol": True,
                    "lineStyle": {"width": 1.5, "color": "#333333"},
                    "itemStyle": {"color": "#333333"},
                    "legendHoverLink": False,
                    "tooltip": {"show": False},
                    "silent": True,
                    "z": 5,
                })
        return _attach_stat_annotation({
            **base,
            "title": {"text": _tr(f"{metric_label} mean ± SEM", f"{metric_label} mean ± SEM") + title_suffix, "top": 4},
            "tooltip": {"trigger": "axis"},
            "legend": _chart_legend(categories),
            "grid": {"top": grid_top, "left": 56, "right": 24, "bottom": 40},
            "color": JOURNAL_PALETTE,
            "xAxis": {"type": "category", "data": categories, "name": _tr("Group", "Group")},
            # The y axis must include 0 (previously it started near the data minimum, e.g. area 630-690)
            "yAxis": {"type": "value", "name": metric_label, "scale": False},
            "series": [
                {
                    "type": "bar",
                    "name": _tr("Mean", "Mean"),
                    "data": bar_data,
                    "barMaxWidth": 48,
                    "z": 1,
                },
                *series_err,
            ],
        }, pairwise_stats, categories)

    if chart_type == "strip":
        scatter_series = []
        for idx, (gname, vals) in enumerate(group_values.items()):
            pts = []
            for j, v in enumerate(vals or []):
                jitter = (j - len(vals) / 2) * 0.06
                pts.append([idx + jitter, float(v)])
            scatter_series.append({
                "type": "scatter",
                "name": gname,
                "data": pts,
                "symbolSize": 7,
                "itemStyle": {"color": _journal_color(idx)},
            })
        return _attach_stat_annotation({
            **base,
            "title": {"text": _tr(f"{metric_label} strip plot", f"{metric_label} strip plot") + title_suffix, "top": 4},
            "tooltip": {"trigger": "item"},
            "legend": _chart_legend(categories),
            "grid": {"top": grid_top, "left": 56, "right": 24, "bottom": 40},
            "color": JOURNAL_PALETTE,
            "xAxis": {"type": "category", "data": categories, "name": _tr("Group", "Group")},
            "yAxis": {"type": "value", "name": metric_label},
            "series": scatter_series,
        }, pairwise_stats, categories)

    if chart_type == "ecdf":
        traces = []
        for idx, (gname, vals) in enumerate(group_values.items()):
            if not vals:
                continue
            arr = np.sort(np.asarray(vals, dtype=float))
            n = int(arr.size)
            y = (np.arange(1, n + 1, dtype=float) / n).tolist()
            traces.append({
                "type": "line",
                "name": gname,
                "data": [[float(x), float(yi)] for x, yi in zip(arr, y)],
                "showSymbol": False,
                "step": "end",
                "lineStyle": {"width": 2, "color": _journal_color(idx)},
            })
        return _attach_stat_annotation({
            **base,
            "title": {"text": f"{metric_label} ECDF{title_suffix}", "top": 4},
            "tooltip": {"trigger": "axis"},
            "legend": _chart_legend([g for g, v in group_values.items() if v]),
            "grid": {"top": grid_top, "left": 56, "right": 24, "bottom": 40},
            "color": JOURNAL_PALETTE,
            "xAxis": {"type": "value", "name": metric_label},
            "yAxis": {"type": "value", "name": _tr("Cumulative fraction", "Cumulative fraction"), "min": 0, "max": 1.02},
            "series": traces,
        }, pairwise_stats, categories)

    if chart_type == "violin":
        return _build_echarts_violin_option(
            group_values, metric_label,
            title=_tr(f"{metric_label} violin", f"{metric_label} violin"),
            categories=categories,
            pairwise_stats=pairwise_stats,
            title_suffix=title_suffix,
            show_points=True,
            points_mode="outliers",
            base=base,
        )
    if chart_type == "all_targets":
        return _build_all_targets_chart(
            group_values, metric, "bar", target_meta=None,
            pairwise_stats=pairwise_stats)

    if chart_type == "radar":
        # Radar chart: normalized performance of each group on mean/median/max/min/sd (ECharts radar)
        stats_names = ["mean", "median", "max", "min", "sd"]
        cache: Dict[str, List[float]] = {s: [] for s in stats_names}
        for v in group_values.values():
            arr = np.asarray(v, dtype=float) if v else np.array([])
            cache["mean"].append(float(arr.mean()) if arr.size else 0.0)
            cache["median"].append(float(np.median(arr)) if arr.size else 0.0)
            cache["max"].append(float(arr.max()) if arr.size else 0.0)
            cache["min"].append(float(arr.min()) if arr.size else 0.0)
            cache["sd"].append(float(arr.std(ddof=1)) if arr.size > 1 else 0.0)
        max_vals = {s: max(abs(x) for x in cache[s]) or 1.0 for s in stats_names}
        radar_data = []
        for idx, g in enumerate(group_values):
            vals = [cache[s][idx] / max_vals[s] for s in stats_names]
            radar_data.append({
                "name": g,
                "value": vals,
                "itemStyle": {"color": _journal_color(idx)},
                "lineStyle": {"color": _journal_color(idx), "width": 2},
                "areaStyle": {"color": _journal_color(idx), "opacity": 0.15},
            })
        return {
            **base,
            "title": {"text": _tr(f"{metric_label} radar (normalized)", f"{metric_label} radar (normalized)") + title_suffix, "top": 4},
            "tooltip": {"trigger": "item"},
            "legend": _chart_legend(categories),
            "color": JOURNAL_PALETTE,
            "radar": {
                "indicator": [{"name": s, "max": 1.05} for s in stats_names],
                "radius": "62%",
                "center": ["50%", "56%"],
                "splitNumber": 4,
                "axisName": {"color": "#334155", "fontSize": 11},
                "splitArea": {
                    "areaStyle": {"color": ["rgba(248,250,252,0.9)", "rgba(226,232,240,0.45)"]},
                },
            },
            "series": [{
                "name": metric_label,
                "type": "radar",
                "data": radar_data,
            }],
        }
    return {}

def compute_comparison_stats(group_values: Dict[str, List[float]],
                             method: str = "t_test",
                             adjust_method: str = "holm",
                             *,
                             unit: str = "replicate",
                             summary_stat: str = "mean",
                             metric_name: str = "",
                             class_name: Optional[str] = None,
                             warnings: Optional[List[str]] = None,
                             ) -> Dict[str, Any]:
    """Run significance tests on group values (always through stats_core.run_group_tests)

    Args:
        group_values: {group name: list of values per statistical unit}
        method: t_test / mann_whitney / anova / kruskal / tukey / dunn / multi_comparison
        adjust_method: bonferroni / fdr_bh / holm / none (Tukey has built-in correction, no second correction)
        unit / summary_stat / metric_name / class_name / warnings: recorded in the result
    Returns:
        stats_core result + compatible fields pairwise / omnibus (adjusted_p_value is the corrected p)
    """
    from services import stats_core
    from services.compare_svc_tasks import COMPARE_METHOD_PLAN
    plan = COMPARE_METHOD_PLAN.get(method)
    if not plan:
        raise BizError(ERR_STATS_NO_DATA, f"Unsupported test method: {method}")
    res = stats_core.run_group_tests(
        group_values, methods=plan, adjust_method=adjust_method, unit=unit,
        summary_stat=summary_stat, metric_name=metric_name, class_name=class_name,
        warnings=warnings)
    res["method"] = method
    res["pairwise"] = [dict(r, adjusted_p_value=r["p_adjusted"])
                       for r in res["results"] if r["method"] not in stats_core.OMNIBUS_METHODS]
    res["omnibus"] = [r for r in res["results"] if r["method"] in stats_core.OMNIBUS_METHODS]
    return res

def _aggregate_comparison_data_impl(db: Session, comparison_task_id: str, *,
                              metric: Optional[str] = None,
                              level: Optional[str] = None,
                              target_code: Optional[str] = None,
                              stat_method: str = "t_test",
                              adjust_method: str = "holm",
                              chart_type: str = "scatter_bar",
                              locale: Optional[str] = None,
                              ) -> Dict[str, Any]:
    """Aggregate comparison task data and generate charts + a statistics summary (main interface of the component comparison)"""
    cmp_task = db.query(ComparisonTask).filter(
        ComparisonTask.comparison_task_id == comparison_task_id).first()
    if not cmp_task:
        raise BizError(ERR_STATS_NO_DATA, "Comparison task not found", http_status=404)
    metrics: List[str] = list(cmp_task.metric_config or [])
    metric = metric or (metrics[0] if metrics else "area_real_um2")
    level = level or cmp_task.data_level or "image"
    chart_lang = ChartLocale(locale).lang
    targets = list_task_targets(db, comparison_task_id, lang=chart_lang)

    if target_code == "__all_targets__":
        by_target: Dict[str, Dict[str, List[float]]] = {}
        units = set()
        for t in targets:
            code = t["code"]
            t_agg = _unit_values_for_task(db, cmp_task, metric, level, target_code=code)
            by_target[code] = t_agg["groups"]
            units.add(t_agg["unit"])
        # Level is the actual statistical unit (replicate / image / object), not the requested data_level
        unit_label = ", ".join(sorted(units)) or level
        eff_type = chart_type if chart_type not in ("all_targets",) else "scatter_bar"
        if eff_type not in ("bar", "scatter_bar", "box", "heatmap"):
            eff_type = "scatter_bar"
        # Multi-target main path uses ECharts (aligned with single-target scatter_bar/bar/box)
        cfg = _build_all_targets_chart(
            by_target, metric, eff_type, target_meta=targets)
        return {
            "comparison_task_id": comparison_task_id,
            "metric": metric,
            "level": unit_label,
            "requested_level": level,
            "target_code": "__all_targets__",
            "targets": targets,
            "group_values": by_target,
            "stats": {},
            "chart_type": eff_type,
            "chart_engine": "echarts",
            "chart_config": cfg,
            "raw_rows": _flatten_all_target_rows(by_target, metric, unit_label),
        }

    tc = target_code or (targets[0]["code"] if targets else None)
    agg = _unit_values_for_task(db, cmp_task, metric, level, target_code=tc)
    group_values = agg["groups"]
    if not any(group_values.values()):
        raise BizError(ERR_STATS_NO_DATA, "No data available")
    stats = compute_comparison_stats(
        group_values, method=stat_method, adjust_method=adjust_method,
        unit=agg["unit"], summary_stat=agg["summary_stat"], metric_name=metric,
        class_name=agg["class_name"], warnings=agg["warnings"])
    from utils.class_name_util import display_label_for_class
    target_label = display_label_for_class(tc, lang=chart_lang) if tc else ""
    echarts_type = chart_type
    if echarts_type not in (
        "bar", "scatter_bar", "box", "hist", "strip", "bar_sem",
        "ecdf", "scatter", "heatmap", "radar", "density", "scatter_violin", "violin",
    ):
        echarts_type = "scatter_bar"
    cfg = _build_chart_config(
        group_values, metric, echarts_type,
        pairwise_stats=stats.get("pairwise"), target_label=target_label)
    engine = "echarts"
    return {
        "comparison_task_id": comparison_task_id,
        "metric": metric,
        "level": agg["unit"],
        "requested_level": level,
        "target_code": tc,
        "targets": targets,
        "group_values": group_values,
        "stats": stats,
        "chart_type": chart_type,
        "chart_engine": engine,
        "chart_config": cfg,
        "raw_rows": _flatten_group_rows(group_values, metric, agg["unit"], target_code=tc),
    }

def _flatten_group_rows(group_values: Dict[str, List[float]], metric: str,
                        level: str,
                        target_code: Optional[str] = None) -> List[Dict[str, Any]]:
    """Flatten single-level group values into export rows"""
    rows: List[Dict[str, Any]] = []
    for gname, nums in group_values.items():
        if not isinstance(nums, list):
            continue
        for v in nums:
            rows.append({
                "target_code": target_code or "",
                "group": gname,
                "metric": metric,
                "level": level,
                "value": float(v),
            })
    return rows

def _flatten_all_target_rows(by_target: Dict[str, Dict[str, List[float]]],
                             metric: str, level: str) -> List[Dict[str, Any]]:
    """Flatten multi-target group values"""
    rows: List[Dict[str, Any]] = []
    for tcode, gvals in by_target.items():
        rows.extend(_flatten_group_rows(gvals, metric, level, target_code=tcode))
    return rows

def _generate_chart_impl(db: Session, comparison_task_id: str, *,
                   chart_type: str,
                   metric: Optional[str] = None,
                   level: Optional[str] = None,
                   target_code: Optional[str] = None,
                   stat_method: str = "t_test",
                   adjust_method: str = "holm",
                   locale: Optional[str] = None,
                   ) -> Dict[str, Any]:
    """Generate a chart of the given type on demand for a comparison task (does not re-run or store the significance tests).

    Args:
        chart_type: bar/scatter_bar/scatter_violin/density/box/scatter/hist/all_targets/...
        target_code: detected-target filter; __all_targets__ merges multiple targets into one chart
        stat_method: t_test / multi_comparison
    """
    if chart_type == "all_targets" or target_code == "__all_targets__":
        agg = _aggregate_comparison_data_impl(
            db, comparison_task_id, metric=metric, level=level,
            target_code="__all_targets__", chart_type="all_targets",
            locale=locale)
        return {
            "visualization_id": f"VIZ-{uuid.uuid4().hex[:8]}",
            "chart_engine": agg["chart_engine"],
            "chart_type": "all_targets",
            "metric": agg["metric"],
            "target_code": "__all_targets__",
            "chart_config": agg["chart_config"],
            "stats": agg.get("stats"),
            "raw_rows": agg.get("raw_rows"),
        }

    cmp_task = db.query(ComparisonTask).filter(
        ComparisonTask.comparison_task_id == comparison_task_id).first()
    if not cmp_task:
        raise BizError(ERR_STATS_NO_DATA, "Comparison task not found", http_status=404)
    metrics: List[str] = list(cmp_task.metric_config or [])
    metric = metric or (metrics[0] if metrics else "area_real_um2")
    level = level or cmp_task.data_level or "image"

    agg = _unit_values_for_task(db, cmp_task, metric, level, target_code=target_code)
    group_values = agg["groups"]
    if not any(group_values.values()):
        raise BizError(ERR_STATS_NO_DATA, "No data available")
    stats = compute_comparison_stats(
        group_values, method=stat_method, adjust_method=adjust_method,
        unit=agg["unit"], summary_stat=agg["summary_stat"], metric_name=metric,
        class_name=agg["class_name"], warnings=agg["warnings"])
    echarts_type = chart_type if chart_type in (
        "bar", "scatter_bar", "box", "hist", "strip", "bar_sem",
        "ecdf", "scatter", "heatmap", "radar", "density", "scatter_violin", "violin",
    ) else "scatter_bar"
    cfg = _build_chart_config(
        group_values, metric, echarts_type,
        pairwise_stats=stats.get("pairwise"))
    engine = "echarts"
    viz_id = f"VIZ-{uuid.uuid4().hex[:8]}"
    db.add(VisualizationResult(
        visualization_id=viz_id,
        comparison_task_id=comparison_task_id,
        chart_type=chart_type,
        chart_engine=engine,
        metric_name=metric,
        chart_config=cfg,
    ))
    db.commit()
    return {
        "visualization_id": viz_id,
        "chart_engine": engine,
        "chart_type": chart_type,
        "metric": metric,
        "target_code": target_code,
        "chart_config": cfg,
        "stats": stats,
        "raw_rows": _flatten_group_rows(group_values, metric, agg["unit"],
                                        target_code=target_code),
    }


def aggregate_comparison_data(db: Session, comparison_task_id: str, **kwargs: Any) -> Dict[str, Any]:
    """Aggregate comparison task data and generate charts + a statistics summary; chart text language follows the locale

    Args:
        db: Session
        comparison_task_id: comparison task ID
        kwargs: metric / level / target_code / stat_method / adjust_method / chart_type / locale
    """
    token = _CHART_LANG.set(ChartLocale(kwargs.get("locale")).lang)
    try:
        return _aggregate_comparison_data_impl(db, comparison_task_id, **kwargs)
    finally:
        _CHART_LANG.reset(token)


def generate_chart(db: Session, comparison_task_id: str, **kwargs: Any) -> Dict[str, Any]:
    """Generate a single comparison chart on demand; chart text language follows the locale

    Args:
        db: Session
        comparison_task_id: comparison task ID
        kwargs: chart_type / metric / level / target_code / stat_method / adjust_method / locale
    """
    token = _CHART_LANG.set(ChartLocale(kwargs.get("locale")).lang)
    try:
        return _generate_chart_impl(db, comparison_task_id, **kwargs)
    finally:
        _CHART_LANG.reset(token)
