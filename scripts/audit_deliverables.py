#!/usr/bin/env python3
"""Step 3: Universal scientific figure, vector/raster metadata, accessibility, source-to-figure
truth, and Harbor output_contract auditor.

Works BOTH on:
  (A) Arbitrary standalone figures (--image fig.png --image fig.pdf --image fig.svg) produced
      by any custom Matplotlib/Seaborn script, AND
  (B) Full sciviz_kit .spec.json manifests (--spec fig.spec.json --source data.csv|db)
      with exact recomputation of plotted statistics across all 8+ chart archetypes,
  (C) Harbor /app/output/result.json contract & secret hygiene verification.

Zero external PDF libraries required (pure-Python PDF MediaBox & Type 42/Type 3 font scanner).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sqlite3
import struct
import sys
import xml.etree.ElementTree as ET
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
PT_PER_INCH = 72.0

CVD_MATRICES: Dict[str, np.ndarray] = {
    "normal": np.eye(3, dtype=float),
    "deuteranopia": np.array([[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]], dtype=float),
    "protanopia": np.array([[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]], dtype=float),
    "tritanopia": np.array([[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.303900]], dtype=float),
    "grayscale": np.array([[0.2126, 0.7152, 0.0722], [0.2126, 0.7152, 0.0722], [0.2126, 0.7152, 0.0722]], dtype=float),
}

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"asp_[A-Za-z0-9_-]{16,}"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}"),
]


# ---------------------------------------------------------------------------
# Colorimetry: WCAG 2.2 Contrast + Machado (2009) CVD + CIE L* Grayscale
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


def wcag_contrast_on_white(hex_color: str) -> float:
    lin = srgb_to_linear(hex_to_srgb(hex_color))
    lum = float(0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2])
    return (1.0 + 0.05) / (lum + 0.05)


def linear_rgb_to_lab(lin_rgb: np.ndarray) -> np.ndarray:
    c = np.clip(lin_rgb, 0.0, 1.0)
    M_xyz = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]], dtype=float)
    xyz = M_xyz @ c
    t = xyz / np.array([0.95047, 1.00000, 1.08883], dtype=float)
    eps, kappa = 216.0 / 24389.0, 24389.0 / 27.0
    f = np.where(t > eps, np.cbrt(t), (kappa * t + 16.0) / 116.0)
    return np.array([116.0 * f[1] - 16.0, 500.0 * (f[0] - f[1]), 200.0 * (f[1] - f[2])], dtype=float)


def audit_palette_accessibility(
    palette_hexes: Sequence[str],
    redundant_encodings: Optional[Dict[str, Any]] = None,
    is_continuous_cmap: bool = False,
) -> Dict[str, Any]:
    unique_hexes: List[str] = []
    for hx in palette_hexes:
        try:
            _ = hex_to_srgb(hx)
            if hx.upper() not in [u.upper() for u in unique_hexes]:
                unique_hexes.append(hx)
        except Exception:
            continue

    wcag_map = {h: round(wcag_contrast_on_white(h), 2) for h in unique_hexes}
    low_wcag = [h for h, cr in wcag_map.items() if cr < 3.0] if not is_continuous_cmap else []

    if len(unique_hexes) < 2:
        warnings = [f"Low WCAG graphical contrast (<3.0:1) on white for {low_wcag}"] if low_wcag else []
        return {
            "evaluated": True, "n_colors": len(unique_hexes), "wcag_on_white": wcag_map,
            "status": "WARN" if warnings else "PASS", "min_delta_e": {}, "warnings": warnings, "failures": [],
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
        or red.get("colorbar_monotonic_luminance")
    )

    warnings: List[str] = []
    failures: List[str] = []
    if low_wcag and not has_redundancy:
        warnings.append(f"Colors below WCAG 2.2 graphical contrast 3.0:1 on white: {low_wcag}")
    if min_de["normal"] < 15.0:
        failures.append(f"Normal vision min Delta-E is {min_de['normal']} (<15) for {worst_pairs['normal']}.")
    for cvd in ("deuteranopia", "protanopia"):
        if min_de[cvd] < 8.0 and not has_redundancy:
            failures.append(f"{cvd} min Delta-E is {min_de[cvd]} (<8) without redundant cue for {worst_pairs[cvd]}.")
        elif min_de[cvd] < 12.0:
            warnings.append(f"{cvd} min Delta-E is {min_de[cvd]} ({worst_pairs[cvd]}); mitigated={has_redundancy}.")
    if min_de["grayscale"] < 10.0 and not has_redundancy:
        warnings.append(f"Grayscale luminance Delta-E is {min_de['grayscale']} (<10) without redundant markers/linestyles/hatches.")

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "evaluated": True, "n_colors": len(unique_hexes), "colors": unique_hexes,
        "wcag_on_white": wcag_map, "min_delta_e": min_de, "worst_pairs": worst_pairs,
        "has_redundant_encoding": has_redundancy, "status": status, "warnings": warnings, "failures": failures,
    }


# ---------------------------------------------------------------------------
# Pure-Python Raster (PNG) + Vector (PDF Type42/Type3 & SVG) File Inspectors
# ---------------------------------------------------------------------------

def parse_png_header_stdlib(png_path: Path) -> Dict[str, Any]:
    data = png_path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return {"valid_png": False, "error": "Invalid PNG signature"}
    pos, width, height, dpi_x, dpi_y = 8, None, None, None, None
    while pos + 8 <= len(data):
        length, chunk_type = struct.unpack(">I4s", data[pos : pos + 8])
        chunk_data = data[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if chunk_type == b"IHDR" and len(chunk_data) >= 8:
            width, height = struct.unpack(">II", chunk_data[:8])
        elif chunk_type == b"pHYs" and len(chunk_data) == 9:
            ppu_x, ppu_y, unit = struct.unpack(">IIB", chunk_data)
            if unit == 1:
                dpi_x, dpi_y = round(ppu_x * 0.0254, 1), round(ppu_y * 0.0254, 1)
        elif chunk_type == b"IEND":
            break
    return {"valid_png": width is not None and height is not None, "width_px": width, "height_px": height, "dpi_x": dpi_x, "dpi_y": dpi_y}


def audit_png_image(png_path: Path, target_dpi: int = 300, target_width_mm: Optional[float] = None) -> Dict[str, Any]:
    if not png_path.is_file():
        return {"status": "FAIL", "failures": [f"PNG missing: {png_path}"], "warnings": []}
    hdr = parse_png_header_stdlib(png_path)
    if not hdr.get("valid_png"):
        return {"status": "FAIL", "failures": [hdr.get("error", "Invalid PNG")], "warnings": []}

    dpi_x, dpi_y = hdr.get("dpi_x"), hdr.get("dpi_y")
    width_px, height_px = hdr["width_px"], hdr["height_px"]
    pixel_checks: Dict[str, Any] = {"pillow_used": False}
    warnings: List[str] = []
    failures: List[str] = []

    if Image is not None:
        with Image.open(png_path) as im:
            mode = im.mode
            has_alpha = "A" in im.getbands()
            rgb = im.convert("RGB")
            if dpi_x is None and "dpi" in im.info:
                d = im.info["dpi"]
                dpi_x, dpi_y = round(float(d[0]), 1), round(float(d[1]), 1)
            arr = np.asarray(rgb, dtype=np.float32) / 255.0
            lum = 0.2126 * arr[:, :, 0] + 0.7152 * arr[:, :, 1] + 0.0722 * arr[:, :, 2]
            ink_mask = lum < 0.96
            ink_ratio = float(np.mean(ink_mask))
            top_e, bot_e = float(np.mean(ink_mask[:2, :])), float(np.mean(ink_mask[-2:, :]))
            left_e, right_e = float(np.mean(ink_mask[:, :2])), float(np.mean(ink_mask[:, -2:]))
            max_border = max(top_e, bot_e, left_e, right_e)
            pixel_checks = {
                "pillow_used": True, "mode": mode, "has_alpha": has_alpha,
                "ink_ratio": round(ink_ratio, 5), "min_luminance": round(float(np.min(lum)), 4),
                "border_ink_ratios": {"top": round(top_e, 4), "bottom": round(bot_e, 4), "left": round(left_e, 4), "right": round(right_e, 4)},
            }
            if ink_ratio < 0.004:
                failures.append(f"Image nearly blank (ink_ratio={ink_ratio:.5f}).")
            elif ink_ratio > 0.85:
                warnings.append(f"Very dense ink ratio ({ink_ratio:.3f}); check whitespace.")
            if max_border > 0.05:
                warnings.append(f"Possible 2px border clipping (border_ink={max_border:.3f}).")

    eff_dpi = dpi_x or target_dpi
    if dpi_x is not None and dpi_x < target_dpi - 2:
        failures.append(f"PNG DPI ({dpi_x}) below target ({target_dpi} dpi).")
    elif dpi_x is None:
        warnings.append("PNG pHYs DPI metadata missing.")

    actual_w_mm = round((width_px / eff_dpi) * MM_PER_INCH, 1) if eff_dpi else None
    actual_h_mm = round((height_px / eff_dpi) * MM_PER_INCH, 1) if eff_dpi else None
    if target_width_mm and actual_w_mm:
        rel_diff = abs(actual_w_mm - target_width_mm) / target_width_mm
        if rel_diff > 0.15:
            warnings.append(f"Exported physical width ({actual_w_mm} mm) deviates {rel_diff*100:.1f}% from journal target ({target_width_mm} mm).")

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "status": status, "format": "PNG", "width_px": width_px, "height_px": height_px,
        "dpi_x": dpi_x, "dpi_y": dpi_y, "actual_width_mm": actual_w_mm, "actual_height_mm": actual_h_mm,
        "pixel_checks": pixel_checks, "warnings": warnings, "failures": failures,
    }


def audit_pdf_vector(pdf_path: Path, target_width_mm: Optional[float] = None) -> Dict[str, Any]:
    """Pure-Python PDF inspector: header, MediaBox physical mm width, Type 42 TrueType vs Type 3 fonts."""
    if not pdf_path.is_file():
        return {"status": "FAIL", "failures": [f"PDF missing: {pdf_path}"], "warnings": []}
    raw = pdf_path.read_bytes()
    failures, warnings = [], []
    if not raw.startswith(b"%PDF"):
        return {"status": "FAIL", "failures": [f"Invalid PDF header: {pdf_path}"], "warnings": []}

    # Extract MediaBox dimensions (points -> mm)
    width_mm = height_mm = None
    mb = re.search(rb"/MediaBox\s*\[\s*([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)\s+([0-9.\-]+)\s*\]", raw)
    if mb:
        x0, y0, x1, y1 = [float(g) for g in mb.groups()]
        width_mm = round(abs(x1 - x0) / PT_PER_INCH * MM_PER_INCH, 1)
        height_mm = round(abs(y1 - y0) / PT_PER_INCH * MM_PER_INCH, 1)

    has_truetype = bool(re.search(rb"/Subtype\s*/TrueType|/FontFile2|/CIDFontType2", raw))
    has_type3 = bool(re.search(rb"/Subtype\s*/Type3", raw))
    if has_type3 and not has_truetype:
        failures.append("PDF embeds bitmap Type 3 fonts instead of TrueType (set pdf.fonttype=42).")
    elif has_type3:
        warnings.append("PDF contains Type 3 font objects alongside TrueType fonts.")
    if target_width_mm and width_mm and abs(width_mm - target_width_mm) / target_width_mm > 0.15:
        warnings.append(f"PDF MediaBox width ({width_mm} mm) deviates >15% from target ({target_width_mm} mm).")

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "status": status, "format": "PDF", "size_bytes": len(raw),
        "width_mm": width_mm, "height_mm": height_mm,
        "truetype_embedded": has_truetype, "type3_detected": has_type3,
        "warnings": warnings, "failures": failures,
    }


def audit_svg_vector(svg_path: Path) -> Dict[str, Any]:
    """Inspect SVG XML validity, physical viewBox, editable <text> nodes, and external image refs."""
    if not svg_path.is_file():
        return {"status": "FAIL", "failures": [f"SVG missing: {svg_path}"], "warnings": []}
    failures, warnings = [], []
    try:
        root = ET.fromstring(svg_path.read_bytes())
    except Exception as exc:
        return {"status": "FAIL", "failures": [f"Invalid SVG XML: {exc}"], "warnings": []}
    if not root.tag.endswith("svg"):
        failures.append("SVG root element is not <svg>.")
    text_nodes = sum(1 for el in root.iter() if el.tag.rsplit("}", 1)[-1].lower() == "text")
    ext_imgs = 0
    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1].lower() == "image":
            href = el.get("href") or el.get("{http://www.w3.org/1999/xlink}href") or ""
            if href and not href.startswith("data:"):
                ext_imgs += 1
    if text_nodes == 0:
        warnings.append("SVG contains 0 editable <text> nodes (verify svg.fonttype='none').")
    if ext_imgs > 0:
        warnings.append(f"SVG references {ext_imgs} external image link(s) (non-self-contained).")
    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "status": status, "format": "SVG", "size_bytes": svg_path.stat().st_size,
        "width_raw": root.get("width"), "height_raw": root.get("height"), "viewBox": root.get("viewBox"),
        "editable_text_nodes": text_nodes, "external_image_links": ext_imgs,
        "warnings": warnings, "failures": failures,
    }


# ---------------------------------------------------------------------------
# Full 8-Archetype Source-to-Figure Truth Verification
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
                # Prefer non-metadata table with most rows
                best_tbl, best_n = None, -1
                for t in tbls:
                    q = '"' + t.replace('"', '""') + '"'
                    n = cur.execute(f"SELECT COUNT(*) FROM {q}").fetchone()[0]
                    if n > best_n:
                        best_n, best_tbl = n, t
                if not best_tbl:
                    raise ValueError("No tables in SQLite DB")
                table = best_tbl
            quoted = '"' + table.replace('"', '""') + '"'
            return pd.read_sql_query(f"SELECT * FROM {quoted}", conn)
        finally:
            conn.close()
    elif ext == ".tsv":
        return pd.read_csv(source_path, sep="\t")
    elif ext == ".json":
        return pd.read_json(source_path)
    return pd.read_csv(source_path)


def verify_panel_consistency(panel: Dict[str, Any], source_df: Optional[pd.DataFrame]) -> Dict[str, Any]:
    failures: List[str] = []
    warnings: List[str] = []
    checked_metrics = 0
    max_abs_diff = 0.0

    if not str(panel.get("x_label", "")).strip():
        failures.append("Missing x-axis label.")
    if not str(panel.get("y_label", "")).strip():
        failures.append("Missing y-axis label.")
    if panel.get("zero_baseline_required") and not panel.get("zero_baseline_ok"):
        failures.append("Bar/histogram chart violates mandatory zero-baseline rule!")
    if not str(panel.get("error_bar_definition", "")).strip():
        failures.append("Missing explicit error_bar_definition.")
    if not panel.get("total_n") or int(panel.get("total_n", 0)) <= 0:
        failures.append("Missing or zero total_n.")
    for u_field in ("x_unit", "y_unit"):
        if str(panel.get(u_field, "")).lower() == "unspecified":
            warnings.append(f"{u_field} is 'unspecified'; supply physical unit or explicit 'dimensionless'.")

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
                        for mn, mv in (("mean", float(np.mean(arr))), ("median", float(np.median(arr)))):
                            diff = abs(float(rec[mn]) - mv)
                            max_abs_diff = max(max_abs_diff, diff)
                            checked_metrics += 1
                            if diff > max(1e-5, 1e-4 * abs(mv)):
                                failures.append(f"Group '{g_key}' {mn} mismatch: plotted={rec[mn]} vs source={mv:.6f}.")

        elif ctype == "scatter_regression" and ps.get("correlation", {}).get("valid"):
            xcol, ycol = panel.get("x_col"), panel.get("y_col")
            if xcol in source_df.columns and ycol in source_df.columns:
                sub = source_df[[xcol, ycol]].apply(pd.to_numeric, errors="coerce").dropna()
                src_r = float(np.corrcoef(sub[xcol], sub[ycol])[0, 1])
                plotted_r = float(ps["correlation"]["pearson_r"])
                diff = abs(plotted_r - src_r)
                max_abs_diff = max(max_abs_diff, diff)
                checked_metrics += 1
                if diff > 1e-4:
                    failures.append(f"Pearson r mismatch: plotted={plotted_r} vs source={src_r:.6f}.")

        elif ctype == "correlation_heatmap" and "correlation_matrix_pairs" in ps:
            feats = panel.get("features", [])
            method = ps.get("method", "pearson")
            if all(f in source_df.columns for f in feats):
                cdf = source_df[feats].apply(pd.to_numeric, errors="coerce").corr(method=method)
                for key, pv in ps["correlation_matrix_pairs"].items():
                    c1, c2 = key.split("__vs__")
                    sv = float(cdf.loc[c1, c2])
                    diff = abs(float(pv) - sv)
                    max_abs_diff = max(max_abs_diff, diff)
                    checked_metrics += 1
                    if diff > 1e-4:
                        failures.append(f"Heatmap {key} mismatch: plotted={pv} vs source={sv:.6f}.")

        elif ctype == "bar_summary" and "bars" in ps:
            cat_col, val_col, agg = panel.get("cat_col"), panel.get("value_col"), ps.get("agg", "count")
            if cat_col in source_df.columns:
                if val_col is None or agg == "count":
                    vc = source_df[cat_col].dropna().astype(str).value_counts()
                    for ck, rec in ps["bars"].items():
                        if ck in ("Other", "其他"):
                            continue
                        sc = int(vc.get(ck, 0))
                        checked_metrics += 1
                        if abs(float(rec["value"]) - sc) > 1e-6:
                            failures.append(f"Bar '{ck}' count mismatch: plotted={rec['value']} vs source={sc}.")
                elif val_col in source_df.columns:
                    sub = source_df[[cat_col, val_col]].copy()
                    sub[val_col] = pd.to_numeric(sub[val_col], errors="coerce")
                    sub = sub.dropna()
                    for ck, rec in ps["bars"].items():
                        arr = sub.loc[sub[cat_col].astype(str) == str(ck), val_col].to_numpy(dtype=float)
                        if arr.size == 0:
                            continue
                        sv = float(np.mean(arr)) if agg == "mean" else (float(np.median(arr)) if agg == "median" else float(np.sum(arr)))
                        diff = abs(float(rec["value"]) - sv)
                        max_abs_diff = max(max_abs_diff, diff)
                        checked_metrics += 1
                        if diff > max(1e-5, 1e-4 * abs(sv)):
                            failures.append(f"Bar '{ck}' {agg} mismatch: plotted={rec['value']} vs source={sv:.6f}.")

        elif ctype == "timeseries_trend" and "series" in ps:
            tcol, vcol = panel.get("x_col"), panel.get("y_col")
            if tcol in source_df.columns and vcol in source_df.columns:
                sub = source_df.copy()
                sub[vcol] = pd.to_numeric(sub[vcol], errors="coerce")
                sub = sub.dropna(subset=[tcol, vcol])
                total_pts_n = sum(pt["n"] for pts in ps["series"].values() for pt in pts)
                checked_metrics += 1
                if total_pts_n != len(sub):
                    failures.append(f"Time-series summed point n={total_pts_n} != valid source rows={len(sub)}.")

        elif ctype == "multivariate_zscore_horizontal" and "zscore_group_profiles" in ps:
            feats = panel.get("features", [])
            gcol = panel.get("group_col")
            if feats and all(f in source_df.columns for f in feats):
                cols = list(feats) + ([gcol] if gcol and gcol in source_df.columns else [])
                sub = source_df[cols].copy()
                for f in feats:
                    sub[f] = pd.to_numeric(sub[f], errors="coerce")
                sub = sub.dropna()
                X = sub[list(feats)].to_numpy(dtype=float)
                Z = pd.DataFrame((X - X.mean(axis=0)) / np.where(X.std(axis=0, ddof=1) == 0, 1.0, X.std(axis=0, ddof=1)), columns=list(feats), index=sub.index)
                for gk, fmap in ps["zscore_group_profiles"].items():
                    gdf = Z.loc[sub[gcol].astype(str) == str(gk)] if (gcol and gcol in sub.columns) else Z
                    for fc, rec in fmap.items():
                        sv = float(gdf[fc].mean())
                        diff = abs(float(rec["z_mean"]) - sv)
                        max_abs_diff = max(max_abs_diff, diff)
                        checked_metrics += 1
                        if diff > 1e-4:
                            failures.append(f"Z-score {gk}/{fc} mismatch: plotted={rec['z_mean']} vs source={sv:.6f}.")

        elif ctype in ("pca_biplot", "multivariate_pca_biplot") and "explained_variance_ratio" in ps:
            feats = panel.get("features", [])
            if feats and all(f in source_df.columns for f in feats):
                sub = source_df[list(feats)].apply(pd.to_numeric, errors="coerce").dropna()
                X = sub.to_numpy(dtype=float)
                stds = X.std(axis=0, ddof=1)
                stds[stds == 0] = 1.0
                _, S, _ = np.linalg.svd((X - X.mean(axis=0)) / stds, full_matrices=False)
                ev_src = (S ** 2) / np.sum(S ** 2)
                for k_i in range(min(2, len(ps["explained_variance_ratio"]), len(ev_src))):
                    diff = abs(float(ps["explained_variance_ratio"][k_i]) - float(ev_src[k_i]))
                    max_abs_diff = max(max_abs_diff, diff)
                    checked_metrics += 1
                    if diff > 1e-4:
                        failures.append(f"PCA PC{k_i+1} variance mismatch: plotted={ps['explained_variance_ratio'][k_i]} vs source={ev_src[k_i]:.6f}.")

        elif ctype == "histogram_kde" and "mean" in ps:
            xcol = panel.get("x_col")
            if xcol in source_df.columns:
                arr = pd.to_numeric(source_df[xcol], errors="coerce").dropna().to_numpy(dtype=float)
                for mn, mv in (("mean", float(np.mean(arr))), ("median", float(np.median(arr)))):
                    diff = abs(float(ps[mn]) - mv)
                    max_abs_diff = max(max_abs_diff, diff)
                    checked_metrics += 1
                    if diff > max(1e-5, 1e-4 * abs(mv)):
                        failures.append(f"Histogram {mn} mismatch: plotted={ps[mn]} vs source={mv:.6f}.")

    is_cmap = bool(panel.get("has_colorbar") or panel.get("chart_type") == "correlation_heatmap")
    palette_audit = audit_palette_accessibility(
        panel.get("palette_hexes", []), redundant_encodings=panel.get("redundant_encodings"), is_continuous_cmap=is_cmap
    )
    failures.extend(palette_audit.get("failures", []))
    warnings.extend(palette_audit.get("warnings", []))

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "panel_id": panel.get("panel_id", "A"), "chart_type": panel.get("chart_type"),
        "status": status, "checked_numeric_metrics": checked_metrics, "max_abs_diff": round(max_abs_diff, 8),
        "palette_accessibility": palette_audit, "warnings": warnings, "failures": failures,
    }


def audit_figure_spec(
    spec_path: Path,
    source_path: Optional[Path] = None,
    table: Optional[str] = None,
    sql: Optional[str] = None,
) -> Dict[str, Any]:
    spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
    failures, warnings = [], []

    # Check live canvas audit recorded during export
    canvas = spec.get("canvas_audit", {})
    if canvas.get("missing_glyph_count", 0) > 0:
        failures.append(f"Pre-save canvas audit detected {canvas['missing_glyph_count']} missing-glyph (tofu) text element(s).")
    if canvas.get("clipped_count", 0) > 0:
        failures.append(f"Pre-save canvas audit detected {canvas['clipped_count']} clipped element(s).")
    if canvas.get("collision_count", 0) >= 3:
        failures.append(f"Pre-save canvas audit detected {canvas['collision_count']} text collisions.")
    elif canvas.get("collision_count", 0) > 0:
        warnings.append(f"Pre-save canvas audit detected {canvas['collision_count']} minor text overlap(s): {canvas.get('collisions', [])[:2]}")

    exported = spec.get("exported_files", {})
    target_w = spec.get("target_width_mm")
    target_dpi = int(spec.get("target_dpi", 300))

    png_audit: Dict[str, Any] = {"status": "FAIL", "failures": ["No PNG exported"], "warnings": []}
    if "png" in exported:
        p = Path(exported["png"]["path"])
        if not p.is_file():
            p = spec_path.parent / exported["png"]["filename"]
        png_audit = audit_png_image(p, target_dpi=target_dpi, target_width_mm=target_w)
        failures.extend(png_audit.get("failures", []))
        warnings.extend(png_audit.get("warnings", []))
    else:
        failures.append("No PNG raster export recorded.")

    pdf_audit = None
    svg_audit = None
    if "pdf" in exported:
        vp = Path(exported["pdf"]["path"])
        if not vp.is_file():
            vp = spec_path.parent / exported["pdf"]["filename"]
        pdf_audit = audit_pdf_vector(vp, target_width_mm=target_w)
        failures.extend(pdf_audit.get("failures", []))
        warnings.extend(pdf_audit.get("warnings", []))
    if "svg" in exported:
        sp = Path(exported["svg"]["path"])
        if not sp.is_file():
            sp = spec_path.parent / exported["svg"]["filename"]
        svg_audit = audit_svg_vector(sp)
        failures.extend(svg_audit.get("failures", []))
        warnings.extend(svg_audit.get("warnings", []))
    vector_ok = bool((pdf_audit and pdf_audit["status"] != "FAIL") or (svg_audit and svg_audit["status"] != "FAIL"))
    if not vector_ok:
        failures.append("No verified vector export (PDF/SVG) present alongside PNG.")

    cap = spec.get("caption", {})
    cap_text = (cap.get("en", "") + " " + cap.get("zh", "")).strip() if isinstance(cap, dict) else str(cap)
    if len(cap_text) < 40:
        failures.append("Standalone figure caption missing or too short (<40 chars).")

    prov = spec.get("data_provenance", {})
    eff_source = source_path or (Path(prov["input_path"]) if prov.get("input_path") else None)
    source_df = None
    if eff_source and eff_source.is_file():
        try:
            source_df = _load_source_df(eff_source, table=table or prov.get("table"), sql=sql or prov.get("sql"))
        except Exception as exc:
            warnings.append(f"Could not reload source for numeric verification: {exc}")

    panel_audits = []
    max_diff_all = 0.0
    total_checked = 0
    for panel in spec.get("panels", []):
        pa = verify_panel_consistency(panel, source_df)
        panel_audits.append(pa)
        max_diff_all = max(max_diff_all, pa["max_abs_diff"])
        total_checked += pa["checked_numeric_metrics"]
        failures.extend([f"[Panel {pa['panel_id']}] {f}" for f in pa["failures"]])
        warnings.extend([f"[Panel {pa['panel_id']}] {w}" for w in pa["warnings"]])

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "figure_id": spec.get("figure_id"), "spec_path": str(spec_path), "status": status,
        "vector_export_verified": vector_ok, "checked_numeric_metrics_total": total_checked,
        "max_abs_diff": round(max_diff_all, 8), "canvas_audit": canvas,
        "png_audit": png_audit, "pdf_audit": pdf_audit, "svg_audit": svg_audit,
        "panel_audits": panel_audits, "warnings": warnings, "failures": failures,
    }


def audit_result_contract(result_path: Path, intake_path: Optional[Path] = None) -> Dict[str, Any]:
    failures, warnings = [], []
    if not result_path.is_file():
        return {"status": "FAIL", "failures": [f"result.json missing: {result_path}"], "warnings": []}
    raw = result_path.read_text(encoding="utf-8-sig")
    for pat in SECRET_PATTERNS:
        if pat.search(raw):
            failures.append(f"Credential/API key pattern matched ({pat.pattern}) in result.json!")
    try:
        res = json.loads(raw)
    except Exception as exc:
        return {"status": "FAIL", "failures": [f"Invalid JSON in result.json: {exc}"], "warnings": []}
    if not isinstance(res, dict):
        return {"status": "FAIL", "failures": ["result.json root must be an object."], "warnings": []}

    required = ["case_id", "status", "sources", "uncertainty", "change_records"]
    expected_cid = None
    if intake_path and intake_path.is_file():
        intake = json.loads(intake_path.read_text(encoding="utf-8-sig"))
        expected_cid = intake.get("case_id")
        for f in intake.get("output_contract", {}).get("required_top_level_fields", []):
            if f not in required:
                required.append(f)

    for f in required:
        if f not in res:
            failures.append(f"Required output_contract field missing: '{f}'")
        elif res[f] is None:
            warnings.append(f"Required field '{f}' is null in result.json.")

    if expected_cid and res.get("case_id") != expected_cid:
        failures.append(f"case_id mismatch: result.json={res.get('case_id')!r} vs expected={expected_cid!r}.")
    if res.get("status") == "in_progress":
        warnings.append("result.json status is still 'in_progress'.")

    out_dir = result_path.parent
    deliv = res.get("deliverables", {})
    if isinstance(deliv, dict):
        for fig in deliv.get("figures", []) or []:
            if isinstance(fig, dict):
                for k in ("png", "svg", "pdf", "spec_json"):
                    rel = fig.get(k)
                    if rel and not (out_dir / rel).is_file() and not Path(rel).is_file():
                        failures.append(f"Referenced deliverable missing: {rel}")
        for key in ("reproducible_scripts", "tables", "audit_reports"):
            for rel in deliv.get(key, []) or []:
                if rel and not (out_dir / rel).is_file() and not Path(rel).is_file():
                    failures.append(f"Referenced deliverable ({key}) missing: {rel}")

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {"result_path": str(result_path), "status": status, "checked_required_fields": required, "warnings": warnings, "failures": failures}


def main() -> int:
    parser = argparse.ArgumentParser(description="Step 3: Universal scientific figure, vector/raster, accessibility, and contract auditor.")
    parser.add_argument("--spec", action="append", default=[], help="Path to figure .spec.json (repeatable).")
    parser.add_argument("--image", action="append", default=[], help="Standalone PNG/PDF/SVG path to audit without spec (repeatable).")
    parser.add_argument("--source", default=None, help="Optional source CSV/SQLite override.")
    parser.add_argument("--table", default=None, help="Optional SQLite table override.")
    parser.add_argument("--target-dpi", type=int, default=300)
    parser.add_argument("--target-width-mm", type=float, default=None)
    parser.add_argument("--result-json", default=None, help="Path to /app/output/result.json.")
    parser.add_argument("--intake-json", "--contract-json", dest="intake_json", default=None, help="Path to intake_and_profile.json.")
    parser.add_argument("--out", default=None, help="Path to write full audit JSON.")
    args = parser.parse_args()

    fig_reports = [audit_figure_spec(Path(s), source_path=Path(args.source) if args.source else None, table=args.table) for s in args.spec]
    img_reports = []
    for img in args.image:
        p = Path(img)
        ext = p.suffix.lower()
        if ext == ".pdf":
            img_reports.append(audit_pdf_vector(p, target_width_mm=args.target_width_mm))
        elif ext == ".svg":
            img_reports.append(audit_svg_vector(p))
        else:
            img_reports.append(audit_png_image(p, target_dpi=args.target_dpi, target_width_mm=args.target_width_mm))
    contract_rep = audit_result_contract(Path(args.result_json), intake_path=Path(args.intake_json) if args.intake_json else None) if args.result_json else None

    statuses = [r["status"] for r in fig_reports] + [r["status"] for r in img_reports] + ([contract_rep["status"]] if contract_rep else [])
    overall = "FAIL" if "FAIL" in statuses else ("WARN" if "WARN" in statuses else "PASS")

    fixes = []
    for r in fig_reports:
        fixes.extend([f"FIX [{r['figure_id']}]: {f}" for f in r["failures"]])
    for r in img_reports:
        fixes.extend([f"FIX [{r.get('format', 'IMG')}]: {f}" for f in r.get("failures", [])])
    if contract_rep:
        fixes.extend([f"FIX [result.json]: {f}" for f in contract_rep["failures"]])

    report = {
        "schema_version": "2.0",
        "audited_at_utc": datetime.now(timezone.utc).isoformat(),
        "overall_status": overall,
        "figure_audits": fig_reports,
        "standalone_image_audits": img_reports,
        "contract_audit": contract_rep,
        "actionable_fixes": fixes,
    }
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({
        "overall_status": overall,
        "figure_statuses": [{r["figure_id"]: r["status"], "max_abs_diff": r["max_abs_diff"], "checked_metrics": r["checked_numeric_metrics_total"]} for r in fig_reports],
        "contract_status": contract_rep["status"] if contract_rep else None,
        "actionable_fixes": fixes,
        "audit_saved_to": args.out,
    }, ensure_ascii=False, indent=2))
    return 0 if overall != "FAIL" else 2


if __name__ == "__main__":
    sys.exit(main())
