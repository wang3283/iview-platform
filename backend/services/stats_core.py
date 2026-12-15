"""Statistics core: hierarchical summary, significance tests, outlier flagging"""
import math
from itertools import combinations
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np
from scipy import stats as sci_stats

# Statistical unit
UNIT_REPLICATE = "replicate"
UNIT_IMAGE = "image"
UNIT_OBJECT = "object"

# Supported tests
PAIRWISE_METHODS = ("t_test", "mann_whitney")
OMNIBUS_METHODS = ("anova", "kruskal")
POSTHOC_METHODS = ("tukey", "dunn")
ALL_METHODS = PAIRWISE_METHODS + OMNIBUS_METHODS + POSTHOC_METHODS
ADJUST_METHODS = ("bonferroni", "holm", "fdr_bh", "none")

# Per-image count measures: images without objects take 0; the rest are within-image summaries of object-level measures
COUNT_METRICS = ("object_count", "object_density", "total_area_um2", "area_ratio")

METHOD_LABELS_ZH = {
    "t_test": "Welch t test",
    "mann_whitney": "Mann-Whitney U test",
    "anova": "One-way ANOVA",
    "kruskal": "Kruskal-Wallis test",
    "tukey": "Tukey HSD",
    "dunn": "Dunn test",
}
METHOD_LABELS_EN = {
    "t_test": "Welch t-test",
    "mann_whitney": "Mann-Whitney U test",
    "anova": "One-way ANOVA",
    "kruskal": "Kruskal-Wallis test",
    "tukey": "Tukey HSD",
    "dunn": "Dunn test",
}
# Smaller p values are unreliable in double precision (may compute as 0); display as "< 1e-15"
P_DISPLAY_FLOOR = 1e-15
UNIT_LABELS_ZH = {
    UNIT_REPLICATE: "Biological replicate",
    UNIT_IMAGE: "Image",
    UNIT_OBJECT: "Object",
}
UNIT_LABELS_EN = {
    UNIT_REPLICATE: "Biological replicate",
    UNIT_IMAGE: "Image",
    UNIT_OBJECT: "Object",
}


def method_label(method: Optional[str], lang: str = "zh") -> str:
    """Display name of a test method (t_test -> Welch t test)

    Args:
        method: method key
        lang: zh / en
    """
    key = (method or "").strip()
    labels = METHOD_LABELS_EN if lang == "en" else METHOD_LABELS_ZH
    return labels.get(key, key)


def p_display(p: Any) -> Any:
    """p value display: < 1e-15 returns the string "< 1e-15", others unchanged (None unchanged)

    Args:
        p: p value
    """
    if p is None:
        return None
    try:
        v = float(p)
    except (TypeError, ValueError):
        return p
    if math.isfinite(v) and v < P_DISPLAY_FLOOR:
        return f"< {P_DISPLAY_FLOOR:g}"
    return v


def _finite(values: Iterable[Any]) -> List[float]:
    """Filter None / NaN / inf and return a float list"""
    out: List[float] = []
    for v in values:
        if v is None:
            continue
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(f):
            out.append(f)
    return out


def summarize(values: Sequence[float], how: str = "mean") -> Optional[float]:
    """Summarize a set of numbers by mean / median; returns None when empty"""
    vals = _finite(values)
    if not vals:
        return None
    return float(np.median(vals)) if how == "median" else float(np.mean(vals))


def describe(values: Sequence[float]) -> Dict[str, Any]:
    """Descriptive statistics: n, mean, SD, SE, median, min, max, CV (SD/SE computed with the number of units passed in)"""
    vals = np.asarray(_finite(values), dtype=float)
    n = int(vals.size)
    if n == 0:
        return {"n": 0, "mean": None, "sd": None, "se": None,
                "median": None, "min": None, "max": None, "cv": None}
    mean = float(vals.mean())
    sd = float(vals.std(ddof=1)) if n > 1 else None
    se = float(sd / math.sqrt(n)) if sd is not None else None
    cv = float(sd / mean) if (sd is not None and mean) else None
    return {"n": n, "mean": mean, "sd": sd, "se": se,
            "median": float(np.median(vals)), "min": float(vals.min()),
            "max": float(vals.max()), "cv": cv}


