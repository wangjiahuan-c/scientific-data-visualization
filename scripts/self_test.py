#!/usr/bin/env python3
"""Reproducible end-to-end verification and regression test suite for the Scientific Data Visualization Skill.

Runs entirely on freshly generated SYNTHETIC datasets in a temporary directory (zero private
or formal benchmark data embedded), verifying:
  Case A: Multivariate regression CSV with exact duplicate rows & outliers;
  Case B: 3-group botanical-style comparison with source variant metadata & unequal variances;
  Case C: Relational SQLite database with >1000x feature scale disparity + read-only logged SQL;
  Case D: Messy Chinese-column time-series dataset (missing values, -999 sentinel, mixed strings, CJK fonts);
  Case E: Negative regression test — verifies verify_and_audit.py catches truncated bar baseline,
          missing error-bar definition, tampered summary statistic, and missing contract fields.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from chart_advisor import advise_visualization
from data_profiler import profile_input_path
from inspect_case import inspect_case
from pub_plot_kit import run_plot_job
from verify_and_audit import audit_figure_spec, audit_result_contract


def run_all_tests(keep_dir: Path | None = None) -> Dict[str, Any]:
    tmp_root = Path(keep_dir) if keep_dir else Path(tempfile.mkdtemp(prefix="sciviz_selftest_"))
    tmp_root.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(2026)
    results: Dict[str, Any] = {"work_root": str(tmp_root), "cases": {}, "all_passed": True}

    try:
        # ------------------------------------------------------------------
        # Case A: Multivariate regression with exact duplicates & outliers
        # ------------------------------------------------------------------
        case_a = tmp_root / "case_a"
        (case_a / "input").mkdir(parents=True, exist_ok=True)
        n_a = 180
        binder = rng.uniform(150, 500, n_a)
        water = rng.uniform(140, 220, n_a)
        age_d = rng.choice([7, 14, 28, 56, 90], size=n_a)
        strength = 0.08 * binder - 0.12 * water + 5.5 * np.log(age_d) + rng.normal(0, 4.0, n_a)
        df_a = pd.DataFrame(
            {
                "binder_kg_m3": np.round(binder, 2),
                "water_kg_m3": np.round(water, 2),
                "curing_age_days": age_d,
                "compressive_strength_mpa": np.round(strength, 2),
            }
        )
        # Inject 6 exact duplicate rows & 2 extreme outliers
        df_a = pd.concat([df_a, df_a.iloc[:6]], ignore_index=True)
        df_a.loc[10, "compressive_strength_mpa"] = 145.0
        csv_a = case_a / "input" / "synthetic_material.csv"
        df_a.to_csv(csv_a, index=False)
        (case_a / "input" / "case.json").write_text(
            json.dumps(
                {
                    "case_id": "synthetic_case_a",
                    "title": "Synthetic Material Strength Regression",
                    "output_contract": {"required": ["case_id", "status", "sources", "deliverables", "anomalies"]},
                },
                indent=2,
            ),
            encoding="utf-8",
        )

        intake_a = inspect_case(case_a / "input", case_a / "work", case_a / "output", init_checkpoint=True)
        prof_a = profile_input_path(csv_a)
        plan_a = advise_visualization(prof_a, intent="correlation", x_col="binder_kg_m3", y_col="compressive_strength_mpa")
        spec_a = run_plot_job(
            {
                "figure_id": "Figure 1",
                "title": "Synthetic Material Strength vs Binder Content and Pairwise Correlations",
                "journal_preset": "nature_double",
                "nrows": 1,
                "ncols": 2,
                "out_stem": str(case_a / "output" / "fig1_material"),
                "source": {
                    "path": str(csv_a),
                    "source_label": "Synthetic Material Dataset (186 rows incl. 6 exact duplicates)",
                    "hygiene_note": "All 186 raw rows retained; 6 exact duplicates and extreme outliers disclosed.",
                },
                "panels": [
                    {
                        "panel_id": "A",
                        "archetype": "scatter_regression",
                        "x_col": "binder_kg_m3",
                        "y_col": "compressive_strength_mpa",
                        "color_col": "curing_age_days",
                        "color_label": "Curing age",
                        "x_unit": "kg/m^3",
                        "y_unit": "MPa",
                        "color_unit": "days",
                        "x_label": "Binder content",
                        "y_label": "Compressive strength",
                        "title": "Strength vs Binder (colored by Age)",
                    },
                    {
                        "panel_id": "B",
                        "archetype": "correlation_heatmap",
                        "feature_cols": ["binder_kg_m3", "water_kg_m3", "curing_age_days", "compressive_strength_mpa"],
                        "method": "spearman",
                        "title": "Spearman Correlation Matrix",
                        "short_labels": {
                            "binder_kg_m3": "Binder",
                            "water_kg_m3": "Water",
                            "curing_age_days": "Age",
                            "compressive_strength_mpa": "Strength",
                        },
                    },
                ],
            }
        )
        audit_a = audit_figure_spec(Path(spec_a["spec_json_path"]), source_path=csv_a)
        passed_a = (
            prof_a["tables"][0]["duplicates"]["exact_duplicate_extra_rows"] == 6
            and audit_a["status"] in ("PASS", "WARN")
            and len(audit_a["failures"]) == 0
            and audit_a["vector_export_verified"]
        )
        results["cases"]["case_a_regression_duplicates"] = {
            "passed": passed_a,
            "duplicates_detected": prof_a["tables"][0]["duplicates"]["exact_duplicate_extra_rows"],
            "audit_status": audit_a["status"],
            "failures": audit_a["failures"],
            "dpi": audit_a["png_audit"].get("dpi_x"),
        }

        # ------------------------------------------------------------------
        # Case B: 3-group botanical comparison with unequal variance
        # ------------------------------------------------------------------
        case_b = tmp_root / "case_b"
        (case_b / "input").mkdir(parents=True, exist_ok=True)
        df_b = pd.DataFrame(
            {
                "species": ["Alpha"] * 45 + ["Beta"] * 45 + ["Gamma"] * 45,
                "petal_length_cm": np.concatenate(
                    [
                        rng.normal(1.5, 0.2, 45),
                        rng.normal(4.2, 0.5, 45),
                        rng.normal(5.6, 0.9, 45),
                    ]
                ),
                "sepal_width_cm": np.concatenate(
                    [
                        rng.normal(3.4, 0.35, 45),
                        rng.normal(2.8, 0.30, 45),
                        rng.normal(3.0, 0.35, 45),
                    ]
                ),
            }
        )
        csv_b = case_b / "input" / "synthetic_morphology.csv"
        df_b.to_csv(csv_b, index=False)
        prof_b = profile_input_path(csv_b)
        plan_b = advise_visualization(prof_b, intent="comparison", group_col="species", y_col="petal_length_cm")
        spec_b = run_plot_job(
            {
                "figure_id": "Figure 2",
                "title": "Synthetic Three-Species Morphological Comparison",
                "journal_preset": "nature_double",
                "nrows": 1,
                "ncols": 2,
                "out_stem": str(case_b / "output" / "fig2_morphology"),
                "source": {"path": str(csv_b), "source_label": "Synthetic Morphology Snapshot (N=135)"},
                "panels": [
                    {
                        "panel_id": "A",
                        "archetype": "distribution_compare",
                        "group_col": "species",
                        "value_col": "petal_length_cm",
                        "y_unit": "cm",
                        "x_label": "Species",
                        "y_label": "Petal length",
                        "title": "Petal Length by Species",
                    },
                    {
                        "panel_id": "B",
                        "archetype": "scatter_regression",
                        "x_col": "sepal_width_cm",
                        "y_col": "petal_length_cm",
                        "group_col": "species",
                        "x_unit": "cm",
                        "y_unit": "cm",
                        "x_label": "Sepal width",
                        "y_label": "Petal length",
                        "title": "Petal vs Sepal Dimensions",
                        "fit_per_group": True,
                    },
                ],
            }
        )
        audit_b = audit_figure_spec(Path(spec_b["spec_json_path"]), source_path=csv_b)
        passed_b = audit_b["status"] in ("PASS", "WARN") and len(audit_b["failures"]) == 0
        results["cases"]["case_b_group_comparison"] = {
            "passed": passed_b,
            "recommended_test": plan_b["statistical_plan"]["group_test"]["omnibus"],
            "audit_status": audit_b["status"],
            "min_de_deuteranopia": audit_b["panel_audits"][0]["palette_accessibility"]["min_delta_e"].get("deuteranopia"),
            "failures": audit_b["failures"],
        }

        # ------------------------------------------------------------------
        # Case C: SQLite DB with >1000x feature scale disparity + logged SQL
        # ------------------------------------------------------------------
        case_c = tmp_root / "case_c"
        (case_c / "input").mkdir(parents=True, exist_ok=True)
        db_c = case_c / "input" / "synthetic_chemistry.sqlite"
        conn = sqlite3.connect(db_c)
        df_c = pd.DataFrame(
            {
                "sample_id": np.arange(1, 151),
                "cultivar": ["Cultivar_1"] * 50 + ["Cultivar_2"] * 50 + ["Cultivar_3"] * 50,
                "phenol_mg_l": np.concatenate([rng.normal(0.28, 0.05, 50), rng.normal(0.36, 0.07, 50), rng.normal(0.45, 0.08, 50)]),
                "alcohol_pct": np.concatenate([rng.normal(13.7, 0.4, 50), rng.normal(12.3, 0.5, 50), rng.normal(13.1, 0.5, 50)]),
                "color_intensity": np.concatenate([rng.normal(5.5, 1.1, 50), rng.normal(3.1, 0.8, 50), rng.normal(7.4, 1.8, 50)]),
                "proline_mg_l": np.concatenate([rng.normal(1115, 180, 50), rng.normal(520, 120, 50), rng.normal(630, 110, 50)]),
            }
        )
        df_c.to_sql("samples", conn, index=False, if_exists="replace")
        pd.DataFrame([{"dataset": "synthetic_chemistry", "variant": "v1_selftest", "notes": "unit test"}]).to_sql(
            "metadata", conn, index=False, if_exists="replace"
        )
        conn.close()

        sql_log = case_c / "work" / "sql_log.json"
        prof_c = profile_input_path(
            db_c,
            table="samples",
            sql="SELECT cultivar, phenol_mg_l, alcohol_pct, color_intensity, proline_mg_l FROM samples",
            sql_log=sql_log,
        )
        plan_c = advise_visualization(prof_c, table_name="samples", intent="auto")
        spec_c = run_plot_job(
            {
                "figure_id": "Figure 3",
                "title": "Synthetic Multi-Scale Chemical Profile from SQLite",
                "journal_preset": "nature_double",
                "nrows": 1,
                "ncols": 2,
                "out_stem": str(case_c / "output" / "fig3_chemistry"),
                "source": {
                    "path": str(db_c),
                    "sql": "SELECT cultivar, phenol_mg_l, alcohol_pct, color_intensity, proline_mg_l FROM samples",
                    "source_label": "synthetic_chemistry.sqlite (table: samples, N=150)",
                    "hygiene_note": "Read-only SQLite query logged; z-score standardization applied due to >1000x raw scale disparity.",
                },
                "panels": [
                    {
                        "panel_id": "A",
                        "archetype": "multivariate_profile",
                        "mode": "zscore_profile",
                        "group_col": "cultivar",
                        "feature_cols": ["phenol_mg_l", "alcohol_pct", "color_intensity", "proline_mg_l"],
                        "title": "Standardized Feature Profile (Mean ± 95% CI)",
                        "short_labels": {
                            "phenol_mg_l": "Phenol",
                            "alcohol_pct": "Alcohol",
                            "color_intensity": "Color Int.",
                            "proline_mg_l": "Proline",
                        },
                    },
                    {
                        "panel_id": "B",
                        "archetype": "multivariate_profile",
                        "mode": "pca_biplot",
                        "group_col": "cultivar",
                        "feature_cols": ["phenol_mg_l", "alcohol_pct", "color_intensity", "proline_mg_l"],
                        "title": "Standardized PCA Biplot",
                        "short_labels": {
                            "phenol_mg_l": "Phenol",
                            "alcohol_pct": "Alcohol",
                            "color_intensity": "Color",
                            "proline_mg_l": "Proline",
                        },
                    },
                ],
            }
        )
        audit_c = audit_figure_spec(Path(spec_c["spec_json_path"]), source_path=db_c, table="samples")
        passed_c = (
            prof_c["tables"][0]["scale_disparity"]["needs_scaling_for_multifeature"]
            and plan_c["detected_intent"] == "multivariate"
            and sql_log.is_file()
            and audit_c["status"] in ("PASS", "WARN")
            and len(audit_c["failures"]) == 0
        )
        results["cases"]["case_c_sqlite_multiscale"] = {
            "passed": passed_c,
            "scale_ratio": prof_c["tables"][0]["scale_disparity"]["range_ratio"],
            "detected_intent": plan_c["detected_intent"],
            "audit_status": audit_c["status"],
            "failures": audit_c["failures"],
        }

        # ------------------------------------------------------------------
        # Case D: Messy Chinese columns + missing + -999 sentinel + time series
        # ------------------------------------------------------------------
        case_d = tmp_root / "case_d"
        (case_d / "input").mkdir(parents=True, exist_ok=True)
        df_d = pd.DataFrame(
            {
                "日期": ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04", "2026-01-05"] * 6,
                "处理组": (["对照组"] * 15) + (["实验组"] * 15),
                "浓度_mgL": [10.2, 11.5, 12.1, 13.0, 14.2] * 3 + [10.0, 12.8, 15.6, 18.2, 21.0] * 3,
            }
        )
        df_d["浓度_mgL"] = df_d["浓度_mgL"].astype(object)
        df_d.loc[2, "浓度_mgL"] = None
        df_d.loc[7, "浓度_mgL"] = "<0.1"
        df_d.loc[12, "浓度_mgL"] = -999.0
        csv_d = case_d / "input" / "messy_cn.csv"
        df_d.to_csv(csv_d, index=False, encoding="utf-8")
        prof_d = profile_input_path(csv_d)
        codes_d = {a["code"] for a in prof_d["tables"][0]["anomalies"]}

        # Also test timeseries_trend and bar_summary on cleaned working copy (excluding sentinel -999)
        df_d_clean = df_d.copy()
        df_d_clean["浓度_mgL"] = pd.to_numeric(df_d_clean["浓度_mgL"], errors="coerce")
        df_d_clean = df_d_clean[df_d_clean["浓度_mgL"] != -999.0].dropna()
        csv_d_clean = case_d / "work" / "clean_cn.csv"
        csv_d_clean.parent.mkdir(parents=True, exist_ok=True)
        df_d_clean.to_csv(csv_d_clean, index=False, encoding="utf-8")
        spec_d = run_plot_job(
            {
                "figure_id": "Figure 4",
                "title": "时间序列趋势与分组均值对照",
                "journal_preset": "report_double",
                "nrows": 1,
                "ncols": 2,
                "out_stem": str(case_d / "output" / "fig4_timeseries_bar"),
                "source": {
                    "path": str(csv_d_clean),
                    "source_label": "messy_cn.csv (cleaned: 1 NaN, 1 '<0.1', 1 sentinel -999 removed and logged)",
                    "hygiene_note": "3 anomalous rows (1 NaN, 1 '<0.1', 1 sentinel -999) excluded after explicit audit logging.",
                },
                "panels": [
                    {
                        "panel_id": "A",
                        "archetype": "timeseries_trend",
                        "time_col": "日期",
                        "value_col": "浓度_mgL",
                        "group_col": "处理组",
                        "x_unit": "YYYY-MM-DD",
                        "y_unit": "mg/L",
                        "error_type": "ci95",
                        "x_label": "采样日期",
                        "y_label": "浓度",
                        "title": "浓度随时间变化趋势",
                    },
                    {
                        "panel_id": "B",
                        "archetype": "bar_summary",
                        "cat_col": "处理组",
                        "value_col": "浓度_mgL",
                        "y_unit": "mg/L",
                        "agg": "mean",
                        "error_type": "ci95",
                        "horizontal": False,
                        "x_label": "处理组",
                        "y_label": "平均浓度 (mg/L)",
                        "title": "各组平均浓度（零基线）",
                    },
                ],
            }
        )
        audit_d = audit_figure_spec(Path(spec_d["spec_json_path"]), source_path=csv_d_clean)
        passed_d = (
            {"MISSING_VALUES", "MIXED_NUMERIC_STRING_COLUMN", "SENTINEL_NUMERIC_VALUES", "NON_ASCII_COLUMN_NAMES"}.issubset(codes_d)
            and audit_d["status"] in ("PASS", "WARN")
            and len(audit_d["failures"]) == 0
        )
        results["cases"]["case_d_messy_chinese_audit"] = {
            "passed": passed_d,
            "detected_anomaly_codes": sorted(codes_d),
            "cjk_font_used": spec_d["font_audit"].get("selected_cjk_font"),
            "audit_status": audit_d["status"],
            "failures": audit_d["failures"],
        }

        # ------------------------------------------------------------------
        # Case E: Negative Regression Test (Auditor MUST catch defects!)
        # ------------------------------------------------------------------
        bad_spec_path = case_a / "work" / "intentionally_bad.spec.json"
        bad_spec = json.loads(Path(spec_a["spec_json_path"]).read_text(encoding="utf-8"))
        # Inject 4 deliberate scientific violations:
        bad_spec["panels"][0]["zero_baseline_required"] = True
        bad_spec["panels"][0]["zero_baseline_ok"] = False
        bad_spec["panels"][0]["error_bar_definition"] = ""
        bad_spec["panels"][0]["plotted_statistics"]["correlation"]["pearson_r"] = 0.9999  # tampered!
        bad_spec["caption"] = {"en": "", "zh": ""}
        bad_spec_path.write_text(json.dumps(bad_spec, indent=2), encoding="utf-8")
        audit_bad = audit_figure_spec(bad_spec_path, source_path=csv_a)

        # Also check result.json contract violation detection
        bad_res_path = case_a / "work" / "bad_result.json"
        bad_res_path.write_text(json.dumps({"case_id": "wrong_id", "status": "completed"}), encoding="utf-8")
        audit_bad_res = audit_result_contract(bad_res_path, intake_path=case_a / "work" / "case_intake.json")

        passed_e = (
            audit_bad["status"] == "FAIL"
            and len(audit_bad["failures"]) >= 4
            and audit_bad_res["status"] == "FAIL"
            and any("case_id mismatch" in f for f in audit_bad_res["failures"])
        )
        results["cases"]["case_e_negative_defect_detection"] = {
            "passed": passed_e,
            "figure_failures_caught": len(audit_bad["failures"]),
            "contract_failures_caught": len(audit_bad_res["failures"]),
        }

        # ------------------------------------------------------------------
        # Case F: Real Plotted-Object Verification (Zero-check honesty,
        #         3->99, Legend Swap, SD-as-SE, Stale Pre-Filter Denominator)
        # ------------------------------------------------------------------
        import matplotlib.pyplot as plt
        from verify_and_audit import audit_live_figure, verify_panel_consistency

        # F1: Zero-check honesty & 3-as-99 without plotted_statistics
        df_f1 = pd.DataFrame({"grp": ["A", "B", "C"], "x": [1.0, 2.0, 3.0], "y": [10.0, 20.0, 30.0]})
        f1_res = verify_panel_consistency(
            {
                "panel_id": "A", "chart_type": "scatter_regression",
                "x_col": "x", "y_col": "y", "x_label": "X", "y_label": "Y",
                "error_bar_definition": "none", "total_n": 99,
                "zero_baseline_required": False, "zero_baseline_ok": True,
                "palette_hexes": ["#0072B2"],
            },
            df_f1,
        )
        f1_ok = (
            f1_res["status"] == "FAIL"
            and any("SAMPLE_SIZE_MISMATCH" in x for x in f1_res["failures"])
            and any("ZERO_VERIFIED_METRICS" in x for x in f1_res["failures"])
        )

        # F2: Live Matplotlib legend swap detection
        df_f2 = pd.DataFrame({
            "grp": ["G1"] * 12 + ["G2"] * 12,
            "x": np.concatenate([np.linspace(1, 10, 12), np.linspace(1, 10, 12)]),
            "y": np.concatenate([rng.normal(10, 0.8, 12), rng.normal(50, 0.8, 12)]),
        })
        fig_f2, ax_f2 = plt.subplots(figsize=(4.2, 3.2))
        h1 = ax_f2.scatter(df_f2.loc[df_f2["grp"] == "G1", "x"], df_f2.loc[df_f2["grp"] == "G1", "y"], color="#0072B2", label="G1 (n=12)")
        h2 = ax_f2.scatter(df_f2.loc[df_f2["grp"] == "G2", "x"], df_f2.loc[df_f2["grp"] == "G2", "y"], color="#E69F00", label="G2 (n=12)")
        ax_f2.legend([h2, h1], ["G1 (n=12)", "G2 (n=12)"])
        ax_f2.set_xlabel("X")
        ax_f2.set_ylabel("Y")
        f2_audit = audit_live_figure(
            fig_f2,
            [{
                "panel_id": "A", "chart_type": "scatter_regression",
                "x_col": "x", "y_col": "y", "group_col": "grp",
                "x_label": "X", "y_label": "Y", "error_bar_definition": "None",
                "total_n": 24, "zero_baseline_required": False, "zero_baseline_ok": True,
                "palette_hexes": ["#0072B2", "#E69F00"], "redundant_encodings": {"markers": ["o", "s"]},
            }],
            [("A", ax_f2)],
            source_df=df_f2,
        )
        plt.close(fig_f2)
        f2_ok = f2_audit["status"] == "FAIL" and any("LEGEND_SWAP_DETECTED" in x for x in f2_audit["failures"])

        # F3: Live Matplotlib SD masquerading as SE detection
        fig_f3, ax_f3 = plt.subplots(figsize=(4.2, 3.2))
        g1_y = df_f2.loc[df_f2["grp"] == "G1", "y"].to_numpy(dtype=float)
        g2_y = df_f2.loc[df_f2["grp"] == "G2", "y"].to_numpy(dtype=float)
        ax_f3.bar([0, 1], [float(np.mean(g1_y)), float(np.mean(g2_y))], yerr=[float(np.std(g1_y, ddof=1)), float(np.std(g2_y, ddof=1))], capsize=3)
        ax_f3.set_xticks([0, 1])
        ax_f3.set_xticklabels(["G1\n(n=12)", "G2\n(n=12)"])
        ax_f3.set_ylim(0, 70)
        ax_f3.set_xlabel("Group")
        ax_f3.set_ylabel("Y")
        f3_audit = audit_live_figure(
            fig_f3,
            [{
                "panel_id": "A", "chart_type": "bar_summary",
                "cat_col": "grp", "value_col": "y", "x_label": "Group", "y_label": "Y",
                "error_bar_definition": "Error bars show ± 1 SE.", "total_n": 24,
                "zero_baseline_required": True, "zero_baseline_ok": True,
                "palette_hexes": ["#0072B2", "#E69F00"], "redundant_encodings": {"direct_axis_labels": True},
            }],
            [("A", ax_f3)],
            source_df=df_f2,
        )
        plt.close(fig_f3)
        f3_ok = f3_audit["status"] == "FAIL" and any("ERROR_BAR_MISLABELED" in x and "SD" in x for x in f3_audit["failures"])

        results["cases"]["case_f_plotted_object_integrity"] = {
            "passed": bool(f1_ok and f2_ok and f3_ok),
            "zero_check_and_3_as_99_caught": f1_ok,
            "legend_swap_caught": f2_ok,
            "sd_as_se_caught": f3_ok,
        }

        results["all_passed"] = all(c["passed"] for c in results["cases"].values())
    finally:
        if keep_dir is None:
            shutil.rmtree(tmp_root, ignore_errors=True)

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Run end-to-end synthetic verification suite for the Skill.")
    parser.add_argument("--keep-dir", default=None, help="Optional directory to retain rendered test outputs.")
    args = parser.parse_args()

    res = run_all_tests(keep_dir=Path(args.keep_dir) if args.keep_dir else None)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
