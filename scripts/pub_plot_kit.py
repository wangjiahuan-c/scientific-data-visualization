#!/usr/bin/env python3
"""Stage 3: Publication-grade scientific visualization toolkit and declarative CLI runner.

Features:
- Journal-calibrated physical dimensions (mm -> inches), minimum font & line-width enforcement;
- Auto-detected CJK & Latin sans-serif font configuration with TrueType vector embedding (Type 42)
  and axes.unicode_minus=False; honest fallback logging if CJK fonts are unavailable;
- Colorblind-safe Okabe-Ito / Cividis / Viridis / RdBu_r palettes paired with redundant marker
  shapes, linestyles, and hatches for grayscale legibility;
- Assumption-gated statistical testing (ANOVA / Welch / Kruskal-Wallis + BH-FDR / Holm-Bonferroni
  post-hoc, exact Pearson r & Spearman rho, OLS regression with 95% CI ribbon, pure-NumPy PCA);
- Dual export: Vector (SVG + PDF) AND Raster (PNG >= 300 dpi);
- Automatic emission of machine-readable figure_spec.json (capturing exact plotted values, axis
  ranges, units, error-bar definitions, sample sizes, and SHA-256 provenance) + standalone
  bilingual (EN/ZH) captions synthesized strictly from verified statistics.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

try:
    from scipy import stats as scipy_stats
except Exception:  # pragma: no cover
    scipy_stats = None

MM_PER_INCH = 25.4
SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = SKILL_ROOT / "templates"

DEFAULT_OKABE_ITO = [
    "#0072B2",  # Blue (L~47)
    "#E69F00",  # Orange (L~71)
    "#009E73",  # Bluish Green (L~58)
    "#CC79A7",  # Reddish Purple (L~60)
    "#D55E00",  # Vermilion (L~52)
    "#56B4E9",  # Sky Blue (L~70)
    "#332288",  # Indigo (L~22)
    "#222222",  # Charcoal (L~14)
]
DEFAULT_MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]
DEFAULT_LINESTYLES: List[Any] = [
    "-",
    "--",
    "-.",
    ":",
    (0, (5, 1)),
    (0, (3, 1, 1, 1)),
    (0, (1, 1)),
    (0, (3, 2, 1, 2)),
]
DEFAULT_HATCHES = ["", "///", "...", "xxx", "\\\\\\", "+++", "---", "ooo"]

CJK_CANDIDATES = [
    "Noto Sans CJK SC",
    "Noto Sans SC",
    "Source Han Sans SC",
    "Source Han Sans CN",
    "WenQuanYi Micro Hei",
    "WenQuanYi Zen Hei",
    "Microsoft YaHei",
    "SimHei",
    "PingFang SC",
    "Hiragino Sans GB",
    "STHeiti",
    "Droid Sans Fallback",
    "Arial Unicode MS",
]
LATIN_CANDIDATES = ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"]

DEFAULT_PRESETS: Dict[str, Dict[str, Any]] = {
    "nature_single": {
        "label": "Nature Single Column", "width_mm": 89.0, "default_height_mm": 68.0,
        "dpi": 300, "min_font_pt": 6.5, "body_font_pt": 7.5, "title_font_pt": 8.5,
        "panel_label_pt": 9.5, "min_line_pt": 0.5,
    },
    "nature_double": {
        "label": "Nature Double Column", "width_mm": 183.0, "default_height_mm": 105.0,
        "dpi": 300, "min_font_pt": 7.0, "body_font_pt": 8.5, "title_font_pt": 9.5,
        "panel_label_pt": 10.5, "min_line_pt": 0.6,
    },
    "science_single": {
        "label": "Science Single Column", "width_mm": 57.0, "default_height_mm": 52.0,
        "dpi": 300, "min_font_pt": 6.0, "body_font_pt": 7.0, "title_font_pt": 8.0,
        "panel_label_pt": 9.0, "min_line_pt": 0.5,
    },
    "science_double": {
        "label": "Science Double Column", "width_mm": 184.0, "default_height_mm": 105.0,
        "dpi": 300, "min_font_pt": 7.0, "body_font_pt": 8.5, "title_font_pt": 9.5,
        "panel_label_pt": 10.5, "min_line_pt": 0.6,
    },
    "cell_single": {
        "label": "Cell Single Column", "width_mm": 85.0, "default_height_mm": 66.0,
        "dpi": 300, "min_font_pt": 6.5, "body_font_pt": 7.5, "title_font_pt": 8.5,
        "panel_label_pt": 9.5, "min_line_pt": 0.5,
    },
    "cell_double": {
        "label": "Cell Double Column", "width_mm": 174.0, "default_height_mm": 102.0,
        "dpi": 300, "min_font_pt": 7.0, "body_font_pt": 8.5, "title_font_pt": 9.5,
        "panel_label_pt": 10.5, "min_line_pt": 0.6,
    },
    "ieee_single": {
        "label": "IEEE Single Column", "width_mm": 88.9, "default_height_mm": 66.0,
        "dpi": 300, "min_font_pt": 7.0, "body_font_pt": 8.0, "title_font_pt": 9.0,
        "panel_label_pt": 9.5, "min_line_pt": 0.6,
    },
    "ieee_double": {
        "label": "IEEE Double Column", "width_mm": 181.9, "default_height_mm": 102.0,
        "dpi": 300, "min_font_pt": 7.5, "body_font_pt": 8.5, "title_font_pt": 9.5,
        "panel_label_pt": 10.5, "min_line_pt": 0.6,
    },
    "report_single": {
        "label": "Technical Report Single Panel", "width_mm": 120.0, "default_height_mm": 85.0,
        "dpi": 300, "min_font_pt": 8.0, "body_font_pt": 9.0, "title_font_pt": 10.0,
        "panel_label_pt": 11.0, "min_line_pt": 0.75,
    },
    "report_double": {
        "label": "Technical Report Multi-Panel", "width_mm": 180.0, "default_height_mm": 115.0,
        "dpi": 300, "min_font_pt": 8.0, "body_font_pt": 9.0, "title_font_pt": 10.0,
        "panel_label_pt": 11.0, "min_line_pt": 0.75,
    },
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def get_journal_preset(preset_name: str) -> Dict[str, Any]:
    tpl = TEMPLATES_DIR / "journal_presets.json"
    if tpl.is_file():
        presets = json.loads(tpl.read_text(encoding="utf-8")).get("presets", {})
        if preset_name in presets:
            return presets[preset_name]
    return DEFAULT_PRESETS.get(preset_name, DEFAULT_PRESETS["nature_double"])


def has_cjk_chars(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" or "\u3400" <= ch <= "\u4dbf" for ch in str(text))


def configure_pub_style(
    preset_name: str = "nature_double",
    prefer_cjk: bool = False,
) -> Dict[str, Any]:
    """Configure Matplotlib rcParams for publication quality, TrueType embedding, and CJK support."""
    preset = get_journal_preset(preset_name)
    available = sorted({f.name for f in font_manager.fontManager.ttflist})
    lower_map = {n.lower(): n for n in available}

    cjk_font: Optional[str] = None
    for cand in CJK_CANDIDATES:
        if cand.lower() in lower_map:
            cjk_font = lower_map[cand.lower()]
            break
        for n in available:
            if cand.lower() in n.lower():
                cjk_font = n
                break
        if cjk_font:
            break

    latin_font = "DejaVu Sans"
    for cand in LATIN_CANDIDATES:
        if cand.lower() in lower_map:
            latin_font = lower_map[cand.lower()]
            break

    font_chain: List[str] = []
    if prefer_cjk and cjk_font:
        font_chain.extend([cjk_font, latin_font, "DejaVu Sans"])
    else:
        font_chain.append(latin_font)
        if cjk_font and cjk_font not in font_chain:
            font_chain.append(cjk_font)
        if "DejaVu Sans" not in font_chain:
            font_chain.append("DejaVu Sans")

    body_pt = float(preset.get("body_font_pt", 8.5))
    min_pt = float(preset.get("min_font_pt", 7.0))
    title_pt = float(preset.get("title_font_pt", 9.5))
    tick_pt = max(min_pt, body_pt - 0.8)
    line_pt = max(0.6, float(preset.get("min_line_pt", 0.6)))

    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": font_chain,
            "axes.unicode_minus": False,
            "font.size": body_pt,
            "axes.titlesize": title_pt,
            "axes.titleweight": "bold",
            "axes.labelsize": body_pt,
            "axes.labelweight": "normal",
            "xtick.labelsize": tick_pt,
            "ytick.labelsize": tick_pt,
            "legend.fontsize": tick_pt,
            "legend.title_fontsize": body_pt,
            "legend.frameon": True,
            "legend.framealpha": 0.9,
            "legend.edgecolor": "#CCCCCC",
            "axes.linewidth": max(0.75, line_pt),
            "xtick.major.width": max(0.7, line_pt),
            "ytick.major.width": max(0.7, line_pt),
            "xtick.direction": "out",
            "ytick.direction": "out",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.color": "#CCCCCC",
            "grid.linestyle": "--",
            "grid.linewidth": 0.5,
            "grid.alpha": 0.4,
            "axes.axisbelow": True,
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "svg.fonttype": "none",
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.facecolor": "white",
            "savefig.dpi": int(preset.get("dpi", 300)),
        }
    )

    return {
        "preset_name": preset_name,
        "preset": preset,
        "font_chain": font_chain,
        "selected_latin_font": latin_font,
        "selected_cjk_font": cjk_font,
        "cjk_available": cjk_font is not None,
        "min_font_pt": min_pt,
        "body_font_pt": body_pt,
        "tick_font_pt": tick_pt,
        "panel_label_pt": float(preset.get("panel_label_pt", 10.5)),
    }


def make_figure_for_preset(
    preset_name: str = "nature_double",
    nrows: int = 1,
    ncols: int = 1,
    height_mm: Optional[float] = None,
    prefer_cjk: bool = False,
) -> Tuple[plt.Figure, Any, Dict[str, Any]]:
    style_info = configure_pub_style(preset_name=preset_name, prefer_cjk=prefer_cjk)
    preset = style_info["preset"]
    w_mm = float(preset.get("width_mm", 183.0))
    h_mm = float(height_mm if height_mm is not None else preset.get("default_height_mm", 105.0))
    fig, axes = plt.subplots(
        nrows,
        ncols,
        figsize=(w_mm / MM_PER_INCH, h_mm / MM_PER_INCH),
        constrained_layout=True,
    )
    style_info["width_mm"] = w_mm
    style_info["height_mm"] = h_mm
    return fig, axes, style_info


def add_panel_label(ax: plt.Axes, label: str, fontsize: float = 10.5) -> None:
    ax.text(
        -0.14,
        1.06,
        str(label),
        transform=ax.transAxes,
        fontsize=fontsize,
        fontweight="bold",
        va="bottom",
        ha="left",
        color="#111111",
        in_layout=False,
    )


def format_label_with_unit(label: str, unit: Optional[str]) -> str:
    if not unit or unit.lower() in ("none", "dimensionless", "count", ""):
        return label
    if f"({unit})" in label or f"[{unit}]" in label:
        return label
    return f"{label} ({unit})"


def _t_crit_95(df: int) -> float:
    if df <= 0:
        return 1.959964
    if scipy_stats is not None:
        return float(scipy_stats.t.ppf(0.975, df))
    return 1.959964 + 2.37 / df + 5.2 / (df * df)


def bh_fdr_adjust(p_values: Sequence[float]) -> List[float]:
    m = len(p_values)
    if m == 0:
        return []
    indexed = sorted(enumerate(p_values), key=lambda x: x[1])
    adj = [0.0] * m
    running_min = 1.0
    for rank_rev, (orig_idx, p) in enumerate(reversed(indexed)):
        rank = m - rank_rev
        val = min(running_min, p * m / rank)
        running_min = val
        adj[orig_idx] = min(1.0, max(0.0, val))
    return adj


def holm_adjust(p_values: Sequence[float]) -> List[float]:
    m = len(p_values)
    if m == 0:
        return []
    indexed = sorted(enumerate(p_values), key=lambda x: x[1])
    adj = [0.0] * m
    running_max = 0.0
    for rank_0, (orig_idx, p) in enumerate(indexed):
        val = max(running_max, p * (m - rank_0))
        running_max = val
        adj[orig_idx] = min(1.0, max(0.0, val))
    return adj


def p_to_stars(p: Optional[float]) -> str:
    if p is None or math.isnan(p):
        return "n/a"
    if p < 0.001:
        return "***"
    if p < 0.01:
        return "**"
    if p < 0.05:
        return "*"
    return "ns"


def fmt_p(p: Optional[float]) -> str:
    if p is None or math.isnan(p):
        return "n/a"
    if p <= 0.0:
        return "<1e-300"
    if p < 1e-4:
        return f"{p:.2e}"
    return f"{p:.4f}"


def _fmt_p_eq(p: Optional[float]) -> str:
    s = fmt_p(p)
    if s.startswith("<"):
        return f"p{s}"
    return f"p={s}"


def compute_group_stats(
    df: pd.DataFrame,
    group_col: str,
    value_col: str,
    group_order: Optional[Sequence[Any]] = None,
) -> Dict[str, Any]:
    """Compute exact per-group descriptive stats and assumption-gated omnibus + post-hoc tests."""
    sub = df[[group_col, value_col]].copy()
    sub[value_col] = pd.to_numeric(sub[value_col], errors="coerce")
    sub = sub.dropna(subset=[group_col, value_col])

    if group_order is None:
        groups_list = sorted(sub[group_col].unique().tolist(), key=lambda v: str(v))
    else:
        groups_list = list(group_order)

    group_arrays: Dict[str, np.ndarray] = {}
    group_summaries: Dict[str, Dict[str, Any]] = {}
    all_normal_flags: List[bool] = []

    for g in groups_list:
        g_key = str(g)
        arr = sub.loc[sub[group_col] == g, value_col].to_numpy(dtype=float)
        group_arrays[g_key] = arr
        n = int(arr.size)
        if n == 0:
            continue
        mean = float(np.mean(arr))
        sd = float(np.std(arr, ddof=1)) if n > 1 else 0.0
        se = sd / math.sqrt(n) if n > 1 else 0.0
        ci_half = _t_crit_95(n - 1) * se if n > 1 else 0.0
        q25, med, q75 = [float(x) for x in np.percentile(arr, [25, 50, 75])]
        shapiro_p: Optional[float] = None
        if scipy_stats is not None and 3 <= n <= 5000 and sd > 0:
            try:
                _, shapiro_p = scipy_stats.shapiro(arr)
                shapiro_p = float(shapiro_p)
                all_normal_flags.append(shapiro_p >= 0.05)
            except Exception:
                pass
        group_summaries[g_key] = {
            "n": n,
            "mean": round(mean, 8),
            "sd": round(sd, 8),
            "se": round(se, 8),
            "ci95_half": round(ci_half, 8),
            "ci95_low": round(mean - ci_half, 8),
            "ci95_high": round(mean + ci_half, 8),
            "median": round(med, 8),
            "q25": round(q25, 8),
            "q75": round(q75, 8),
            "iqr": round(q75 - q25, 8),
            "min": round(float(np.min(arr)), 8),
            "max": round(float(np.max(arr)), 8),
            "shapiro_p": round(shapiro_p, 8) if shapiro_p is not None else None,
        }

    valid_keys = [k for k in [str(g) for g in groups_list] if k in group_arrays and group_arrays[k].size > 0]
    arrays = [group_arrays[k] for k in valid_keys]
    min_n = min((a.size for a in arrays), default=0)

    levene_p: Optional[float] = None
    if scipy_stats is not None and len(arrays) >= 2 and all(a.size >= 2 for a in arrays):
        try:
            _, lp = scipy_stats.levene(*arrays, center="median")
            levene_p = float(lp)
        except Exception:
            levene_p = None

    use_parametric = bool(
        scipy_stats is not None
        and len(all_normal_flags) == len(arrays)
        and all(all_normal_flags)
        and min_n >= 15
    )
    equal_var = bool(levene_p is not None and levene_p >= 0.05)

    omnibus: Dict[str, Any] = {"test": None, "statistic": None, "p_value": None}
    pairwise: List[Dict[str, Any]] = []

    if scipy_stats is not None and len(arrays) >= 2 and all(a.size >= 2 for a in arrays):
        if len(arrays) == 2:
            if use_parametric and equal_var:
                st, pv = scipy_stats.ttest_ind(arrays[0], arrays[1], equal_var=True)
                omnibus = {"test": "Student two-sample t-test", "statistic": float(st), "p_value": float(pv)}
            elif use_parametric:
                st, pv = scipy_stats.ttest_ind(arrays[0], arrays[1], equal_var=False)
                omnibus = {"test": "Welch's two-sample t-test", "statistic": float(st), "p_value": float(pv)}
            else:
                st, pv = scipy_stats.mannwhitneyu(arrays[0], arrays[1], alternative="two-sided")
                omnibus = {"test": "Mann-Whitney U test", "statistic": float(st), "p_value": float(pv)}
            pairwise.append(
                {
                    "group_a": valid_keys[0],
                    "group_b": valid_keys[1],
                    "test": omnibus["test"],
                    "statistic": round(omnibus["statistic"], 6),
                    "p_raw": float(omnibus["p_value"]),
                    "p_adj": float(omnibus["p_value"]),
                    "correction": "none (single pair)",
                    "stars": p_to_stars(omnibus["p_value"]),
                }
            )
        else:
            if use_parametric and equal_var:
                st, pv = scipy_stats.f_oneway(*arrays)
                omnibus = {"test": "One-way ANOVA", "statistic": float(st), "p_value": float(pv)}
                pair_test_name = "Welch's t-test"
                corr_name = "Holm-Bonferroni"
            else:
                st, pv = scipy_stats.kruskal(*arrays)
                omnibus = {"test": "Kruskal-Wallis H test", "statistic": float(st), "p_value": float(pv)}
                pair_test_name = "Mann-Whitney U test"
                corr_name = "Benjamini-Hochberg FDR"

            raw_ps: List[float] = []
            tmp_pairs: List[Dict[str, Any]] = []
            for i in range(len(valid_keys)):
                for j in range(i + 1, len(valid_keys)):
                    a, b = arrays[i], arrays[j]
                    if pair_test_name == "Welch's t-test":
                        pst, ppv = scipy_stats.ttest_ind(a, b, equal_var=False)
                    else:
                        pst, ppv = scipy_stats.mannwhitneyu(a, b, alternative="two-sided")
                    raw_ps.append(float(ppv))
                    tmp_pairs.append(
                        {
                            "group_a": valid_keys[i],
                            "group_b": valid_keys[j],
                            "test": pair_test_name,
                            "statistic": round(float(pst), 6),
                            "p_raw": float(ppv),
                        }
                    )
            adj_ps = holm_adjust(raw_ps) if corr_name == "Holm-Bonferroni" else bh_fdr_adjust(raw_ps)
            for item, ap in zip(tmp_pairs, adj_ps):
                item["p_adj"] = float(ap)
                item["correction"] = corr_name
                item["stars"] = p_to_stars(ap)
                pairwise.append(item)

    return {
        "group_col": group_col,
        "value_col": value_col,
        "total_n": int(len(sub)),
        "groups_order": valid_keys,
        "group_summaries": group_summaries,
        "assumptions": {
            "all_groups_normal_shapiro": all(all_normal_flags) if all_normal_flags else None,
            "levene_p": round(levene_p, 8) if levene_p is not None else None,
            "equal_variance_at_0_05": equal_var if levene_p is not None else None,
            "min_group_n": int(min_n),
        },
        "omnibus": omnibus,
        "pairwise": pairwise,
    }


def compute_correlation_stats(x: np.ndarray, y: np.ndarray) -> Dict[str, Any]:
    mask = np.isfinite(x) & np.isfinite(y)
    xv, yv = x[mask].astype(float), y[mask].astype(float)
    n = int(xv.size)
    if n < 3 or np.std(xv) == 0 or np.std(yv) == 0:
        return {"n": n, "valid": False}

    slope, intercept = np.polyfit(xv, yv, 1)
    y_hat = slope * xv + intercept
    ss_res = float(np.sum((yv - y_hat) ** 2))
    ss_tot = float(np.sum((yv - np.mean(yv)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else 0.0

    if scipy_stats is not None:
        pr, pp = scipy_stats.pearsonr(xv, yv)
        sr, sp = scipy_stats.spearmanr(xv, yv)
    else:
        pr = float(np.corrcoef(xv, yv)[0, 1])
        pp = None
        rx = pd.Series(xv).rank().to_numpy()
        ry = pd.Series(yv).rank().to_numpy()
        sr = float(np.corrcoef(rx, ry)[0, 1])
        sp = None

    return {
        "n": n,
        "valid": True,
        "pearson_r": round(float(pr), 8),
        "pearson_p": float(pp) if pp is not None else None,
        "spearman_rho": round(float(sr), 8),
        "spearman_p": float(sp) if sp is not None else None,
        "ols_slope": round(float(slope), 8),
        "ols_intercept": round(float(intercept), 8),
        "r_squared": round(float(r2), 8),
        "residual_se": round(math.sqrt(ss_res / max(1, n - 2)), 8),
    }


def compute_pca_2d(df: pd.DataFrame, feature_cols: Sequence[str]) -> Dict[str, Any]:
    """Pure-NumPy standardized PCA via SVD (zero sklearn dependency)."""
    sub = df[list(feature_cols)].apply(pd.to_numeric, errors="coerce")
    valid_mask = sub.notna().all(axis=1)
    X_raw = sub.loc[valid_mask].to_numpy(dtype=float)
    means = np.mean(X_raw, axis=0)
    stds = np.std(X_raw, axis=0, ddof=1)
    stds[stds == 0] = 1.0
    Z = (X_raw - means) / stds
    U, S, Vt = np.linalg.svd(Z, full_matrices=False)
    var_explained = (S ** 2) / np.sum(S ** 2)
    scores = U[:, :2] * S[:2]
    loadings = Vt[:2, :].T  # shape (n_features, 2)
    return {
        "valid_index": sub.index[valid_mask].tolist(),
        "n_rows": int(X_raw.shape[0]),
        "n_features": int(X_raw.shape[1]),
        "scores": scores,
        "loadings": loadings,
        "explained_variance_ratio": [round(float(v), 6) for v in var_explained[: min(5, len(var_explained))]],
        "feature_means": {c: round(float(m), 6) for c, m in zip(feature_cols, means)},
        "feature_stds": {c: round(float(s), 6) for c, s in zip(feature_cols, stds)},
    }


# ---------------------------------------------------------------------------
# High-craft publication plot archetypes
# ---------------------------------------------------------------------------

def plot_distribution_compare(
    ax: plt.Axes,
    df: pd.DataFrame,
    group_col: str,
    value_col: str,
    y_unit: Optional[str] = None,
    x_label: Optional[str] = None,
    y_label: Optional[str] = None,
    title: Optional[str] = None,
    group_order: Optional[Sequence[Any]] = None,
    seed: int = 42,
    show_significance: bool = True,
    max_sig_brackets: int = 3,
    error_type: str = "ci95",
    yscale: str = "linear",
) -> Dict[str, Any]:
    """Box + jittered raw data points + mean±error diamond + assumption-gated stat brackets."""
    rng = np.random.default_rng(seed)
    stats_res = compute_group_stats(df, group_col, value_col, group_order=group_order)
    groups = stats_res["groups_order"]
    sub = df[[group_col, value_col]].copy()
    sub[value_col] = pd.to_numeric(sub[value_col], errors="coerce")
    sub = sub.dropna(subset=[group_col, value_col])

    positions = np.arange(len(groups))
    palette_used: List[str] = []
    markers_used: List[str] = []
    min_n = stats_res["assumptions"]["min_group_n"]
    err_kind = error_type if error_type in ("ci95", "se", "sd") else "ci95"
    err_label_short = {"ci95": "95% CI", "se": "± 1 SE", "sd": "± 1 SD"}[err_kind]

    box_data = [sub.loc[sub[group_col].astype(str) == g, value_col].to_numpy(dtype=float) for g in groups]

    # Draw subtle boxplot only if smallest group n >= 5
    if min_n >= 5:
        bp = ax.boxplot(
            box_data,
            positions=positions,
            widths=0.42,
            patch_artist=True,
            showfliers=False,
            zorder=2,
            medianprops={"color": "#111111", "linewidth": 1.4},
            whiskerprops={"color": "#444444", "linewidth": 0.9},
            capprops={"color": "#444444", "linewidth": 0.9},
            boxprops={"linewidth": 0.9, "edgecolor": "#444444"},
        )
        for idx, patch in enumerate(bp["boxes"]):
            col = DEFAULT_OKABE_ITO[idx % len(DEFAULT_OKABE_ITO)]
            patch.set_facecolor(col)
            patch.set_alpha(0.22)

    # Overlay jittered individual points + mean ± error diamond
    for idx, (g, arr) in enumerate(zip(groups, box_data)):
        col = DEFAULT_OKABE_ITO[idx % len(DEFAULT_OKABE_ITO)]
        mk = DEFAULT_MARKERS[idx % len(DEFAULT_MARKERS)]
        palette_used.append(col)
        markers_used.append(mk)

        jitter = rng.uniform(-0.14, 0.14, size=arr.size)
        ax.scatter(
            positions[idx] + jitter,
            arr,
            color=col,
            marker=mk,
            s=16 if arr.size <= 120 else 8,
            alpha=0.65 if arr.size <= 120 else 0.4,
            edgecolors="white",
            linewidths=0.35,
            zorder=3,
            label=f"{g} (n={arr.size})",
        )
        gs = stats_res["group_summaries"][g]
        err_val = gs["ci95_half"] if err_kind == "ci95" else (gs["se"] if err_kind == "se" else gs["sd"])
        ax.errorbar(
            positions[idx] + (0.27 if min_n >= 5 else 0.0),
            gs["mean"],
            yerr=err_val,
            fmt="D",
            color="#111111",
            markerfacecolor=col,
            markeredgecolor="#111111",
            markersize=4.5,
            elinewidth=1.2,
            capsize=3.0,
            zorder=5,
        )

    # Significance brackets (top significant pairs)
    y_vals_all = np.concatenate(box_data) if box_data else np.array([0.0, 1.0])
    y_min_d, y_max_d = float(np.min(y_vals_all)), float(np.max(y_vals_all))
    span = max(y_max_d - y_min_d, 1e-6)
    top_y = y_max_d + 0.06 * span

    if yscale == "log" and y_min_d > 0:
        ax.set_yscale("log")
        ax.set_ylim(y_min_d * 0.72, y_max_d * 1.45)
    elif show_significance and stats_res["pairwise"]:
        sig_pairs = [p for p in stats_res["pairwise"] if p["stars"] != "ns"]
        chosen_pairs = sig_pairs[:max_sig_brackets] if sig_pairs else stats_res["pairwise"][:1]
        step_h = 0.105 * span
        for k_idx, pair in enumerate(chosen_pairs):
            i = groups.index(pair["group_a"])
            j = groups.index(pair["group_b"])
            y_b = top_y + k_idx * step_h
            ax.plot([i, i, j, j], [y_b - 0.015 * span, y_b, y_b, y_b - 0.015 * span], color="#222222", lw=0.85, zorder=4)
            txt = f"{pair['stars']} ({_fmt_p_eq(pair['p_adj'])})"
            ax.text((i + j) / 2.0, y_b + 0.01 * span, txt, ha="center", va="bottom", fontsize=max(6.5, plt.rcParams["xtick.labelsize"] - 0.4), color="#111111")
        ax.set_ylim(y_min_d - 0.26 * span, top_y + len(chosen_pairs) * step_h + 0.09 * span)
    else:
        ax.set_ylim(y_min_d - 0.26 * span, y_max_d + 0.10 * span)

    tick_labels = [f"{g}\n(n={stats_res['group_summaries'][g]['n']})" for g in groups]
    ax.set_xticks(positions)
    ax.set_xticklabels(tick_labels)
    ax.set_xlabel(x_label or group_col)
    ax.set_ylabel(format_label_with_unit(y_label or value_col, y_unit))
    if title:
        ax.set_title(title, pad=8)

    omnibus = stats_res["omnibus"]
    if omnibus.get("test"):
        short_test = (
            omnibus["test"]
            .replace("Student two-sample t-test", "t-test")
            .replace("Welch's two-sample t-test", "Welch t-test")
            .replace("Mann-Whitney U test", "Mann-Whitney U")
            .replace("Kruskal-Wallis H test", "Kruskal-Wallis")
        )
        sub_note = f"{short_test}: {_fmt_p_eq(omnibus['p_value'])}\n♦ Mean ({err_label_short})"
        ax.text(
            0.02,
            0.02,
            sub_note,
            transform=ax.transAxes,
            fontsize=max(5.8, plt.rcParams["xtick.labelsize"] - 0.7),
            va="bottom",
            ha="left",
            bbox={"boxstyle": "round,pad=0.22", "facecolor": "white", "edgecolor": "#CCCCCC", "alpha": 0.92},
            in_layout=False,
        )

    return {
        "chart_type": "distribution_compare",
        "group_col": group_col,
        "x_col": group_col,
        "y_col": value_col,
        "x_label": ax.get_xlabel(),
        "y_label": ax.get_ylabel(),
        "x_unit": "categorical",
        "y_unit": y_unit or "unspecified",
        "x_scale": ax.get_xscale(),
        "y_scale": ax.get_yscale(),
        "x_lim": [round(float(v), 6) for v in ax.get_xlim()],
        "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
        "zero_baseline_required": False,
        "zero_baseline_ok": True,
        "error_bar_kind": err_kind,
        "error_bar_definition": (
            f"Boxes span IQR (Q1-Q3) with median bar and 1.5xIQR whiskers; diamonds show mean ({err_label_short}); overlaid points are raw observations."
            if min_n >= 5
            else f"Diamonds and bars show mean ({err_label_short}); overlaid points are all raw observations (box omitted due to small n < 5)."
        ),
        "sample_sizes": {g: stats_res["group_summaries"][g]["n"] for g in groups},
        "total_n": stats_res["total_n"],
        "palette_hexes": palette_used,
        "redundant_encodings": {"markers": markers_used, "direct_axis_labels": True},
        "plotted_statistics": {"group_summaries": stats_res["group_summaries"]},
        "statistical_tests": {"omnibus": omnibus, "pairwise": stats_res["pairwise"], "assumptions": stats_res["assumptions"]},
    }


def plot_scatter_regression(
    ax: plt.Axes,
    df: pd.DataFrame,
    x_col: str,
    y_col: str,
    x_unit: Optional[str] = None,
    y_unit: Optional[str] = None,
    group_col: Optional[str] = None,
    color_col: Optional[str] = None,
    color_label: Optional[str] = None,
    color_unit: Optional[str] = None,
    x_label: Optional[str] = None,
    y_label: Optional[str] = None,
    title: Optional[str] = None,
    fit_line: bool = True,
    fit_per_group: bool = False,
    xscale: str = "linear",
    yscale: str = "linear",
    sample_n: Optional[int] = None,
    seed: int = 42,
) -> Dict[str, Any]:
    """Scatter plot with optional Okabe-Ito grouping (plus shapes) or Cividis colorbar + OLS 95% CI ribbon."""
    cols_needed = [x_col, y_col]
    if group_col:
        cols_needed.append(group_col)
    if color_col:
        cols_needed.append(color_col)
    sub = df[cols_needed].copy()
    sub[x_col] = pd.to_numeric(sub[x_col], errors="coerce")
    sub[y_col] = pd.to_numeric(sub[y_col], errors="coerce")
    if color_col:
        sub[color_col] = pd.to_numeric(sub[color_col], errors="coerce")
    sub = sub.dropna(subset=[x_col, y_col] + ([group_col] if group_col else []) + ([color_col] if color_col else []))

    xv_full = sub[x_col].to_numpy(dtype=float)
    yv_full = sub[y_col].to_numpy(dtype=float)
    corr = compute_correlation_stats(xv_full, yv_full)

    sampling_rule: Optional[Dict[str, Any]] = None
    plot_sub = sub
    if sample_n is not None and int(sample_n) > 0 and len(sub) > int(sample_n):
        plot_sub = sub.sample(n=int(sample_n), random_state=int(seed)).copy()
        sampling_rule = {
            "method": "deterministic_random_subset",
            "seed": int(seed),
            "source_n": int(len(sub)),
            "plotted_n": int(len(plot_sub)),
        }
    xv = plot_sub[x_col].to_numpy(dtype=float)
    yv = plot_sub[y_col].to_numpy(dtype=float)

    palette_used: List[str] = []
    markers_used: List[str] = []
    sample_sizes: Dict[str, int] = {}
    within_group_corrs: Dict[str, Any] = {}
    simpsons_paradox_flag = False
    has_colorbar = False
    cb_label = None
    cb_range = None

    if group_col:
        groups = sorted(sub[group_col].unique().tolist(), key=lambda v: str(v))
        for idx, g in enumerate(groups):
            col = DEFAULT_OKABE_ITO[idx % len(DEFAULT_OKABE_ITO)]
            mk = DEFAULT_MARKERS[idx % len(DEFAULT_MARKERS)]
            palette_used.append(col)
            markers_used.append(mk)
            gsub = sub[sub[group_col] == g]
            pgsub = plot_sub[plot_sub[group_col] == g]
            sample_sizes[str(g)] = int(len(gsub))
            gx = gsub[x_col].to_numpy(dtype=float)
            gy = gsub[y_col].to_numpy(dtype=float)
            g_corr = compute_correlation_stats(gx, gy)
            within_group_corrs[str(g)] = g_corr
            ax.scatter(
                pgsub[x_col].to_numpy(dtype=float),
                pgsub[y_col].to_numpy(dtype=float),
                color=col,
                marker=mk,
                s=22 if len(plot_sub) <= 250 else 12,
                alpha=0.72 if len(plot_sub) <= 250 else 0.52,
                edgecolors="white",
                linewidths=0.35,
                zorder=3,
                label=f"{g} (n={len(gsub)})",
            )
            if fit_per_group and g_corr.get("valid"):
                xg = np.linspace(float(np.min(gx)), float(np.max(gx)), 80)
                yg = g_corr["ols_slope"] * xg + g_corr["ols_intercept"]
                ax.plot(xg, yg, color=col, lw=1.4, ls=DEFAULT_LINESTYLES[idx % len(DEFAULT_LINESTYLES)], zorder=4)

        # Check Simpson's paradox: pooled r sign opposite to majority of within-group r signs
        if corr.get("valid"):
            pooled_sign = 1 if corr["pearson_r"] > 0.1 else (-1 if corr["pearson_r"] < -0.1 else 0)
            g_signs = [
                (1 if gc["pearson_r"] > 0.1 else (-1 if gc["pearson_r"] < -0.1 else 0))
                for gc in within_group_corrs.values()
                if gc.get("valid")
            ]
            if pooled_sign != 0 and g_signs and all(s == -pooled_sign for s in g_signs):
                simpsons_paradox_flag = True

        ax.legend(title=group_col, loc="best", frameon=True)
    elif color_col:
        cv = plot_sub[color_col].to_numpy(dtype=float)
        sc = ax.scatter(
            xv,
            yv,
            c=cv,
            cmap="cividis",
            s=22 if len(plot_sub) <= 300 else 12,
            alpha=0.75 if len(plot_sub) <= 300 else 0.55,
            edgecolors="none",
            zorder=3,
        )
        cb = plt.colorbar(sc, ax=ax, pad=0.02, shrink=0.92)
        cb_label = format_label_with_unit(color_label or color_col, color_unit)
        cb.set_label(cb_label)
        has_colorbar = True
        cb_range = [round(float(np.min(cv)), 6), round(float(np.max(cv)), 6)]
        palette_used = ["#00204C", "#7C7B78", "#FFEA46"]
        markers_used = ["o"]
        sample_sizes["all"] = int(len(sub))
    else:
        col = DEFAULT_OKABE_ITO[0]
        palette_used = [col]
        markers_used = ["o"]
        sample_sizes["all"] = int(len(sub))
        ax.scatter(
            xv,
            yv,
            color=col,
            marker="o",
            s=22 if len(plot_sub) <= 300 else 12,
            alpha=0.65 if len(plot_sub) <= 300 else 0.45,
            edgecolors="white",
            linewidths=0.35,
            zorder=3,
        )

    error_def = (
        "Per-group OLS linear trendlines shown (distinct linestyles)."
        if (group_col and fit_per_group)
        else "None (individual observations only)"
    )
    if fit_line and not fit_per_group and corr.get("valid"):
        x_grid = np.linspace(float(np.min(xv_full)), float(np.max(xv_full)), 150)
        y_grid = corr["ols_slope"] * x_grid + corr["ols_intercept"]
        n = corr["n"]
        x_mean = float(np.mean(xv_full))
        sxx = float(np.sum((xv_full - x_mean) ** 2))
        se_fit = corr["residual_se"] * np.sqrt(1.0 / n + ((x_grid - x_mean) ** 2) / max(sxx, 1e-12))
        t_c = _t_crit_95(n - 2)
        ax.plot(x_grid, y_grid, color="#111111", lw=1.6, linestyle="-", zorder=4, label="Pooled OLS fit" if group_col else "OLS fit")
        ax.fill_between(
            x_grid,
            y_grid - t_c * se_fit,
            y_grid + t_c * se_fit,
            color="#444444",
            alpha=0.18,
            zorder=2,
            label="95% CI of mean fit",
        )
        error_def = "Shaded ribbon shows 95% confidence interval of the OLS mean regression line."
        stat_text = (
            f"N = {n}\n"
            f"Pearson r = {corr['pearson_r']:.3f} ({_fmt_p_eq(corr['pearson_p'])})\n"
            f"Spearman ρ = {corr['spearman_rho']:.3f} ({_fmt_p_eq(corr['spearman_p'])})\n"
            f"OLS R² = {corr['r_squared']:.3f}, slope = {corr['ols_slope']:.3g}"
        )
        if simpsons_paradox_flag:
            stat_text += "\nNote: within-group r has opposite sign"
        if yscale == "linear":
            y0_s, y1_s = ax.get_ylim()
            ax.set_ylim(y0_s, y1_s + 0.22 * (y1_s - y0_s))
        ax.text(
            0.03,
            0.97,
            stat_text,
            transform=ax.transAxes,
            va="top",
            ha="left",
            fontsize=max(6.2, plt.rcParams["xtick.labelsize"] - 0.5),
            bbox={"boxstyle": "round,pad=0.3", "facecolor": "white", "edgecolor": "#CCCCCC", "alpha": 0.92},
            zorder=6,
            in_layout=False,
        )
    elif group_col and fit_per_group and within_group_corrs:
        lines = [f"N = {len(sub)} (within-group OLS)"]
        for gk, gc in within_group_corrs.items():
            if gc.get("valid"):
                lines.append(f"{gk}: r={gc['pearson_r']:.2f} ({_fmt_p_eq(gc['pearson_p'])})")
        if yscale == "linear":
            y0_s, y1_s = ax.get_ylim()
            ax.set_ylim(y0_s, y1_s + 0.24 * (y1_s - y0_s))
        ax.text(
            0.03,
            0.97,
            "\n".join(lines),
            transform=ax.transAxes,
            va="top",
            ha="left",
            fontsize=max(6.0, plt.rcParams["xtick.labelsize"] - 0.6),
            bbox={"boxstyle": "round,pad=0.28", "facecolor": "white", "edgecolor": "#CCCCCC", "alpha": 0.92},
            zorder=6,
            in_layout=False,
        )

    if xscale == "log" and np.all(xv > 0):
        ax.set_xscale("log")
    if yscale == "log" and np.all(yv > 0):
        ax.set_yscale("log")

    ax.set_xlabel(format_label_with_unit(x_label or x_col, x_unit))
    ax.set_ylabel(format_label_with_unit(y_label or y_col, y_unit))
    if title:
        ax.set_title(title, pad=8)

    return {
        "chart_type": "scatter_regression",
        "x_col": x_col,
        "y_col": y_col,
        "group_col": group_col,
        "color_col": color_col,
        "x_label": ax.get_xlabel(),
        "y_label": ax.get_ylabel(),
        "x_unit": x_unit or "unspecified",
        "y_unit": y_unit or "unspecified",
        "x_scale": ax.get_xscale(),
        "y_scale": ax.get_yscale(),
        "x_lim": [round(float(v), 6) for v in ax.get_xlim()],
        "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
        "has_colorbar": has_colorbar,
        "colorbar_label": cb_label,
        "colorbar_range": cb_range,
        "zero_baseline_required": False,
        "zero_baseline_ok": True,
        "error_bar_kind": "ci95" if (fit_line and not fit_per_group and corr.get("valid")) else "none",
        "error_bar_definition": error_def,
        "sampling_rule": sampling_rule,
        "sample_sizes": sample_sizes,
        "total_n": int(len(sub)),
        "palette_hexes": palette_used,
        "redundant_encodings": {"markers": markers_used, "colorbar_monotonic_luminance": has_colorbar},
        "plotted_statistics": {
            "correlation": corr,
            "within_group_correlations": within_group_corrs,
            "simpsons_paradox_warning": simpsons_paradox_flag,
        },
        "statistical_tests": {"bivariate_association": corr, "within_group_associations": within_group_corrs},
    }


def plot_correlation_heatmap(
    ax: plt.Axes,
    df: pd.DataFrame,
    feature_cols: Sequence[str],
    method: str = "pearson",
    title: Optional[str] = None,
    short_labels: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Colorblind-safe diverging RdBu_r [-1, 1] annotated correlation matrix."""
    sub = df[list(feature_cols)].apply(pd.to_numeric, errors="coerce")
    corr_df = sub.corr(method=method)
    mat = corr_df.to_numpy(dtype=float)
    n_f = len(feature_cols)

    im = ax.imshow(mat, cmap="RdBu_r", vmin=-1.0, vmax=1.0, aspect="auto")
    for spine in ax.spines.values():
        spine.set_visible(True)
        spine.set_linewidth(0.7)
    ax.grid(False)

    labels = [short_labels.get(c, c) if short_labels else c for c in feature_cols]
    ax.set_xticks(np.arange(n_f))
    ax.set_yticks(np.arange(n_f))
    ax.set_xticklabels(labels, rotation=40, ha="right")
    ax.set_yticklabels(labels)

    if n_f <= 14:
        ann_fs = max(5.8, min(7.5, 82.0 / max(n_f, 1)))
        for i in range(n_f):
            for j in range(n_f):
                val = mat[i, j]
                if math.isnan(val):
                    continue
                txt_color = "white" if abs(val) >= 0.55 else "#111111"
                ax.text(j, i, f"{val:.2f}", ha="center", va="center", color=txt_color, fontsize=ann_fs)

    cb = plt.colorbar(im, ax=ax, pad=0.02, shrink=0.9)
    cb_lbl = f"{method.capitalize()} correlation ({'r' if method == 'pearson' else 'ρ'})"
    cb.set_label(cb_lbl)
    if title:
        ax.set_title(title, pad=8)

    corr_records = {
        f"{feature_cols[i]}__vs__{feature_cols[j]}": round(float(mat[i, j]), 6)
        for i in range(n_f)
        for j in range(i + 1, n_f)
        if not math.isnan(mat[i, j])
    }

    return {
        "chart_type": "correlation_heatmap",
        "features": list(feature_cols),
        "x_label": "Variables",
        "y_label": "Variables",
        "x_unit": "dimensionless",
        "y_unit": "dimensionless",
        "x_scale": "categorical",
        "y_scale": "categorical",
        "x_lim": [round(float(v), 6) for v in ax.get_xlim()],
        "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
        "has_colorbar": True,
        "colorbar_label": cb_lbl,
        "colorbar_range": [-1.0, 1.0],
        "zero_baseline_required": False,
        "zero_baseline_ok": True,
        "error_bar_definition": "None (correlation matrix; exact coefficients annotated in cells)",
        "sample_sizes": {"complete_rows": int(sub.dropna().shape[0]), "total_rows": int(len(sub))},
        "total_n": int(len(sub)),
        "palette_hexes": ["#2166AC", "#F7F7F7", "#B2182B"],
        "redundant_encodings": {"numeric_cell_annotations": n_f <= 14},
        "plotted_statistics": {"correlation_matrix_pairs": corr_records, "method": method},
        "statistical_tests": {"method": method, "n_features": n_f},
    }