def image_metric_value(metric: str, object_values: Sequence[float],
                       count_value: Optional[float], summary: str = "mean"
                       ) -> Optional[float]:
    """Image-level value for one image and one class

    Args:
        metric: measure name
        object_values: measure values of each object of this class in this image (for object-level measures)
        count_value: image-level value of count measures (pass 0 when there are no objects)
        summary: how object values are summarized, mean / median
    """
    if metric in COUNT_METRICS:
        return None if count_value is None else float(count_value)
    return summarize(object_values, summary)


def build_unit_values(image_rows: List[Dict[str, Any]], *,
                      level: str = "auto",
                      summary: str = "mean"
                      ) -> Dict[str, Any]:
    """Summarize image-level values to the statistical unit

    Args:
        image_rows: [{"image_id", "group", "replicate_id", "value", "object_values"}]
                    value is the image-level value (None means no usable value for this image);
                    object_values is used only when level=object
        level: auto (by replicate when replicate IDs exist, otherwise by image) / replicate / image / object
        summary: how image values are summarized to a replicate, mean / median

    Returns:
        {"unit": statistical unit, "groups": {group: [unit values...]}, "units": {group: [{"unit_id", "value", "n_images"}]},
         "warnings": [...]}
    """
    warnings: List[str] = []
    rows = [r for r in image_rows if r.get("group")]
    groups_order: List[str] = []
    for r in rows:
        if r["group"] not in groups_order:
            groups_order.append(r["group"])

    if level == UNIT_OBJECT:
        warnings.append(
            "Statistical unit: object. Objects within the same image / individual are not independent, "
            "so tests using objects as the unit overstate significance and are recommended only for describing distributions.")
        groups: Dict[str, List[float]] = {g: [] for g in groups_order}
        units: Dict[str, List[Dict[str, Any]]] = {g: [] for g in groups_order}
        for r in rows:
            for i, v in enumerate(_finite(r.get("object_values") or [])):
                groups[r["group"]].append(v)
                units[r["group"]].append(
                    {"unit_id": f"{r['image_id']}#{i + 1}", "value": v, "n_images": 1})
        return {"unit": UNIT_OBJECT, "groups": groups, "units": units, "warnings": warnings}

    valued = [r for r in rows if r.get("value") is not None]
    missing_rep = [r["image_id"] for r in valued if not str(r.get("replicate_id") or "").strip()]
    unit = UNIT_REPLICATE
    if level == UNIT_IMAGE:
        unit = UNIT_IMAGE
        warnings.append("Statistical unit: image (as selected by the user). Multiple images of the same individual are not independent replicates.")
    elif missing_rep:
        unit = UNIT_IMAGE
        warnings.append(
            f"Statistical unit: image. {len(missing_rep)} images have no biological replicate ID, "
            "so they cannot be summarized by biological replicate; multiple images of the same individual are not independent replicates. Fill in the IDs and rerun the statistics.")

    groups = {g: [] for g in groups_order}
    units = {g: [] for g in groups_order}
    if unit == UNIT_IMAGE:
        for r in valued:
            groups[r["group"]].append(float(r["value"]))
            units[r["group"]].append(
                {"unit_id": r["image_id"], "value": float(r["value"]), "n_images": 1})
    else:
        bucket: Dict[Tuple[str, str], List[float]] = {}
        for r in valued:
            key = (r["group"], str(r["replicate_id"]).strip())
            bucket.setdefault(key, []).append(float(r["value"]))
        for (g, rep), vals in bucket.items():
            v = summarize(vals, summary)
            groups[g].append(v)
            units[g].append({"unit_id": rep, "value": v, "n_images": len(vals)})
    small = [g for g, vals in groups.items() if 0 < len(vals) < 3]
    if small:
        warnings.append(
            f"The following groups have fewer than 3 {UNIT_LABELS_ZH[unit]} units: {', '.join(small)}; statistical power is very low and results are for reference only.")
    return {"unit": unit, "groups": groups, "units": units, "warnings": warnings}


