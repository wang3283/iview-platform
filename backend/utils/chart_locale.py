
from typing import Dict, Optional


def normalize_chart_lang(locale: Optional[str]) -> str:
    """zh | en"""
    if locale and str(locale).lower().startswith("en"):
        return "en"
    return "zh"


class ChartLocale:
    """Text pack for comparison/statistics charts"""

    def __init__(self, locale: Optional[str] = None):
        self.lang = normalize_chart_lang(locale)

    def t(self, zh: str, en: str) -> str:
        return en if self.lang == "en" else zh

    @property
    def group_axis(self) -> str:
        return self.t("Group", "Group")

    @property
    def cumulative_ratio(self) -> str:
        return self.t("Cumulative proportion", "Cumulative proportion")

    @property
    def probability_density(self) -> str:
        return self.t("Density", "Density")

    def metric_label(self, metric: str) -> str:
        labels_zh: Dict[str, str] = {
            "area_real_um2": "Area (μm²)",
            "area_um2": "Area (μm²)",
            "major_axis_um": "Major axis (μm)",
            "major_axis_real_um": "Major axis (μm)",
            "minor_axis_um": "Minor axis (μm)",
            "minor_axis_real_um": "Minor axis (μm)",
            "perimeter_real_um": "Perimeter (μm)",
            "equivalent_diameter_um": "Equiv. diameter (μm)",
            "roundness": "Roundness",
            "aspect_ratio": "Aspect ratio",
            "circularity": "Circularity",
            "mean_circularity": "Mean circularity",
            "mean_aspect_ratio": "Mean aspect ratio",
            "object_count": "Object count",
        }
        labels_en: Dict[str, str] = {
            "area_real_um2": "Area (μm²)",
            "area_um2": "Area (μm²)",
            "major_axis_um": "Major axis (μm)",
            "major_axis_real_um": "Major axis (μm)",
            "minor_axis_um": "Minor axis (μm)",
            "minor_axis_real_um": "Minor axis (μm)",
            "perimeter_real_um": "Perimeter (μm)",
            "equivalent_diameter_um": "Equiv. diameter (μm)",
            "roundness": "Roundness",
            "aspect_ratio": "Aspect ratio",
            "circularity": "Circularity",
            "mean_circularity": "Mean circularity",
            "mean_aspect_ratio": "Mean aspect ratio",
            "object_count": "Object count",
        }
        pack = labels_en if self.lang == "en" else labels_zh
        return pack.get(metric, metric)

    def chart_type_suffix(self, chart_type: str) -> str:
        m = {
            "scatter_bar": ("Scatter + bar", "Scatter + bar"),
            "scatter_violin": ("Violin", "Violin"),
            "density": ("Density", "Density"),
            "bar": ("Group mean", "Group mean"),
            "box": ("Box plot", "Box plot"),
            "hist": ("Histogram", "Histogram"),
            "strip": ("Strip plot", "Strip plot"),
            "bar_sem": ("Mean ± SEM", "Mean ± SEM"),
            "ecdf": ("ECDF", "ECDF"),
        }
        zh, en = m.get(chart_type, ("", ""))
        return self.t(zh, en)

    def hover_group_mean(self) -> str:
        return self.t("Group mean: %{y:.4g}", "Group mean: %{y:.4g}")

    def hover_mean(self) -> str:
        return self.t("Mean: %{y:.4g}", "Mean: %{y:.4g}")

    def hover_mean_sem(self) -> str:
        return self.t("Mean: %{y:.4g} ± SEM", "Mean: %{y:.4g} ± SEM")

    def hover_image_pca(self, group: str) -> str:
        if self.lang == "en":
            return (
                f"{group}<br>Image %{{text}}<br>"
                "PC1=%{x:.3f}<br>PC2=%{y:.3f}<extra></extra>"
            )
        return (
            f"{group}<br>Image %{{text}}<br>"
            "PC1=%{x:.3f}<br>PC2=%{y:.3f}<extra></extra>"
        )

    def hover_cluster_pca(self) -> str:
        return self.t(
            "Image %{text}<br>PC1=%{x:.3f}<br>PC2=%{y:.3f}<extra></extra>",
            "Image %{text}<br>PC1=%{x:.3f}<br>PC2=%{y:.3f}<extra></extra>",
        )

    def pca_title(self, *, by_group: bool, k: int, n: int) -> str:
        if by_group:
            return self.t(
                f"PCA sample map (by group, n={n})",
                f"PCA sample map (by group, n={n})",
            )
        return self.t(
            f"PCA sample map (KMeans k={k}, n={n})",
            f"PCA sample map (KMeans k={k}, n={n})",
        )

    def pca_insufficient_message(self) -> str:
        return self.t(
            "PCA needs statistics for at least 3 images",
            "PCA needs statistics for at least 3 images",
        )

    def pca_matrix_insufficient(self) -> str:
        return self.t(
            "Not enough valid image metrics for PCA (check scale and summary)",
            "Not enough valid image metrics for PCA (check scale and summary)",
        )