def plot_timeseries_trend(
    ax: plt.Axes,
    df: pd.DataFrame,
    time_col: str,
    value_col: str,
    group_col: Optional[str] = None,
    x_unit: Optional[str] = None,
    y_unit: Optional[str] = None,
    error_type: str = "ci95",
    x_label: Optional[str] = None,
    y_label: Optional[str] = None,
    title: Optional[str] = None,
) -> Dict[str, Any]:
    """Ordered/temporal line chart with distinct Okabe-Ito color + linestyle + marker + explicit error ribbon."""
    cols = [time_col, value_col] + ([group_col] if group_col else [])
    sub = df[cols].copy()
    sub[value_col] = pd.to_numeric(sub[value_col], errors="coerce")
    is_num_time = pd.api.types.is_numeric_dtype(sub[time_col])
    if not is_num_time:
        parsed_dt = pd.to_datetime(sub[time_col], errors="coerce", format="mixed")
        if parsed_dt.notna().mean() >= 0.8:
            sub[time_col] = parsed_dt
        else:
            coerced_t = pd.to_numeric(sub[time_col], errors="coerce")
            if coerced_t.notna().mean() >= 0.8:
                sub[time_col] = coerced_t
    sub = sub.dropna(subset=[time_col, value_col] + ([group_col] if group_col else []))
    sub = sub.sort_values(time_col)

    series_keys = sorted(sub[group_col].unique().tolist(), key=lambda v: str(v)) if group_col else ["All"]
    palette_used: List[str] = []
    markers_used: List[str] = []
    linestyles_used: List[str] = []
    series_stats: Dict[str, Any] = {}
    sample_sizes: Dict[str, int] = {}

    err_label_map = {"ci95": "95% CI", "sd": "± 1 SD", "se": "± 1 SE", "none": "none"}
    err_desc = err_label_map.get(error_type, "95% CI")

    for idx, sk in enumerate(series_keys):
        col = DEFAULT_OKABE_ITO[idx % len(DEFAULT_OKABE_ITO)]
        mk = DEFAULT_MARKERS[idx % len(DEFAULT_MARKERS)]
        ls = DEFAULT_LINESTYLES[idx % len(DEFAULT_LINESTYLES)]
        palette_used.append(col)
        markers_used.append(mk)
        linestyles_used.append(str(ls))

        sdf = sub[sub[group_col] == sk] if group_col else sub
        sample_sizes[str(sk)] = int(len(sdf))
        grouped = sdf.groupby(time_col, sort=True)[value_col]
        xs = []
        means = []
        errs = []
        pts = []
        for tval, grp in grouped:
            arr = grp.to_numpy(dtype=float)
            m = float(np.mean(arr))
            sd = float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0
            se = sd / math.sqrt(arr.size) if arr.size > 1 else 0.0
            if error_type == "sd":
                e = sd
            elif error_type == "se":
                e = se
            elif error_type == "none":
                e = 0.0
            else:
                e = _t_crit_95(arr.size - 1) * se if arr.size > 1 else 0.0
            xs.append(tval)
            means.append(m)
            errs.append(e)
            pts.append({"x": str(tval), "n": int(arr.size), "mean": round(m, 6), "err": round(e, 6)})

        ax.plot(
            xs,
            means,
            color=col,
            marker=mk,
            linestyle=ls,
            linewidth=1.6,
            markersize=4.5,
            label=f"{sk} (n={len(sdf)})",
            zorder=4,
        )
        if error_type != "none" and any(e > 0 for e in errs):
            m_arr = np.array(means)
            e_arr = np.array(errs)
            ax.fill_between(xs, m_arr - e_arr, m_arr + e_arr, color=col, alpha=0.16, zorder=2)
        series_stats[str(sk)] = pts

    if len(series_keys) > 1 or error_type != "none":
        ax.legend(title=(f"{group_col} (band: {err_desc})" if group_col else f"Mean ({err_desc})"), loc="best")

    ax.set_xlabel(format_label_with_unit(x_label or time_col, x_unit))
    ax.set_ylabel(format_label_with_unit(y_label or value_col, y_unit))
    if title:
        ax.set_title(title, pad=8)
    if pd.api.types.is_datetime64_any_dtype(sub[time_col]):
        import matplotlib.dates as mdates

        locator = mdates.AutoDateLocator(minticks=3, maxticks=6)
        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))
        plt.setp(ax.get_xticklabels(), rotation=20, ha="right")

    return {
        "chart_type": "timeseries_trend",
        "group_col": group_col,
        "x_col": time_col,
        "y_col": value_col,
        "x_label": ax.get_xlabel(),
        "y_label": ax.get_ylabel(),
        "x_unit": x_unit or "time/ordered",
        "y_unit": y_unit or "unspecified",
        "x_scale": ax.get_xscale(),
        "y_scale": ax.get_yscale(),
        "x_lim": [round(float(v), 6) for v in ax.get_xlim()],
        "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
        "zero_baseline_required": False,
        "zero_baseline_ok": True,
        "error_bar_kind": error_type if error_type in ("ci95", "sd", "se", "none") else "ci95",
        "error_bar_definition": f"Lines indicate group means at each point; shaded bands represent {err_desc}." if error_type != "none" else "None (point values only)",
        "sample_sizes": sample_sizes,
        "total_n": int(len(sub)),
        "palette_hexes": palette_used,
        "redundant_encodings": {"markers": markers_used, "linestyles": linestyles_used},
        "plotted_statistics": {"series": series_stats},
        "statistical_tests": {},
    }


