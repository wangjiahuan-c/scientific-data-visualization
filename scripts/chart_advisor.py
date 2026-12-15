#!/usr/bin/env python3
"""Stage 2: Data-driven & task-driven scientific chart advisor.

Consumes Stage 1 data_profile.json and outputs viz_plan.json containing:
- Ranked recommended chart archetypes with perceptual & statistical rationale;
- Explicitly rejected anti-pattern charts and why they distort scientific conclusions;
- Visual encoding specification (position, length, color, shape/linestyle/hatch, scale, units);
- Assumption-gated statistical test and error-bar selection plan;
- Target journal export specification (column width, DPI, fonts, formats);
- Data hygiene disclosure checklist carried from Stage 1 anomalies.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = SKILL_ROOT / "templates"


def load_json_template(filename: str) -> Dict[str, Any]:
    path = TEMPLATES_DIR / filename
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _find_col(table: Dict[str, Any], name: Optional[str]) -> Optional[Dict[str, Any]]:
    if not name:
        return None
    for c in table.get("columns", []):
        if c["name"] == name:
            return c
    return None


def advise_visualization(
    profile: Dict[str, Any],
    table_name: Optional[str] = None,
    intent: str = "auto",
    x_col: Optional[str] = None,
    y_col: Optional[str] = None,
    group_col: Optional[str] = None,
    journal_preset: str = "nature_double",
) -> Dict[str, Any]:
    tables = profile.get("tables", [])
    if not tables:
        raise ValueError("No profiled tables found in data_profile.json.")

    table = tables[0]
    if table_name:
        matches = [t for t in tables if t.get("source_name") == table_name]
        if not matches:
            raise ValueError(f"Table {table_name!r} not found. Available: {[t.get('source_name') for t in tables]}")
        table = matches[0]

    presets_doc = load_json_template("journal_presets.json")
    palettes_doc = load_json_template("palettes.json")
    preset = presets_doc.get("presets", {}).get(
        journal_preset,
        {
            "label": "Nature Double Column",
            "width_mm": 183.0,
            "default_height_mm": 105.0,
            "dpi": 300,
            "min_font_pt": 7.0,
            "body_font_pt": 8.5,
            "panel_label_pt": 10.5,
            "min_line_pt": 0.6,
            "preferred_formats": ["pdf", "svg", "png"],
        },
    )
    okabe = palettes_doc.get("categorical", {}).get(
        "okabe_ito_high_contrast",
        {
            "colors": ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#D55E00", "#56B4E9", "#332288", "#222222"],
            "markers": ["o", "s", "^", "D", "v", "P", "X", "*"],
            "linestyles": ["-", "--", "-.", ":"],
            "hatches": ["", "///", "...", "xxx"],
        },
    )

    cols = table.get("columns", [])
    cont_cols = [c for c in cols if c["inferred_semantic_type"] in ("continuous_numeric", "discrete_numeric")]
    cat_cols = [
        c
        for c in cols
        if c["inferred_semantic_type"] in ("categorical", "discrete_categorical_candidate", "boolean")
    ]
    dt_cols = [c for c in cols if c["inferred_semantic_type"] == "datetime"]

    # Auto-resolve key roles if not explicitly supplied
    chosen_group = _find_col(table, group_col)
    if chosen_group is None and cat_cols:
        # Prefer low-cardinality grouping column (2..8 levels)
        good_cats = [c for c in cat_cols if 2 <= c["n_unique"] <= 8]
        chosen_group = good_cats[0] if good_cats else cat_cols[0]

    chosen_y = _find_col(table, y_col)
    if chosen_y is None and cont_cols:
        chosen_y = cont_cols[-1]

    chosen_x = _find_col(table, x_col)
    if chosen_x is None:
        if dt_cols:
            chosen_x = dt_cols[0]
        elif len(cont_cols) >= 2:
            # Prefer strongest correlated predictor to chosen_y if available
            top_corrs = table.get("top_correlations", [])
            best_x = None
            if chosen_y:
                for pair in top_corrs:
                    if pair["col_y"] == chosen_y["name"]:
                        best_x = _find_col(table, pair["col_x"])
                        break
                    if pair["col_x"] == chosen_y["name"]:
                        best_x = _find_col(table, pair["col_y"])
                        break
            chosen_x = best_x or cont_cols[0]

    scale_disp = table.get("scale_disparity", {})
    high_scale_ratio = bool(scale_disp.get("needs_scaling_for_multifeature"))
    ratio_val = scale_disp.get("range_ratio")

    # Infer analytical intent if auto
    detected_intent = intent
    if intent == "auto":
        if dt_cols and cont_cols:
            detected_intent = "trend"
        elif chosen_group and len(cont_cols) >= 4 and high_scale_ratio:
            detected_intent = "multivariate"
        elif chosen_group and cont_cols:
            detected_intent = "comparison"
        elif len(cont_cols) >= 4:
            detected_intent = "correlation"
        elif len(cont_cols) >= 2:
            detected_intent = "correlation"
        elif cont_cols:
            detected_intent = "distribution"
        else:
            detected_intent = "composition"

    recommended: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []

    # Build primary & secondary recommendations + explicit anti-pattern rejections
    if detected_intent == "comparison" and chosen_group and chosen_y:
        k_groups = chosen_group["n_unique"]
        min_n = chosen_group.get("min_group_n", 10)
        if k_groups <= 8:
            recommended.append(
                {
                    "rank": 1,
                    "archetype": "distribution_compare",
                    "chart_type": "box_plus_jitter_and_mean_ci95" if min_n >= 5 else "raw_dot_strip_plus_median",
                    "rationale": (
                        f"Compares continuous '{chosen_y['name']}' across {k_groups} groups of '{chosen_group['name']}' "
                        "using aligned position on a common scale while exposing full sample distribution, outliers, "
                        "exact sample sizes n, median/IQR, and mean±95% CI."
                    ),
                    "encoding_map": {
                        "x": f"{chosen_group['name']} (categorical, labeled with per-group n)",
                        "y": f"{chosen_y['name']} (continuous, include explicit unit)",
                        "color": f"{chosen_group['name']} (Okabe-Ito colorblind-safe palette)",
                        "shape": f"{chosen_group['name']} (distinct marker shapes for grayscale redundancy)",
                    },
                    "required_annotations": [
                        "Per-group sample size n on x-axis ticks",
                        "Explicit error-bar definition (IQR box + mean±95% CI diamond)",
                        "Omnibus + multiple-testing-adjusted pairwise p-values with test name",
                    ],
                }
            )
            if len(cont_cols) >= 2 and chosen_x and chosen_x["name"] != chosen_y["name"]:
                recommended.append(
                    {
                        "rank": 2,
                        "archetype": "scatter_regression",
                        "chart_type": "grouped_scatter_with_regression",
                        "rationale": (
                            f"Complements group comparison by displaying bivariate relationship between "
                            f"'{chosen_x['name']}' and '{chosen_y['name']}' stratified by '{chosen_group['name']}'."
                        ),
                        "encoding_map": {
                            "x": f"{chosen_x['name']} (unit)",
                            "y": f"{chosen_y['name']} (unit)",
                            "color": f"{chosen_group['name']} (Okabe-Ito)",
                            "shape": f"{chosen_group['name']} (distinct markers)",
                        },
                        "required_annotations": ["Pearson r, Spearman rho, R^2, p-value, and n"],
                    }
                )
        else:
            recommended.append(
                {
                    "rank": 1,
                    "archetype": "bar_summary",
                    "chart_type": "sorted_horizontal_dot_or_bar_top_k",
                    "rationale": (
                        f"'{chosen_group['name']}' has {k_groups} (>8) categories; sorted horizontal layout with "
                        "Top-K + Other or faceting avoids unreadable rotated labels and hue overload."
                    ),
                    "encoding_map": {
                        "y": f"{chosen_group['name']} (sorted by summary metric)",
                        "x": f"{chosen_y['name']} (unit, zero baseline enforced for bars)",
                    },
                    "required_annotations": ["Explicit summary metric & error bar definition", "Category n"],
                }
            )
        rejected.extend(
            [
                {
                    "chart_type": "bar_sem_dynamite_plot",
                    "reason": "Bar + SEM conceals skewness, multimodality, outliers, and sample size differences, and visually exaggerates precision as n grows.",
                },
                {
                    "chart_type": "pie_chart",
                    "reason": "Pie charts cannot represent continuous measurement distributions and suffer from poor angle/area discrimination.",
                },
                {
                    "chart_type": "truncated_baseline_bar",
                    "reason": "Truncating the quantitative baseline on length-encoded bars distorts perceived fold-changes.",
                },
            ]
        )

    elif detected_intent == "multivariate" and len(cont_cols) >= 3:
        recommended.append(
            {
                "rank": 1,
                "archetype": "multivariate_profile",
                "chart_type": "standardized_zscore_profile_and_pca_biplot",
                "rationale": (
                    f"Dataset has {len(cont_cols)} numeric features with {ratio_val}x range disparity; "
                    "z-score standardization (with raw unit/range disclosure) and standardized PCA biplot allow "
                    "fair multi-feature comparison without large-magnitude variables flattening smaller ones."
                ),
                "encoding_map": {
                    "features": "Standardized z-score (mean=0, SD=1) or PC1/PC2 (% variance explained)",
                    "color": f"{chosen_group['name'] if chosen_group else 'cluster/feature'} (Okabe-Ito)",
                    "shape_and_linestyle": "Redundant marker shape + linestyle per group for grayscale legibility",
                },
                "required_annotations": [
                    "Explicit z-score formula and original feature units/ranges in caption or table",
                    "PC1 and PC2 explained variance percentages",
                    "Group sample sizes n and mean±95% CI definition",
                ],
            }
        )
        recommended.append(
            {
                "rank": 2,
                "archetype": "correlation_heatmap",
                "chart_type": "diverging_annotated_correlation_heatmap",
                "rationale": "Reveals collinearity and feature clusters across all numeric measurements using a colorblind-safe diverging RdBu_r scale fixed at [-1, 1].",
                "encoding_map": {
                    "x_and_y": "Numeric features",
                    "color": "Pearson r or Spearman rho on diverging RdBu_r [-1, 1]",
                    "text": "Exact numeric correlation values with luminance-adaptive text color",
                },
                "required_annotations": ["Correlation method (Pearson/Spearman), sample size N, colorbar [-1, 1]"],
            }
        )
        rejected.extend(
            [
                {
                    "chart_type": "unscaled_shared_axis_multifeature_bar_or_box",
                    "reason": (
                        f"Feature scales differ by {ratio_val}x; sharing a raw y-axis collapses small-scale features "
                        "to near-zero height and hides real effect sizes."
                    ),
                },
                {
                    "chart_type": "radar_spider_chart",
                    "reason": "Polygon area depends arbitrarily on axis ordering and obscures pairwise quantitative comparisons compared to aligned z-score profiles.",
                },
                {
                    "chart_type": "rainbow_jet_heatmap",
                    "reason": "Non-monotonic luminance in jet/rainbow introduces artificial perceptual edges and fails in grayscale/CVD.",
                },
            ]
        )

    elif detected_intent == "trend" and chosen_x and chosen_y:
        recommended.append(
            {
                "rank": 1,
                "archetype": "timeseries_trend",
                "chart_type": "line_with_explicit_ci_band_and_redundant_markers",
                "rationale": (
                    f"Ordered/temporal x-axis ('{chosen_x['name']}') encodes continuity and rate of change via aligned position and slope; "
                    "pairing Okabe-Ito hue with distinct linestyles and markers ensures grayscale readability."
                ),
                "encoding_map": {
                    "x": f"{chosen_x['name']} (ordered time/dose/age with unit)",
                    "y": f"{chosen_y['name']} (unit)",
                    "color_linestyle_marker": f"{chosen_group['name'] if chosen_group else 'single series'}",
                },
                "required_annotations": ["Explicit error band definition (mean±95% CI or SD)", "Total N and per-timepoint n"],
            }
        )
        rejected.extend(
            [
                {
                    "chart_type": "grouped_bar_for_time_series",
                    "reason": "Side-by-side bars fragment temporal continuity and distort uneven time intervals.",
                },
                {
                    "chart_type": "dual_y_axis_overlay",
                    "reason": "Independent y-axes create arbitrary visual intersections; use stacked aligned panels instead.",
                },
            ]
        )

    elif detected_intent == "correlation" and len(cont_cols) >= 2:
        if chosen_x and chosen_y and chosen_x["name"] != chosen_y["name"]:
            recommended.append(
                {
                    "rank": 1,
                    "archetype": "scatter_regression",
                    "chart_type": "scatter_with_ols_and_95ci_band",
                    "rationale": (
                        f"Shows exact individual observations for '{chosen_x['name']}' vs '{chosen_y['name']}', "
                        "revealing linearity, heteroscedasticity, clusters, and leverage points alongside OLS fit and 95% CI."
                    ),
                    "encoding_map": {
                        "x": f"{chosen_x['name']} (unit)",
                        "y": f"{chosen_y['name']} (unit)",
                        "color": (
                            f"{chosen_group['name']} (Okabe-Ito)"
                            if chosen_group
                            else "3rd continuous variable (Cividis colorbar) or primary Okabe-Ito blue"
                        ),
                    },
                    "required_annotations": ["n, Pearson r, Spearman rho, OLS R^2, slope, p-value, and 95% CI ribbon definition"],
                }
            )
        if len(cont_cols) >= 3:
            recommended.append(
                {
                    "rank": 2,
                    "archetype": "correlation_heatmap",
                    "chart_type": "diverging_annotated_correlation_heatmap",
                    "rationale": "Summarizes global pairwise relationships across all numeric variables with colorblind-safe diverging RdBu_r [-1, 1] scale.",
                    "encoding_map": {"color": "RdBu_r [-1, 1]", "text": "exact r/rho values"},
                    "required_annotations": ["Correlation type, N, colorbar range [-1, 1]"],
                }
            )
        rejected.extend(
            [
                {
                    "chart_type": "binned_bar_chart_for_continuous_xy",
                    "reason": "Arbitrary binning discards continuous variation and can create Simpson's paradox or hide nonlinear trends.",
                },
                {
                    "chart_type": "rainbow_jet_colormap",
                    "reason": "Non-monotonic luminance fails grayscale and CVD readability.",
                },
            ]
        )

    else:
        # Distribution or composition fallback
        if cont_cols:
            recommended.append(
                {
                    "rank": 1,
                    "archetype": "distribution_compare",
                    "chart_type": "histogram_kde_plus_boxplot_summary",
                    "rationale": "Exposes empirical distribution shape, skewness, multimodality, and median/IQR alongside mean±SD.",
                    "encoding_map": {"x": f"{chosen_y['name']} (unit)", "y": "Count or Density (zero baseline)"},
                    "required_annotations": ["N, mean±SD, median [IQR], Shapiro-Wilk normality p-value"],
                }
            )
        else:
            recommended.append(
                {
                    "rank": 1,
                    "archetype": "bar_summary",
                    "chart_type": "sorted_horizontal_bar_zero_baseline",
                    "rationale": "Aligned length from a strict zero baseline gives highest perceptual accuracy for categorical counts/proportions.",
                    "encoding_map": {"y": "Category (sorted)", "x": "Count / Proportion (zero baseline enforced)"},
                    "required_annotations": ["Exact counts and percentages, total N"],
                }
            )
        rejected.append(
            {
                "chart_type": "pie_or_3d_chart",
                "reason": "Angle/area and 3D perspective projections distort quantitative comparisons relative to aligned bars/positions.",
            }
        )

    # Scale transform recommendations per continuous column
    scale_advice: List[Dict[str, Any]] = []
    for c in cont_cols:
        ns = c.get("numeric_stats", {})
        if not ns or ns.get("n_valid", 0) == 0:
            continue
        mn = ns.get("min")
        mx = ns.get("max")
        skew = ns.get("skewness") or 0.0
        zero_cnt = ns.get("zero_count", 0)
        neg_cnt = ns.get("negative_count", 0)
        if mn is not None and mx is not None and mn > 0 and mx / mn >= 100 and abs(skew) >= 1.5:
            scale_advice.append(
                {
                    "column": c["name"],
                    "recommended_scale": "log10",
                    "reason": f"Strictly positive spanning {mx/mn:.1f}x with skewness={skew:.2f}; log10 improves visual resolution.",
                }
            )
        elif abs(skew) >= 2.0 and (zero_cnt > 0 or neg_cnt > 0):
            scale_advice.append(
                {
                    "column": c["name"],
                    "recommended_scale": "linear_with_robust_summary_or_symlog",
                    "reason": (
                        f"Right-skewed (skew={skew:.2f}) but contains {zero_cnt} zeros / {neg_cnt} negatives; "
                        "do NOT silently drop zeros for log scale—use linear with median/IQR or explicitly labeled symlog."
                    ),
                }
            )

    # Statistical test selection gated on Stage 1 assumptions
    stat_plan: Dict[str, Any] = {
        "summary_metric": "median_iqr_plus_mean_ci95",
        "error_bar_policy": "Always explicitly state error bar meaning in legend and caption; never write bare 'error bars'.",
        "group_test": None,
        "correlation_policy": "Report both Pearson r (linear) and Spearman rho (monotonic/robust) with exact p-values and N.",
    }
    group_assump = table.get("group_assumptions", {})
    if chosen_group and chosen_y and group_assump.get("features", {}).get(chosen_y["name"]):
        fa = group_assump["features"][chosen_y["name"]]
        k = fa["n_groups"]
        all_norm = fa.get("all_groups_normal_shapiro")
        eq_var = fa.get("equal_variance_at_0_05")
        min_g = min(fa.get("group_sizes", [0]))
        if all_norm is True and eq_var is True and min_g >= 15:
            stat_plan["group_test"] = {
                "omnibus": "Student t-test" if k == 2 else "One-way ANOVA",
                "post_hoc": "None (2 groups)" if k == 2 else "Pairwise t-test with Holm-Bonferroni / Tukey HSD",
                "rationale": f"All {k} groups passed Shapiro-Wilk normality and Levene equal-variance tests (min n={min_g}).",
            }
        elif all_norm is True and eq_var is False and min_g >= 15:
            stat_plan["group_test"] = {
                "omnibus": "Welch's t-test" if k == 2 else "Welch's one-way ANOVA",
                "post_hoc": "None (2 groups)" if k == 2 else "Pairwise Welch's t-test with Holm-Bonferroni correction",
                "rationale": f"Groups are normal but Levene test indicated unequal variances (p={fa.get('levene_p')}).",
            }
        else:
            stat_plan["group_test"] = {
                "omnibus": "Mann-Whitney U test" if k == 2 else "Kruskal-Wallis H test",
                "post_hoc": "None (2 groups)" if k == 2 else "Pairwise Mann-Whitney U with Benjamini-Hochberg FDR correction",
                "rationale": (
                    f"Non-normal distribution (all_normal={all_norm}) or small group size (min n={min_g}); "
                    "non-parametric rank tests avoid Gaussian assumption violations."
                ),
            }
    elif chosen_group and chosen_y:
        k = chosen_group["n_unique"]
        stat_plan["group_test"] = {
            "omnibus": "Mann-Whitney U test" if k == 2 else "Kruskal-Wallis H test",
            "post_hoc": "None (2 groups)" if k == 2 else "Pairwise Mann-Whitney U with Benjamini-Hochberg FDR correction",
            "rationale": "Conservative assumption-safe default when parametric assumptions are untested or violated.",
        }

    plan: Dict[str, Any] = {
        "schema_version": "1.0",
        "source_table": table.get("source_name"),
        "detected_intent": detected_intent,
        "selected_variables": {
            "x": chosen_x["name"] if chosen_x else None,
            "y": chosen_y["name"] if chosen_y else None,
            "group": chosen_group["name"] if chosen_group else None,
            "numeric_columns": [c["name"] for c in cont_cols],
            "categorical_columns": [c["name"] for c in cat_cols],
        },
        "recommended_charts": recommended,
        "rejected_antipatterns": rejected,
        "scale_recommendations": scale_advice,
        "statistical_plan": stat_plan,
        "encoding_and_accessibility_plan": {
            "categorical_palette": okabe.get("colors", []),
            "redundant_markers": okabe.get("markers", []),
            "redundant_linestyles": okabe.get("linestyles", []),
            "redundant_hatches": okabe.get("hatches", []),
            "sequential_colormap": "cividis",
            "diverging_colormap": "RdBu_r",
            "prohibited_colormaps": palettes_doc.get("prohibited_colormaps", ["jet", "rainbow", "hsv"]),
            "grayscale_strategy": "Pair hue with distinct marker shapes, linestyles, hatches, or direct axis labels.",
        },
        "export_spec": {
            "journal_preset": journal_preset,
            **preset,
        },
        "data_hygiene_checklist": table.get("anomalies", []),
    }
    return plan


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 2: Recommend charts, encodings, stats, and export specs.")
    parser.add_argument("--profile", required=True, help="Path to Stage 1 data_profile.json.")
    parser.add_argument("--table", default=None, help="Optional table name if profile has multiple tables.")
    parser.add_argument(
        "--intent",
        default="auto",
        choices=["auto", "distribution", "comparison", "correlation", "trend", "composition", "multivariate"],
        help="Primary analytical intent.",
    )
    parser.add_argument("--x", default=None, help="Optional x-axis column name.")
    parser.add_argument("--y", default=None, help="Optional y-axis column name.")
    parser.add_argument("--group", default=None, help="Optional grouping column name.")
    parser.add_argument("--journal", default="nature_double", help="Target journal preset key.")
    parser.add_argument("--out", default=None, help="Path to write viz_plan.json.")
    args = parser.parse_args()

    profile = json.loads(Path(args.profile).read_text(encoding="utf-8-sig"))
    plan = advise_visualization(
        profile=profile,
        table_name=args.table,
        intent=args.intent,
        x_col=args.x,
        y_col=args.y,
        group_col=args.group,
        journal_preset=args.journal,
    )

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(plan, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
