#!/usr/bin/env python3
"""Stage 4: Automated scientific integrity, source-to-figure consistency, accessibility,
publication-export, and Harbor output_contract auditor.

Checks performed:
1. Export integrity: verifies PNG/SVG/PDF exist, non-empty, valid headers, PNG DPI >= target (300),
   and physical width aligns with target journal column width;
2. Perceptual accessibility (Machado 2009 severity=1.0 linearized-sRGB CVD simulation for
   Deuteranopia, Protanopia, Tritanopia + Rec.709 Grayscale -> D65 CIELAB Delta-E76 pairwise
   discriminability + redundant encoding verification);
3. Pixel readability (via Pillow + NumPy when installed, with pure-stdlib PNG header fallback):
   blank/over-dense ink ratio, white print canvas check, and 2px border-clipping detection;
4. Scientific & source-to-figure consistency: axis labels/units, zero-baseline on bars, explicit
   error-bar definition, sample sizes n, standalone caption presence, and exact recomputation of
   plotted statistics against the original CSV/SQLite source within numeric tolerance (1e-5);
5. Harbor output_contract & secret hygiene: checks result.json required fields, case_id, referenced
   paths, honest status/sources/anomalies/uncertainty/change_records, and zero leaked API keys.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

try:
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None

MM_PER_INCH = 25.4

# Machado, Oliveira & Fernandes (2009) severity 1.0 linearized-sRGB matrices
CVD_MATRICES: Dict[str, np.ndarray] = {
    "normal": np.eye(3, dtype=float),
    "deuteranopia": np.array(
        [
            [0.367322, 0.860646, -0.227968],
            [0.280085, 0.672501, 0.047413],
            [-0.011820, 0.042940, 0.968881],
        ],
        dtype=float,
    ),
    "protanopia": np.array(
        [
            [0.152286, 1.052583, -0.204868],
            [0.114503, 0.786281, 0.099216],
            [-0.003882, -0.048116, 1.051998],
        ],
        dtype=float,
    ),
    "tritanopia": np.array(
        [
            [1.255528, -0.076749, -0.178779],
            [-0.078411, 0.930809, 0.147602],
            [0.004733, 0.691367, 0.303900],
        ],
        dtype=float,
    ),
    "grayscale": np.array(
        [
            [0.2126, 0.7152, 0.0722],
            [0.2126, 0.7152, 0.0722],
            [0.2126, 0.7152, 0.0722],
        ],
        dtype=float,
    ),
}

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"asp_[A-Za-z0-9_-]{16,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}"),
]


# ---------------------------------------------------------------------------
# Colorimetry: Hex -> Linear sRGB -> CVD -> XYZ (D65) -> CIELAB -> Delta-E76
# ---------------------------------------------------------------------------

def hex_to_srgb(hex_color: str) -> np.ndarray:
    h = hex_color.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        raise ValueError(f"Invalid hex color: {hex_color}")
    return np.array([int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)], dtype=float) / 255.0


def srgb_to_linear(rgb: np.ndarray) -> np.ndarray:
    return np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)


def linear_rgb_to_lab(lin_rgb: np.ndarray) -> np.ndarray:
    c = np.clip(lin_rgb, 0.0, 1.0)
    # sRGB linear to CIE XYZ (D65)
    M_xyz = np.array(
        [
            [0.4124564, 0.3575761, 0.1804375],
            [0.2126729, 0.7151522, 0.0721750],
            [0.0193339, 0.1191920, 0.9503041],
        ],
        dtype=float,
    )
    xyz = M_xyz @ c
    ref = np.array([0.95047, 1.00000, 1.08883], dtype=float)
    t = xyz / ref
    eps = 216.0 / 24389.0
    kappa = 24389.0 / 27.0
    f = np.where(t > eps, np.cbrt(t), (kappa * t + 16.0) / 116.0)
    L = 116.0 * f[1] - 16.0
    a = 500.0 * (f[0] - f[1])
    b = 200.0 * (f[1] - f[2])
    return np.array([L, a, b], dtype=float)


def audit_palette_accessibility(
    palette_hexes: Sequence[str],
    redundant_encodings: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    unique_hexes: List[str] = []
    for hx in palette_hexes:
        try:
            _ = hex_to_srgb(hx)
            if hx.upper() not in [u.upper() for u in unique_hexes]:
                unique_hexes.append(hx)
        except Exception:
            continue

    if len(unique_hexes) < 2:
        return {
            "evaluated": True,
            "n_colors": len(unique_hexes),
            "status": "PASS",
            "note": "Single-color or continuous colormap; categorical pair distance not required.",
            "min_delta_e": {},
        }

    lin_colors = [srgb_to_linear(hex_to_srgb(h)) for h in unique_hexes]
    min_de: Dict[str, float] = {}
    worst_pairs: Dict[str, List[str]] = {}

    for mode, mat in CVD_MATRICES.items():
        labs = [linear_rgb_to_lab(mat @ c) for c in lin_colors]
        best_min = float("inf")
        pair_hex = ["", ""]
        for i in range(len(labs)):
            for j in range(i + 1, len(labs)):
                de = float(np.linalg.norm(labs[i] - labs[j]))
                if de < best_min:
                    best_min = de
                    pair_hex = [unique_hexes[i], unique_hexes[j]]
        min_de[mode] = round(best_min, 2)
        worst_pairs[mode] = pair_hex

    red = redundant_encodings or {}
    has_redundancy = bool(
        (isinstance(red.get("markers"), list) and len(set(red["markers"])) >= min(len(unique_hexes), 2))
        or (isinstance(red.get("linestyles"), list) and len(set(red["linestyles"])) >= min(len(unique_hexes), 2))
        or (isinstance(red.get("hatches"), list) and len(set(red["hatches"])) >= min(len(unique_hexes), 2))
        or red.get("direct_axis_labels")
        or red.get("numeric_cell_annotations")
    )

    warnings: List[str] = []
    failures: List[str] = []
    if min_de["normal"] < 15.0:
        failures.append(f"Normal vision min Delta-E is {min_de['normal']} (<15) for {worst_pairs['normal']}.")
    for cvd in ("deuteranopia", "protanopia"):
        if min_de[cvd] < 8.0 and not has_redundancy:
            failures.append(f"{cvd} min Delta-E is {min_de[cvd]} (<8) without redundant encoding for {worst_pairs[cvd]}.")
        elif min_de[cvd] < 12.0:
            warnings.append(
                f"{cvd} min Delta-E is {min_de[cvd]} ({worst_pairs[cvd]}); mitigated={has_redundancy} via redundant encoding."
            )
    if min_de["grayscale"] < 10.0 and not has_redundancy:
        warnings.append(
            f"Grayscale luminance Delta-E is {min_de['grayscale']} (<10) without redundant markers/linestyles/hatches."
        )

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "evaluated": True,
        "n_colors": len(unique_hexes),
        "colors": unique_hexes,
        "min_delta_e": min_de,
        "worst_pairs": worst_pairs,
        "has_redundant_encoding": has_redundancy,
        "status": status,
        "warnings": warnings,
        "failures": failures,
    }


# ---------------------------------------------------------------------------
# PNG Header & Pixel Inspection (Pillow + pure-stdlib fallback)
# ---------------------------------------------------------------------------

def parse_png_header_stdlib(png_path: Path) -> Dict[str, Any]:
    data = png_path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return {"valid_png": False, "error": "Invalid PNG signature"}
    pos = 8
    width = height = None
    dpi_x = dpi_y = None
    while pos + 8 <= len(data):
        length, chunk_type = struct.unpack(">I4s", data[pos : pos + 8])
        chunk_data = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if chunk_type == b"IHDR" and len(chunk_data) >= 8:
            width, height = struct.unpack(">II", chunk_data[:8])
        elif chunk_type == b"pHYs" and len(chunk_data) == 9:
            ppu_x, ppu_y, unit = struct.unpack(">IIB", chunk_data)
            if unit == 1:  # meters
                dpi_x = round(ppu_x * 0.0254, 1)
                dpi_y = round(ppu_y * 0.0254, 1)
        elif chunk_type == b"IEND":
            break
    return {
        "valid_png": width is not None and height is not None,
        "width_px": width,
        "height_px": height,
        "dpi_x": dpi_x,
        "dpi_y": dpi_y,
    }


def audit_png_image(
    png_path: Path,
    target_dpi: int = 300,
    target_width_mm: Optional[float] = None,
) -> Dict[str, Any]:
    if not png_path.is_file():
        return {"status": "FAIL", "error": f"PNG file missing: {png_path}"}

    hdr = parse_png_header_stdlib(png_path)
    if not hdr.get("valid_png"):
        return {"status": "FAIL", "error": hdr.get("error", "Invalid PNG")}

    dpi_x = hdr.get("dpi_x")
    dpi_y = hdr.get("dpi_y")
    width_px = hdr["width_px"]
    height_px = hdr["height_px"]

    pixel_checks: Dict[str, Any] = {"pillow_used": False}
    warnings: List[str] = []
    failures: List[str] = []

    if Image is not None:
        with Image.open(png_path) as im:
            rgb = im.convert("RGB")
            if dpi_x is None and "dpi" in im.info:
                d = im.info["dpi"]
                dpi_x, dpi_y = round(float(d[0]), 1), round(float(d[1]), 1)
            arr = np.asarray(rgb, dtype=np.float32) / 255.0
            lum = 0.2126 * arr[:, :, 0] + 0.7152 * arr[:, :, 1] + 0.0722 * arr[:, :, 2]

            # Ink ratio (pixels significantly darker than pure white)
            ink_mask = lum < 0.96
            ink_ratio = float(np.mean(ink_mask))
            dark_ink_exists = bool(np.min(lum) < 0.40)

            # 2-pixel outer edge clipping heuristic
            top_edge = float(np.mean(ink_mask[:2, :]))
            bottom_edge = float(np.mean(ink_mask[-2:, :]))
            left_edge = float(np.mean(ink_mask[:, :2]))
            right_edge = float(np.mean(ink_mask[:, -2:]))
            max_border_ink = max(top_edge, bottom_edge, left_edge, right_edge)

            pixel_checks = {
                "pillow_used": True,
                "ink_ratio": round(ink_ratio, 5),
                "min_luminance": round(float(np.min(lum)), 4),
                "max_luminance": round(float(np.max(lum)), 4),
                "border_ink_ratios": {
                    "top": round(top_edge, 4),
                    "bottom": round(bottom_edge, 4),
                    "left": round(left_edge, 4),
                    "right": round(right_edge, 4),
                },
            }
            if ink_ratio < 0.005:
                failures.append(f"Image appears nearly blank (ink_ratio={ink_ratio:.5f}).")
            elif ink_ratio > 0.85:
                warnings.append(f"Image has very high ink coverage ({ink_ratio:.3f}); check whitespace/background.")
            if not dark_ink_exists:
                warnings.append("No high-contrast dark text/lines found (min_luminance >= 0.40).")
            if max_border_ink > 0.08:
                warnings.append(
                    f"Possible edge clipping detected (border ink ratio={max_border_ink:.3f}); increase pad_inches or margins."
                )

    effective_dpi = dpi_x or target_dpi
    if dpi_x is not None and dpi_x < target_dpi - 2:
        failures.append(f"PNG DPI ({dpi_x}) is below target publication minimum ({target_dpi} dpi).")
    elif dpi_x is None:
        warnings.append("PNG pHYs DPI metadata not found; verify savefig(dpi=300).")

    actual_width_mm = round((width_px / effective_dpi) * MM_PER_INCH, 1) if effective_dpi else None
    actual_height_mm = round((height_px / effective_dpi) * MM_PER_INCH, 1) if effective_dpi else None

    if target_width_mm and actual_width_mm:
        rel_diff = abs(actual_width_mm - target_width_mm) / target_width_mm
        if rel_diff > 0.25:
            warnings.append(
                f"Exported physical width ({actual_width_mm} mm) differs >25% from journal target ({target_width_mm} mm)."
            )

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "width_px": width_px,
        "height_px": height_px,
        "dpi_x": dpi_x,
        "dpi_y": dpi_y,
        "actual_width_mm": actual_width_mm,
        "actual_height_mm": actual_height_mm,
        "pixel_checks": pixel_checks,
        "warnings": warnings,
        "failures": failures,
    }


# ---------------------------------------------------------------------------
# Source-to-Figure Numeric Consistency Verification
# ---------------------------------------------------------------------------

def _load_source_df(source_path: Path, table: Optional[str] = None, sql: Optional[str] = None) -> pd.DataFrame:
    ext = source_path.suffix.lower()
    if ext in (".db", ".sqlite", ".sqlite3"):
        uri = f"file:{source_path.resolve().as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        try:
            if sql:
                return pd.read_sql_query(sql, conn)
            if not table:
                cur = conn.cursor()
                tbls = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()]
                if not tbls:
                    raise ValueError("No tables in SQLite DB")
                table = tbls[0]
            quoted = '"' + table.replace('"', '""') + '"'
            return pd.read_sql_query(f"SELECT * FROM {quoted}", conn)
        finally:
            conn.close()
    elif ext == ".tsv":
        return pd.read_csv(source_path, sep="\t")
    elif ext == ".json":
        return pd.read_json(source_path)
    return pd.read_csv(source_path)


def verify_panel_consistency(
    panel: Dict[str, Any],
    source_df: Optional[pd.DataFrame],
) -> Dict[str, Any]:
    failures: List[str] = []
    warnings: List[str] = []
    checked_metrics = 0
    max_abs_diff = 0.0

    # Structural scientific checks
    if not str(panel.get("x_label", "")).strip():
        failures.append("Missing x-axis label.")
    if not str(panel.get("y_label", "")).strip():
        failures.append("Missing y-axis label.")
    if panel.get("zero_baseline_required") and not panel.get("zero_baseline_ok"):
        failures.append("Bar/area chart violates mandatory zero-baseline rule!")
    if not str(panel.get("error_bar_definition", "")).strip():
        failures.append("Missing explicit error_bar_definition (must state SD/SE/95% CI/IQR or explicit None).")
    if not panel.get("total_n") or int(panel.get("total_n", 0)) <= 0:
        failures.append("Missing or zero sample size total_n.")
    for u_field in ("x_unit", "y_unit"):
        if str(panel.get(u_field, "")).lower() == "unspecified":
            warnings.append(f"{u_field} is marked 'unspecified'; supply physical unit or explicit 'dimensionless'.")

    # Direct recomputation against source_df when available
    if source_df is not None:
        ps = panel.get("plotted_statistics", {})
        ctype = panel.get("chart_type")

        if ctype == "distribution_compare" and "group_summaries" in ps:
            gcol, vcol = panel.get("x_col"), panel.get("y_col")
            if gcol in source_df.columns and vcol in source_df.columns:
                sub = source_df[[gcol, vcol]].copy()
                sub[vcol] = pd.to_numeric(sub[vcol], errors="coerce")
                sub = sub.dropna()
                for g_key, rec in ps["group_summaries"].items():
                    arr = sub.loc[sub[gcol].astype(str) == str(g_key), vcol].to_numpy(dtype=float)
                    if arr.size != int(rec["n"]):
                        failures.append(f"Group '{g_key}' n mismatch: plotted={rec['n']} vs source={arr.size}.")
                    if arr.size > 0:
                        for m_name, m_val in (("mean", float(np.mean(arr))), ("median", float(np.median(arr)))):
                            diff = abs(float(rec[m_name]) - m_val)
                            max_abs_diff = max(max_abs_diff, diff)
                            checked_metrics += 1
                            if diff > max(1e-5, 1e-4 * abs(m_val)):
                                failures.append(
                                    f"Group '{g_key}' {m_name} mismatch: plotted={rec[m_name]} vs source={m_val:.6f}."
                                )

        elif ctype == "scatter_regression" and "correlation" in ps and ps["correlation"].get("valid"):
            xcol, ycol = panel.get("x_col"), panel.get("y_col")
            if xcol in source_df.columns and ycol in source_df.columns:
                sub = source_df[[xcol, ycol]].apply(pd.to_numeric, errors="coerce").dropna()
                xv, yv = sub[xcol].to_numpy(dtype=float), sub[ycol].to_numpy(dtype=float)
                src_r = float(np.corrcoef(xv, yv)[0, 1])
                plotted_r = float(ps["correlation"]["pearson_r"])
                diff = abs(plotted_r - src_r)
                max_abs_diff = max(max_abs_diff, diff)
                checked_metrics += 1
                if diff > 1e-4:
                    failures.append(f"Pearson r mismatch: plotted={plotted_r} vs source={src_r:.6f}.")
                if int(ps["correlation"]["n"]) != int(len(sub)):
                    # Could happen if third color/group column had additional NaNs; warn rather than hard fail if subset
                    if int(ps["correlation"]["n"]) > int(len(sub)):
                        failures.append(f"Plotted n={ps['correlation']['n']} exceeds valid source pairs ({len(sub)}).")

        elif ctype == "correlation_heatmap" and "correlation_matrix_pairs" in ps:
            feats = panel.get("features", [])
            method = ps.get("method", "pearson")
            if all(f in source_df.columns for f in feats):
                corr_df = source_df[feats].apply(pd.to_numeric, errors="coerce").corr(method=method)
                for key, plotted_v in ps["correlation_matrix_pairs"].items():
                    c1, c2 = key.split("__vs__")
                    src_v = float(corr_df.loc[c1, c2])
                    diff = abs(float(plotted_v) - src_v)
                    max_abs_diff = max(max_abs_diff, diff)
                    checked_metrics += 1
                    if diff > 1e-4:
                        failures.append(f"Heatmap {key} mismatch: plotted={plotted_v} vs source={src_v:.6f}.")

        elif ctype == "bar_summary" and "bars" in ps:
            cat_col = panel.get("cat_col")
            val_col = panel.get("value_col")
            agg = ps.get("agg", "mean")
            if cat_col in source_df.columns:
                if val_col is None or agg == "count":
                    vc = source_df[cat_col].dropna().astype(str).value_counts()
                    for c_key, rec in ps["bars"].items():
                        if c_key == "Other":
                            continue
                        src_c = int(vc.get(c_key, 0))
                        checked_metrics += 1
                        if abs(float(rec["value"]) - src_c) > 1e-6:
                            failures.append(f"Bar '{c_key}' count mismatch: plotted={rec['value']} vs source={src_c}.")
                elif val_col in source_df.columns:
                    sub = source_df[[cat_col, val_col]].copy()
                    sub[val_col] = pd.to_numeric(sub[val_col], errors="coerce")
                    sub = sub.dropna()
                    for c_key, rec in ps["bars"].items():
                        arr = sub.loc[sub[cat_col].astype(str) == str(c_key), val_col].to_numpy(dtype=float)
                        if arr.size == 0:
                            continue
                        src_v = float(np.mean(arr)) if agg == "mean" else (float(np.median(arr)) if agg == "median" else float(np.sum(arr)))
                        diff = abs(float(rec["value"]) - src_v)
                        max_abs_diff = max(max_abs_diff, diff)
                        checked_metrics += 1
                        if diff > max(1e-5, 1e-4 * abs(src_v)):
                            failures.append(f"Bar '{c_key}' {agg} mismatch: plotted={rec['value']} vs source={src_v:.6f}.")

    palette_audit = audit_palette_accessibility(
        panel.get("palette_hexes", []),
        redundant_encodings=panel.get("redundant_encodings"),
    )
    failures.extend(palette_audit.get("failures", []))
    warnings.extend(palette_audit.get("warnings", []))

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "panel_id": panel.get("panel_id", "A"),
        "chart_type": panel.get("chart_type"),
        "status": status,
        "checked_numeric_metrics": checked_metrics,
        "max_abs_diff": round(max_abs_diff, 8),
        "palette_accessibility": palette_audit,
        "warnings": warnings,
        "failures": failures,
    }


def audit_figure_spec(
    spec_path: Path,
    source_path: Optional[Path] = None,
    table: Optional[str] = None,
    sql: Optional[str] = None,
) -> Dict[str, Any]:
    spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
    failures: List[str] = []
    warnings: List[str] = []

    # Check exported files
    exported = spec.get("exported_files", {})
    png_audit: Dict[str, Any] = {"status": "FAIL", "error": "No PNG exported"}
    if "png" in exported:
        p_path = Path(exported["png"]["path"])
        if not p_path.is_file():
            p_path = spec_path.parent / exported["png"]["filename"]
        png_audit = audit_png_image(
            p_path,
            target_dpi=int(spec.get("target_dpi", 300)),
            target_width_mm=spec.get("target_width_mm"),
        )
        failures.extend(png_audit.get("failures", []))
        warnings.extend(png_audit.get("warnings", []))
    else:
        failures.append("No PNG raster export recorded in figure_spec.")

    vector_ok = False
    for vfmt in ("svg", "pdf"):
        if vfmt in exported:
            vp = Path(exported[vfmt]["path"])
            if not vp.is_file():
                vp = spec_path.parent / exported[vfmt]["filename"]
            if vp.is_file() and vp.stat().st_size > 100:
                head = vp.read_bytes()[:64]
                if (vfmt == "pdf" and head.startswith(b"%PDF")) or (vfmt == "svg" and (b"<svg" in vp.read_bytes()[:512] or b"<?xml" in head)):
                    vector_ok = True
                else:
                    failures.append(f"Exported {vfmt} header appears invalid: {vp}")
            else:
                failures.append(f"Exported {vfmt} missing or empty: {vp}")
    if not vector_ok:
        warnings.append("No verified vector export (SVG or PDF) present alongside PNG.")

    # Caption check
    cap = spec.get("caption", {})
    cap_text = (cap.get("en", "") + " " + cap.get("zh", "")).strip() if isinstance(cap, dict) else str(cap)
    if len(cap_text) < 40:
        failures.append("Standalone figure caption is missing or too short (<40 chars).")

    # Load source dataframe for numeric cross-check
    prov = spec.get("data_provenance", {})
    eff_source = source_path or (Path(prov["input_path"]) if prov.get("input_path") else None)
    eff_table = table or prov.get("table")
    eff_sql = sql or prov.get("sql")
    source_df: Optional[pd.DataFrame] = None
    if eff_source and eff_source.is_file():
        try:
            source_df = _load_source_df(eff_source, table=eff_table, sql=eff_sql)
        except Exception as exc:
            warnings.append(f"Could not reload source for numeric cross-check: {exc}")

    panel_audits: List[Dict[str, Any]] = []
    for panel in spec.get("panels", []):
        pa = verify_panel_consistency(panel, source_df)
        panel_audits.append(pa)
        failures.extend([f"[Panel {pa['panel_id']}] {f}" for f in pa["failures"]])
        warnings.extend([f"[Panel {pa['panel_id']}] {w}" for w in pa["warnings"]])

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "figure_id": spec.get("figure_id"),
        "spec_path": str(spec_path),
        "status": status,
        "vector_export_verified": vector_ok,
        "png_audit": png_audit,
        "panel_audits": panel_audits,
        "warnings": warnings,
        "failures": failures,
    }


def audit_result_contract(
    result_path: Path,
    intake_path: Optional[Path] = None,
) -> Dict[str, Any]:
    failures: List[str] = []
    warnings: List[str] = []

    if not result_path.is_file():
        return {"status": "FAIL", "failures": [f"result.json missing at {result_path}"], "warnings": []}

    raw_text = result_path.read_text(encoding="utf-8-sig")
    # Secret / credential scan
    for pat in SECRET_PATTERNS:
        if pat.search(raw_text):
            failures.append(f"Potential credential/API-key pattern matched ({pat.pattern}) in result.json!")

    try:
        res = json.loads(raw_text)
    except Exception as exc:
        return {"status": "FAIL", "failures": [f"Invalid JSON in result.json: {exc}"], "warnings": []}

    if not isinstance(res, dict):
        return {"status": "FAIL", "failures": ["result.json root must be a JSON object."], "warnings": []}

    required = ["case_id", "status", "sources", "uncertainty", "change_records"]
    expected_case_id = None
    if intake_path and intake_path.is_file():
        intake = json.loads(intake_path.read_text(encoding="utf-8-sig"))
        expected_case_id = intake.get("case_id")
        for f in intake.get("output_contract", {}).get("required_top_level_fields", []):
            if f not in required:
                required.append(f)

    for f in required:
        if f not in res:
            failures.append(f"Required output_contract field missing in result.json: '{f}'")
        elif res[f] is None:
            warnings.append(f"Required field '{f}' is null in result.json.")

    if expected_case_id and res.get("case_id") != expected_case_id:
        failures.append(f"case_id mismatch: result.json has {res.get('case_id')!r}, expected {expected_case_id!r}.")

    if res.get("status") == "in_progress":
        warnings.append("result.json status is still 'in_progress'; update to 'completed' or honest 'partial'.")

    # Verify relative deliverable paths exist under result_path.parent
    out_dir = result_path.parent
    deliv = res.get("deliverables", {})
    if isinstance(deliv, dict):
        for fig in deliv.get("figures", []):
            if isinstance(fig, dict):
                for k in ("png", "svg", "pdf", "spec_json"):
                    rel = fig.get(k)
                    if rel and not (out_dir / rel).is_file() and not Path(rel).is_file():
                        failures.append(f"Referenced figure deliverable missing: {rel}")
        for key in ("reproducible_scripts", "tables", "audit_reports"):
            for rel in deliv.get(key, []) or []:
                if rel and not (out_dir / rel).is_file() and not Path(rel).is_file():
                    failures.append(f"Referenced deliverable ({key}) missing: {rel}")

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "result_path": str(result_path),
        "status": status,
        "checked_required_fields": required,
        "warnings": warnings,
        "failures": failures,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 4: Audit figures, source consistency, CVD/grayscale, and result.json.")
    parser.add_argument("--spec", action="append", default=[], help="Path to figure .spec.json (can repeat).")
    parser.add_argument("--source", default=None, help="Optional override source CSV/SQLite path for numeric verification.")
    parser.add_argument("--table", default=None, help="Optional SQLite table name override.")
    parser.add_argument("--result-json", default=None, help="Path to /app/output/result.json to validate.")
    parser.add_argument("--contract-json", default=None, help="Path to /app/work/case_intake.json.")
    parser.add_argument("--out", default=None, help="Path to write full audit_report.json.")
    args = parser.parse_args()

    figure_reports = [
        audit_figure_spec(
            Path(sp),
            source_path=Path(args.source) if args.source else None,
            table=args.table,
        )
        for sp in args.spec
    ]
    contract_report = (
        audit_result_contract(
            Path(args.result_json),
            intake_path=Path(args.contract_json) if args.contract_json else None,
        )
        if args.result_json
        else None
    )

    all_statuses = [r["status"] for r in figure_reports] + ([contract_report["status"]] if contract_report else [])
    overall = "FAIL" if "FAIL" in all_statuses else ("WARN" if "WARN" in all_statuses else "PASS")

    actionable_fixes: List[str] = []
    for fr in figure_reports:
        for f in fr["failures"]:
            actionable_fixes.append(f"FIX [{fr['figure_id']}]: {f}")
    if contract_report:
        for f in contract_report["failures"]:
            actionable_fixes.append(f"FIX [result.json]: {f}")

    report = {
        "schema_version": "1.0",
        "audited_at_utc": datetime.now(timezone.utc).isoformat(),
        "overall_status": overall,
        "figure_audits": figure_reports,
        "contract_audit": contract_report,
        "actionable_fixes": actionable_fixes,
    }

    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if overall != "FAIL" else 2


if __name__ == "__main__":
    sys.exit(main())