def adjust_pvalues(p_values: Sequence[float], method: str) -> List[float]:
    """Multiple comparison adjustment; returned unchanged when method=none"""
    ps = [float(p) for p in p_values]
    if not ps or method in (None, "", "none"):
        return ps
    from statsmodels.stats.multitest import multipletests
    return [float(x) for x in multipletests(ps, method=method)[1]]


def dunn_test(groups: List[Tuple[str, np.ndarray]]) -> List[Dict[str, Any]]:
    """Dunn (1964) pairwise comparison (with tie correction); returns unadjusted p

    Consistent with scikit-posthocs.posthoc_dunn:
        z = (R̄i - R̄j) / sqrt((N(N+1)/12 - Σ(t³-t)/(12(N-1))) · (1/ni + 1/nj))
    """
    all_vals = np.concatenate([a for _, a in groups])
    n_total = all_vals.size
    ranks = sci_stats.rankdata(all_vals)
    _, tie_counts = np.unique(all_vals, return_counts=True)
    tie_term = float(np.sum(tie_counts ** 3 - tie_counts)) / (12.0 * (n_total - 1)) if n_total > 1 else 0.0
    base = n_total * (n_total + 1) / 12.0 - tie_term
    mean_ranks: Dict[str, float] = {}
    pos = 0
    for name, arr in groups:
        mean_ranks[name] = float(ranks[pos:pos + arr.size].mean())
        pos += arr.size
    sizes = {name: arr.size for name, arr in groups}
    out: List[Dict[str, Any]] = []
    for (ga, _), (gb, _) in combinations(groups, 2):
        denom = math.sqrt(base * (1.0 / sizes[ga] + 1.0 / sizes[gb])) if base > 0 else 0.0
        if denom == 0:
            z, p = 0.0, 1.0
        else:
            z = (mean_ranks[ga] - mean_ranks[gb]) / denom
            p = float(2 * sci_stats.norm.sf(abs(z)))
        out.append({"group_a": ga, "group_b": gb, "statistic": float(z), "p_value": p})
    return out


def _cohens_d(a: np.ndarray, b: np.ndarray) -> Optional[float]:
    """Cohen's d (pooled SD)"""
    if a.size < 2 or b.size < 2:
        return None
    pooled = math.sqrt(((a.size - 1) * a.var(ddof=1) + (b.size - 1) * b.var(ddof=1))
                       / (a.size + b.size - 2))
    return float((a.mean() - b.mean()) / pooled) if pooled > 0 else None


def p_to_label(p: Optional[float]) -> str:
    """p value -> asterisk label"""
    if p is None:
        return "ns"
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"