def plot_bar_summary(
    ax: plt.Axes,
    df: pd.DataFrame,
    cat_col: str,
    value_col: Optional[str] = None,
    y_unit: Optional[str] = None,
    agg: str = "mean",
    error_type: str = "ci95",
    horizontal: bool = True,
    top_k: int = 10,
    x_label: Optional[str] = None,
    y_label: Optional[str] = None,
    title: Optional[str] = None,
) -> Dict[str, Any]:
    """Sorted bar chart with STRICT zero-baseline enforcement, explicit error bars, and hatches."""
    if value_col is None or agg == "count":
        vc = df[cat_col].dropna().astype(str).value_counts()
        if len(vc) > top_k:
            top = vc.iloc[:top_k]
            other = pd.Series({"Other": int(vc.iloc[top_k:].sum())})
            vc = pd.concat([top, other])
        cats = vc.index.tolist()
        vals = vc.to_numpy(dtype=float)
        errs = np.zeros_like(vals)
        ns = [int(v) for v in vals]
        err_def = "None (exact category counts)"
        metric_name = "Count"
    else:
        sub = df[[cat_col, value_col]].copy()
        sub[value_col] = pd.to_numeric(sub[value_col], errors="coerce")
        sub = sub.dropna()
        rows_s = []
        for c_val, grp in sub.groupby(cat_col):
            arr = grp[value_col].to_numpy(dtype=float)
            m = float(np.mean(arr)) if agg == "mean" else (float(np.median(arr)) if agg == "median" else float(np.sum(arr)))
            sd = float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0
            se = sd / math.sqrt(arr.size) if arr.size > 1 else 0.0
            e = sd if error_type == "sd" else (se if error_type == "se" else (_t_crit_95(arr.size - 1) * se if arr.size > 1 else 0.0))
            if agg == "sum" or error_type == "none":
                e = 0.0
            rows_s.append((str(c_val), m, e, int(arr.size)))
        rows_s.sort(key=lambda r: r[1], reverse=True)
        rows_s = rows_s[:top_k]
        cats = [r[0] for r in rows_s]
        vals = np.array([r[1] for r in rows_s], dtype=float)
        errs = np.array([r[2] for r in rows_s], dtype=float)
        ns = [r[3] for r in rows_s]
        err_map = {"ci95": "95% CI", "sd": "± 1 SD", "se": "± 1 SE", "none": "none"}
        err_def = f"Bar lengths represent group {agg}; error bars represent {err_map.get(error_type, '95% CI')}." if np.any(errs > 0) else f"Bar lengths represent group {agg} (no error bars)."
        metric_name = format_label_with_unit(f"{agg.capitalize()} {value_col}", y_unit)

    pos = np.arange(len(cats))
    palette_used = [DEFAULT_OKABE_ITO[i % len(DEFAULT_OKABE_ITO)] for i in range(len(cats))]
    hatches_used = [DEFAULT_HATCHES[i % len(DEFAULT_HATCHES)] for i in range(len(cats))]

    if horizontal:
        bars = ax.barh(
            pos,
            vals,
            xerr=errs if np.any(errs > 0) else None,
            color=palette_used,
            edgecolor="#222222",
            linewidth=0.75,
            capsize=2.5 if np.any(errs > 0) else 0,
            error_kw={"elinewidth": 1.0, "ecolor": "#222222"},
            zorder=3,
        )
        for b, h in zip(bars, hatches_used):
            if h:
                b.set_hatch(h)
        ax.set_yticks(pos)
        ax.set_yticklabels([f"{c} (n={n})" for c, n in zip(cats, ns)])
        ax.invert_yaxis()
        # Enforce zero baseline
        x0, x1 = ax.get_xlim()
        ax.set_xlim(min(0.0, x0), max(0.0, x1) * 1.12 if x1 > 0 else 0.0)
        ax.set_xlabel(x_label or metric_name)
        ax.set_ylabel(y_label or cat_col)
        zero_ok = bool(ax.get_xlim()[0] <= 0.0 <= ax.get_xlim()[1])
    else:
        bars = ax.bar(
            pos,
            vals,
            yerr=errs if np.any(errs > 0) else None,
            color=palette_used,
            edgecolor="#222222",
            linewidth=0.75,
            capsize=2.5 if np.any(errs > 0) else 0,
            error_kw={"elinewidth": 1.0, "ecolor": "#222222"},
            zorder=3,
        )
        for b, h in zip(bars, hatches_used):
            if h:
                b.set_hatch(h)
        ax.set_xticks(pos)
        ax.set_xticklabels([f"{c}\n(n={n})" for c, n in zip(cats, ns)])
        y0, y1 = ax.get_ylim()
        ax.set_ylim(min(0.0, y0), max(0.0, y1) * 1.12 if y1 > 0 else 0.0)
        ax.set_xlabel(x_label or cat_col)
        ax.set_ylabel(y_label or metric_name)
        zero_ok = bool(ax.get_ylim()[0] <= 0.0 <= ax.get_ylim()[1])

    if title:
        ax.set_title(title, pad=8)
    if np.any(errs > 0):
        err_short = {"ci95": "Error bars: 95% CI", "sd": "Error bars: ± 1 SD", "se": "Error bars: ± 1 SE"}.get(error_type, "Error bars: 95% CI")
        ax.text(
            0.98,
            0.97,
            err_short,
            transform=ax.transAxes,
            ha="right",
            va="top",
            fontsize=max(6.2, plt.rcParams["xtick.labelsize"] - 0.5),
            bbox={"boxstyle": "round,pad=0.25", "facecolor": "white", "edgecolor": "#CCCCCC", "alpha": 0.92},
            in_layout=False,
        )

    bar_stats = {
        c: {"value": round(float(v), 8), "error": round(float(e), 8), "n": int(n)}
        for c, v, e, n in zip(cats, vals, errs, ns)
    }

    return {
        "chart_type": "bar_summary",
        "cat_col": cat_col,
        "value_col": value_col,
        "x_label": ax.get_xlabel(),
        "y_label": ax.get_ylabel(),
        "x_unit": (y_unit or "count") if horizontal else "categorical",
        "y_unit": "categorical" if horizontal else (y_unit or "count"),
        "x_scale": ax.get_xscale(),
        "y_scale": ax.get_yscale(),
        "x_lim": [round(float(v), 6) for v in ax.get_xlim()],
        "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
        "zero_baseline_required": True,
        "zero_baseline_ok": zero_ok,
        "error_bar_kind": (error_type if error_type in ("ci95", "sd", "se") else "ci95") if np.any(errs > 0) else "none",
        "error_bar_definition": err_def,
        "sample_sizes": {c: int(n) for c, n in zip(cats, ns)},
        "total_n": int(sum(ns)),
        "palette_hexes": palette_used,
        "redundant_encodings": {"hatches": hatches_used, "direct_axis_labels": True},
        "plotted_statistics": {"bars": bar_stats, "agg": agg},
        "statistical_tests": {},
    }


