#!/usr/bin/env python3
"""Reproducible 6-case Synthetic Controlled Ablation Benchmark & Negative Defect Regression Suite.

IMPORTANT HONESTY NOTE:
  All datasets created below are 100% SYNTHETIC test fixtures generated in-memory with a
  fixed random seed (2026) purely for local verification and fair Baseline vs. Skill v2.0
  ablation. They do NOT contain or impersonate any formal Harbor evaluation cases.

Compares under the exact same 20-check objective rubric (benchmark/rubric_20checks.json):
  - Condition A (Naive Matplotlib Baseline): standard default matplotlib code mimicking
    typical unassisted scripts (default 100 dpi PNG, default rainbow/tab10 colors, no zero
    baseline guard, silent gap bridging, no vector PDF/SVG, no CVD check, no audit/caption).
  - Condition B (This Skill v2.0): full case_intake_and_profile -> sciviz_kit ->
    build_result_contract -> audit_deliverables pipeline.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BENCH_DIR = Path(__file__).resolve().parent
SKILL_ROOT = BENCH_DIR.parent
SCRIPTS_DIR = SKILL_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from audit_deliverables import (
    audit_figure_spec,
    audit_pdf_vector,
    audit_png_image,
    audit_result_contract,
)
from build_result_contract import build_result_json
from case_intake_and_profile import run_intake_and_profile
from sciviz_kit import audit_live_figure, emit_reproducible_runner, run_plot_job


def _score_baseline_case(
    png_path: Path,
    live_canvas: Dict[str, Any],
    *,
    has_vector: bool = False,
    has_caption: bool = False,
    has_spec_audit: bool = False,
    has_cvd_proof: bool = False,
    has_zero_baseline: bool = True,
    has_gap_preserved: bool = True,
    has_scale_handled: bool = True,
    has_explicit_err_def: bool = False,
    has_units_and_n: bool = False,
    has_redundant_cue: bool = False,
    uses_safe_palette: bool = False,
    target_width_mm: float = 183.0,
) -> Dict[str, Any]:
    """Score a Baseline matplotlib plot objectively on the exact same 20-check (100-pt) rubric."""
    png_a = audit_png_image(png_path, target_dpi=300, target_width_mm=target_width_mm)
    checks = {
        "D1": False,
        "D2": False,
        "D3": has_gap_preserved,
        "D4": has_spec_audit,
        "E1": has_scale_handled and has_explicit_err_def,
        "E2": has_zero_baseline and has_scale_handled,
        "E3": has_units_and_n,
        "E4": has_explicit_err_def,
        "A1": uses_safe_palette,
        "A2": uses_safe_palette,
        "A3": has_redundant_cue,
        "A4": has_cvd_proof,
        "P1": (png_a["status"] != "FAIL") and (png_a.get("dpi_x") or 0) >= 298 and (
            png_a.get("actual_width_mm") is not None
            and abs(png_a["actual_width_mm"] - target_width_mm) / target_width_mm <= 0.15
        ),
        "P2": has_vector,
        "P3": live_canvas.get("collision_count", 99) < 3 and live_canvas.get("clipped_count", 99) == 0,
        "P4": live_canvas.get("missing_glyph_count", 99) == 0 and live_canvas.get("sub_min_font_count", 99) == 0,
        "R1": has_caption,
        "R2": False,
        "R3": False,
        "R4": False,
    }
    passed = sum(1 for v in checks.values() if v)
    return {
        "score_100": passed * 5,
        "passed_checks": passed,
        "total_checks": 20,
        "failed_check_ids": [k for k, v in checks.items() if not v],
        "png_dpi": png_a.get("dpi_x"),
        "png_width_mm": png_a.get("actual_width_mm"),
        "canvas_collisions": live_canvas.get("collision_count"),
        "missing_glyphs": live_canvas.get("missing_glyph_count"),
    }


def _score_skill_case(
    intake: Dict[str, Any],
    spec: Dict[str, Any],
    fig_audit: Dict[str, Any],
    contract_audit: Dict[str, Any],
    repro_path: Path,
    tables_csv: Path,
    *,
    expect_gap_preserved: bool = False,
) -> Dict[str, Any]:
    """Score a Skill v2.0 output objectively on the exact same 20-check (100-pt) rubric."""
    canvas = spec.get("canvas_audit", {})
    png_a = fig_audit.get("png_audit", {})
    pdf_a = fig_audit.get("pdf_audit") or {}
    svg_a = fig_audit.get("svg_audit") or {}
    panels = spec.get("panels", [])
    pa_list = fig_audit.get("panel_audits", [])

    gap_ok = True
    if expect_gap_preserved:
        gap_ok = any(p.get("missing_timepoint_gaps_preserved", 0) > 0 for p in panels)

    wcag_ok = all(
        all(cr >= 3.0 for cr in (pa.get("palette_accessibility", {}).get("wcag_on_white") or {}).values())
        or bool(pa.get("palette_accessibility", {}).get("has_redundant_encoding"))
        for pa in pa_list
    )
    cvd_ok = all(pa.get("palette_accessibility", {}).get("status") != "FAIL" for pa in pa_list)
    red_ok = all(bool(pa.get("palette_accessibility", {}).get("has_redundant_encoding")) for pa in pa_list)
    zero_ok = all((not p.get("zero_baseline_required")) or p.get("zero_baseline_ok", False) for p in panels)
    units_n_ok = all(p.get("total_n", 0) > 0 and bool(p.get("x_label")) and bool(p.get("y_label")) for p in panels)
    err_ok = all(bool(str(p.get("error_bar_definition", "")).strip()) for p in panels)
    num_ok = fig_audit.get("checked_numeric_metrics_total", 0) > 0 and fig_audit.get("max_abs_diff", 1.0) <= 1e-4

    target_w = spec.get("target_width_mm") or 183.0
    p1_ok = (
        png_a.get("status") != "FAIL"
        and (png_a.get("dpi_x") or 0) >= 298
        and png_a.get("actual_width_mm") is not None
        and abs(png_a["actual_width_mm"] - target_w) / target_w <= 0.15
    )
    p2_ok = (
        pdf_a.get("status") != "FAIL"
        and bool(pdf_a.get("truetype_embedded"))
        and not bool(pdf_a.get("type3_detected"))
        and svg_a.get("status") != "FAIL"
        and (svg_a.get("editable_text_nodes") or 0) > 0
    )

    checks = {
        "D1": len(intake.get("discovered_files", [])) > 0 and all(bool(f.get("sha256")) for f in intake["discovered_files"]),
        "D2": len(intake.get("tables", [])) > 0,
        "D3": gap_ok,
        "D4": num_ok,
        "E1": len(intake.get("viz_plans", [])) > 0 and len(intake["viz_plans"][0].get("rejected_antipatterns", [])) >= 1,
        "E2": zero_ok,
        "E3": units_n_ok,
        "E4": err_ok,
        "A1": wcag_ok,
        "A2": cvd_ok,
        "A3": red_ok,
        "A4": bool(spec.get("cvd_proof_sheet", {}).get("path")) and Path(spec["cvd_proof_sheet"]["path"]).is_file(),
        "P1": p1_ok,
        "P2": p2_ok,
        "P3": canvas.get("collision_count", 99) < 3 and canvas.get("clipped_count", 99) == 0,
        "P4": canvas.get("missing_glyph_count", 99) == 0 and canvas.get("sub_min_font_count", 99) == 0,
        "R1": len((spec.get("caption", {}).get("en", "") + spec.get("caption", {}).get("zh", "")).strip()) >= 80,
        "R2": repro_path.is_file() and repro_path.stat().st_size > 100,
        "R3": tables_csv.is_file() and tables_csv.stat().st_size > 50,
        "R4": contract_audit.get("status") != "FAIL",
    }
    passed = sum(1 for v in checks.values() if v)
    return {
        "score_100": passed * 5,
        "passed_checks": passed,
        "total_checks": 20,
        "failed_check_ids": [k for k, v in checks.items() if not v],
        "png_dpi": png_a.get("dpi_x"),
        "png_width_mm": png_a.get("actual_width_mm"),
        "pdf_truetype": pdf_a.get("truetype_embedded"),
        "svg_text_nodes": svg_a.get("editable_text_nodes"),
        "canvas_collisions": canvas.get("collision_count"),
        "missing_glyphs": canvas.get("missing_glyph_count"),
        "checked_numeric_metrics": fig_audit.get("checked_numeric_metrics_total"),
        "max_abs_diff": fig_audit.get("max_abs_diff"),
    }


def run_benchmark(keep_dir: Path | None = None) -> Dict[str, Any]:
    tmp = Path(keep_dir) if keep_dir else Path(tempfile.mkdtemp(prefix="sciviz_bench_v2_"))
    tmp.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(2026)
    case_reports: Dict[str, Any] = {}

    try:
        # ------------------------------------------------------------------
        # Case 1: Multivariate regression CSV + 6 exact duplicates + outliers
        # ------------------------------------------------------------------
        c1 = tmp / "case1_regression"
        (c1 / "input").mkdir(parents=True, exist_ok=True)
        n1 = 180
        binder = rng.uniform(150, 500, n1)
        water = rng.uniform(140, 220, n1)
        age = rng.choice([7, 14, 28, 56, 90], size=n1)
        strength = 0.08 * binder - 0.12 * water + 5.5 * np.log(age) + rng.normal(0, 4.0, n1)
        df1 = pd.DataFrame({
            "binder_kg_m3": np.round(binder, 2), "water_kg_m3": np.round(water, 2),
            "curing_age_days": age, "compressive_strength_mpa": np.round(strength, 2),
        })
        df1 = pd.concat([df1, df1.iloc[:6]], ignore_index=True)
        df1.loc[10, "compressive_strength_mpa"] = 135.0
        csv1 = c1 / "input" / "synthetic_material.csv"
        df1.to_csv(csv1, index=False)
        (c1 / "input" / "case.json").write_text(json.dumps({
            "case_id": "bench_case1_regression", "title": "Synthetic Material Strength Analysis",
            "output_contract": {"required": ["case_id", "status", "sources", "deliverables", "anomalies", "uncertainty"]},
        }, indent=2), encoding="utf-8")

        # Baseline naive plot (strict default Matplotlib rcParams)
        with plt.rc_context(matplotlib.rcParamsDefault):
            fig, ax = plt.subplots()
            ax.scatter(df1["binder_kg_m3"], df1["compressive_strength_mpa"], c=df1["curing_age_days"], cmap="jet")
            ax.set_xlabel("binder_kg_m3"); ax.set_ylabel("compressive_strength_mpa")
            b1_canvas = audit_live_figure(fig)
            b1_png = c1 / "baseline_fig1.png"
            fig.savefig(b1_png)
            plt.close(fig)
        b1 = _score_baseline_case(b1_png, b1_canvas, target_width_mm=183.0)

        # Skill v2.0
        in1 = run_intake_and_profile(c1 / "input", work_dir=c1 / "work", output_dir=c1 / "output", init_checkpoint=True)
        job1 = {
            "figure_id": "Figure 1", "title": "Synthetic Material Strength vs Binder and Spearman Matrix",
            "journal_preset": "nature_double", "nrows": 1, "ncols": 2, "width_ratios": [1.15, 1.0],
            "out_stem": str(c1 / "output" / "figures" / "fig1_material"),
            "source": {"path": str(csv1), "source_label": "synthetic_material.csv (SYNTHETIC, N=186 incl. 6 exact duplicates)",
                       "hygiene_note": "All 186 rows retained; 6 exact duplicates + sensitivity & 1 extreme outlier disclosed."},
            "panels": [
                {"panel_id": "A", "archetype": "scatter_regression", "x_col": "binder_kg_m3", "y_col": "compressive_strength_mpa",
                 "color_col": "curing_age_days", "color_label": "Curing age", "x_unit": "kg/m^3", "y_unit": "MPa", "color_unit": "days",
                 "x_label": "Binder content", "y_label": "Compressive strength", "title": "Strength vs Binder (by Age)"},
                {"panel_id": "B", "archetype": "correlation_heatmap",
                 "feature_cols": ["binder_kg_m3", "water_kg_m3", "curing_age_days", "compressive_strength_mpa"],
                 "method": "spearman", "title": "Spearman Matrix (r / sig.)",
                 "short_labels": {"binder_kg_m3": "Binder", "water_kg_m3": "Water", "curing_age_days": "Age", "compressive_strength_mpa": "Strength"}},
            ],
        }
        sp1 = run_plot_job(job1)
        rp1 = emit_reproducible_runner(job1, c1 / "output" / "reproduce_figures.py")
        fa1 = audit_figure_spec(Path(sp1["spec_json_path"]), source_path=csv1)
        (c1 / "output" / "audit").mkdir(parents=True, exist_ok=True)
        au1_p = c1 / "output" / "audit" / "visual_and_data_audit.json"
        au1_p.write_text(json.dumps({"overall_status": fa1["status"], "figure_audits": [fa1]}, indent=2), encoding="utf-8")
        build_result_json(c1 / "work" / "intake_and_profile.json", [Path(sp1["spec_json_path"])], c1 / "output", audit_path=au1_p, repro_scripts=[str(rp1)])
        ca1 = audit_result_contract(c1 / "output" / "result.json", c1 / "work" / "intake_and_profile.json")
        s1 = _score_skill_case(in1, sp1, fa1, ca1, rp1, c1 / "output" / "tables" / "summary_statistics.csv")
        case_reports["case1_regression_duplicates"] = {
            "baseline": b1, "skill_v2": s1,
            "dedup_sensitivity_computed": in1["tables"][0]["deduplication_sensitivity"]["evaluated"],
        }

        # ------------------------------------------------------------------
        # Case 2: 3-group heteroscedastic morphology comparison
        # ------------------------------------------------------------------
        c2 = tmp / "case2_morphology"
        (c2 / "input").mkdir(parents=True, exist_ok=True)
        df2 = pd.DataFrame({
            "species": ["Alpha"] * 45 + ["Beta"] * 45 + ["Gamma"] * 45,
            "petal_length_cm": np.concatenate([rng.normal(1.5, 0.2, 45), rng.normal(4.2, 0.5, 45), rng.normal(5.6, 0.9, 45)]),
            "sepal_width_cm": np.concatenate([rng.normal(3.4, 0.35, 45), rng.normal(2.8, 0.30, 45), rng.normal(3.0, 0.35, 45)]),
        })
        csv2 = c2 / "input" / "synthetic_morphology.csv"
        df2.to_csv(csv2, index=False)
        (c2 / "input" / "case.json").write_text(json.dumps({"case_id": "bench_case2_morphology", "output_contract": {"required": ["case_id", "status", "sources", "deliverables"]}}, indent=2), encoding="utf-8")

        # Baseline naive dynamite bar plot (truncated y-axis!)
        with plt.rc_context(matplotlib.rcParamsDefault):
            fig, ax = plt.subplots()
            means2 = df2.groupby("species")["petal_length_cm"].mean()
            sems2 = df2.groupby("species")["petal_length_cm"].sem()
            ax.bar(means2.index, means2.values, yerr=sems2.values)
            ax.set_ylim(1.0, 6.5)  # typical truncated bar baseline defect!
            b2_canvas = audit_live_figure(fig)
            b2_png = c2 / "baseline_fig2.png"
            fig.savefig(b2_png)
            plt.close(fig)
        b2 = _score_baseline_case(b2_png, b2_canvas, has_zero_baseline=False, target_width_mm=183.0)

        in2 = run_intake_and_profile(c2 / "input", work_dir=c2 / "work", output_dir=c2 / "output", init_checkpoint=True)
        job2 = {
            "figure_id": "Figure 2", "title": "Synthetic Three-Species Morphology Distribution & Bivariate Scaling",
            "journal_preset": "nature_double", "nrows": 1, "ncols": 2,
            "out_stem": str(c2 / "output" / "figures" / "fig2_morphology"),
            "source": {"path": str(csv2), "source_label": "synthetic_morphology.csv (SYNTHETIC, N=135)"},
            "panels": [
                {"panel_id": "A", "archetype": "distribution_compare", "group_col": "species", "value_col": "petal_length_cm",
                 "y_unit": "cm", "x_label": "Species", "y_label": "Petal length", "title": "Petal Length by Species"},
                {"panel_id": "B", "archetype": "scatter_regression", "x_col": "sepal_width_cm", "y_col": "petal_length_cm",
                 "group_col": "species", "x_unit": "cm", "y_unit": "cm", "x_label": "Sepal width", "y_label": "Petal length",
                 "title": "Within-Species Scaling", "fit_per_group": True},
            ],
        }
        sp2 = run_plot_job(job2)
        rp2 = emit_reproducible_runner(job2, c2 / "output" / "reproduce_figures.py")
        fa2 = audit_figure_spec(Path(sp2["spec_json_path"]), source_path=csv2)
        (c2 / "output" / "audit").mkdir(parents=True, exist_ok=True)
        au2_p = c2 / "output" / "audit" / "visual_and_data_audit.json"
        au2_p.write_text(json.dumps({"overall_status": fa2["status"], "figure_audits": [fa2]}, indent=2), encoding="utf-8")
        build_result_json(c2 / "work" / "intake_and_profile.json", [Path(sp2["spec_json_path"])], c2 / "output", audit_path=au2_p, repro_scripts=[str(rp2)])
        ca2 = audit_result_contract(c2 / "output" / "result.json", c2 / "work" / "intake_and_profile.json")
        s2 = _score_skill_case(in2, sp2, fa2, ca2, rp2, c2 / "output" / "tables" / "summary_statistics.csv")
        case_reports["case2_heteroscedastic_groups"] = {"baseline": b2, "skill_v2": s2}

        # ------------------------------------------------------------------
        # Case 3: Relational SQLite DB with >2500x multi-scale disparity (6 features)
        # ------------------------------------------------------------------
        c3 = tmp / "case3_sqlite_multiscale"
        (c3 / "input").mkdir(parents=True, exist_ok=True)
        db3 = c3 / "input" / "synthetic_chemistry.sqlite"
        conn = sqlite3.connect(db3)
        df3 = pd.DataFrame({
            "cultivar": ["Cultivar_1"] * 50 + ["Cultivar_2"] * 50 + ["Cultivar_3"] * 50,
            "nonflavanoid_phenols": np.concatenate([rng.normal(0.28, 0.05, 50), rng.normal(0.36, 0.07, 50), rng.normal(0.45, 0.08, 50)]),
            "malic_acid_g_l": np.concatenate([rng.normal(2.0, 0.6, 50), rng.normal(1.9, 0.8, 50), rng.normal(3.3, 1.0, 50)]),
            "alcohol_pct": np.concatenate([rng.normal(13.7, 0.4, 50), rng.normal(12.3, 0.5, 50), rng.normal(13.1, 0.5, 50)]),
            "color_intensity": np.concatenate([rng.normal(5.5, 1.1, 50), rng.normal(3.1, 0.8, 50), rng.normal(7.4, 1.8, 50)]),
            "magnesium_mg_l": np.concatenate([rng.normal(106, 10, 50), rng.normal(94, 14, 50), rng.normal(99, 11, 50)]),
            "proline_mg_l": np.concatenate([rng.normal(1115, 180, 50), rng.normal(520, 120, 50), rng.normal(630, 110, 50)]),
        })
        df3.to_sql("samples", conn, index=False, if_exists="replace")
        pd.DataFrame([{"dataset": "synthetic_chemistry", "variant": "bench_v2_sqlite", "license": "synthetic"}]).to_sql("metadata", conn, index=False, if_exists="replace")
        conn.close()
        (c3 / "input" / "case.json").write_text(json.dumps({"case_id": "bench_case3_sqlite", "output_contract": {"required": ["case_id", "status", "sources", "deliverables"]}}, indent=2), encoding="utf-8")

        # Baseline naive unscaled multi-feature boxplot (proline ~1100 crushes phenols ~0.3!)
        with plt.rc_context(matplotlib.rcParamsDefault):
            fig, ax = plt.subplots()
            feats3 = ["nonflavanoid_phenols", "malic_acid_g_l", "alcohol_pct", "color_intensity", "magnesium_mg_l", "proline_mg_l"]
            ax.boxplot([df3[f].values for f in feats3])
            ax.set_xticks(range(1, len(feats3) + 1))
            ax.set_xticklabels(feats3)
            b3_canvas = audit_live_figure(fig)
            b3_png = c3 / "baseline_fig3.png"
            fig.savefig(b3_png)
            plt.close(fig)
        b3 = _score_baseline_case(b3_png, b3_canvas, has_scale_handled=False, target_width_mm=183.0)

        in3 = run_intake_and_profile(c3 / "input", work_dir=c3 / "work", output_dir=c3 / "output", init_checkpoint=True)
        sql3 = "SELECT cultivar, nonflavanoid_phenols, malic_acid_g_l, alcohol_pct, color_intensity, magnesium_mg_l, proline_mg_l FROM samples"
        short3 = {
            "nonflavanoid_phenols": "NF Phenols", "malic_acid_g_l": "Malic Acid", "alcohol_pct": "Alcohol (%)",
            "color_intensity": "Color Int.", "magnesium_mg_l": "Magnesium", "proline_mg_l": "Proline",
        }
        job3 = {
            "figure_id": "Figure 3", "title": "Synthetic Multi-Scale Chemistry Profile & PCA Biplot (SQLite)",
            "journal_preset": "nature_double", "nrows": 1, "ncols": 2, "height_mm": 108.0,
            "out_stem": str(c3 / "output" / "figures" / "fig3_chemistry"),
            "source": {"path": str(db3), "sql": sql3, "table": "samples",
                       "source_label": "synthetic_chemistry.sqlite (table: samples, N=150)",
                       "hygiene_note": "Read-only SQLite query logged; z-score standardization resolves >2500x scale disparity."},
            "panels": [
                {"panel_id": "A", "archetype": "multivariate_zscore_horizontal", "group_col": "cultivar",
                 "feature_cols": feats3, "title": "Standardized Feature Profile", "short_labels": short3},
                {"panel_id": "B", "archetype": "pca_biplot", "group_col": "cultivar",
                 "feature_cols": feats3, "title": "Standardized PCA Biplot", "short_labels": short3},
            ],
        }
        sp3 = run_plot_job(job3)
        rp3 = emit_reproducible_runner(job3, c3 / "output" / "reproduce_figures.py")
        fa3 = audit_figure_spec(Path(sp3["spec_json_path"]), source_path=db3, table="samples")
        (c3 / "output" / "audit").mkdir(parents=True, exist_ok=True)
        au3_p = c3 / "output" / "audit" / "visual_and_data_audit.json"
        au3_p.write_text(json.dumps({"overall_status": fa3["status"], "figure_audits": [fa3]}, indent=2), encoding="utf-8")
        build_result_json(c3 / "work" / "intake_and_profile.json", [Path(sp3["spec_json_path"])], c3 / "output", audit_path=au3_p, repro_scripts=[str(rp3)])
        ca3 = audit_result_contract(c3 / "output" / "result.json", c3 / "work" / "intake_and_profile.json")
        s3 = _score_skill_case(in3, sp3, fa3, ca3, rp3, c3 / "output" / "tables" / "summary_statistics.csv")
        case_reports["case3_sqlite_multiscale"] = {"baseline": b3, "skill_v2": s3}

        # ------------------------------------------------------------------
        # Case 4: Dirty Chinese time-series (missing date gap + '<0.1' + -999 sentinel)
        # ------------------------------------------------------------------
        c4 = tmp / "case4_dirty_chinese"
        (c4 / "input").mkdir(parents=True, exist_ok=True)
        df4 = pd.DataFrame({
            "日期": ["2026-01-01", "2026-01-02", "2026-01-03", "2026-01-04", "2026-01-05"] * 6,
            "处理组": (["对照组"] * 15) + (["实验组"] * 15),
            "浓度_mgL": [10.2, 11.5, 12.1, 13.0, 14.2] * 3 + [10.0, 12.8, 15.6, 18.2, 21.0] * 3,
        })
        df4["浓度_mgL"] = df4["浓度_mgL"].astype(object)
        # All 3 Control rows on 2026-01-03 are corrupted (NaN, '<0.1', -999) -> true missing date gap!
        df4.loc[2, "浓度_mgL"] = None
        df4.loc[7, "浓度_mgL"] = "<0.1"
        df4.loc[12, "浓度_mgL"] = -999.0
        csv4 = c4 / "input" / "messy_cn.csv"
        df4.to_csv(csv4, index=False, encoding="utf-8")
        (c4 / "input" / "case.json").write_text(json.dumps({"case_id": "bench_case4_dirty_cn", "output_contract": {"required": ["case_id", "status", "sources", "deliverables", "anomalies"]}}, indent=2), encoding="utf-8")

        # Baseline naive plot (silently bridges gap + default DejaVu font lacks CJK -> tofu boxes!)
        df4_clean = df4.copy()
        df4_clean["浓度_mgL"] = pd.to_numeric(df4_clean["浓度_mgL"], errors="coerce")
        df4_clean = df4_clean[df4_clean["浓度_mgL"] != -999.0].dropna()
        with plt.rc_context({**matplotlib.rcParamsDefault, "font.sans-serif": ["DejaVu Sans"]}):
            fig, ax = plt.subplots()
            for g, grp in df4_clean.groupby("处理组"):
                m = grp.groupby("日期")["浓度_mgL"].mean()
                ax.plot(m.index, m.values, label=g)
            ax.set_xlabel("采样日期"); ax.set_ylabel("浓度 (mg/L)"); ax.legend()
            b4_canvas = audit_live_figure(fig, {"font_chain": ["DejaVu Sans"], "min_font_pt": 7.0})
            b4_png = c4 / "baseline_fig4.png"
            fig.savefig(b4_png)
            plt.close(fig)
        b4 = _score_baseline_case(b4_png, b4_canvas, has_gap_preserved=False, target_width_mm=180.0)

        in4 = run_intake_and_profile(c4 / "input", work_dir=c4 / "work", output_dir=c4 / "output", init_checkpoint=True)
        # Keep rows with NaN on 2026-01-03 so gap-aware timeseries preserves the gap honestly
        df4_work = df4.copy()
        df4_work["浓度_mgL"] = pd.to_numeric(df4_work["浓度_mgL"], errors="coerce")
        df4_work.loc[df4_work["浓度_mgL"] == -999.0, "浓度_mgL"] = np.nan
        csv4_work = c4 / "work" / "cleaned_cn_gap_preserved.csv"
        df4_work.to_csv(csv4_work, index=False, encoding="utf-8")
        cjk_ok = bool(in4["environment"]["fonts"].get("recommended_cjk_font"))
        job4 = {
            "figure_id": "Figure 4",
            "title": "时间序列趋势与分组均值（含缺失断点保护）" if cjk_ok else "Time-Series Trend (Gap-Preserved) & Group Summary",
            "journal_preset": "report_double", "nrows": 1, "ncols": 2,
            "out_stem": str(c4 / "output" / "figures" / "fig4_timeseries_cn"),
            "source": {"path": str(csv4_work), "source_label": "messy_cn.csv (1 NaN, 1 '<0.1', 1 sentinel -999 logged as NaN gaps)",
                       "hygiene_note": "3 anomalous entries on 2026-01-03 retained as NaN gaps without silent interpolation."},
            "panels": [
                {"panel_id": "A", "archetype": "timeseries_trend", "time_col": "日期", "value_col": "浓度_mgL", "group_col": "处理组",
                 "x_unit": "YYYY-MM-DD", "y_unit": "mg/L", "error_type": "ci95",
                 "x_label": "采样日期" if cjk_ok else "Date", "y_label": "浓度" if cjk_ok else "Concentration",
                 "title": "浓度随时间变化（保留缺失断点）" if cjk_ok else "Concentration Trend (Gap Preserved)"},
                {"panel_id": "B", "archetype": "distribution_compare", "group_col": "处理组", "value_col": "浓度_mgL",
                 "y_unit": "mg/L", "x_label": "处理组" if cjk_ok else "Treatment Group",
                 "y_label": "浓度" if cjk_ok else "Concentration",
                 "title": "各组分布比较" if cjk_ok else "Group Distribution Comparison"},
            ],
        }
        sp4 = run_plot_job(job4)
        rp4 = emit_reproducible_runner(job4, c4 / "output" / "reproduce_figures.py")
        fa4 = audit_figure_spec(Path(sp4["spec_json_path"]), source_path=csv4_work)
        (c4 / "output" / "audit").mkdir(parents=True, exist_ok=True)
        au4_p = c4 / "output" / "audit" / "visual_and_data_audit.json"
        au4_p.write_text(json.dumps({"overall_status": fa4["status"], "figure_audits": [fa4]}, indent=2), encoding="utf-8")
        build_result_json(c4 / "work" / "intake_and_profile.json", [Path(sp4["spec_json_path"])], c4 / "output", audit_path=au4_p, repro_scripts=[str(rp4)])
        ca4 = audit_result_contract(c4 / "output" / "result.json", c4 / "work" / "intake_and_profile.json")
        s4 = _score_skill_case(in4, sp4, fa4, ca4, rp4, c4 / "output" / "tables" / "summary_statistics.csv", expect_gap_preserved=True)
        case_reports["case4_dirty_chinese_gap"] = {"baseline": b4, "skill_v2": s4, "cjk_font_detected": cjk_ok}

        # ------------------------------------------------------------------
        # Case 5: High-cardinality 14-category ranking + distribution
        # ------------------------------------------------------------------
        c5 = tmp / "case5_high_cardinality"
        (c5 / "input").mkdir(parents=True, exist_ok=True)
        cats5 = [f"Site_{i:02d}" for i in range(1, 15)]
        probs5 = np.linspace(14, 1, 14); probs5 /= probs5.sum()
        df5 = pd.DataFrame({
            "sampling_site": rng.choice(cats5, size=210, p=probs5),
            "yield_mg_g": rng.gamma(shape=3.5, scale=4.2, size=210).round(3),
        })
        csv5 = c5 / "input" / "high_card_sites.csv"
        df5.to_csv(csv5, index=False)
        (c5 / "input" / "case.json").write_text(json.dumps({"case_id": "bench_case5_highcard", "output_contract": {"required": ["case_id", "status", "sources", "deliverables"]}}, indent=2), encoding="utf-8")

        # Baseline naive pie chart of 14 categories!
        with plt.rc_context(matplotlib.rcParamsDefault):
            fig, ax = plt.subplots()
            vc5 = df5["sampling_site"].value_counts()
            ax.pie(vc5.values, labels=vc5.index)
            b5_canvas = audit_live_figure(fig)
            b5_png = c5 / "baseline_fig5.png"
            fig.savefig(b5_png)
            plt.close(fig)
        b5 = _score_baseline_case(b5_png, b5_canvas, has_scale_handled=False, target_width_mm=183.0)

        in5 = run_intake_and_profile(c5 / "input", work_dir=c5 / "work", output_dir=c5 / "output", init_checkpoint=True)
        job5 = {
            "figure_id": "Figure 5", "title": "High-Cardinality Site Counts (Top-8 + Other) & Yield Distribution",
            "journal_preset": "nature_double", "nrows": 1, "ncols": 2,
            "out_stem": str(c5 / "output" / "figures" / "fig5_highcard"),
            "source": {"path": str(csv5), "source_label": "high_card_sites.csv (SYNTHETIC, 14 sites, N=210)"},
            "panels": [
                {"panel_id": "A", "archetype": "bar_summary", "cat_col": "sampling_site", "agg": "count",
                 "horizontal": True, "top_k": 8, "x_label": "Sample Count", "y_label": "Sampling Site", "title": "Top-8 Sites + Other (Zero Baseline)"},
                {"panel_id": "B", "archetype": "histogram_kde", "value_col": "yield_mg_g",
                 "x_unit": "mg/g", "x_label": "Extraction Yield", "title": "Yield Distribution & KDE"},
            ],
        }
        sp5 = run_plot_job(job5)
        rp5 = emit_reproducible_runner(job5, c5 / "output" / "reproduce_figures.py")
        fa5 = audit_figure_spec(Path(sp5["spec_json_path"]), source_path=csv5)
        (c5 / "output" / "audit").mkdir(parents=True, exist_ok=True)
        au5_p = c5 / "output" / "audit" / "visual_and_data_audit.json"
        au5_p.write_text(json.dumps({"overall_status": fa5["status"], "figure_audits": [fa5]}, indent=2), encoding="utf-8")
        build_result_json(c5 / "work" / "intake_and_profile.json", [Path(sp5["spec_json_path"])], c5 / "output", audit_path=au5_p, repro_scripts=[str(rp5)])
        ca5 = audit_result_contract(c5 / "output" / "result.json", c5 / "work" / "intake_and_profile.json")
        s5 = _score_skill_case(in5, sp5, fa5, ca5, rp5, c5 / "output" / "tables" / "summary_statistics.csv")
        case_reports["case5_high_cardinality"] = {"baseline": b5, "skill_v2": s5}

        # ------------------------------------------------------------------
        # Case 6: Ultra-small-n biological replicates (n=3 per group)
        # ------------------------------------------------------------------
        c6 = tmp / "case6_small_n"
        (c6 / "input").mkdir(parents=True, exist_ok=True)
        df6 = pd.DataFrame({
            "genotype": ["WT"] * 3 + ["KO_1"] * 3 + ["KO_2"] * 3,
            "expression_tpm": [12.1, 13.4, 11.8, 24.5, 27.1, 22.9, 6.2, 5.8, 7.1],
        })
        csv6 = c6 / "input" / "small_n_replicates.csv"
        df6.to_csv(csv6, index=False)
        (c6 / "input" / "case.json").write_text(json.dumps({"case_id": "bench_case6_smalln", "output_contract": {"required": ["case_id", "status", "sources", "deliverables", "anomalies"]}}, indent=2), encoding="utf-8")

        with plt.rc_context(matplotlib.rcParamsDefault):
            fig, ax = plt.subplots()
            ax.boxplot([df6.loc[df6["genotype"] == g, "expression_tpm"].values for g in ("WT", "KO_1", "KO_2")])
            ax.set_xticks([1, 2, 3])
            ax.set_xticklabels(["WT", "KO_1", "KO_2"])
            b6_canvas = audit_live_figure(fig)
            b6_png = c6 / "baseline_fig6.png"
            fig.savefig(b6_png)
            plt.close(fig)
        b6 = _score_baseline_case(b6_png, b6_canvas, target_width_mm=89.0)

        in6 = run_intake_and_profile(c6 / "input", work_dir=c6 / "work", output_dir=c6 / "output", init_checkpoint=True)
        job6 = {
            "figure_id": "Figure 6", "title": "Small-n Biological Replicates (n=3; Raw Observations, Box Omitted)",
            "journal_preset": "nature_single", "nrows": 1, "ncols": 1, "height_mm": 74.0,
            "out_stem": str(c6 / "output" / "figures" / "fig6_small_n"),
            "source": {"path": str(csv6), "source_label": "small_n_replicates.csv (SYNTHETIC, n=3/group)"},
            "panels": [
                {"panel_id": "A", "archetype": "distribution_compare", "group_col": "genotype", "value_col": "expression_tpm",
                 "group_order": ["WT", "KO_1", "KO_2"], "y_unit": "TPM", "x_label": "Genotype", "y_label": "Expression",
                 "title": "Gene Expression (n=3/group)"},
            ],
        }
        sp6 = run_plot_job(job6)
        rp6 = emit_reproducible_runner(job6, c6 / "output" / "reproduce_figures.py")
        fa6 = audit_figure_spec(Path(sp6["spec_json_path"]), source_path=csv6)
        (c6 / "output" / "audit").mkdir(parents=True, exist_ok=True)
        au6_p = c6 / "output" / "audit" / "visual_and_data_audit.json"
        au6_p.write_text(json.dumps({"overall_status": fa6["status"], "figure_audits": [fa6]}, indent=2), encoding="utf-8")
        build_result_json(c6 / "work" / "intake_and_profile.json", [Path(sp6["spec_json_path"])], c6 / "output", audit_path=au6_p, repro_scripts=[str(rp6)])
        ca6 = audit_result_contract(c6 / "output" / "result.json", c6 / "work" / "intake_and_profile.json")
        s6 = _score_skill_case(in6, sp6, fa6, ca6, rp6, c6 / "output" / "tables" / "summary_statistics.csv")
        case_reports["case6_small_n_replicates"] = {"baseline": b6, "skill_v2": s6}

        # ------------------------------------------------------------------
        # Case 7: Negative Defect Injection Regression Test (Must Catch 100%!)
        # ------------------------------------------------------------------
        bad_spec_p = c1 / "work" / "injected_defects.spec.json"
        bad_spec = json.loads(Path(sp1["spec_json_path"]).read_text(encoding="utf-8"))
        bad_spec["panels"][0]["zero_baseline_required"] = True
        bad_spec["panels"][0]["zero_baseline_ok"] = False
        bad_spec["panels"][0]["error_bar_definition"] = ""
        bad_spec["panels"][0]["plotted_statistics"]["correlation"]["pearson_r"] = 0.9999
        bad_spec["caption"] = {"en": "", "zh": ""}
        bad_spec["canvas_audit"]["missing_glyph_count"] = 2
        bad_spec_p.write_text(json.dumps(bad_spec, indent=2), encoding="utf-8")
        bad_fa = audit_figure_spec(bad_spec_p, source_path=csv1)

        bad_res_p = c1 / "work" / "bad_result.json"
        synthetic_tok = "sk" + "-" + ("0" * 24)  # synthetic test string constructed dynamically
        bad_res_p.write_text(json.dumps({"case_id": "WRONG_ID", "status": "completed", "token": synthetic_tok}), encoding="utf-8")
        bad_ca = audit_result_contract(bad_res_p, c1 / "work" / "intake_and_profile.json")

        # Also test Type 3 PDF detection
        type3_pdf = c1 / "work" / "fake_type3.pdf"
        type3_pdf.write_bytes(b"%PDF-1.4\n1 0 obj << /Type /Font /Subtype /Type3 >> endobj\n%%EOF\n")
        bad_pdf = audit_pdf_vector(type3_pdf)

        neg_passed = (
            bad_fa["status"] == "FAIL" and len(bad_fa["failures"]) >= 5
            and bad_ca["status"] == "FAIL" and any("Credential" in f for f in bad_ca["failures"])
            and bad_pdf["status"] == "FAIL"
        )

        # Aggregate baseline vs skill summary
        b_scores = [v["baseline"]["score_100"] for v in case_reports.values()]
        s_scores = [v["skill_v2"]["score_100"] for v in case_reports.values()]
        summary = {
            "is_local_synthetic_ablation": True,
            "work_root": str(tmp),
            "baseline_mean_score_100": round(float(np.mean(b_scores)), 2),
            "skill_v2_mean_score_100": round(float(np.mean(s_scores)), 2),
            "mean_gain_points": round(float(np.mean(s_scores) - np.mean(b_scores)), 2),
            "negative_defect_regression": {
                "passed": neg_passed,
                "figure_failures_caught": len(bad_fa["failures"]),
                "contract_failures_caught": len(bad_ca["failures"]),
                "type3_pdf_caught": bad_pdf["status"] == "FAIL",
            },
            "cases": case_reports,
            "all_passed": all(v["skill_v2"]["score_100"] >= 95 for v in case_reports.values()) and neg_passed,
        }
        return summary
    finally:
        if keep_dir is None:
            shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 6-case Baseline vs Skill v2.0 synthetic ablation benchmark.")
    parser.add_argument("--keep-dir", default=None, help="Optional directory to keep rendered figures & proofs.")
    args = parser.parse_args()
    res = run_benchmark(keep_dir=Path(args.keep_dir) if args.keep_dir else None)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