def run_group_tests(group_values: Dict[str, List[float]], *,
                    methods: Optional[Sequence[str]] = None,
                    adjust_method: str = "holm",
                    unit: str = UNIT_REPLICATE,
                    summary_stat: str = "mean",
                    metric_name: str = "",
                    class_name: Optional[str] = None,
                    warnings: Optional[List[str]] = None,
                    ) -> Dict[str, Any]:
    """Unified between-group significance test (shared by UI / export / charts)

    Args:
        group_values: {group name: [unit values]}
        methods: t_test / mann_whitney / anova / kruskal / tukey / dunn
        adjust_method: adjustment for pairwise comparisons: bonferroni / holm / fdr_bh / none (not applicable to Tukey)
        unit: statistical unit replicate / image / object
        summary_stat: lower-level summary method (for the record)
        metric_name / class_name: for the record
        warnings: upstream warnings (e.g. statistical unit fallback), passed through unchanged

    Returns:
        {"metric_name", "class_name", "stat_unit", "summary_stat", "adjust_method",
         "groups": [{name, n, mean, sd, se, median}], "results": [...], "warnings": [...]}
        results per row: method, comparison, group_a, group_b, statistic, p_value, p_adjusted,
                     adjust_method, family_size, n_a, n_b, effect_size, effect_size_name, significant, label
    """
    methods = [m for m in (methods or ["t_test"]) if m in ALL_METHODS]
    if adjust_method not in ADJUST_METHODS:
        adjust_method = "holm"
    warn = list(warnings or [])
    groups = [(g, np.asarray(_finite(v), dtype=float)) for g, v in group_values.items()]
    dropped = [g for g, a in groups if a.size < 2]
    groups = [(g, a) for g, a in groups if a.size >= 2]
    if dropped:
        warn.append(f"The following groups have fewer than 2 statistical units and were not tested: {', '.join(dropped)}")

    out: Dict[str, Any] = {
        "metric_name": metric_name,
        "class_name": class_name,
        "stat_unit": unit,
        "stat_unit_label": UNIT_LABELS_ZH.get(unit, unit),
        "stat_unit_label_en": UNIT_LABELS_EN.get(unit, unit),
        "summary_stat": summary_stat,
        "adjust_method": adjust_method,
        "methods": methods,
        "group_count": len(groups),
        "n_total": int(sum(a.size for _, a in groups)),
        "groups": [{"name": g, **describe(a.tolist())} for g, a in group_values_items(group_values)],
        "results": [],
        "warnings": warn,
    }
    if len(groups) < 2:
        out["warnings"].append("Fewer than 2 testable groups; no test was run.")
        return out

    results: List[Dict[str, Any]] = []
    sizes = {g: int(a.size) for g, a in groups}
    arrays = dict(groups)

    def _pair_family(method: str, rows: List[Dict[str, Any]], adjust: str) -> None:
        """One adjustment family: all pairwise comparisons of the same measure and method"""
        adj = adjust_pvalues([r["p_value"] for r in rows], adjust)
        for r, ap in zip(rows, adj):
            r.update({
                "method": method,
                "comparison": f"{r['group_a']} vs {r['group_b']}",
                "p_adjusted": ap,
                "adjust_method": adjust,
                "family_size": len(rows),
                "n_a": sizes.get(r["group_a"]),
                "n_b": sizes.get(r["group_b"]),
                "significant": bool(ap < 0.05),
                "label": p_to_label(ap),
            })
            results.append(r)

    for method in methods:
        if method == "t_test":
            rows = []
            for (ga, a), (gb, b) in combinations(groups, 2):
                stat, p = sci_stats.ttest_ind(a, b, equal_var=False)
                rows.append({"group_a": ga, "group_b": gb, "statistic": float(stat),
                             "p_value": float(p), "effect_size": _cohens_d(a, b),
                             "effect_size_name": "cohens_d"})
            _pair_family(method, rows, adjust_method)
        elif method == "mann_whitney":
            rows = []
            for (ga, a), (gb, b) in combinations(groups, 2):
                u, p = sci_stats.mannwhitneyu(a, b, alternative="two-sided")
                rbc = float(1 - 2 * u / (a.size * b.size))
                rows.append({"group_a": ga, "group_b": gb, "statistic": float(u),
                             "p_value": float(p), "effect_size": rbc,
                             "effect_size_name": "rank_biserial"})
            _pair_family(method, rows, adjust_method)
        elif method == "dunn":
            _pair_family(method, [
                dict(r, effect_size=None, effect_size_name=None) for r in dunn_test(groups)
            ], adjust_method)
        elif method in ("anova", "kruskal"):
            fn = sci_stats.f_oneway if method == "anova" else sci_stats.kruskal
            stat, p = fn(*[a for _, a in groups])
            results.append({
                "method": method, "comparison": "All groups", "group_a": "All groups", "group_b": "",
                "statistic": float(stat), "p_value": float(p), "p_adjusted": float(p),
                "adjust_method": "none", "family_size": 1,
                "n_a": int(sum(sizes.values())), "n_b": None,
                "effect_size": None, "effect_size_name": None,
                "significant": bool(p < 0.05), "label": p_to_label(float(p)),
            })
        elif method == "tukey":
            try:
                from statsmodels.stats.multicomp import pairwise_tukeyhsd
                vals = np.concatenate([a for _, a in groups])
                labels = np.concatenate([np.array([g] * a.size, dtype=object) for g, a in groups])
                tk = pairwise_tukeyhsd(vals, labels)
                # p uses the unrounded tk.pvalues (the summary table keeps only 4 decimals); the statistic is the studentized range q = |mean difference| / pooled standard error
                names = [str(g) for g in tk.groupsunique]
                pairs = list(zip(*tk._multicomp.pairindices))
                n_pairs = len(pairs)
                for k, (i, j) in enumerate(pairs):
                    ga, gb = names[i], names[j]
                    q = abs(float(tk.meandiffs[k])) / float(tk.std_pairs[k]) if float(tk.std_pairs[k]) > 0 else float("nan")
                    p_adj = float(tk.pvalues[k])
                    results.append({
                        "method": "tukey", "comparison": f"{ga} vs {gb}",
                        "group_a": ga, "group_b": gb,
                        "statistic": q, "statistic_name": "q",
                        "mean_diff": float(tk.meandiffs[k]),
                        "p_value": p_adj, "p_adjusted": p_adj,
                        "adjust_method": "tukey_hsd", "family_size": n_pairs,
                        "n_a": sizes.get(ga), "n_b": sizes.get(gb),
                        "effect_size": _cohens_d(arrays[ga], arrays[gb]) if ga in arrays and gb in arrays else None,
                        "effect_size_name": "cohens_d",
                        "significant": bool(p_adj < 0.05), "label": p_to_label(p_adj),
                    })
            except Exception as exc:
                out["warnings"].append(f"Tukey HSD could not be run: {exc}")
    for r in results:
        r["method_label"] = method_label(r.get("method"))
        r["p_display"] = p_display(r.get("p_value"))
        r["p_adjusted_display"] = p_display(r.get("p_adjusted"))
    out["results"] = results
    return out