def plot_multivariate_profile(
    ax: plt.Axes,
    df: pd.DataFrame,
    feature_cols: Sequence[str],
    group_col: Optional[str] = None,
    mode: str = "zscore_profile",
    title: Optional[str] = None,
    short_labels: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Multivariate standardized profile (z-score mean ± 95% CI) or pure-NumPy PCA biplot."""
    cols = list(feature_cols) + ([group_col] if group_col else [])
    sub = df[cols].copy()
    for c in feature_cols:
        sub[c] = pd.to_numeric(sub[c], errors="coerce")
    sub = sub.dropna(subset=list(feature_cols) + ([group_col] if group_col else []))

    palette_used: List[str] = []
    markers_used: List[str] = []
    linestyles_used: List[str] = []
    sample_sizes: Dict[str, int] = {}

    if mode == "pca_biplot":
        pca = compute_pca_2d(sub, feature_cols)
        scores = pca["scores"]
        loadings = pca["loadings"]
        ev = pca["explained_variance_ratio"]
        sub_valid = sub.loc[pca["valid_index"]]

        if group_col:
            groups = sorted(sub_valid[group_col].unique().tolist(), key=lambda v: str(v))
            for idx, g in enumerate(groups):
                col = DEFAULT_OKABE_ITO[idx % len(DEFAULT_OKABE_ITO)]
                mk = DEFAULT_MARKERS[idx % len(DEFAULT_MARKERS)]
                palette_used.append(col)
                markers_used.append(mk)
                mask = (sub_valid[group_col] == g).to_numpy()
                sample_sizes[str(g)] = int(np.sum(mask))
                ax.scatter(
                    scores[mask, 0],
                    scores[mask, 1],
                    color=col,
                    marker=mk,
                    s=24,
                    alpha=0.75,
                    edgecolors="white",
                    linewidths=0.35,
                    zorder=3,
                    label=f"{g} (n={int(np.sum(mask))})",
                )
            ax.legend(title=group_col, loc="best")
        else:
            palette_used = [DEFAULT_OKABE_ITO[0]]
            markers_used = ["o"]
            sample_sizes["all"] = pca["n_rows"]
            ax.scatter(scores[:, 0], scores[:, 1], color=DEFAULT_OKABE_ITO[0], s=20, alpha=0.7, zorder=3)

        # Overlay top 5 feature loading arrows scaled cleanly into score space
        load_norms = np.linalg.norm(loadings, axis=1)
        top_idx = np.argsort(load_norms)[::-1][: min(5, len(feature_cols))]
        scale_factor = 0.72 * min(float(np.max(np.abs(scores[:, 0]))), float(np.max(np.abs(scores[:, 1]))))
        max_norm = max(float(np.max(load_norms)), 1e-6)
        for fi in top_idx:
            dx = loadings[fi, 0] / max_norm * scale_factor
            dy = loadings[fi, 1] / max_norm * scale_factor
            ax.annotate(
                "",
                xy=(dx, dy),
                xytext=(0, 0),
                arrowprops={"arrowstyle": "->", "color": "#333333", "lw": 0.9, "alpha": 0.75},
                zorder=5,
            )
            lbl = short_labels.get(feature_cols[fi], feature_cols[fi]) if short_labels else feature_cols[fi]
            ax.text(
                dx * 1.12,
                dy * 1.12,
                lbl,
                fontsize=max(6.2, plt.rcParams["xtick.labelsize"] - 0.5),
                color="#111111",
                fontweight="bold",
                ha="center",
                va="center",
                bbox={"boxstyle": "round,pad=0.14", "facecolor": "white", "edgecolor": "none", "alpha": 0.78},
                zorder=6,
            )

        ax.axhline(0, color="#999999", lw=0.6, ls=":")
        ax.axvline(0, color="#999999", lw=0.6, ls=":")
        ax.set_xlabel(f"PC1 ({ev[0]*100:.1f}% variance, standardized)")
        ax.set_ylabel(f"PC2 ({ev[1]*100:.1f}% variance, standardized)")
        if title:
            ax.set_title(title, pad=8)

        return {
            "chart_type": "multivariate_pca_biplot",
            "group_col": group_col,
            "features": list(feature_cols),
            "x_label": ax.get_xlabel(),
            "y_label": ax.get_ylabel(),
            "x_unit": "standardized PC1 score (SD units)",
            "y_unit": "standardized PC2 score (SD units)",
            "x_scale": "linear",
            "y_scale": "linear",
            "x_lim": [round(float(v), 6) for v in ax.get_xlim()],
            "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
            "zero_baseline_required": False,
            "zero_baseline_ok": True,
            "error_bar_kind": "none",
            "error_bar_definition": "None (individual standardized PCA scores with top feature loading vectors)",
            "sample_sizes": sample_sizes,
            "total_n": pca["n_rows"],
            "palette_hexes": palette_used,
            "redundant_encodings": {"markers": markers_used},
            "plotted_statistics": {
                "explained_variance_ratio": ev,
                "feature_raw_means": pca["feature_means"],
                "feature_raw_stds": pca["feature_stds"],
            },
            "statistical_tests": {"pca_pc1_pc2_cum_var": round(ev[0] + ev[1], 6)},
        }

    # Default: zscore_profile (standardized group mean ± 95% CI across features)
    X_raw = sub[list(feature_cols)].to_numpy(dtype=float)
    g_means = np.mean(X_raw, axis=0)
    g_stds = np.std(X_raw, axis=0, ddof=1)
    g_stds[g_stds == 0] = 1.0
    Z_df = pd.DataFrame((X_raw - g_means) / g_stds, columns=list(feature_cols), index=sub.index)
    if group_col:
        Z_df[group_col] = sub[group_col].values

    groups = sorted(sub[group_col].unique().tolist(), key=lambda v: str(v)) if group_col else ["All"]
    x_pos = np.arange(len(feature_cols))
    profile_stats: Dict[str, Dict[str, Any]] = {}

    for idx, g in enumerate(groups):
        col = DEFAULT_OKABE_ITO[idx % len(DEFAULT_OKABE_ITO)]
        mk = DEFAULT_MARKERS[idx % len(DEFAULT_MARKERS)]
        ls = DEFAULT_LINESTYLES[idx % len(DEFAULT_LINESTYLES)]
        palette_used.append(col)
        markers_used.append(mk)
        linestyles_used.append(str(ls))

        gdf = Z_df[Z_df[group_col] == g] if group_col else Z_df
        sample_sizes[str(g)] = int(len(gdf))
        z_means = []
        z_cis = []
        g_rec: Dict[str, Any] = {}
        for fc in feature_cols:
            arr = gdf[fc].to_numpy(dtype=float)
            m = float(np.mean(arr))
            sd = float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0
            ci = _t_crit_95(arr.size - 1) * (sd / math.sqrt(arr.size)) if arr.size > 1 else 0.0
            z_means.append(m)
            z_cis.append(ci)
            g_rec[fc] = {"z_mean": round(m, 6), "z_ci95_half": round(ci, 6), "n": int(arr.size)}
        profile_stats[str(g)] = g_rec

        offset = (idx - (len(groups) - 1) / 2.0) * 0.08
        ax.errorbar(
            x_pos + offset,
            z_means,
            yerr=z_cis,
            color=col,
            marker=mk,
            linestyle=ls,
            linewidth=1.5,
            markersize=4.5,
            capsize=2.5,
            elinewidth=1.0,
            label=f"{g} (n={len(gdf)})",
            zorder=4,
        )

    ax.axhline(0.0, color="#666666", lw=0.8, ls=":", zorder=1)
    y0, y1 = ax.get_ylim()
    ax.set_ylim(y0 - 0.05 * (y1 - y0), y1 + 0.36 * (y1 - y0))
    labels = [short_labels.get(c, c) if short_labels else c for c in feature_cols]
    ax.set_xticks(x_pos)
    ax.set_xticklabels(labels, rotation=32, ha="right")
    ax.set_xlabel("Standardized Variables")
    ax.set_ylabel("Standardized Value (z-score, SD units)")
    ax.legend(
        title=(f"{group_col} (Mean ± 95% CI)" if group_col else "Mean ± 95% CI"),
        loc="upper center",
        ncol=min(len(groups), 2),
        columnspacing=0.9,
        handlelength=1.8,
        fontsize=max(5.8, plt.rcParams["legend.fontsize"] - 0.7),
    )
    if title:
        ax.set_title(title, pad=8)

    raw_ranges = {
        c: {"raw_mean": round(float(m), 6), "raw_sd": round(float(s), 6)}
        for c, m, s in zip(feature_cols, g_means, g_stds)
    }

    return {
        "chart_type": "multivariate_zscore_profile",
        "group_col": group_col,
        "features": list(feature_cols),
        "x_label": ax.get_xlabel(),
        "y_label": ax.get_ylabel(),
        "x_unit": "variables",
        "y_unit": "z-score (SD units)",
        "x_scale": "categorical",
        "y_scale": "linear",
        "x_lim": [round(float(v), 6) for v in ax.get_xlim()],
        "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
        "zero_baseline_required": False,
        "zero_baseline_ok": True,
        "error_bar_kind": "ci95",
        "error_bar_definition": "Markers show group mean z-scores (standardized across full sample: (x-mean)/SD); error bars represent 95% CI.",
        "sample_sizes": sample_sizes,
        "total_n": int(len(sub)),
        "palette_hexes": palette_used,
        "redundant_encodings": {"markers": markers_used, "linestyles": linestyles_used},
        "plotted_statistics": {"zscore_group_profiles": profile_stats, "raw_feature_scaling": raw_ranges},
        "statistical_tests": {},
    }


# ---------------------------------------------------------------------------
# Caption synthesis & dual vector/raster publication export
# ---------------------------------------------------------------------------

def synthesize_caption(spec: Dict[str, Any]) -> Dict[str, str]:
    """Generate standalone EN and ZH captions grounded strictly in verified figure_spec metadata."""
    fig_id = spec.get("figure_id", "Figure 1")
    title = spec.get("title", "Scientific Visualization")
    prov = spec.get("data_provenance", {})
    src_desc = prov.get("source_label") or prov.get("input_path") or "input dataset"
    raw_n = prov.get("raw_rows")
    hygiene_note = prov.get("hygiene_note") or "No silent exclusions applied."
    panels = spec.get("panels", [])

    en_parts = [f"**{fig_id}. {title}.** Source: {src_desc}" + (f" (raw N = {raw_n})." if raw_n else ".")]
    zh_parts = [f"**{fig_id}：{title}。** 数据来源：{src_desc}" + (f"（原始总样本量 N = {raw_n}）。" if raw_n else "。")]

    for p in panels:
        pid = p.get("panel_id", "A")
        ctype = p.get("chart_type", "plot")
        xl = p.get("x_label", "")
        yl = p.get("y_label", "")
        tn = p.get("total_n")
        ss = p.get("sample_sizes", {})
        ss_str = ", ".join(f"{k}: n={v}" for k, v in ss.items()) if ss else f"N={tn}"
        edef = p.get("error_bar_definition", "None")

        st_en = ""
        st_zh = ""
        tests = p.get("statistical_tests", {})
        if tests.get("omnibus", {}).get("test"):
            ob = tests["omnibus"]
            st_en = f" Statistical analysis: {ob['test']} (stat={ob['statistic']:.3g}, p={fmt_p(ob['p_value'])})."
            st_zh = f" 统计检验：{ob['test']}（统计量={ob['statistic']:.3g}，p={fmt_p(ob['p_value'])}）。"
            if tests.get("pairwise"):
                corr = tests["pairwise"][0].get("correction", "adjusted")
                st_en += f" Pairwise comparisons used {tests['pairwise'][0]['test']} with {corr} adjustment (*** p<0.001, ** p<0.01, * p<0.05, ns p>=0.05)."
                st_zh += f" 两两比较采用 {tests['pairwise'][0]['test']} 并行 {corr} 校正（*** p<0.001，** p<0.01，* p<0.05，ns 表示无显著差异）。"
        elif tests.get("bivariate_association", {}).get("valid"):
            ba = tests["bivariate_association"]
            st_en = (
                f" Association (N={ba['n']}): Pearson r={ba['pearson_r']:.3f} (p={fmt_p(ba['pearson_p'])}), "
                f"Spearman rho={ba['spearman_rho']:.3f} (p={fmt_p(ba['spearman_p'])}), OLS R^2={ba['r_squared']:.3f}."
            )
            st_zh = (
                f" 相关性与回归（N={ba['n']}）：Pearson r={ba['pearson_r']:.3f}（p={fmt_p(ba['pearson_p'])}），"
                f"Spearman ρ={ba['spearman_rho']:.3f}（p={fmt_p(ba['spearman_p'])}），OLS R²={ba['r_squared']:.3f}。"
            )

        en_parts.append(
            f"({pid}) {ctype} showing {yl} vs {xl} ({ss_str}). {edef} "
            f"Colorblind-safe palette (Okabe-Ito/Cividis/RdBu_r) paired with redundant visual encodings.{st_en}"
        )
        zh_parts.append(
            f"（{pid}）{ctype}，展示 {yl} 与 {xl} 的关系（样本量：{ss_str}）。误差线/统计量定义：{edef}"
            f" 采用色盲友好配色（Okabe-Ito/Cividis/RdBu_r）并配合冗余视觉编码以保证灰度打印可辨。{st_zh}"
        )

    en_parts.append(f"Data hygiene & reproducibility: {hygiene_note}")
    zh_parts.append(f"数据口径与复现说明：{hygiene_note}")
    return {"en": " ".join(en_parts), "zh": " ".join(zh_parts)}


def _write_reproducible_script(
    repro_path: Path,
    job_cfg: Dict[str, Any],
    script_dir: Path,
) -> Dict[str, Any]:
    """Emit a clean standalone Python reproduction script that regenerates the figure deterministically."""
    cfg_json = json.dumps(job_cfg, ensure_ascii=False, indent=2)
    code = f'''#!/usr/bin/env python3
"""Auto-generated deterministic reproduction script for {job_cfg.get("figure_id", "Figure")}.

Re-runs the exact declarative plot specification using pub_plot_kit.py and audits the outputs.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SKILL_SCRIPTS = Path({str(script_dir)!r})
if str(SKILL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SKILL_SCRIPTS))

