"""compare_svc_common — split from compare_service (behavior unchanged)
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

logger = get_logger("compare_service")

JOURNAL_PALETTE = [
    "#0072B2", "#E69F00", "#009E73", "#CC79A7",
    "#56B4E9", "#D55E00", "#F0E442", "#999999",
]

def _journal_color(idx: int) -> str:
    """Return the journal palette color by index"""
    return JOURNAL_PALETTE[idx % len(JOURNAL_PALETTE)]

def _resolve_group_config_for_stats(db: Session, statistics_task_id: str,
                                    group_config: Optional[Dict[str, List[str]]]
                                    ) -> Dict[str, List[str]]:
    """Resolve groups for comparison: a valid group_config first, otherwise fall back to the summary task / AI experiment groups"""
    cfg = dict(group_config or {})
    if _groups_dict_has_members(cfg):
        return {
            str(k): [str(i) for i in (v or []) if i]
            for k, v in cfg.items()
            if v
        }
    stats_task = (db.query(StatisticsTask)
                  .filter(StatisticsTask.statistics_task_id == statistics_task_id)
                  .first())
    if stats_task:
        resolved = _resolve_groups_dict(db, stats_task)
        if resolved:
            return resolved
    return cfg

def _ensure_legend(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Add a legend (group / series names) to a journal figure"""
    series = cfg.get("series") or []
    names: List[str] = []
    for s in series:
        n = s.get("name")
        if n and n not in ("±SD", "Mean") and n not in names:
            names.append(str(n))
    if names:
        cfg = dict(cfg)
        cfg["legend"] = {
            "data": names,
            "top": 8,
            "textStyle": {"fontSize": 11},
        }
        grid = dict(cfg.get("grid") or {})
        grid["top"] = max(int(grid.get("top") or 48), 56)
        cfg["grid"] = grid
    return cfg

def _echarts_base_style() -> Dict[str, Any]:
    """ECharts base style (UI colors are injected by the front-end applyJournalTheme)"""
    return {
        "backgroundColor": "transparent",
        "textStyle": {"fontSize": 12, "fontFamily": "Helvetica, Arial, sans-serif"},
    }

def _configure_matplotlib_cn() -> Optional[str]:
    """Configure a CJK font for matplotlib so exported PDF/PNG do not show boxes for Chinese text."""
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    candidates = [
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    ]
    font_name: Optional[str] = None
    for path in candidates:
        if not os.path.exists(path):
            continue
        try:
            font_manager.fontManager.addfont(path)
            font_name = font_manager.FontProperties(fname=path).get_name()
            break
        except Exception as exc:
            logger.warning("Failed to load CJK font %s: %s", path, exc)
    if font_name:
        plt.rcParams["font.sans-serif"] = [font_name, "Arial Unicode MS", "DejaVu Sans"]
        plt.rcParams["font.family"] = "sans-serif"
    else:
        plt.rcParams["font.sans-serif"] = ["Arial Unicode MS", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    plt.rcParams["pdf.fonttype"] = 42
    plt.rcParams["ps.fonttype"] = 42
    return font_name

def _metric_display_label(metric: str, locale: Optional[str] = None) -> str:
    """Morphology measure -> axis label (follows locale zh/en)"""
    return ChartLocale(locale).metric_label(metric)

def _chart_legend(categories: List[str]) -> Dict[str, Any]:
    """Group legend (journal layout)"""
    return {
        "data": categories,
        "top": 28,
        "textStyle": {"fontSize": 11},
    }

def _p_to_label(p: float) -> str:
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"

def _safe_export_name(text: str) -> str:
    """Make an export file name safe"""
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in (text or "metric"))

_PDF_CN_FONT: Optional[str] = None

def _method_display_label(method: Optional[str]) -> str:
    """Display name of a statistical test method"""
    mapping = {
        "t_test": "Welch t test",
        "mann_whitney": "Mann-Whitney U",
        "anova": "One-way ANOVA",
        "kruskal": "Kruskal-Wallis",
        "multi_comparison": "Multiple comparison",
    }
    key = (method or "t_test").strip()
    if key in mapping:
        return mapping[key]
    from services.stats_core import method_label
    return method_label(key)

def _level_display_label(level: Optional[str]) -> str:
    """Display name of the data level"""
    mapping = {
        "object": "Object level",
        "image": "Image level",
        "sample": "Sample level",
        "group": "Group level",
    }
    key = (level or "image").strip()
    return mapping.get(key, key)