def group_values_items(group_values: Dict[str, List[float]]) -> List[Tuple[str, np.ndarray]]:
    """Return (group name, array) in input order, for descriptive statistics"""
    return [(g, np.asarray(_finite(v), dtype=float)) for g, v in group_values.items()]


def robust_outliers(rows: List[Dict[str, Any]], *, threshold: float = 3.5
                    ) -> List[Dict[str, Any]]:
    """Robust z outliers (computed per group and class, flagged but not removed)

    Args:
        rows: [{"group", "class_name", "value", ...}] (other fields passed through unchanged)
        threshold: |z| threshold, default 3.5 (Iglewicz & Hoaglin)

    Returns:
        rows above the threshold, with robust_z / median / mad added
        robust_z = 0.6745 × (x − median) / MAD
    """
    buckets: Dict[Tuple[Any, Any], List[Dict[str, Any]]] = {}
    for r in rows:
        if r.get("value") is None:
            continue
        buckets.setdefault((r.get("group"), r.get("class_name")), []).append(r)
    out: List[Dict[str, Any]] = []
    for items in buckets.values():
        vals = np.asarray([float(r["value"]) for r in items], dtype=float)
        if vals.size < 3:
            continue
        med = float(np.median(vals))
        mad = float(np.median(np.abs(vals - med)))
        if mad == 0:
            continue
        for r, v in zip(items, vals):
            z = 0.6745 * (v - med) / mad
            if abs(z) > threshold:
                out.append(dict(r, robust_z=float(z), z_score=float(z),
                                median=med, mad=mad))
    out.sort(key=lambda r: -abs(r["robust_z"]))
    return out