from pub_plot_kit import run_plot_job
from verify_and_audit import audit_figure_spec

JOB_CONFIG = json.loads(r"""{cfg_json}""")


def main() -> int:
    parser = argparse.ArgumentParser(description="Reproduce publication figure deterministically.")
    parser.add_argument("--out-stem", default=None, help="Optional override output stem path.")
    parser.add_argument("--source", default=None, help="Optional override source file path.")
    args = parser.parse_args()

    cfg = json.loads(json.dumps(JOB_CONFIG))
    if args.out_stem:
        cfg["out_stem"] = str(args.out_stem)
    if args.source:
        cfg["source"]["path"] = str(args.source)

    saved = run_plot_job(cfg)
    audit = audit_figure_spec(Path(saved["spec_json_path"]))
    print(json.dumps({{"figure_id": saved["figure_id"], "audit_status": audit["status"], "failures": audit["failures"]}}, ensure_ascii=False, indent=2))
    return 0 if audit["status"] != "FAIL" else 2


if __name__ == "__main__":
    sys.exit(main())
'''
    repro_path.write_text(code, encoding="utf-8")
    return {
        "path": str(repro_path),
        "filename": repro_path.name,
        "size_bytes": repro_path.stat().st_size,
        "sha256": sha256_file(repro_path),
    }


def save_publication_figure(
    fig: plt.Figure,
    out_stem: Path,
    spec_data: Dict[str, Any],
    dpi: int = 300,
    formats: Sequence[str] = ("png", "svg", "pdf"),
    panel_axes_map: Optional[Sequence[Tuple[str, plt.Axes]]] = None,
    plot_df: Optional[pd.DataFrame] = None,
    job_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Export figure in raster + vector formats, extract live Matplotlib artist geometry & glyph checks,
    save exact plotting data CSV & reproduction script, embed PNG tEXt hashes, and write spec JSON."""
    out_stem.parent.mkdir(parents=True, exist_ok=True)
    spec_full = dict(spec_data)
    spec_full["panels"] = [dict(p) for p in spec_data.get("panels", [])]

    # Import Stage 4 live artist extractor & content-hash helper lazily to avoid circular imports
    if str(Path(__file__).resolve().parent) not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    from verify_and_audit import compute_spec_content_hash, extract_figure_rendered_objects

    # 1. Extract real Matplotlib rendered objects & glyph audit BEFORE saving/closing
    eff_axes_map: List[Tuple[str, plt.Axes]] = []
    if panel_axes_map:
        eff_axes_map = [(str(pid), ax) for pid, ax in panel_axes_map]
    else:
        vis_axes = [ax for ax in fig.axes if ax.get_visible() and not getattr(ax, "_colorbar", None)]
        for idx, p in enumerate(spec_full["panels"]):
            if idx < len(vis_axes):
                eff_axes_map.append((str(p.get("panel_id", chr(ord("A") + idx))), vis_axes[idx]))
    if eff_axes_map:
        rendered_bundle = extract_figure_rendered_objects(fig, eff_axes_map)
        spec_full["glyph_audit"] = rendered_bundle["glyph_audit"]
        for p in spec_full["panels"]:
            pid = str(p.get("panel_id", "A"))
            if pid in rendered_bundle["panels"]:
                p["rendered_objects"] = rendered_bundle["panels"][pid]

    # 2. Save exact plotting data CSV when available
    plot_data_sha256: Optional[str] = None
    if plot_df is not None:
        pd_csv_path = out_stem.with_suffix(".plot_data.csv")
        plot_df.to_csv(pd_csv_path, index=False, encoding="utf-8")
        plot_data_sha256 = sha256_file(pd_csv_path)
        spec_full["plot_data_export"] = {
            "path": str(pd_csv_path),
            "filename": pd_csv_path.name,
            "rows": int(len(plot_df)),
            "columns": list(plot_df.columns),
            "sha256": plot_data_sha256,
        }

    # 3. Compute canonical figure content SHA-256 BEFORE raster export so PNG tEXt carries provenance
    content_sha256 = compute_spec_content_hash(spec_full)
    spec_full["figure_content_sha256"] = content_sha256

    exported: Dict[str, Dict[str, Any]] = {}
    for fmt in formats:
        ext = fmt.lower().lstrip(".")
        fpath = out_stem.with_suffix(f".{ext}")
        save_kwargs: Dict[str, Any] = {
            "bbox_inches": "tight",
            "pad_inches": 0.06,
            "facecolor": "white",
        }
        if ext in ("png", "tif", "tiff", "jpg"):
            save_kwargs["dpi"] = max(300, int(dpi))
        if ext == "png":
            png_meta = {
                "figure_id": str(spec_full.get("figure_id", out_stem.name)),
                "figure_content_sha256": content_sha256,
            }
            if plot_data_sha256:
                png_meta["plot_data_sha256"] = plot_data_sha256
            save_kwargs["metadata"] = png_meta
        fig.savefig(fpath, **save_kwargs)
        exported[ext] = {
            "path": str(fpath),
            "filename": fpath.name,
            "size_bytes": fpath.stat().st_size,
            "sha256": sha256_file(fpath),
        }

    spec_full["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    spec_full["target_dpi"] = max(300, int(dpi))
    spec_full["exported_files"] = exported
    spec_full["runtime"] = {
        "python": platform.python_version(),
        "matplotlib": matplotlib.__version__,
        "numpy": np.__version__,
        "pandas": pd.__version__,
    }
    if job_cfg is not None:
        repro_info = _write_reproducible_script(
            out_stem.with_suffix(".reproduce.py"),
            job_cfg=job_cfg,
            script_dir=Path(__file__).resolve().parent,
        )
        spec_full["reproduce_script"] = repro_info

    if "caption" not in spec_full or not spec_full["caption"]:
        spec_full["caption"] = synthesize_caption(spec_full)

    spec_path = out_stem.with_suffix(".spec.json")
    spec_path.write_text(json.dumps(spec_full, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    cap_path = out_stem.with_suffix(".caption.md")
    cap_md = (
        f"# {spec_full.get('figure_id', out_stem.name)} Standalone Caption\n\n"
        f"## English\n\n{spec_full['caption'].get('en', '')}\n\n"
        f"## 中文\n\n{spec_full['caption'].get('zh', '')}\n"
    )
    cap_path.write_text(cap_md, encoding="utf-8")

    spec_full["spec_json_path"] = str(spec_path)
    spec_full["caption_md_path"] = str(cap_path)
    return spec_full


# ---------------------------------------------------------------------------
# Declarative JSON Job Runner (CLI)
# ---------------------------------------------------------------------------

def load_source_dataframe(src_cfg: Dict[str, Any]) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    path = Path(src_cfg["path"])
    ext = path.suffix.lower()
    fhash = sha256_file(path)
    if ext in (".db", ".sqlite", ".sqlite3"):
        uri = f"file:{path.resolve().as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        try:
            if src_cfg.get("sql"):
                raw_df = pd.read_sql_query(src_cfg["sql"], conn)
            else:
                tbl = src_cfg["table"]
                quoted = '"' + tbl.replace('"', '""') + '"'
                raw_df = pd.read_sql_query(f"SELECT * FROM {quoted}", conn)
        finally:
            conn.close()
    elif ext == ".tsv":
        raw_df = pd.read_csv(path, sep="\t")
    elif ext == ".json":
        raw_df = pd.read_json(path)
    else:
        raw_df = pd.read_csv(path)

    filter_query = src_cfg.get("filter_query")
    if filter_query:
        df = raw_df.query(str(filter_query)).copy()
        default_hygiene = (
            f"Explicit filter applied ({filter_query}): {len(raw_df)} raw rows -> {len(df)} effective rows "
            f"({len(raw_df) - len(df)} excluded and disclosed)."
        )
    else:
        df = raw_df
        default_hygiene = "Full raw table loaded read-only; no rows silently dropped."

    prov = {
        "input_path": str(path),
        "sha256": fhash,
        "source_label": src_cfg.get("source_label", path.name),
        "table": src_cfg.get("table"),
        "sql": src_cfg.get("sql"),
        "filter_query": filter_query,
        "raw_rows": int(len(raw_df)),
        "effective_rows": int(len(df)),
        "hygiene_note": src_cfg.get("hygiene_note", default_hygiene),
    }
    return df, prov


def run_plot_job(job_cfg: Dict[str, Any]) -> Dict[str, Any]:
    df, prov = load_source_dataframe(job_cfg["source"])
    preset = job_cfg.get("journal_preset", "nature_double")
    panels_cfg = job_cfg["panels"]
    nrows = int(job_cfg.get("nrows", 1))
    ncols = int(job_cfg.get("ncols", len(panels_cfg)))
    height_mm = job_cfg.get("height_mm")
    title = job_cfg.get("title", "Scientific Visualization")
    prefer_cjk = bool(job_cfg.get("prefer_cjk", has_cjk_chars(json.dumps(job_cfg, ensure_ascii=False))))

    fig, axes_raw, style_info = make_figure_for_preset(
        preset_name=preset,
        nrows=nrows,
        ncols=ncols,
        height_mm=height_mm,
        prefer_cjk=prefer_cjk,
    )
    if isinstance(axes_raw, np.ndarray):
        axes_list = axes_raw.ravel().tolist()
    else:
        axes_list = [axes_raw]

    panel_specs: List[Dict[str, Any]] = []
    panel_axes_map: List[Tuple[str, plt.Axes]] = []
    for idx, pcfg in enumerate(panels_cfg):
        ax = axes_list[idx]
        pid = pcfg.get("panel_id", chr(ord("A") + idx))
        kind = pcfg["archetype"]
        panel_df = df
        pfilter = pcfg.get("panel_filter")
        if isinstance(pfilter, dict) and pfilter.get("col") in panel_df.columns:
            panel_df = panel_df[panel_df[pfilter["col"]].astype(str) == str(pfilter["value"])].copy()
        if pcfg.get("filter_query"):
            panel_df = panel_df.query(str(pcfg["filter_query"])).copy()

        if kind == "distribution_compare":
            p_meta = plot_distribution_compare(
                ax, panel_df,
                group_col=pcfg["group_col"],
                value_col=pcfg["value_col"],
                y_unit=pcfg.get("y_unit"),
                x_label=pcfg.get("x_label"),
                y_label=pcfg.get("y_label"),
                title=pcfg.get("title"),
                group_order=pcfg.get("group_order"),
                seed=int(pcfg.get("seed", 42)),
                show_significance=bool(pcfg.get("show_significance", True)),
                error_type=pcfg.get("error_type", "ci95"),
                yscale=pcfg.get("yscale", "linear"),
            )
        elif kind == "scatter_regression":
            p_meta = plot_scatter_regression(
                ax, panel_df,
                x_col=pcfg["x_col"],
                y_col=pcfg["y_col"],
                x_unit=pcfg.get("x_unit"),
                y_unit=pcfg.get("y_unit"),
                group_col=pcfg.get("group_col"),
                color_col=pcfg.get("color_col"),
                color_label=pcfg.get("color_label"),
                color_unit=pcfg.get("color_unit"),
                x_label=pcfg.get("x_label"),
                y_label=pcfg.get("y_label"),
                title=pcfg.get("title"),
                fit_line=bool(pcfg.get("fit_line", True)),
                fit_per_group=bool(pcfg.get("fit_per_group", False)),
                xscale=pcfg.get("xscale", "linear"),
                yscale=pcfg.get("yscale", "linear"),
                sample_n=pcfg.get("sample_n"),
                seed=int(pcfg.get("seed", 42)),
            )
        elif kind == "correlation_heatmap":
            p_meta = plot_correlation_heatmap(
                ax, panel_df,
                feature_cols=pcfg["feature_cols"],
                method=pcfg.get("method", "pearson"),
                title=pcfg.get("title"),
                short_labels=pcfg.get("short_labels"),
            )
        elif kind == "timeseries_trend":
            p_meta = plot_timeseries_trend(
                ax, panel_df,
                time_col=pcfg["time_col"],
                value_col=pcfg["value_col"],
                group_col=pcfg.get("group_col"),
                x_unit=pcfg.get("x_unit"),
                y_unit=pcfg.get("y_unit"),
                error_type=pcfg.get("error_type", "ci95"),
                x_label=pcfg.get("x_label"),
                y_label=pcfg.get("y_label"),
                title=pcfg.get("title"),
            )
        elif kind == "bar_summary":
            p_meta = plot_bar_summary(
                ax, panel_df,
                cat_col=pcfg["cat_col"],
                value_col=pcfg.get("value_col"),
                y_unit=pcfg.get("y_unit"),
                agg=pcfg.get("agg", "mean"),
                error_type=pcfg.get("error_type", "ci95"),
                horizontal=bool(pcfg.get("horizontal", True)),
                top_k=int(pcfg.get("top_k", 10)),
                x_label=pcfg.get("x_label"),
                y_label=pcfg.get("y_label"),
                title=pcfg.get("title"),
            )
        elif kind == "multivariate_profile":
            p_meta = plot_multivariate_profile(
                ax, panel_df,
                feature_cols=pcfg["feature_cols"],
                group_col=pcfg.get("group_col"),
                mode=pcfg.get("mode", "zscore_profile"),
                title=pcfg.get("title"),
                short_labels=pcfg.get("short_labels"),
            )
        else:
            raise ValueError(f"Unknown panel archetype: {kind}")

        p_meta["panel_id"] = pid
        if pfilter:
            p_meta["panel_filter"] = pfilter
        if pcfg.get("filter_query"):
            p_meta["filter_query"] = pcfg["filter_query"]
        if len(panels_cfg) > 1:
            add_panel_label(ax, pid, fontsize=style_info["panel_label_pt"])
        panel_specs.append(p_meta)
        panel_axes_map.append((str(pid), ax))

    # Hide unused axes if grid > panels
    for extra_ax in axes_list[len(panels_cfg):]:
        extra_ax.set_visible(False)

    spec_data = {
        "schema_version": "2.0",
        "figure_id": job_cfg.get("figure_id", "Figure 1"),
        "title": title,
        "journal_preset": preset,
        "target_width_mm": style_info["width_mm"],
        "target_height_mm": style_info["height_mm"],
        "font_audit": style_info,
        "data_provenance": prov,
        "panels": panel_specs,
    }
    out_stem = Path(job_cfg["out_stem"])
    dpi = int(job_cfg.get("dpi", style_info["preset"].get("dpi", 300)))
    formats = job_cfg.get("formats", ["png", "svg", "pdf"])
    saved = save_publication_figure(
        fig,
        out_stem=out_stem,
        spec_data=spec_data,
        dpi=dpi,
        formats=formats,
        panel_axes_map=panel_axes_map,
        plot_df=df,
        job_cfg=job_cfg,
    )
    plt.close(fig)
    return saved


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 3: Run declarative publication figure job.")
    parser.add_argument("--job", required=True, help="Path to plot_job.json specification.")
    args = parser.parse_args()
    job_cfg = json.loads(Path(args.job).read_text(encoding="utf-8-sig"))
    saved = run_plot_job(job_cfg)
    print(
        json.dumps(
            {
                "figure_id": saved["figure_id"],
                "exported_files": saved["exported_files"],
                "spec_json_path": saved["spec_json_path"],
                "caption_md_path": saved["caption_md_path"],
                "cjk_available": saved["font_audit"]["cjk_available"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
