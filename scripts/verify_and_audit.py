#!/usr/bin/env python3
"""Stage 4: Automated scientific integrity, plotted-object extraction, source-to-figure
consistency, accessibility, publication-export, and Harbor output_contract auditor.

Checks performed:
1. Export & preview freshness integrity: verifies PNG/SVG/PDF exist, non-empty, valid headers,
   SHA-256 provenance, PNG tEXt metadata freshness (catches stale previews), PNG DPI >= target (300),
   physical width alignment, and saved plotting-data CSV provenance;
2. Real Matplotlib plotted-object inspection (extract_axes_rendered_objects / audit_live_figure):
   reads actual rendered artist geometry directly from Matplotlib Figure/Axes BEFORE closing
   (scatter PathCollection offsets & colors, BarContainer heights/bases/colors, ErrorbarContainer
   segments exact endpoints & half-widths, Line2D curves, PolyCollection fill_between ribbons,
   AxesImage heatmap matrices, legend handle-to-color mapping, legend-vs-data occlusion,
   on-figure n=/N= text claims, and font/glyph coverage with full mathtext subscript/superscript support);
3. Source-to-figure independent verification: recomputes group summaries, continuous regression,
   trend series, bar summaries, correlation matrices, standardized multivariate profiles, PCA,
   and facet subsets directly from raw/filtered source CSV/SQLite; detects total_n mismatch
   (e.g., 3 written as 99), legend swaps, SD masquerading as SE/CI95, and stale pre-filter
   denominators; refuses to report PASS when checked_numeric_metrics == 0; records itemized
   evidence_checklist (VERIFIED / FAILED / UNVERIFIED) and actionable repair_actions;
4. Perceptual accessibility (Machado 2009 severity=1.0 linearized-sRGB CVD simulation for
   Deuteranopia, Protanopia, Tritanopia + Rec.709 Grayscale -> D65 CIELAB Delta-E76 pairwise
   discriminability + redundant encoding verification);
5. Pixel readability (via Pillow + NumPy when installed, with pure-stdlib PNG header fallback):
   blank/over-dense ink ratio, white print canvas check, and 2px border-clipping detection;
6. Harbor output_contract & secret hygiene: checks result.json required fields, case_id, referenced
   paths, honest status/sources/anomalies/uncertainty/change_records, and zero leaked API keys.
"""
from __future__ import annotations

import argparse
import hashlib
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

try:
    from scipy import stats as scipy_stats
except Exception:  # pragma: no cover
    scipy_stats = None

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

N_CLAIM_RE = re.compile(r"(?<![A-Za-z0-9_])([nN])\s*=\s*(\d+)\b")
GROUP_N_LABEL_RE = re.compile(r"^(.*?)(?:[\s\n]*[\(\[,;:]\s*n\s*=\s*(\d+)\s*[\)\]]?)\s*$", re.IGNORECASE)
MATHTEXT_SEG_RE = re.compile(r"(?<!\\)\$[^$]+(?<!\\)\$")

AUXILIARY_LEGEND_PREFIXES = (
    "pooled ols",
    "ols fit",
    "ols trend",
    "linear fit",
    "regression",
    "95% ci",
    "confidence interval",
    "mean ±",
    "mean +/-",
    "reference",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_spec_content_hash(spec: Dict[str, Any]) -> str:
    """Deterministic SHA-256 of the scientific content of a figure spec (excluding file hashes/timestamps)."""
    core = {
        "figure_id": spec.get("figure_id"),
        "title": spec.get("title"),
        "journal_preset": spec.get("journal_preset"),
        "target_width_mm": spec.get("target_width_mm"),
        "target_height_mm": spec.get("target_height_mm"),
        "data_provenance": spec.get("data_provenance"),
        "panels": spec.get("panels"),
    }
    blob = json.dumps(core, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()


def _t_crit_95(df: int) -> float:
    if df <= 0:
        return 1.959964
    if scipy_stats is not None:
        return float(scipy_stats.t.ppf(0.975, df))
    return 1.959964 + 2.37 / df + 5.2 / (df * df)


def _strip_group_n(label: str) -> Tuple[str, Optional[int]]:
    s = str(label or "").strip()
    m = GROUP_N_LABEL_RE.match(s)
    if m:
        return m.group(1).strip(), int(m.group(2))
    return s, None


def _is_auxiliary_legend_label(label: str) -> bool:
    low = str(label or "").strip().lower()
    if not low or low.startswith("_"):
        return True
    return any(low.startswith(pref) for pref in AUXILIARY_LEGEND_PREFIXES)


def _parse_error_bar_kind(text: Optional[str]) -> Optional[str]:
    """Canonicalize error-bar definition text into 'ci95' | 'se' | 'sd' | 'iqr' | 'none' | None."""
    if not text:
        return None
    low = str(text).strip().lower()
    if not low:
        return None
    if low in ("none", "n/a", "na", "null") or low.startswith("none"):
        return "none"
    # Check 95% CI first (e.g. "Boxes span IQR ...; diamonds show mean ± 95% CI")
    if re.search(r"\b95\s*%\s*ci\b|\bci\s*95\b|\bci95\b|confidence\s+interval", low):
        return "ci95"
    if re.search(r"±\s*1?\s*sem?\b|\+/-\s*1?\s*sem?\b|standard\s+error|\bsem\b|\bse\b", low):
        # Guard against "se" inside words like "observed", "based" (word boundary handles this),
        # and guard against "z-score (SD units)" when text explicitly says SE
        return "se"
    if re.search(r"±\s*1?\s*sd\b|\+/-\s*1?\s*sd\b|standard\s+deviation|\bsd\b", low):
        # Guard against "SD units" in z-score axis descriptions when no SD errorbar is claimed
        if "sd units" in low and "±" not in low and "standard deviation" not in low and "error bars: sd" not in low:
            return None
        return "sd"
    if re.search(r"\biqr\b|interquartile", low):
        return "iqr"
    return None


def _color_hex_distance(hex_a: Optional[str], hex_b: Optional[str]) -> float:
    if not hex_a or not hex_b:
        return 999.0
    try:
        a = hex_to_srgb(hex_a)
        b = hex_to_srgb(hex_b)
        return float(np.linalg.norm(a - b))
    except Exception:
        return 999.0


def _colors_match(hex_a: Optional[str], hex_b: Optional[str], tol: float = 0.05) -> bool:
    if not hex_a or not hex_b:
        return False
    if hex_a.upper() == hex_b.upper():
        return True
    return _color_hex_distance(hex_a, hex_b) <= tol


def _to_hex_safe(color_val: Any) -> Optional[str]:
    if color_val is None:
        return None
    try:
        from matplotlib import colors as mcolors

        if isinstance(color_val, str):
            if color_val.lower() in ("none", ""):
                return None
            return mcolors.to_hex(color_val, keep_alpha=False).upper()
        arr = np.asarray(color_val)
        if arr.size == 0:
            return None
        if arr.ndim == 2:
            if arr.shape[0] == 0:
                return None
            first = arr[0]
            if arr.shape[1] >= 4 and float(first[3]) == 0.0:
                return None
            return mcolors.to_hex(first[:3], keep_alpha=False).upper()
        if arr.ndim == 1 and arr.size >= 3:
            if arr.size >= 4 and float(arr[3]) == 0.0:
                return None
            return mcolors.to_hex(arr[:3], keep_alpha=False).upper()
    except Exception:
        return None
    return None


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
# Real Matplotlib Plotted-Object Extraction, Glyph Audit & Legend Occlusion
# ---------------------------------------------------------------------------

def check_figure_text_glyphs(fig: Any) -> Dict[str, Any]:
    """Check all visible Text artists in a Matplotlib Figure for missing glyphs (e.g. CJK tofu).

    Explicitly validates Matplotlib mathtext ($...$, subscripts _, superscripts ^, Greek macros)
    via MathTextParser so legitimate scientific notation ($R^2$, CO$_2$, $\\mu$M) produces 0 false positives.
    """
    import matplotlib.pyplot as plt
    from matplotlib import font_manager, ft2font, mathtext

    # Build combined codepoint coverage across configured font.sans-serif fallback chain
    chain = list(plt.rcParams.get("font.sans-serif", []))
    if "DejaVu Sans" not in chain:
        chain.append("DejaVu Sans")

    covered_cps: set[int] = set()
    resolved_fonts: List[str] = []
    for fname in chain:
        try:
            fp = font_manager.findfont(font_manager.FontProperties(family=fname), fallback_to_default=False)
            if fp and fp not in resolved_fonts:
                resolved_fonts.append(fp)
                cm = ft2font.FT2Font(fp).get_charmap()
                covered_cps.update(cm.keys())
        except Exception:
            continue
    if not covered_cps:
        try:
            fp = font_manager.findfont("DejaVu Sans")
            resolved_fonts.append(fp)
            covered_cps.update(ft2font.FT2Font(fp).get_charmap().keys())
        except Exception:
            pass

    mt_parser = mathtext.MathTextParser("agg")
    missing_records: List[Dict[str, Any]] = []
    mathtext_errors: List[str] = []
    checked_texts = 0

    all_texts = []
    try:
        if getattr(fig, "_suptitle", None) is not None and fig._suptitle.get_visible():
            all_texts.append(("suptitle", fig._suptitle))
    except Exception:
        pass
    for ax_idx, ax in enumerate(fig.axes):
        if not ax.get_visible():
            continue
        all_texts.append((f"ax[{ax_idx}].title", ax.title))
        all_texts.append((f"ax[{ax_idx}].xlabel", ax.xaxis.label))
        all_texts.append((f"ax[{ax_idx}].ylabel", ax.yaxis.label))
        for ti, t in enumerate(ax.get_xticklabels()):
            all_texts.append((f"ax[{ax_idx}].xtick[{ti}]", t))
        for ti, t in enumerate(ax.get_yticklabels()):
            all_texts.append((f"ax[{ax_idx}].ytick[{ti}]", t))
        for ti, t in enumerate(ax.texts):
            all_texts.append((f"ax[{ax_idx}].text[{ti}]", t))
        leg = ax.get_legend()
        if leg is not None and leg.get_visible():
            if leg.get_title() is not None:
                all_texts.append((f"ax[{ax_idx}].legend.title", leg.get_title()))
            for ti, t in enumerate(leg.get_texts()):
                all_texts.append((f"ax[{ax_idx}].legend.text[{ti}]", t))

    for locator, text_obj in all_texts:
        try:
            if not text_obj.get_visible():
                continue
            txt = str(text_obj.get_text() or "")
        except Exception:
            continue
        if not txt.strip():
            continue
        checked_texts += 1

        # Validate mathtext segments ($...$) directly with Matplotlib's MathTextParser
        # and remove them before checking plain-font charmap coverage.
        if "$" in txt:
            segs = MATHTEXT_SEG_RE.findall(txt)
            for seg in segs:
                try:
                    mt_parser.parse(seg)
                except Exception as exc:
                    mathtext_errors.append(f"{locator}: invalid mathtext {seg!r}: {exc}")
            plain = MATHTEXT_SEG_RE.sub(" ", txt)
        else:
            plain = txt

        # Also inspect font specific to this text object if it overrides global rcParams
        local_cps = set(covered_cps)
        try:
            fp_local = font_manager.findfont(text_obj.get_fontproperties(), fallback_to_default=True)
            if fp_local:
                local_cps.update(ft2font.FT2Font(fp_local).get_charmap().keys())
        except Exception:
            pass

        missing_chars: List[str] = []
        for ch in plain:
            cp = ord(ch)
            if ch.isspace() or cp < 32:
                continue
            if cp == 0x2212:  # Unicode minus handled by axes.unicode_minus=False or DejaVu
                continue
            if cp not in local_cps and ch not in missing_chars:
                missing_chars.append(ch)
        if missing_chars:
            missing_records.append(
                {
                    "locator": locator,
                    "text_excerpt": txt[:80],
                    "missing_chars": missing_chars[:12],
                    "missing_codepoints": [f"U+{ord(c):04X}" for c in missing_chars[:12]],
                }
            )

    status = "FAIL" if (missing_records or mathtext_errors) else "PASS"
    return {
        "status": status,
        "checked_text_artists": checked_texts,
        "resolved_font_files": [Path(f).name for f in resolved_fonts],
        "missing_glyphs": missing_records,
        "mathtext_errors": mathtext_errors,
    }


def _extract_handle_color_style(handle: Any) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Return (color_hex, marker, linestyle) for a Matplotlib legend handle."""
    from matplotlib.collections import PathCollection, PolyCollection
    from matplotlib.container import BarContainer, ErrorbarContainer
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    if isinstance(handle, ErrorbarContainer):
        data_line = handle.lines[0] if handle.lines else None
        if data_line is not None:
            mfc = _to_hex_safe(data_line.get_markerfacecolor())
            lc = _to_hex_safe(data_line.get_color())
            col = mfc or lc
            mk = str(data_line.get_marker()) if data_line.get_marker() not in (None, "", "None") else None
            ls = str(data_line.get_linestyle()) if data_line.get_linestyle() not in (None, "", "None") else None
            return col, mk, ls
        return None, None, None
    if isinstance(handle, BarContainer):
        if len(handle.patches) > 0:
            return _to_hex_safe(handle.patches[0].get_facecolor()), None, None
        return None, None, None
    if isinstance(handle, Line2D):
        mfc = _to_hex_safe(handle.get_markerfacecolor())
        lc = _to_hex_safe(handle.get_color())
        # Prefer line color unless line is hidden ('None') and marker is visible
        ls_raw = handle.get_linestyle()
        col = (mfc if (str(ls_raw) in ("None", "none", "") and mfc) else (lc or mfc))
        mk = str(handle.get_marker()) if handle.get_marker() not in (None, "", "None") else None
        ls = str(ls_raw) if ls_raw not in (None, "", "None") else None
        return col, mk, ls
    if isinstance(handle, (PathCollection, PolyCollection)):
        fc = _to_hex_safe(handle.get_facecolor())
        ec = _to_hex_safe(handle.get_edgecolor())
        return fc or ec, None, None
    if isinstance(handle, Patch):
        return _to_hex_safe(handle.get_facecolor()) or _to_hex_safe(handle.get_edgecolor()), None, None
    if hasattr(handle, "get_facecolor"):
        return _to_hex_safe(handle.get_facecolor()), None, None
    if hasattr(handle, "get_color"):
        return _to_hex_safe(handle.get_color()), None, None
    return None, None, None


def extract_axes_rendered_objects(
    ax: Any,
    fig: Any = None,
    panel_id: str = "A",
) -> Dict[str, Any]:
    """Inspect a live Matplotlib Axes and extract exact plotted artist geometry and text claims.

    Reads directly from Matplotlib artists (PathCollection, BarContainer, ErrorbarContainer,
    Line2D, PolyCollection, AxesImage, Legend, Ticks, Annotations) — never guesses numbers from PNG pixels.
    """
    from matplotlib.collections import PathCollection, PolyCollection
    from matplotlib.container import BarContainer, ErrorbarContainer

    fig_obj = fig or ax.figure
    renderer = None
    try:
        fig_obj.canvas.draw()
        renderer = fig_obj.canvas.get_renderer()
    except Exception:
        renderer = None

    x_lim = [round(float(v), 8) for v in ax.get_xlim()]
    y_lim = [round(float(v), 8) for v in ax.get_ylim()]
    x_scale = str(ax.get_xscale())
    y_scale = str(ax.get_yscale())

    xticks = [float(v) for v in ax.get_xticks()]
    yticks = [float(v) for v in ax.get_yticks()]
    xticklabels = [t.get_text() for t in ax.get_xticklabels()]
    yticklabels = [t.get_text() for t in ax.get_yticklabels()]
    annotations = [t.get_text() for t in ax.texts if t.get_visible() and str(t.get_text()).strip()]

    # Collect explicit n=/N= text claims across ticks, title, annotations, and legend
    text_n_claims: List[Dict[str, Any]] = []
    on_figure_error_kinds: List[Dict[str, Any]] = []

    def _scan_text(locator: str, txt: str, is_tick_or_legend: bool = False) -> None:
        if not txt or not str(txt).strip():
            return
        if is_tick_or_legend:
            grp, grp_n = _strip_group_n(txt)
            if grp_n is not None:
                text_n_claims.append(
                    {"locator": locator, "scope": "group", "group": grp, "n": grp_n, "raw_text": txt}
                )
        else:
            for m in N_CLAIM_RE.finditer(txt):
                sym, val = m.group(1), int(m.group(2))
                scope = "total" if sym == "N" else "mentioned"
                text_n_claims.append(
                    {"locator": locator, "scope": scope, "group": None, "n": val, "raw_text": txt[:120]}
                )
        ek = _parse_error_bar_kind(txt)
        if ek and ek != "none":
            on_figure_error_kinds.append({"locator": locator, "kind": ek, "raw_text": txt[:120]})

    _scan_text("title", ax.get_title(), is_tick_or_legend=False)
    for i, lbl in enumerate(xticklabels):
        _scan_text(f"xtick[{i}]", lbl, is_tick_or_legend=True)
    for i, lbl in enumerate(yticklabels):
        _scan_text(f"ytick[{i}]", lbl, is_tick_or_legend=True)
    for i, ann in enumerate(annotations):
        _scan_text(f"annotation[{i}]", ann, is_tick_or_legend=False)

    # Legend extraction
    legend_entries: List[Dict[str, Any]] = []
    legend_title = None
    leg = ax.get_legend()
    if leg is not None and leg.get_visible():
        if leg.get_title() is not None and str(leg.get_title().get_text()).strip():
            legend_title = str(leg.get_title().get_text()).strip()
            _scan_text("legend.title", legend_title, is_tick_or_legend=False)
        handles = getattr(leg, "legend_handles", getattr(leg, "legendHandles", []))
        texts = leg.get_texts()
        for li, (h, t) in enumerate(zip(handles, texts)):
            raw_lbl = str(t.get_text() or "").strip()
            grp_name, grp_n = _strip_group_n(raw_lbl)
            col_hex, mk, ls = _extract_handle_color_style(h)
            entry = {
                "index": li,
                "label": raw_lbl,
                "group_name": grp_name,
                "claimed_n": grp_n,
                "color_hex": col_hex,
                "marker": mk,
                "linestyle": ls,
                "is_auxiliary": _is_auxiliary_legend_label(raw_lbl),
            }
            legend_entries.append(entry)
            _scan_text(f"legend[{li}]", raw_lbl, is_tick_or_legend=True)

    # Collect errorbar internal artist IDs so we don't duplicate them as plain lines
    eb_line_ids: set[int] = set()
    errorbars: List[Dict[str, Any]] = []
    bars: List[Dict[str, Any]] = []

    def _nearest_tick_label(pos: float, ticks: List[float], labels: List[str]) -> Optional[str]:
        if not ticks or not labels:
            return None
        best_i = int(np.argmin([abs(t - pos) for t in ticks]))
        if best_i < len(labels) and abs(ticks[best_i] - pos) <= 0.65:
            grp, _ = _strip_group_n(labels[best_i])
            return grp
        return None

    for container in ax.containers:
        if isinstance(container, BarContainer):
            orient = getattr(container, "orientation", "vertical")
            c_label = str(container.get_label() or "")
            for bi, rect in enumerate(container.patches):
                if orient == "horizontal":
                    pos = float(rect.get_y() + rect.get_height() / 2.0)
                    base = float(rect.get_x())
                    val = float(rect.get_width())
                    cat = _nearest_tick_label(pos, yticks, yticklabels)
                else:
                    pos = float(rect.get_x() + rect.get_width() / 2.0)
                    base = float(rect.get_y())
                    val = float(rect.get_height())
                    cat = _nearest_tick_label(pos, xticks, xticklabels)
                bars.append(
                    {
                        "index": bi,
                        "orientation": orient,
                        "position": round(pos, 6),
                        "category_label": cat,
                        "base": round(base, 8),
                        "value": round(val, 8),
                        "top": round(base + val, 8),
                        "color_hex": _to_hex_safe(rect.get_facecolor()),
                        "hatch": rect.get_hatch() or "",
                        "container_label": c_label if not c_label.startswith("_") else "",
                    }
                )
        elif isinstance(container, ErrorbarContainer):
            data_line, caplines, barlinecols = container.lines
            if data_line is not None:
                eb_line_ids.add(id(data_line))
            for cl in caplines or []:
                eb_line_ids.add(id(cl))
            c_label = str(container.get_label() or "")
            if c_label.startswith("_"):
                c_label = ""
            grp_name, grp_n = _strip_group_n(c_label) if c_label else ("", None)
            color_hex = None
            if data_line is not None:
                color_hex = _to_hex_safe(data_line.get_markerfacecolor()) or _to_hex_safe(data_line.get_color())
            if color_hex is None and barlinecols:
                color_hex = _to_hex_safe(barlinecols[0].get_color())

            # Optional explicit data_line centers (for asymmetric or exact center reference)
            dl_x = np.asarray(data_line.get_xdata(), dtype=float) if data_line is not None else np.array([])
            dl_y = np.asarray(data_line.get_ydata(), dtype=float) if data_line is not None else np.array([])

            segments_out: List[Dict[str, Any]] = []
            for blc in barlinecols or []:
                for si, seg in enumerate(blc.get_segments()):
                    seg_arr = np.asarray(seg, dtype=float)
                    if seg_arr.shape != (2, 2) or not np.all(np.isfinite(seg_arr)):
                        continue
                    x0, y0 = float(seg_arr[0, 0]), float(seg_arr[0, 1])
                    x1, y1 = float(seg_arr[1, 0]), float(seg_arr[1, 1])
                    if abs(x0 - x1) <= 1e-9 * max(1.0, abs(x0), abs(x1)):
                        low, high = min(y0, y1), max(y0, y1)
                        center_y = float(dl_y[si]) if si < dl_y.size and np.isfinite(dl_y[si]) else 0.5 * (low + high)
                        cat = _nearest_tick_label(x0, xticks, xticklabels)
                        segments_out.append(
                            {
                                "orientation": "vertical",
                                "x": round(x0, 8),
                                "center": round(center_y, 8),
                                "low": round(low, 8),
                                "high": round(high, 8),
                                "half_width": round(0.5 * (high - low), 8),
                                "half_low": round(center_y - low, 8),
                                "half_high": round(high - center_y, 8),
                                "category_label": cat,
                            }
                        )
                    elif abs(y0 - y1) <= 1e-9 * max(1.0, abs(y0), abs(y1)):
                        low, high = min(x0, x1), max(x0, x1)
                        center_x = float(dl_x[si]) if si < dl_x.size and np.isfinite(dl_x[si]) else 0.5 * (low + high)
                        cat = _nearest_tick_label(y0, yticks, yticklabels)
                        segments_out.append(
                            {
                                "orientation": "horizontal",
                                "y": round(y0, 8),
                                "center": round(center_x, 8),
                                "low": round(low, 8),
                                "high": round(high, 8),
                                "half_width": round(0.5 * (high - low), 8),
                                "half_low": round(center_x - low, 8),
                                "half_high": round(high - center_x, 8),
                                "category_label": cat,
                            }
                        )
            errorbars.append(
                {
                    "label": c_label,
                    "group_name": grp_name,
                    "claimed_n": grp_n,
                    "color_hex": color_hex,
                    "n_segments": len(segments_out),
                    "segments": segments_out,
                }
            )

    # Scatter collections & fill_between ribbons
    scatter_series: List[Dict[str, Any]] = []
    ribbons: List[Dict[str, Any]] = []
    data_points_for_occlusion: List[np.ndarray] = []

    for col in ax.collections:
        if not col.get_visible():
            continue
        if isinstance(col, PathCollection):
            offsets = np.asarray(col.get_offsets(), dtype=float)
            if offsets.ndim != 2 or offsets.shape[0] == 0:
                continue
            finite_mask = np.isfinite(offsets[:, 0]) & np.isfinite(offsets[:, 1])
            pts = offsets[finite_mask]
            if pts.shape[0] == 0:
                continue
            data_points_for_occlusion.append(pts)
            raw_lbl = str(col.get_label() or "")
            if raw_lbl.startswith("_"):
                raw_lbl = ""
            grp_name, grp_n = _strip_group_n(raw_lbl) if raw_lbl else ("", None)
            has_cmap = col.get_array() is not None and len(np.asarray(col.get_array()).ravel()) > 0
            fc_hex = None if has_cmap else _to_hex_safe(col.get_facecolor())
            xv = pts[:, 0]
            yv = pts[:, 1]
            rec: Dict[str, Any] = {
                "label": raw_lbl,
                "group_name": grp_name,
                "claimed_n": grp_n,
                "color_hex": fc_hex,
                "has_colormap": bool(has_cmap),
                "n_points": int(pts.shape[0]),
                "x_min": round(float(np.min(xv)), 8),
                "x_max": round(float(np.max(xv)), 8),
                "x_mean": round(float(np.mean(xv)), 8),
                "y_min": round(float(np.min(yv)), 8),
                "y_max": round(float(np.max(yv)), 8),
                "y_mean": round(float(np.mean(yv)), 8),
                "y_median": round(float(np.median(yv)), 8),
                "y_sd": round(float(np.std(yv, ddof=1)), 8) if pts.shape[0] > 1 else 0.0,
                "all_x_positive": bool(np.all(xv > 0)),
                "all_y_positive": bool(np.all(yv > 0)),
            }
            if pts.shape[0] <= 2000:
                rec["x_values"] = [round(float(v), 7) for v in xv]
                rec["y_values"] = [round(float(v), 7) for v in yv]
            else:
                rec["y_quantiles"] = [round(float(v), 7) for v in np.percentile(yv, [0, 10, 25, 50, 75, 90, 100])]
            scatter_series.append(rec)
        elif isinstance(col, PolyCollection):
            raw_lbl = str(col.get_label() or "")
            if raw_lbl.startswith("_"):
                raw_lbl = ""
            fc_hex = _to_hex_safe(col.get_facecolor())
            envelope_pts: List[Dict[str, float]] = []
            for pth in col.get_paths():
                verts = np.asarray(pth.vertices, dtype=float)
                if verts.ndim != 2 or verts.shape[0] < 4:
                    continue
                verts = verts[np.isfinite(verts[:, 0]) & np.isfinite(verts[:, 1])]
                if verts.shape[0] < 4:
                    continue
                # Group vertices by rounded x to recover upper/lower fill_between envelopes
                by_x: Dict[float, List[float]] = {}
                for vx, vy in verts:
                    xk = round(float(vx), 7)
                    by_x.setdefault(xk, []).append(float(vy))
                for xk in sorted(by_x.keys()):
                    ys = by_x[xk]
                    if len(ys) >= 2:
                        lo, hi = min(ys), max(ys)
                        envelope_pts.append(
                            {
                                "x": xk,
                                "low": round(lo, 8),
                                "high": round(hi, 8),
                                "center": round(0.5 * (lo + hi), 8),
                                "half_width": round(0.5 * (hi - lo), 8),
                            }
                        )
            if envelope_pts:
                ribbons.append(
                    {
                        "label": raw_lbl,
                        "color_hex": fc_hex,
                        "n_x_nodes": len(envelope_pts),
                        "nodes": envelope_pts[:200],
                    }
                )

    # Lines (excluding errorbar internal lines and axes-transform axhline/axvline reference lines)
    lines_out: List[Dict[str, Any]] = []
    for ln in ax.lines:
        if not ln.get_visible() or id(ln) in eb_line_ids:
            continue
        # Skip pure reference lines using blended transforms (axhline / axvline)
        if ln.get_transform() != ax.transData:
            continue
        try:
            xd_raw = ln.get_xdata()
            yd_raw = ln.get_ydata()
            # Convert datetime xdata if needed via matplotlib.dates
            xd_arr = np.asarray(xd_raw)
            if np.issubdtype(xd_arr.dtype, np.datetime64):
                import matplotlib.dates as mdates

                xd = np.asarray(mdates.date2num(xd_arr), dtype=float)
            else:
                xd = np.asarray(xd_raw, dtype=float)
            yd = np.asarray(yd_raw, dtype=float)
        except Exception:
            continue
        if xd.size == 0 or yd.size == 0 or xd.size != yd.size:
            continue
        mask = np.isfinite(xd) & np.isfinite(yd)
        xd, yd = xd[mask], yd[mask]
        if xd.size == 0:
            continue
        raw_lbl = str(ln.get_label() or "")
        if raw_lbl.startswith("_"):
            raw_lbl = ""
        grp_name, grp_n = _strip_group_n(raw_lbl) if raw_lbl else ("", None)
        # Include labeled curves or non-trivial curves in occlusion points
        if raw_lbl and not _is_auxiliary_legend_label(raw_lbl):
            data_points_for_occlusion.append(np.column_stack([xd, yd]))
        lines_out.append(
            {
                "label": raw_lbl,
                "group_name": grp_name,
                "claimed_n": grp_n,
                "color_hex": _to_hex_safe(ln.get_color()),
                "marker": str(ln.get_marker()) if ln.get_marker() not in (None, "", "None") else None,
                "linestyle": str(ln.get_linestyle()),
                "n_points": int(xd.size),
                "x_values": [round(float(v), 7) for v in xd[:500]],
                "y_values": [round(float(v), 7) for v in yd[:500]],
                "all_x_positive": bool(np.all(xd > 0)),
                "all_y_positive": bool(np.all(yd > 0)),
            }
        )

    # Bar tops for occlusion check
    if bars:
        bpts = []
        for b in bars:
            if b["orientation"] == "horizontal":
                bpts.append([b["top"], b["position"]])
            else:
                bpts.append([b["position"], b["top"]])
        if bpts:
            data_points_for_occlusion.append(np.asarray(bpts, dtype=float))

    # Heatmap images
    images_out: List[Dict[str, Any]] = []
    for im in ax.images:
        if not im.get_visible():
            continue
        arr = np.asarray(im.get_array(), dtype=float)
        if arr.ndim == 2:
            vmin, vmax = im.get_clim()
            images_out.append(
                {
                    "shape": [int(arr.shape[0]), int(arr.shape[1])],
                    "vmin": round(float(vmin), 6) if vmin is not None else None,
                    "vmax": round(float(vmax), 6) if vmax is not None else None,
                    "cmap": im.get_cmap().name if im.get_cmap() is not None else None,
                    "matrix": [[None if math.isnan(float(v)) else round(float(v), 6) for v in row] for row in arr]
                    if arr.size <= 400
                    else None,
                }
            )

    # Legend-vs-Data Occlusion check (display coordinates; NEVER flags normal errorbar-point intersection!)
    legend_occlusion: Dict[str, Any] = {
        "has_legend": leg is not None and leg.get_visible(),
        "evaluated": False,
        "occluded_points": 0,
        "total_data_points": 0,
        "occluded_fraction": 0.0,
        "status": "PASS",
    }
    if leg is not None and leg.get_visible() and renderer is not None and data_points_for_occlusion:
        try:
            leg_bbox = leg.get_window_extent(renderer)
            all_pts = np.vstack(data_points_for_occlusion)
            disp_pts = ax.transData.transform(all_pts)
            inside = (
                (disp_pts[:, 0] >= leg_bbox.x0)
                & (disp_pts[:, 0] <= leg_bbox.x1)
                & (disp_pts[:, 1] >= leg_bbox.y0)
                & (disp_pts[:, 1] <= leg_bbox.y1)
            )
            occ = int(np.sum(inside))
            tot = int(all_pts.shape[0])
            frac = occ / max(tot, 1)
            occ_status = "FAIL" if (occ >= 8 or frac >= 0.15) else ("WARN" if occ >= 2 and frac >= 0.04 else "PASS")
            legend_occlusion = {
                "has_legend": True,
                "evaluated": True,
                "occluded_points": occ,
                "total_data_points": tot,
                "occluded_fraction": round(frac, 4),
                "status": occ_status,
            }
        except Exception as exc:
            legend_occlusion["error"] = str(exc)

    # Check rendered axes physical dimensions (catches constrained_layout collapse!)
    axes_layout: Dict[str, Any] = {"evaluated": False, "status": "PASS"}
    if renderer is not None:
        try:
            ax_bbox = ax.get_window_extent(renderer)
            dpi_cur = float(getattr(fig_obj, "dpi", 100.0) or 100.0)
            w_mm = round((ax_bbox.width / dpi_cur) * MM_PER_INCH, 2)
            h_mm = round((ax_bbox.height / dpi_cur) * MM_PER_INCH, 2)
            collapsed = bool(w_mm < 15.0 or h_mm < 15.0)
            axes_layout = {
                "evaluated": True,
                "width_mm": w_mm,
                "height_mm": h_mm,
                "collapsed": collapsed,
                "status": "FAIL" if collapsed else "PASS",
            }
        except Exception as exc:
            axes_layout["error"] = str(exc)

    return {
        "panel_id": panel_id,
        "x_scale": x_scale,
        "y_scale": y_scale,
        "x_lim": x_lim,
        "y_lim": y_lim,
        "axes_layout": axes_layout,
        "title": ax.get_title(),
        "x_label": ax.get_xlabel(),
        "y_label": ax.get_ylabel(),
        "xticklabels": xticklabels,
        "yticklabels": yticklabels,
        "annotations": annotations,
        "text_n_claims": text_n_claims,
        "on_figure_error_kinds": on_figure_error_kinds,
        "legend_title": legend_title,
        "legend_entries": legend_entries,
        "legend_occlusion": legend_occlusion,
        "bars": bars,
        "errorbars": errorbars,
        "scatter_series": scatter_series,
        "lines": lines_out,
        "ribbons": ribbons,
        "images": images_out,
    }


def extract_figure_rendered_objects(
    fig: Any,
    panel_axes_map: Sequence[Tuple[str, Any]],
) -> Dict[str, Any]:
    """Extract rendered artist objects for all panel axes plus figure-wide glyph coverage."""
    by_panel: Dict[str, Dict[str, Any]] = {}
    for pid, ax in panel_axes_map:
        by_panel[str(pid)] = extract_axes_rendered_objects(ax, fig=fig, panel_id=str(pid))
    glyph_audit = check_figure_text_glyphs(fig)
    return {
        "panels": by_panel,
        "glyph_audit": glyph_audit,
    }


# ---------------------------------------------------------------------------
# PNG Header, tEXt Provenance & Pixel Inspection (Pillow + pure-stdlib fallback)
# ---------------------------------------------------------------------------

def parse_png_header_stdlib(png_path: Path) -> Dict[str, Any]:
    data = png_path.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return {"valid_png": False, "error": "Invalid PNG signature"}
    pos = 8
    width = height = None
    dpi_x = dpi_y = None
    text_chunks: Dict[str, str] = {}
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
        elif chunk_type == b"tEXt" and b"\x00" in chunk_data:
            k_raw, v_raw = chunk_data.split(b"\x00", 1)
            try:
                text_chunks[k_raw.decode("latin-1")] = v_raw.decode("utf-8", errors="replace")
            except Exception:
                pass
        elif chunk_type == b"IEND":
            break
    return {
        "valid_png": width is not None and height is not None,
        "width_px": width,
        "height_px": height,
        "dpi_x": dpi_x,
        "dpi_y": dpi_y,
        "text_chunks": text_chunks,
    }


def audit_png_image(
    png_path: Path,
    target_dpi: int = 300,
    target_width_mm: Optional[float] = None,
    expected_sha256: Optional[str] = None,
    expected_content_sha256: Optional[str] = None,
    expected_plot_data_sha256: Optional[str] = None,
) -> Dict[str, Any]:
    if not png_path.is_file():
        return {"status": "FAIL", "error": f"PNG file missing: {png_path}", "failures": [f"PNG file missing: {png_path}"], "warnings": []}

    hdr = parse_png_header_stdlib(png_path)
    if not hdr.get("valid_png"):
        err = hdr.get("error", "Invalid PNG")
        return {"status": "FAIL", "error": err, "failures": [err], "warnings": []}

    dpi_x = hdr.get("dpi_x")
    dpi_y = hdr.get("dpi_y")
    width_px = hdr["width_px"]
    height_px = hdr["height_px"]
    text_chunks = hdr.get("text_chunks", {})
    actual_sha256 = sha256_file(png_path)

    pixel_checks: Dict[str, Any] = {"pillow_used": False}
    warnings: List[str] = []
    failures: List[str] = []

    # Preview freshness / provenance checks
    if expected_sha256 and actual_sha256 != expected_sha256:
        failures.append(
            f"STALE_OR_MODIFIED_PNG_PREVIEW: PNG on disk sha256 ({actual_sha256[:12]}) != spec sha256 ({expected_sha256[:12]})."
        )
    if expected_content_sha256:
        emb_content = text_chunks.get("figure_content_sha256")
        if emb_content and emb_content != expected_content_sha256:
            failures.append(
                f"STALE_PNG_PREVIEW: PNG embedded figure_content_sha256 ({emb_content[:12]}) != current spec content hash ({expected_content_sha256[:12]}); re-render figure."
            )
    if expected_plot_data_sha256:
        emb_data = text_chunks.get("plot_data_sha256")
        if emb_data and emb_data != expected_plot_data_sha256:
            failures.append(
                f"STALE_PNG_PREVIEW: PNG embedded plot_data_sha256 ({emb_data[:12]}) != plotting CSV sha256 ({expected_plot_data_sha256[:12]}); re-render figure."
            )

    if Image is not None:
        with Image.open(png_path) as im:
            rgb = im.convert("RGB")
            if dpi_x is None and "dpi" in im.info:
                d = im.info["dpi"]
                dpi_x, dpi_y = round(float(d[0]), 1), round(float(d[1]), 1)
            arr = np.asarray(rgb, dtype=np.float32) / 255.0
            lum = 0.2126 * arr[:, :, 0] + 0.7152 * arr[:, :, 1] + 0.0722 * arr[:, :, 2]

            ink_mask = lum < 0.96
            ink_ratio = float(np.mean(ink_mask))
            dark_ink_exists = bool(np.min(lum) < 0.40)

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
        "sha256": actual_sha256,
        "text_chunks": {k: v for k, v in text_chunks.items() if k in ("figure_content_sha256", "plot_data_sha256", "figure_id")},
        "pixel_checks": pixel_checks,
        "warnings": warnings,
        "failures": failures,
    }


# ---------------------------------------------------------------------------
# Source Loading, Filtering & Independent Statistical Verification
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


def _apply_panel_filter(df: pd.DataFrame, panel: Dict[str, Any]) -> pd.DataFrame:
    """Apply optional panel-level facet filter (e.g. {'col': 'region', 'value': 'North'} or filter_query)."""
    out = df
    pf = panel.get("panel_filter")
    if isinstance(pf, dict) and pf.get("col") in out.columns:
        out = out[out[pf["col"]].astype(str) == str(pf["value"])]
    fq = panel.get("filter_query")
    if fq:
        out = out.query(str(fq))
    return out


def _expected_error_value(arr: np.ndarray, err_kind: Optional[str]) -> Optional[float]:
    n = int(arr.size)
    if n <= 1 or err_kind in (None, "none"):
        return 0.0 if err_kind == "none" else None
    sd = float(np.std(arr, ddof=1))
    se = sd / math.sqrt(n)
    if err_kind == "sd":
        return sd
    if err_kind == "se":
        return se
    if err_kind == "ci95":
        return _t_crit_95(n - 1) * se
    if err_kind == "iqr":
        q25, q75 = [float(v) for v in np.percentile(arr, [25, 75])]
        return q75 - q25
    return None


def _diagnose_error_bar_mismatch(
    group_label: str,
    drawn_hw: float,
    arr: np.ndarray,
    declared_kind: str,
) -> Optional[str]:
    """Return specific diagnostic failure string if drawn errorbar half-width mismatches declared kind."""
    n = int(arr.size)
    if n <= 1:
        return None
    sd = float(np.std(arr, ddof=1))
    se = sd / math.sqrt(n)
    ci95 = _t_crit_95(n - 1) * se
    expected = {"sd": sd, "se": se, "ci95": ci95}.get(declared_kind)
    if expected is None:
        return None
    tol = max(1e-4, 2.5e-3 * max(abs(expected), abs(sd), 1e-6))
    if abs(drawn_hw - expected) <= tol:
        return None

    # Check if it masquerades as another standard error metric (e.g., SD plotted while SE declared!)
    other_matches = []
    for cand_name, cand_val in (("SD", sd), ("SE", se), ("95% CI", ci95)):
        if cand_name.lower().replace("95% ", "") == declared_kind.replace("95", ""):
            continue
        if abs(drawn_hw - cand_val) <= max(1e-4, 3e-3 * max(abs(cand_val), 1e-6)):
            other_matches.append((cand_name, cand_val))
    if other_matches:
        matched_name, matched_val = other_matches[0]
        return (
            f"ERROR_BAR_MISLABELED: Group '{group_label}' rendered error bar half-width ({drawn_hw:.6f}) "
            f"matches {matched_name} ({matched_val:.6f}), NOT declared {declared_kind.upper()} ({expected:.6f})."
        )
    return (
        f"ERROR_BAR_VALUE_MISMATCH: Group '{group_label}' rendered error bar half-width ({drawn_hw:.6f}) "
        f"does not match source {declared_kind.upper()} ({expected:.6f}, SD={sd:.6f}, SE={se:.6f}, CI95={ci95:.6f})."
    )


def _check_legend_color_to_group_consistency(
    rendered: Dict[str, Any],
    source_groups: Dict[str, Dict[str, Any]],
    mode: str,
    failures: List[str],
    repair_actions: List[Dict[str, Any]],
    evidence: List[Dict[str, Any]],
) -> int:
    """Verify legend handle colors map to the ACTUAL plotted artist data matching each legend group in source_df.

    Catches BOTH handle-label swaps (ax.legend(handles, swapped_labels)) AND data-label swaps.
    Returns number of checked legend-series metrics.
    """
    leg_entries = [e for e in rendered.get("legend_entries", []) if not e.get("is_auxiliary")]
    if not leg_entries or not source_groups:
        return 0

    checked = 0
    # Build candidate rendered artists (scatter, lines, or errorbars)
    artists: List[Dict[str, Any]] = []
    if mode in ("scatter", "distribution", "pca"):
        for sc in rendered.get("scatter_series", []):
            if sc.get("color_hex"):
                artists.append(
                    {
                        "kind": "scatter",
                        "label": sc.get("label", ""),
                        "group_name": sc.get("group_name", ""),
                        "color_hex": sc.get("color_hex"),
                        "n": sc.get("n_points"),
                        "y_mean": sc.get("y_mean"),
                        "x_mean": sc.get("x_mean"),
                        "y_values": sc.get("y_values"),
                        "x_values": sc.get("x_values"),
                    }
                )
    if mode in ("line", "timeseries"):
        for ln in rendered.get("lines", []):
            if ln.get("color_hex") and ln.get("y_values") and not _is_auxiliary_legend_label(ln.get("label", "")):
                yv = np.asarray(ln["y_values"], dtype=float)
                artists.append(
                    {
                        "kind": "line",
                        "label": ln.get("label", ""),
                        "group_name": ln.get("group_name", ""),
                        "color_hex": ln.get("color_hex"),
                        "n": ln.get("n_points"),
                        "y_mean": float(np.mean(yv)),
                        "y_values": ln["y_values"],
                    }
                )
    if mode == "zscore":
        for eb in rendered.get("errorbars", []):
            if eb.get("color_hex") and eb.get("segments"):
                centers = [s["center"] for s in eb["segments"]]
                artists.append(
                    {
                        "kind": "errorbar",
                        "label": eb.get("label", ""),
                        "group_name": eb.get("group_name", ""),
                        "color_hex": eb.get("color_hex"),
                        "n": len(centers),
                        "y_mean": float(np.mean(centers)),
                        "y_values": centers,
                    }
                )

    if not artists:
        return 0

    for le in leg_entries:
        g_lbl = le.get("group_name") or le.get("label")
        leg_col = le.get("color_hex")
        if g_lbl not in source_groups or not leg_col:
            continue

        # Find artist whose rendered color matches this legend handle's color
        matched_artists = [a for a in artists if _colors_match(a.get("color_hex"), leg_col)]
        if not matched_artists:
            continue
        # If multiple share color, pick the one with matching group_name if available
        art = next((a for a in matched_artists if a.get("group_name") == g_lbl), matched_artists[0])
        src_rec = source_groups[g_lbl]

        # Check 1: Artist internal label vs legend label for the SAME color (direct ax.legend handle swap!)
        if art.get("group_name") and art["group_name"] != g_lbl and art["group_name"] in source_groups:
            msg = (
                f"LEGEND_SWAP_DETECTED: Legend assigns label '{g_lbl}' to color {leg_col}, "
                f"but the rendered {art['kind']} artist with color {leg_col} belongs to '{art['group_name']}'."
            )
            failures.append(msg)
            repair_actions.append(
                {
                    "issue": "legend_swap",
                    "legend_label": g_lbl,
                    "color_hex": leg_col,
                    "actual_artist_group": art["group_name"],
                    "action": f"Re-bind legend label '{g_lbl}' to its true plotted series color/handle.",
                }
            )
            evidence.append({"item": f"legend_mapping[{g_lbl}]", "status": "FAILED", "detail": msg})
            checked += 1
            continue

        # Check 2: Compare rendered artist's actual plotted mean/values against independent source group g_lbl!
        if "y_mean" in src_rec and art.get("y_mean") is not None:
            exp_m = float(src_rec["y_mean"])
            obs_m = float(art["y_mean"])
            tol = max(1e-4, 1e-3 * max(abs(exp_m), 1.0))
            checked += 1
            if abs(obs_m - exp_m) > tol:
                # See which source group actually matches obs_m!
                best_match_g = None
                for og, orec in source_groups.items():
                    if og != g_lbl and "y_mean" in orec:
                        if abs(obs_m - float(orec["y_mean"])) <= max(1e-4, 1e-3 * max(abs(float(orec["y_mean"])), 1.0)):
                            best_match_g = og
                            break
                if best_match_g is not None:
                    msg = (
                        f"LEGEND_SWAP_DETECTED: Legend label '{g_lbl}' (color {leg_col}) maps to plotted data "
                        f"with y_mean={obs_m:.6f}, which matches source group '{best_match_g}' (mean={source_groups[best_match_g]['y_mean']:.6f}) "
                        f"instead of '{g_lbl}' (mean={exp_m:.6f})."
                    )
                else:
                    msg = (
                        f"LEGEND_DATA_MISMATCH: Legend label '{g_lbl}' (color {leg_col}) maps to plotted data "
                        f"with y_mean={obs_m:.6f} != source '{g_lbl}' mean={exp_m:.6f}."
                    )
                failures.append(msg)
                repair_actions.append(
                    {
                        "issue": "legend_swap" if best_match_g else "series_data_mismatch",
                        "legend_label": g_lbl,
                        "color_hex": leg_col,
                        "expected_mean": round(exp_m, 6),
                        "observed_mean": round(obs_m, 6),
                        "matched_other_group": best_match_g,
                        "action": f"Fix legend/color mapping so '{g_lbl}' matches source group '{g_lbl}' data.",
                    }
                )
                evidence.append(
                    {
                        "item": f"legend_data_alignment[{g_lbl}]",
                        "status": "FAILED",
                        "expected": round(exp_m, 6),
                        "observed": round(obs_m, 6),
                        "detail": msg,
                    }
                )
            else:
                evidence.append(
                    {
                        "item": f"legend_data_alignment[{g_lbl}]",
                        "status": "VERIFIED",
                        "expected": round(exp_m, 6),
                        "observed": round(obs_m, 6),
                        "detail": f"Color {leg_col} legend entry matches source group '{g_lbl}'.",
                    }
                )

    return checked


def verify_panel_consistency(
    panel: Dict[str, Any],
    source_df: Optional[pd.DataFrame],
    raw_df: Optional[pd.DataFrame] = None,
    raw_rows_override: Optional[int] = None,
) -> Dict[str, Any]:
    """Verify scientific integrity & source-to-figure consistency of one panel.

    Checks BOTH spec metadata AND actual Matplotlib rendered_objects (when present) against
    independent recomputation from source_df (and raw_df for stale-denominator detection).
    Never returns PASS when checked_numeric_metrics == 0.
    """
    failures: List[str] = []
    warnings: List[str] = []
    evidence: List[Dict[str, Any]] = []
    repair_actions: List[Dict[str, Any]] = []
    checked_metrics = 0
    max_abs_diff = 0.0

    pid = str(panel.get("panel_id", "A"))
    ctype = str(panel.get("chart_type") or "")
    rendered: Optional[Dict[str, Any]] = panel.get("rendered_objects") if isinstance(panel.get("rendered_objects"), dict) else None
    sampling_rule: Optional[Dict[str, Any]] = panel.get("sampling_rule") if isinstance(panel.get("sampling_rule"), dict) else None

    # 1. Structural scientific checks
    if not str(panel.get("x_label", "")).strip():
        failures.append("Missing x-axis label.")
        evidence.append({"item": "x_label", "status": "FAILED", "detail": "Missing x-axis label."})
    else:
        evidence.append({"item": "x_label", "status": "VERIFIED", "observed": panel.get("x_label")})

    if not str(panel.get("y_label", "")).strip():
        failures.append("Missing y-axis label.")
        evidence.append({"item": "y_label", "status": "FAILED", "detail": "Missing y-axis label."})
    else:
        evidence.append({"item": "y_label", "status": "VERIFIED", "observed": panel.get("y_label")})

    # Zero baseline check ONLY for bars/stacked area (legitimate non-zero range on scatter/line/box is NEVER penalized!)
    is_bar = ctype == "bar_summary" or bool(panel.get("zero_baseline_required"))
    if is_bar:
        z_ok = bool(panel.get("zero_baseline_ok", True))
        if rendered and rendered.get("bars"):
            bar_bases_ok = all(abs(float(b.get("base", 0.0))) <= 1e-6 for b in rendered["bars"])
            orient = rendered["bars"][0].get("orientation", "vertical")
            lim = rendered.get("x_lim") if orient == "horizontal" else rendered.get("y_lim")
            lim_ok = bool(lim and len(lim) == 2 and float(lim[0]) <= 1e-9 and float(lim[1]) >= -1e-9)
            # Only require zero baseline if axis is linear (log bar is flagged separately)
            scale = rendered.get("x_scale") if orient == "horizontal" else rendered.get("y_scale")
            if scale == "linear":
                z_ok = z_ok and bar_bases_ok and lim_ok
        if not z_ok:
            msg = "Bar/area chart violates mandatory zero-baseline rule!"
            failures.append(msg)
            evidence.append({"item": "zero_baseline", "status": "FAILED", "detail": msg})
            repair_actions.append({"issue": "truncated_bar_baseline", "action": "Set bar axis baseline to include 0.0."})
        else:
            evidence.append({"item": "zero_baseline", "status": "VERIFIED", "detail": "Bar chart starts at zero baseline."})
    else:
        evidence.append(
            {
                "item": "axis_range_policy",
                "status": "VERIFIED",
                "detail": "Non-bar chart; non-zero axis range truncation is scientifically permitted.",
            }
        )

    err_def_text = str(panel.get("error_bar_definition", "")).strip()
    if not err_def_text:
        failures.append("Missing explicit error_bar_definition (must state SD/SE/95% CI/IQR or explicit None).")
        evidence.append({"item": "error_bar_definition", "status": "FAILED", "detail": "Empty error_bar_definition."})
    else:
        evidence.append({"item": "error_bar_definition", "status": "VERIFIED", "observed": err_def_text})

    if not panel.get("total_n") or int(panel.get("total_n", 0)) <= 0:
        failures.append("Missing or zero sample size total_n.")
        evidence.append({"item": "total_n_present", "status": "FAILED", "detail": "Missing or non-positive total_n."})

    for u_field in ("x_unit", "y_unit"):
        if str(panel.get(u_field, "")).lower() == "unspecified":
            warnings.append(f"{u_field} is marked 'unspecified'; supply physical unit or explicit 'dimensionless'.")

    # Declared error-bar kind + on-figure text consistency check
    declared_err_kind = panel.get("error_bar_kind") or _parse_error_bar_kind(err_def_text)
    if rendered:
        # Check rendered axes layout collapse (e.g., constrained_layout squashing multi-column subplots)
        alayout = rendered.get("axes_layout", {})
        if alayout.get("evaluated"):
            if alayout.get("collapsed"):
                msg = (
                    f"AXES_LAYOUT_COLLAPSED: Rendered axes box collapsed to {alayout['width_mm']}x{alayout['height_mm']} mm "
                    f"(<15 mm); shrink/wrap in-axes annotations (in_layout=False) or increase figure size."
                )
                failures.append(msg)
                repair_actions.append({"issue": "axes_layout_collapsed", "action": "Set in_layout=False on internal text badges or enlarge figure width/height."})
                evidence.append({"item": "axes_layout", "status": "FAILED", "detail": msg})
            else:
                evidence.append({"item": "axes_layout", "status": "VERIFIED", "detail": f"Rendered axes box {alayout['width_mm']}x{alayout['height_mm']} mm."})

        # Check legend occlusion from live render
        locc = rendered.get("legend_occlusion", {})
        if locc.get("evaluated"):
            if locc.get("status") == "FAIL":
                msg = (
                    f"LEGEND_OCCLUSION: Legend covers {locc['occluded_points']}/{locc['total_data_points']} "
                    f"plotted data points ({locc['occluded_fraction']*100:.1f}%)."
                )
                failures.append(msg)
                repair_actions.append({"issue": "legend_occlusion", "action": "Relocate legend or expand headroom."})
                evidence.append({"item": "legend_occlusion", "status": "FAILED", "detail": msg})
            elif locc.get("status") == "WARN":
                warnings.append(
                    f"Minor legend overlap with {locc['occluded_points']}/{locc['total_data_points']} points; consider relocating legend."
                )
                evidence.append({"item": "legend_occlusion", "status": "VERIFIED", "detail": f"Minor overlap ({locc['occluded_points']} pts)."})
            else:
                evidence.append({"item": "legend_occlusion", "status": "VERIFIED", "detail": "0 significant legend-data occlusion."})

        # Check log-axis positivity rule
        if rendered.get("x_scale") == "log":
            bad_x = [sc for sc in rendered.get("scatter_series", []) if not sc.get("all_x_positive", True)]
            bad_lx = [ln for ln in rendered.get("lines", []) if not ln.get("all_x_positive", True)]
            if bad_x or bad_lx:
                failures.append("LOG_SCALE_DOMAIN_ERROR: Non-positive x values plotted on logarithmic x-axis.")
            else:
                evidence.append({"item": "log_x_domain", "status": "VERIFIED", "detail": "All plotted x > 0 on log axis."})
        if rendered.get("y_scale") == "log":
            bad_y = [sc for sc in rendered.get("scatter_series", []) if not sc.get("all_y_positive", True)]
            bad_ly = [ln for ln in rendered.get("lines", []) if not ln.get("all_y_positive", True)]
            if bad_y or bad_ly:
                failures.append("LOG_SCALE_DOMAIN_ERROR: Non-positive y values plotted on logarithmic y-axis.")
            else:
                evidence.append({"item": "log_y_domain", "status": "VERIFIED", "detail": "All plotted y > 0 on log axis."})

        # Check conflict between panel declared error kind and on-figure text badges
        for fk in rendered.get("on_figure_error_kinds", []):
            fig_kind = fk.get("kind")
            if declared_err_kind and declared_err_kind != "none" and fig_kind and fig_kind != declared_err_kind:
                # Ignore IQR mention if panel has both boxplot (IQR) and errorbar (CI95)
                if not ({declared_err_kind, fig_kind} == {"ci95", "iqr"} and ctype == "distribution_compare"):
                    msg = (
                        f"ERROR_BAR_LABEL_CONFLICT: Spec error_bar_definition declares {declared_err_kind.upper()}, "
                        f"but figure text at {fk['locator']} states {fig_kind.upper()} ({fk['raw_text']!r})."
                    )
                    failures.append(msg)
                    repair_actions.append({"issue": "error_bar_label_conflict", "action": "Align error bar computation and label."})
            elif (not declared_err_kind or declared_err_kind == "none") and fig_kind in ("sd", "se", "ci95"):
                # On-figure label claims error bars while spec claims none
                declared_err_kind = fig_kind

    # 2. Direct independent recomputation against source_df (and raw_df)
    if source_df is None:
        evidence.append(
            {
                "item": "source_data_verification",
                "status": "UNVERIFIED",
                "detail": "No source DataFrame provided; numeric source-to-figure verification could not be executed.",
            }
        )
        warnings.append("Source DataFrame unavailable; plotted numeric consistency is UNVERIFIED.")
    else:
        eff_df = _apply_panel_filter(source_df, panel)
        raw_total_rows = (
            int(len(raw_df))
            if raw_df is not None
            else (int(raw_rows_override) if raw_rows_override is not None else int(len(source_df)))
        )
        ps = panel.get("plotted_statistics") or {}
        claimed_total_n = int(panel.get("total_n", 0) or 0)

        # Helper to check total_n and detect stale pre-filter denominator
        def _verify_total_n(expected_n: int, context_label: str) -> None:
            nonlocal checked_metrics
            checked_metrics += 1
            if sampling_rule and isinstance(sampling_rule.get("plotted_n"), int):
                # Explicit downsampling: allow total_n to be either source_n (expected_n) or plotted_n if clearly disclosed
                if claimed_total_n not in (expected_n, int(sampling_rule["plotted_n"])):
                    msg = (
                        f"SAMPLE_SIZE_MISMATCH: Panel claims total_n={claimed_total_n}, neither source n={expected_n} "
                        f"nor declared sampled_n={sampling_rule['plotted_n']} ({context_label})."
                    )
                    failures.append(msg)
                    evidence.append({"item": "total_n", "status": "FAILED", "expected": expected_n, "observed": claimed_total_n, "detail": msg})
                else:
                    evidence.append({"item": "total_n", "status": "VERIFIED", "expected": expected_n, "observed": claimed_total_n})
                return

            if claimed_total_n != expected_n:
                if raw_total_rows > expected_n and claimed_total_n == raw_total_rows:
                    msg = (
                        f"STALE_PREFILTER_DENOMINATOR: Panel claims total_n={claimed_total_n} (unfiltered raw_rows={raw_total_rows}) "
                        f"instead of post-filter effective n={expected_n} ({context_label})."
                    )
                    issue = "stale_prefilter_denominator"
                else:
                    msg = (
                        f"SAMPLE_SIZE_MISMATCH: Panel claims total_n={claimed_total_n} vs effective source n={expected_n} ({context_label})."
                    )
                    issue = "sample_size_mismatch"
                failures.append(msg)
                repair_actions.append({"issue": issue, "expected_n": expected_n, "observed_n": claimed_total_n, "action": f"Update total_n and figure labels from {claimed_total_n} to {expected_n}."})
                evidence.append({"item": "total_n", "status": "FAILED", "expected": expected_n, "observed": claimed_total_n, "detail": msg})
            else:
                evidence.append({"item": "total_n", "status": "VERIFIED", "expected": expected_n, "observed": claimed_total_n})

        # Helper to check on-figure n=/N= claims against expected total and per-group counts
        def _verify_rendered_text_n_claims(
            expected_total: int,
            expected_group_ns: Optional[Dict[str, int]] = None,
            raw_group_ns: Optional[Dict[str, int]] = None,
        ) -> None:
            nonlocal checked_metrics
            if not rendered:
                return
            for claim in rendered.get("text_n_claims", []):
                c_n = int(claim["n"])
                loc = claim["locator"]
                if claim.get("scope") == "group" and expected_group_ns is not None:
                    grp = str(claim.get("group") or "")
                    if grp in expected_group_ns:
                        checked_metrics += 1
                        exp_gn = int(expected_group_ns[grp])
                        if c_n != exp_gn:
                            if raw_group_ns and grp in raw_group_ns and c_n == int(raw_group_ns[grp]) and raw_group_ns[grp] != exp_gn:
                                msg = (
                                    f"STALE_PREFILTER_DENOMINATOR: Rendered {loc} displays '{grp} (n={c_n})' "
                                    f"(unfiltered raw n={raw_group_ns[grp]}) instead of post-filter effective n={exp_gn}."
                                )
                                issue = "stale_prefilter_denominator"
                            else:
                                msg = (
                                    f"RENDERED_N_MISMATCH: Rendered {loc} displays '{grp} (n={c_n})' "
                                    f"vs independent source group n={exp_gn}."
                                )
                                issue = "rendered_group_n_mismatch"
                            failures.append(msg)
                            repair_actions.append({"issue": issue, "locator": loc, "group": grp, "expected_n": exp_gn, "observed_n": c_n, "action": f"Fix {loc} n={c_n} -> n={exp_gn}."})
                            evidence.append({"item": f"rendered_n[{loc}]", "status": "FAILED", "expected": exp_gn, "observed": c_n, "detail": msg})
                        else:
                            evidence.append({"item": f"rendered_n[{loc}]", "status": "VERIFIED", "expected": exp_gn, "observed": c_n})
                elif claim.get("scope") == "total":
                    checked_metrics += 1
                    if c_n != expected_total:
                        if raw_total_rows > expected_total and c_n == raw_total_rows:
                            msg = (
                                f"STALE_PREFILTER_DENOMINATOR: Rendered {loc} displays N={c_n} "
                                f"(unfiltered raw_rows={raw_total_rows}) instead of post-filter effective N={expected_total}."
                            )
                            issue = "stale_prefilter_denominator"
                        else:
                            msg = f"RENDERED_N_MISMATCH: Rendered {loc} displays N={c_n} vs effective source N={expected_total}."
                            issue = "rendered_total_n_mismatch"
                        failures.append(msg)
                        repair_actions.append({"issue": issue, "locator": loc, "expected_n": expected_total, "observed_n": c_n, "action": f"Fix {loc} N={c_n} -> N={expected_total}."})
                        evidence.append({"item": f"rendered_N[{loc}]", "status": "FAILED", "expected": expected_total, "observed": c_n, "detail": msg})
                    else:
                        evidence.append({"item": f"rendered_N[{loc}]", "status": "VERIFIED", "expected": expected_total, "observed": c_n})

        # ----- Chart-specific independent recomputation & rendered-object cross-checks -----
        if ctype == "distribution_compare":
            gcol, vcol = panel.get("x_col") or panel.get("group_col"), panel.get("y_col") or panel.get("value_col")
            if gcol in eff_df.columns and vcol in eff_df.columns:
                sub = eff_df[[gcol, vcol]].copy()
                sub[vcol] = pd.to_numeric(sub[vcol], errors="coerce")
                sub = sub.dropna(subset=[gcol, vcol])
                _verify_total_n(len(sub), "distribution_compare")

                src_group_arrays: Dict[str, np.ndarray] = {}
                src_group_ns: Dict[str, int] = {}
                src_group_info: Dict[str, Dict[str, Any]] = {}
                for gk, gdf in sub.groupby(sub[gcol].astype(str)):
                    arr = gdf[vcol].to_numpy(dtype=float)
                    src_group_arrays[str(gk)] = arr
                    src_group_ns[str(gk)] = int(arr.size)
                    src_group_info[str(gk)] = {
                        "n": int(arr.size),
                        "y_mean": float(np.mean(arr)),
                        "median": float(np.median(arr)),
                    }
                raw_group_ns = None
                if raw_df is not None and gcol in raw_df.columns:
                    raw_group_ns = {str(k): int(v) for k, v in raw_df[gcol].dropna().astype(str).value_counts().items()}
                _verify_rendered_text_n_claims(len(sub), expected_group_ns=src_group_ns, raw_group_ns=raw_group_ns)

                # Spec plotted_statistics check
                if "group_summaries" in ps and isinstance(ps["group_summaries"], dict):
                    for g_key, rec in ps["group_summaries"].items():
                        arr = src_group_arrays.get(str(g_key), np.array([], dtype=float))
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

                # Real rendered artist checks (scatter jitter + exact y values + errorbar half-width + legend swap)
                if rendered:
                    checked_metrics += _check_legend_color_to_group_consistency(
                        rendered, src_group_info, mode="distribution",
                        failures=failures, repair_actions=repair_actions, evidence=evidence,
                    )
                    # Verify rendered scatter strip points against source groups
                    for sc in rendered.get("scatter_series", []):
                        g_key = sc.get("group_name") or ""
                        if not g_key and rendered.get("xticklabels"):
                            idx_est = int(round(float(sc.get("x_mean", -999))))
                            if 0 <= idx_est < len(rendered["xticklabels"]):
                                g_key, _ = _strip_group_n(rendered["xticklabels"][idx_est])
                        if g_key not in src_group_arrays:
                            continue
                        arr = src_group_arrays[g_key]
                        checked_metrics += 1
                        if int(sc["n_points"]) != int(arr.size):
                            msg = f"RENDERED_POINTS_MISMATCH: Group '{g_key}' plotted scatter points={sc['n_points']} != source n={arr.size}."
                            failures.append(msg)
                            evidence.append({"item": f"rendered_scatter_n[{g_key}]", "status": "FAILED", "expected": int(arr.size), "observed": int(sc["n_points"]), "detail": msg})
                        elif "y_values" in sc:
                            obs_sorted = np.sort(np.asarray(sc["y_values"], dtype=float))
                            exp_sorted = np.sort(arr)
                            ydiff = float(np.max(np.abs(obs_sorted - exp_sorted))) if arr.size > 0 else 0.0
                            max_abs_diff = max(max_abs_diff, ydiff)
                            if ydiff > max(1e-5, 1e-4 * max(1.0, float(np.max(np.abs(exp_sorted))))):
                                msg = f"RENDERED_Y_COORDS_MISMATCH: Group '{g_key}' plotted scatter y values differ from source (max_diff={ydiff:.6f})."
                                failures.append(msg)
                                evidence.append({"item": f"rendered_scatter_y[{g_key}]", "status": "FAILED", "detail": msg})
                            else:
                                evidence.append({"item": f"rendered_scatter_y[{g_key}]", "status": "VERIFIED", "detail": f"Exact {arr.size} jittered scatter points match source y-values (max_diff={ydiff:.2e})."})

                    # Verify rendered errorbars (center = mean, half_width = declared SD/SE/CI95)
                    for eb in rendered.get("errorbars", []):
                        for seg in eb.get("segments", []):
                            if seg.get("orientation") != "vertical":
                                continue
                            g_key = seg.get("category_label") or eb.get("group_name")
                            if not g_key and rendered.get("xticklabels"):
                                idx_est = int(round(float(seg["x"])))
                                if 0 <= idx_est < len(rendered["xticklabels"]):
                                    g_key, _ = _strip_group_n(rendered["xticklabels"][idx_est])
                            if g_key not in src_group_arrays:
                                continue
                            arr = src_group_arrays[g_key]
                            src_mean = float(np.mean(arr))
                            cdiff = abs(float(seg["center"]) - src_mean)
                            max_abs_diff = max(max_abs_diff, cdiff)
                            checked_metrics += 1
                            if cdiff > max(1e-4, 1e-3 * max(1.0, abs(src_mean))):
                                failures.append(
                                    f"RENDERED_ERRORBAR_CENTER_MISMATCH: Group '{g_key}' errorbar center={seg['center']:.6f} != source mean={src_mean:.6f}."
                                )
                            if declared_err_kind in ("sd", "se", "ci95"):
                                checked_metrics += 1
                                eb_err = _diagnose_error_bar_mismatch(g_key, float(seg["half_width"]), arr, declared_err_kind)
                                if eb_err:
                                    failures.append(eb_err)
                                    repair_actions.append({"issue": "error_bar_definition_mismatch", "group": g_key, "declared": declared_err_kind, "action": f"Recompute error bars using {declared_err_kind.upper()} or update error bar label."})
                                    evidence.append({"item": f"rendered_errorbar[{g_key}]", "status": "FAILED", "detail": eb_err})
                                else:
                                    evidence.append({"item": f"rendered_errorbar[{g_key}]", "status": "VERIFIED", "detail": f"Rendered error bar matches {declared_err_kind.upper()}."})

        elif ctype == "scatter_regression":
            xcol, ycol = panel.get("x_col"), panel.get("y_col")
            gcol = panel.get("group_col")
            ccol = panel.get("color_col")
            if xcol in eff_df.columns and ycol in eff_df.columns:
                cols = [xcol, ycol] + ([gcol] if gcol and gcol in eff_df.columns else []) + ([ccol] if ccol and ccol in eff_df.columns else [])
                sub = eff_df[cols].copy()
                sub[xcol] = pd.to_numeric(sub[xcol], errors="coerce")
                sub[ycol] = pd.to_numeric(sub[ycol], errors="coerce")
                if ccol and ccol in sub.columns:
                    sub[ccol] = pd.to_numeric(sub[ccol], errors="coerce")
                sub = sub.dropna(subset=cols)
                _verify_total_n(len(sub), "scatter_regression")

                src_group_ns = None
                src_group_info: Dict[str, Dict[str, Any]] = {}
                raw_group_ns = None
                if gcol and gcol in sub.columns:
                    src_group_ns = {}
                    for gk, gdf in sub.groupby(sub[gcol].astype(str)):
                        src_group_ns[str(gk)] = int(len(gdf))
                        src_group_info[str(gk)] = {
                            "n": int(len(gdf)),
                            "x_mean": float(np.mean(gdf[xcol].to_numpy(dtype=float))),
                            "y_mean": float(np.mean(gdf[ycol].to_numpy(dtype=float))),
                        }
                    if raw_df is not None and gcol in raw_df.columns:
                        raw_group_ns = {str(k): int(v) for k, v in raw_df[gcol].dropna().astype(str).value_counts().items()}
                _verify_rendered_text_n_claims(len(sub), expected_group_ns=src_group_ns, raw_group_ns=raw_group_ns)

                xv, yv = sub[xcol].to_numpy(dtype=float), sub[ycol].to_numpy(dtype=float)
                if "correlation" in ps and isinstance(ps["correlation"], dict) and ps["correlation"].get("valid") and len(sub) >= 3:
                    src_r = float(np.corrcoef(xv, yv)[0, 1])
                    plotted_r = float(ps["correlation"]["pearson_r"])
                    diff = abs(plotted_r - src_r)
                    max_abs_diff = max(max_abs_diff, diff)
                    checked_metrics += 1
                    if diff > 1e-4:
                        failures.append(f"Pearson r mismatch: plotted={plotted_r} vs source={src_r:.6f}.")
                        evidence.append({"item": "pearson_r", "status": "FAILED", "expected": round(src_r, 6), "observed": plotted_r})
                    else:
                        evidence.append({"item": "pearson_r", "status": "VERIFIED", "expected": round(src_r, 6), "observed": plotted_r})
                    if int(ps["correlation"]["n"]) != int(len(sub)):
                        if int(ps["correlation"]["n"]) > int(len(sub)):
                            failures.append(f"Plotted correlation n={ps['correlation']['n']} exceeds valid source pairs ({len(sub)}).")

                if rendered:
                    if src_group_info:
                        checked_metrics += _check_legend_color_to_group_consistency(
                            rendered, src_group_info, mode="scatter",
                            failures=failures, repair_actions=repair_actions, evidence=evidence,
                        )
                    # Total rendered scatter points check (with explicit sampling rule support!)
                    sc_list = rendered.get("scatter_series", [])
                    if sc_list:
                        total_plotted_pts = sum(int(sc["n_points"]) for sc in sc_list)
                        checked_metrics += 1
                        if sampling_rule and isinstance(sampling_rule.get("plotted_n"), int):
                            exp_pts = int(sampling_rule["plotted_n"])
                            if total_plotted_pts != exp_pts:
                                failures.append(f"RENDERED_SAMPLED_N_MISMATCH: Plotted scatter points={total_plotted_pts} != declared sampled_n={exp_pts}.")
                            else:
                                # Verify plotted points are an authentic subset of source points
                                all_px = np.concatenate([np.asarray(sc["x_values"], dtype=float) for sc in sc_list if "x_values" in sc]) if all("x_values" in sc for sc in sc_list) else None
                                all_py = np.concatenate([np.asarray(sc["y_values"], dtype=float) for sc in sc_list if "y_values" in sc]) if all("y_values" in sc for sc in sc_list) else None
                                if all_px is not None and all_py is not None:
                                    src_pairs = {(round(float(a), 4), round(float(b), 4)) for a, b in zip(xv, yv)}
                                    unmatched = sum(1 for a, b in zip(all_px, all_py) if (round(float(a), 4), round(float(b), 4)) not in src_pairs)
                                    if unmatched > 0:
                                        failures.append(f"SAMPLED_POINTS_NOT_IN_SOURCE: {unmatched} plotted points do not exist in source data.")
                                    else:
                                        evidence.append({"item": "rendered_sampled_scatter", "status": "VERIFIED", "detail": f"All {total_plotted_pts} downsampled points verified as exact source subset."})
                        else:
                            if total_plotted_pts != len(sub):
                                failures.append(f"RENDERED_POINTS_MISMATCH: Plotted scatter points={total_plotted_pts} != source valid n={len(sub)}.")
                                evidence.append({"item": "rendered_scatter_n", "status": "FAILED", "expected": len(sub), "observed": total_plotted_pts})
                            else:
                                # Verify exact plotted y-mean matches source y-mean
                                obs_y_mean = sum(float(sc["y_mean"]) * int(sc["n_points"]) for sc in sc_list) / max(total_plotted_pts, 1)
                                src_y_mean = float(np.mean(yv))
                                ydiff = abs(obs_y_mean - src_y_mean)
                                max_abs_diff = max(max_abs_diff, ydiff)
                                checked_metrics += 1
                                if ydiff > max(1e-4, 1e-3 * max(1.0, abs(src_y_mean))):
                                    failures.append(f"RENDERED_SCATTER_MEAN_MISMATCH: Plotted points y_mean={obs_y_mean:.6f} != source y_mean={src_y_mean:.6f}.")
                                else:
                                    evidence.append({"item": "rendered_scatter_coords", "status": "VERIFIED", "detail": f"{total_plotted_pts} rendered points align with source data."})

                    # Verify rendered OLS fit line if present
                    if len(sub) >= 3 and np.std(xv) > 0:
                        src_slope, src_int = np.polyfit(xv, yv, 1)
                        for ln in rendered.get("lines", []):
                            if "ols" in ln.get("label", "").lower() and ln.get("x_values") and ln.get("y_values"):
                                lx = np.asarray(ln["x_values"], dtype=float)
                                ly = np.asarray(ln["y_values"], dtype=float)
                                ldiff = float(np.max(np.abs(ly - (src_slope * lx + src_int))))
                                max_abs_diff = max(max_abs_diff, ldiff)
                                checked_metrics += 1
                                if ldiff > max(1e-3, 1e-2 * max(1.0, float(np.std(yv)))):
                                    failures.append(f"RENDERED_OLS_LINE_MISMATCH: Rendered OLS line deviates from source fit (max_diff={ldiff:.5f}).")
                                else:
                                    evidence.append({"item": "rendered_ols_line", "status": "VERIFIED", "detail": f"Rendered OLS curve matches source regression (max_diff={ldiff:.2e})."})

        elif ctype == "correlation_heatmap":
            feats = panel.get("features", [])
            method = ps.get("method", "pearson")
            if feats and all(f in eff_df.columns for f in feats):
                sub_f = eff_df[feats].apply(pd.to_numeric, errors="coerce")
                _verify_total_n(len(sub_f), "correlation_heatmap")
                corr_df = sub_f.corr(method=method)
                if "correlation_matrix_pairs" in ps:
                    for key, plotted_v in ps["correlation_matrix_pairs"].items():
                        c1, c2 = key.split("__vs__")
                        src_v = float(corr_df.loc[c1, c2])
                        diff = abs(float(plotted_v) - src_v)
                        max_abs_diff = max(max_abs_diff, diff)
                        checked_metrics += 1
                        if diff > 1e-4:
                            failures.append(f"Heatmap {key} mismatch: plotted={plotted_v} vs source={src_v:.6f}.")
                if rendered and rendered.get("images"):
                    im_mat = rendered["images"][0].get("matrix")
                    if im_mat is not None and len(im_mat) == len(feats):
                        src_mat = corr_df.to_numpy(dtype=float)
                        mat_diff = 0.0
                        for i in range(len(feats)):
                            for j in range(len(feats)):
                                if im_mat[i][j] is not None and not math.isnan(src_mat[i, j]):
                                    mat_diff = max(mat_diff, abs(float(im_mat[i][j]) - float(src_mat[i, j])))
                        max_abs_diff = max(max_abs_diff, mat_diff)
                        checked_metrics += 1
                        if mat_diff > 1e-4:
                            failures.append(f"RENDERED_HEATMAP_MATRIX_MISMATCH: Rendered AxesImage matrix differs from source corr (max_diff={mat_diff:.6f}).")
                        else:
                            evidence.append({"item": "rendered_heatmap_matrix", "status": "VERIFIED", "detail": f"Rendered {len(feats)}x{len(feats)} heatmap matches source {method} correlations (max_diff={mat_diff:.2e})."})

        elif ctype == "bar_summary":
            cat_col = panel.get("cat_col") or panel.get("x_col")
            val_col = panel.get("value_col") or panel.get("y_col")
            agg = ps.get("agg", "mean")
            if cat_col in eff_df.columns:
                if val_col is None or agg == "count" or val_col not in eff_df.columns:
                    valid_series = eff_df[cat_col].dropna().astype(str)
                    vc = valid_series.value_counts()
                    # Total n for top-K bar chart equals sum of shown bars if top-k truncated, else len(valid_series)
                    shown_cats = list(ps.get("bars", {}).keys()) if isinstance(ps.get("bars"), dict) else vc.index.tolist()
                    exp_tot = int(len(valid_series)) if (not shown_cats or "Other" in shown_cats or len(shown_cats) >= len(vc)) else int(sum(int(vc.get(c, 0)) for c in shown_cats))
                    _verify_total_n(exp_tot, "bar_summary_count")
                    src_cat_ns = {str(k): int(v) for k, v in vc.items()}
                    raw_cat_ns = {str(k): int(v) for k, v in raw_df[cat_col].dropna().astype(str).value_counts().items()} if (raw_df is not None and cat_col in raw_df.columns) else None
                    _verify_rendered_text_n_claims(exp_tot, expected_group_ns=src_cat_ns, raw_group_ns=raw_cat_ns)
                    if "bars" in ps:
                        for c_key, rec in ps["bars"].items():
                            if c_key == "Other":
                                continue
                            src_c = int(vc.get(c_key, 0))
                            checked_metrics += 1
                            if abs(float(rec["value"]) - src_c) > 1e-6:
                                failures.append(f"Bar '{c_key}' count mismatch: plotted={rec['value']} vs source={src_c}.")
                    if rendered and rendered.get("bars"):
                        for b in rendered["bars"]:
                            ck = b.get("category_label")
                            if ck and ck != "Other" and ck in src_cat_ns:
                                checked_metrics += 1
                                bdiff = abs(float(b["value"]) - src_cat_ns[ck])
                                max_abs_diff = max(max_abs_diff, bdiff)
                                if bdiff > 1e-5:
                                    failures.append(f"RENDERED_BAR_HEIGHT_MISMATCH: Bar '{ck}' height={b['value']} != source count={src_cat_ns[ck]}.")
                                else:
                                    evidence.append({"item": f"rendered_bar[{ck}]", "status": "VERIFIED", "expected": src_cat_ns[ck], "observed": b["value"]})
                else:
                    sub = eff_df[[cat_col, val_col]].copy()
                    sub[val_col] = pd.to_numeric(sub[val_col], errors="coerce")
                    sub = sub.dropna(subset=[cat_col, val_col])
                    src_cat_arrays: Dict[str, np.ndarray] = {}
                    src_cat_ns: Dict[str, int] = {}
                    for ck, gdf in sub.groupby(sub[cat_col].astype(str)):
                        arr = gdf[val_col].to_numpy(dtype=float)
                        src_cat_arrays[str(ck)] = arr
                        src_cat_ns[str(ck)] = int(arr.size)
                    shown_cats = list(ps.get("bars", {}).keys()) if isinstance(ps.get("bars"), dict) else list(src_cat_ns.keys())
                    exp_tot = int(sum(src_cat_ns.get(c, 0) for c in shown_cats)) if shown_cats else int(len(sub))
                    _verify_total_n(exp_tot, "bar_summary_agg")
                    raw_cat_ns = {str(k): int(v) for k, v in raw_df[cat_col].dropna().astype(str).value_counts().items()} if (raw_df is not None and cat_col in raw_df.columns) else None
                    _verify_rendered_text_n_claims(exp_tot, expected_group_ns=src_cat_ns, raw_group_ns=raw_cat_ns)

                    if "bars" in ps:
                        for c_key, rec in ps["bars"].items():
                            arr = src_cat_arrays.get(str(c_key), np.array([], dtype=float))
                            if arr.size == 0:
                                continue
                            src_v = float(np.mean(arr)) if agg == "mean" else (float(np.median(arr)) if agg == "median" else float(np.sum(arr)))
                            diff = abs(float(rec["value"]) - src_v)
                            max_abs_diff = max(max_abs_diff, diff)
                            checked_metrics += 1
                            if diff > max(1e-5, 1e-4 * abs(src_v)):
                                failures.append(f"Bar '{c_key}' {agg} mismatch: plotted={rec['value']} vs source={src_v:.6f}.")

                    # Check REAL rendered bars and error bars!
                    if rendered:
                        for b in rendered.get("bars", []):
                            ck = b.get("category_label")
                            if ck and ck in src_cat_arrays:
                                arr = src_cat_arrays[ck]
                                src_v = float(np.mean(arr)) if agg == "mean" else (float(np.median(arr)) if agg == "median" else float(np.sum(arr)))
                                bdiff = abs(float(b["value"]) - src_v)
                                max_abs_diff = max(max_abs_diff, bdiff)
                                checked_metrics += 1
                                if bdiff > max(1e-4, 1e-3 * max(1.0, abs(src_v))):
                                    failures.append(f"RENDERED_BAR_HEIGHT_MISMATCH: Bar '{ck}' height={b['value']:.6f} != source {agg}={src_v:.6f}.")
                                    evidence.append({"item": f"rendered_bar[{ck}]", "status": "FAILED", "expected": round(src_v, 6), "observed": b["value"]})
                                else:
                                    evidence.append({"item": f"rendered_bar[{ck}]", "status": "VERIFIED", "expected": round(src_v, 6), "observed": b["value"]})

                        for eb in rendered.get("errorbars", []):
                            for seg in eb.get("segments", []):
                                ck = seg.get("category_label")
                                if ck and ck in src_cat_arrays and declared_err_kind in ("sd", "se", "ci95"):
                                    checked_metrics += 1
                                    eb_err = _diagnose_error_bar_mismatch(ck, float(seg["half_width"]), src_cat_arrays[ck], declared_err_kind)
                                    if eb_err:
                                        failures.append(eb_err)
                                        repair_actions.append({"issue": "error_bar_definition_mismatch", "group": ck, "declared": declared_err_kind, "action": f"Recompute bar error for '{ck}' as {declared_err_kind.upper()}."})
                                        evidence.append({"item": f"rendered_bar_errorbar[{ck}]", "status": "FAILED", "detail": eb_err})
                                    else:
                                        evidence.append({"item": f"rendered_bar_errorbar[{ck}]", "status": "VERIFIED", "detail": f"Bar '{ck}' errorbar matches {declared_err_kind.upper()}."})

        elif ctype in ("timeseries_trend", "trend_line"):
            tcol = panel.get("x_col") or panel.get("time_col")
            vcol = panel.get("y_col") or panel.get("value_col")
            gcol = panel.get("group_col")
            if tcol in eff_df.columns and vcol in eff_df.columns:
                cols = [tcol, vcol] + ([gcol] if gcol and gcol in eff_df.columns else [])
                sub = eff_df[cols].copy()
                sub[vcol] = pd.to_numeric(sub[vcol], errors="coerce")
                if not pd.api.types.is_numeric_dtype(sub[tcol]):
                    parsed_dt = pd.to_datetime(sub[tcol], errors="coerce", format="mixed")
                    if parsed_dt.notna().mean() >= 0.8:
                        sub[tcol] = parsed_dt
                    else:
                        coerced_t = pd.to_numeric(sub[tcol], errors="coerce")
                        if coerced_t.notna().mean() >= 0.8:
                            sub[tcol] = coerced_t
                sub = sub.dropna(subset=cols).sort_values(tcol)
                _verify_total_n(len(sub), ctype)

                series_keys = sorted(sub[gcol].astype(str).unique().tolist()) if (gcol and gcol in sub.columns) else ["All"]
                src_series_means: Dict[str, List[float]] = {}
                src_series_arrays: Dict[str, List[np.ndarray]] = {}
                src_series_ns: Dict[str, int] = {}
                src_series_info: Dict[str, Dict[str, Any]] = {}
                for sk in series_keys:
                    sdf = sub[sub[gcol].astype(str) == sk] if (gcol and gcol in sub.columns) else sub
                    src_series_ns[sk] = int(len(sdf))
                    means_s: List[float] = []
                    arrs_s: List[np.ndarray] = []
                    for _, grp in sdf.groupby(tcol, sort=True):
                        arr = grp[vcol].to_numpy(dtype=float)
                        means_s.append(float(np.mean(arr)))
                        arrs_s.append(arr)
                    src_series_means[sk] = means_s
                    src_series_arrays[sk] = arrs_s
                    src_series_info[sk] = {"n": int(len(sdf)), "y_mean": float(np.mean(means_s)) if means_s else 0.0}
                raw_group_ns = {str(k): int(v) for k, v in raw_df[gcol].dropna().astype(str).value_counts().items()} if (raw_df is not None and gcol and gcol in raw_df.columns) else None
                _verify_rendered_text_n_claims(len(sub), expected_group_ns=src_series_ns, raw_group_ns=raw_group_ns)

                # Spec plotted_statistics check
                if "series" in ps and isinstance(ps["series"], dict):
                    for sk, pts in ps["series"].items():
                        exp_means = src_series_means.get(str(sk), [])
                        if len(pts) != len(exp_means):
                            failures.append(f"Trend series '{sk}' point count mismatch: plotted={len(pts)} vs source={len(exp_means)}.")
                        else:
                            for pt, em in zip(pts, exp_means):
                                diff = abs(float(pt["mean"]) - em)
                                max_abs_diff = max(max_abs_diff, diff)
                                checked_metrics += 1
                                if diff > max(1e-4, 1e-3 * max(1.0, abs(em))):
                                    failures.append(f"Trend series '{sk}' x={pt['x']} mean={pt['mean']} != source={em:.6f}.")

                # Real rendered lines, ribbons, and legend-swap check!
                if rendered:
                    checked_metrics += _check_legend_color_to_group_consistency(
                        rendered, src_series_info, mode="line",
                        failures=failures, repair_actions=repair_actions, evidence=evidence,
                    )
                    for ln in rendered.get("lines", []):
                        sk = ln.get("group_name") or ("All" if len(series_keys) == 1 else "")
                        if sk in src_series_means and ln.get("y_values"):
                            obs_y = np.asarray(ln["y_values"], dtype=float)
                            exp_y = np.asarray(src_series_means[sk], dtype=float)
                            if obs_y.size == exp_y.size:
                                ydiff = float(np.max(np.abs(obs_y - exp_y)))
                                max_abs_diff = max(max_abs_diff, ydiff)
                                checked_metrics += 1
                                if ydiff > max(1e-4, 1e-3 * max(1.0, float(np.max(np.abs(exp_y))))):
                                    failures.append(f"RENDERED_LINE_MISMATCH: Series '{sk}' rendered curve deviates from source means (max_diff={ydiff:.6f}).")
                                else:
                                    evidence.append({"item": f"rendered_line[{sk}]", "status": "VERIFIED", "detail": f"Curve ({obs_y.size} pts) matches source means (max_diff={ydiff:.2e})."})
                    # Verify rendered ribbons against declared error bar kind (SD vs SE vs CI95)
                    if declared_err_kind in ("sd", "se", "ci95") and rendered.get("ribbons"):
                        for rib in rendered["ribbons"]:
                            # Match ribbon to series by color
                            matched_sk = None
                            for ln in rendered.get("lines", []):
                                if _colors_match(ln.get("color_hex"), rib.get("color_hex")) and ln.get("group_name") in src_series_arrays:
                                    matched_sk = ln["group_name"]
                                    break
                            if matched_sk is None and len(series_keys) == 1:
                                matched_sk = series_keys[0]
                            if matched_sk and len(rib.get("nodes", [])) == len(src_series_arrays[matched_sk]):
                                for node, arr in zip(rib["nodes"], src_series_arrays[matched_sk]):
                                    if arr.size > 1 and float(np.std(arr, ddof=1)) > 1e-12:
                                        checked_metrics += 1
                                        eb_err = _diagnose_error_bar_mismatch(matched_sk, float(node["half_width"]), arr, declared_err_kind)
                                        if eb_err:
                                            failures.append(eb_err)
                                            repair_actions.append({"issue": "error_bar_definition_mismatch", "group": matched_sk, "declared": declared_err_kind, "action": f"Recompute ribbon half-width as {declared_err_kind.upper()}."})
                                            break
                                else:
                                    evidence.append({"item": f"rendered_ribbon[{matched_sk}]", "status": "VERIFIED", "detail": f"Error ribbon matches {declared_err_kind.upper()}."})

        elif ctype == "multivariate_zscore_profile":
            feats = panel.get("features", [])
            gcol = panel.get("group_col")
            if feats and all(f in eff_df.columns for f in feats):
                cols = list(feats) + ([gcol] if gcol and gcol in eff_df.columns else [])
                sub = eff_df[cols].copy()
                for c in feats:
                    sub[c] = pd.to_numeric(sub[c], errors="coerce")
                sub = sub.dropna(subset=cols)
                _verify_total_n(len(sub), ctype)

                X_raw = sub[list(feats)].to_numpy(dtype=float)
                g_means = np.mean(X_raw, axis=0)
                g_stds = np.std(X_raw, axis=0, ddof=1)
                g_stds[g_stds == 0] = 1.0
                Z_df = pd.DataFrame((X_raw - g_means) / g_stds, columns=list(feats), index=sub.index)
                if gcol and gcol in sub.columns:
                    Z_df[gcol] = sub[gcol].astype(str).values
                groups = sorted(Z_df[gcol].unique().tolist()) if (gcol and gcol in Z_df.columns) else ["All"]

                src_group_ns: Dict[str, int] = {}
                src_z_info: Dict[str, Dict[str, Any]] = {}
                src_z_arrays: Dict[str, Dict[str, np.ndarray]] = {}
                for g in groups:
                    gdf = Z_df[Z_df[gcol] == g] if (gcol and gcol in Z_df.columns) else Z_df
                    src_group_ns[g] = int(len(gdf))
                    src_z_arrays[g] = {fc: gdf[fc].to_numpy(dtype=float) for fc in feats}
                    zm_list = [float(np.mean(src_z_arrays[g][fc])) for fc in feats]
                    src_z_info[g] = {"n": int(len(gdf)), "y_mean": float(np.mean(zm_list))}
                raw_group_ns = {str(k): int(v) for k, v in raw_df[gcol].dropna().astype(str).value_counts().items()} if (raw_df is not None and gcol and gcol in raw_df.columns) else None
                _verify_rendered_text_n_claims(len(sub), expected_group_ns=src_group_ns, raw_group_ns=raw_group_ns)

                if "zscore_group_profiles" in ps and isinstance(ps["zscore_group_profiles"], dict):
                    for g, fdict in ps["zscore_group_profiles"].items():
                        if g not in src_z_arrays:
                            continue
                        for fc, rec in fdict.items():
                            if fc not in src_z_arrays[g]:
                                continue
                            src_zm = float(np.mean(src_z_arrays[g][fc]))
                            diff = abs(float(rec["z_mean"]) - src_zm)
                            max_abs_diff = max(max_abs_diff, diff)
                            checked_metrics += 1
                            if diff > 1e-4:
                                failures.append(f"Z-score profile '{g}' feature '{fc}' z_mean={rec['z_mean']} != source={src_zm:.6f}.")

                if rendered:
                    checked_metrics += _check_legend_color_to_group_consistency(
                        rendered, src_z_info, mode="zscore",
                        failures=failures, repair_actions=repair_actions, evidence=evidence,
                    )
                    for eb in rendered.get("errorbars", []):
                        g = eb.get("group_name")
                        if g in src_z_arrays and len(eb.get("segments", [])) == len(feats):
                            for seg, fc in zip(eb["segments"], feats):
                                arr = src_z_arrays[g][fc]
                                src_zm = float(np.mean(arr))
                                cdiff = abs(float(seg["center"]) - src_zm)
                                max_abs_diff = max(max_abs_diff, cdiff)
                                checked_metrics += 1
                                if cdiff > 1e-4:
                                    failures.append(f"RENDERED_ZSCORE_MISMATCH: '{g}' '{fc}' center={seg['center']:.6f} != source={src_zm:.6f}.")
                                if declared_err_kind in ("sd", "se", "ci95"):
                                    checked_metrics += 1
                                    eb_err = _diagnose_error_bar_mismatch(f"{g}/{fc}", float(seg["half_width"]), arr, declared_err_kind)
                                    if eb_err:
                                        failures.append(eb_err)
                                        repair_actions.append({"issue": "error_bar_definition_mismatch", "group": g, "declared": declared_err_kind, "action": f"Recompute z-profile errorbars using {declared_err_kind.upper()}."})
                            evidence.append({"item": f"rendered_zscore_profile[{g}]", "status": "VERIFIED", "detail": f"Verified {len(feats)} z-score points & errorbars for '{g}'."})

        elif ctype == "multivariate_pca_biplot":
            feats = panel.get("features", [])
            gcol = panel.get("group_col")
            if feats and all(f in eff_df.columns for f in feats):
                cols = list(feats) + ([gcol] if gcol and gcol in eff_df.columns else [])
                sub = eff_df[cols].copy()
                for c in feats:
                    sub[c] = pd.to_numeric(sub[c], errors="coerce")
                sub = sub.dropna(subset=cols)
                _verify_total_n(len(sub), ctype)

                X_raw = sub[list(feats)].to_numpy(dtype=float)
                means = np.mean(X_raw, axis=0)
                stds = np.std(X_raw, axis=0, ddof=1)
                stds[stds == 0] = 1.0
                Z = (X_raw - means) / stds
                U, S, _ = np.linalg.svd(Z, full_matrices=False)
                ev = (S ** 2) / np.sum(S ** 2)
                scores = U[:, :2] * S[:2]

                if "explained_variance_ratio" in ps:
                    for pi, (pv, sv) in enumerate(zip(ps["explained_variance_ratio"][:2], ev[:2])):
                        diff = abs(float(pv) - float(sv))
                        max_abs_diff = max(max_abs_diff, diff)
                        checked_metrics += 1
                        if diff > 1e-4:
                            failures.append(f"PCA PC{pi+1} explained variance mismatch: plotted={pv} vs source={sv:.6f}.")
                        else:
                            evidence.append({"item": f"pca_ev_pc{pi+1}", "status": "VERIFIED", "expected": round(float(sv), 6), "observed": float(pv)})

                src_group_ns = None
                if gcol and gcol in sub.columns:
                    src_group_ns = {str(k): int(v) for k, v in sub[gcol].astype(str).value_counts().items()}
                raw_group_ns = {str(k): int(v) for k, v in raw_df[gcol].dropna().astype(str).value_counts().items()} if (raw_df is not None and gcol and gcol in raw_df.columns) else None
                _verify_rendered_text_n_claims(len(sub), expected_group_ns=src_group_ns, raw_group_ns=raw_group_ns)

                if rendered and rendered.get("scatter_series"):
                    tot_pts = sum(int(sc["n_points"]) for sc in rendered["scatter_series"])
                    checked_metrics += 1
                    if tot_pts != len(sub):
                        failures.append(f"RENDERED_PCA_POINTS_MISMATCH: Plotted PCA points={tot_pts} != source n={len(sub)}.")
                    else:
                        evidence.append({"item": "rendered_pca_points", "status": "VERIFIED", "expected": len(sub), "observed": tot_pts})
                    # Also check PCA legend color-to-group alignment (allowing standard ±1 sign flip on PC axes)
                    if gcol and gcol in sub.columns:
                        # Infer sign flips s1, s2 from first matched group if available
                        pca_group_info: Dict[str, Dict[str, Any]] = {}
                        for gk in src_group_ns or {}:
                            mask = (sub[gcol].astype(str) == gk).to_numpy()
                            pca_group_info[gk] = {
                                "n": int(np.sum(mask)),
                                "pc1_mean": float(np.mean(scores[mask, 0])),
                                "pc2_mean": float(np.mean(scores[mask, 1])),
                            }
                        # Verify each legend color against plotted scatter artist label & |score| match
                        leg_entries = [e for e in rendered.get("legend_entries", []) if not e.get("is_auxiliary")]
                        for le in leg_entries:
                            gl = le.get("group_name")
                            lc = le.get("color_hex")
                            if gl not in pca_group_info or not lc:
                                continue
                            art = next((sc for sc in rendered["scatter_series"] if _colors_match(sc.get("color_hex"), lc)), None)
                            if art is None:
                                continue
                            checked_metrics += 1
                            if art.get("group_name") and art["group_name"] != gl and art["group_name"] in pca_group_info:
                                msg = f"LEGEND_SWAP_DETECTED: PCA legend assigns '{gl}' to {lc}, but plotted artist belongs to '{art['group_name']}'."
                                failures.append(msg)
                                repair_actions.append({"issue": "legend_swap", "legend_label": gl, "color_hex": lc, "action": "Restore PCA legend handles/labels."})
                            else:
                                # Compare distance of |mean| to expected |mean|
                                d_same = abs(abs(float(art["x_mean"])) - abs(pca_group_info[gl]["pc1_mean"])) + abs(abs(float(art["y_mean"])) - abs(pca_group_info[gl]["pc2_mean"]))
                                if d_same > 0.05:
                                    failures.append(
                                        f"LEGEND_SWAP_DETECTED: PCA legend '{gl}' (color {lc}) centroid ({art['x_mean']:.3f}, {art['y_mean']:.3f}) "
                                        f"does not match source PCA centroid for '{gl}' (±{abs(pca_group_info[gl]['pc1_mean']):.3f}, ±{abs(pca_group_info[gl]['pc2_mean']):.3f})."
                                    )
                                else:
                                    evidence.append({"item": f"rendered_pca_legend[{gl}]", "status": "VERIFIED", "detail": f"PCA legend '{gl}' ({lc}) aligns with source centroid."})

        else:
            # Generic fallback when chart_type is custom/unknown: still check total_n against source_df!
            _verify_total_n(len(eff_df), ctype or "generic")

        # 3. ZERO-CHECK HONESTY GUARD: NEVER return PASS if 0 plotted numeric values were verified!
        # Note: _verify_total_n alone is NOT enough if plotted_statistics AND rendered_objects are both empty!
        has_plotted_evidence = bool(
            (isinstance(ps, dict) and any(bool(v) for v in ps.values()))
            or (rendered and any(rendered.get(k) for k in ("bars", "errorbars", "scatter_series", "lines", "ribbons", "images")))
        )
        if not has_plotted_evidence:
            checked_metrics = 0
            msg = (
                f"ZERO_VERIFIED_METRICS: Panel '{pid}' ({ctype}) has neither verifiable rendered_objects nor "
                f"plotted_statistics; refusing to issue PASS without independent plotted-value evidence."
            )
            failures.append(msg)
            repair_actions.append(
                {
                    "issue": "missing_plotted_evidence",
                    "panel_id": pid,
                    "action": "Attach Matplotlib rendered_objects via extract_axes_rendered_objects(ax) and plotted_statistics before auditing.",
                }
            )
            evidence.append({"item": "plotted_numeric_evidence", "status": "UNVERIFIED", "detail": msg})
        elif checked_metrics == 0:
            msg = (
                f"ZERO_VERIFIED_METRICS: Panel '{pid}' ({ctype}) completed with checked_numeric_metrics=0; "
                f"refusing to issue PASS."
            )
            failures.append(msg)
            evidence.append({"item": "plotted_numeric_evidence", "status": "UNVERIFIED", "detail": msg})

    palette_audit = audit_palette_accessibility(
        panel.get("palette_hexes", []),
        redundant_encodings=panel.get("redundant_encodings"),
    )
    failures.extend(palette_audit.get("failures", []))
    warnings.extend(palette_audit.get("warnings", []))

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "panel_id": pid,
        "chart_type": ctype,
        "status": status,
        "checked_numeric_metrics": checked_metrics,
        "max_abs_diff": round(max_abs_diff, 8),
        "has_rendered_object_audit": rendered is not None,
        "evidence_checklist": evidence,
        "repair_actions": repair_actions,
        "palette_accessibility": palette_audit,
        "warnings": warnings,
        "failures": failures,
    }


def audit_live_figure(
    fig: Any,
    panels_spec: Sequence[Dict[str, Any]],
    panel_axes_map: Sequence[Tuple[str, Any]],
    source_df: pd.DataFrame,
    raw_df: Optional[pd.DataFrame] = None,
    png_path: Optional[Path] = None,
    target_dpi: int = 300,
    target_width_mm: Optional[float] = None,
) -> Dict[str, Any]:
    """Audit ANY live Matplotlib Figure directly against source_df (and optional raw_df).

    Works for figures created by pub_plot_kit.py OR custom user Matplotlib code.
    """
    rendered_bundle = extract_figure_rendered_objects(fig, panel_axes_map)
    glyph_audit = rendered_bundle["glyph_audit"]
    failures: List[str] = []
    warnings: List[str] = []
    repair_actions: List[Dict[str, Any]] = []

    if glyph_audit["status"] == "FAIL":
        for rec in glyph_audit["missing_glyphs"]:
            msg = f"MISSING_FONT_GLYPHS at {rec['locator']}: missing {rec['missing_codepoints']} in {rec['text_excerpt']!r}."
            failures.append(msg)
            repair_actions.append({"issue": "missing_glyphs", "locator": rec["locator"], "action": "Install/select a font covering these characters or switch plot text to ASCII with bilingual caption."})
        for merr in glyph_audit["mathtext_errors"]:
            failures.append(f"MATHTEXT_ERROR: {merr}")

    panel_audits: List[Dict[str, Any]] = []
    for p in panels_spec:
        pid = str(p.get("panel_id", "A"))
        p_copy = dict(p)
        if pid in rendered_bundle["panels"]:
            p_copy["rendered_objects"] = rendered_bundle["panels"][pid]
        pa = verify_panel_consistency(p_copy, source_df=source_df, raw_df=raw_df)
        panel_audits.append(pa)
        failures.extend([f"[Panel {pid}] {f}" for f in pa["failures"]])
        warnings.extend([f"[Panel {pid}] {w}" for w in pa["warnings"]])
        repair_actions.extend(pa.get("repair_actions", []))

    png_audit = None
    if png_path is not None:
        png_audit = audit_png_image(png_path, target_dpi=target_dpi, target_width_mm=target_width_mm)
        failures.extend(png_audit.get("failures", []))
        warnings.extend(png_audit.get("warnings", []))

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "status": status,
        "glyph_audit": glyph_audit,
        "png_audit": png_audit,
        "panel_audits": panel_audits,
        "repair_actions": repair_actions,
        "warnings": warnings,
        "failures": failures,
    }


def audit_figure_spec(
    spec_path: Path,
    source_path: Optional[Path] = None,
    raw_source_path: Optional[Path] = None,
    table: Optional[str] = None,
    sql: Optional[str] = None,
) -> Dict[str, Any]:
    spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
    failures: List[str] = []
    warnings: List[str] = []
    repair_actions: List[Dict[str, Any]] = []

    # Recompute current spec content hash to catch edits made without re-rendering PNG
    current_content_sha256 = compute_spec_content_hash(spec)

    # Check saved plotting data CSV provenance if present
    plot_data_sha256: Optional[str] = None
    plot_data_info = spec.get("plot_data_export")
    if isinstance(plot_data_info, dict) and plot_data_info.get("path"):
        pd_path = Path(plot_data_info["path"])
        if not pd_path.is_file() and plot_data_info.get("filename"):
            pd_path = spec_path.parent / plot_data_info["filename"]
        if pd_path.is_file():
            actual_pd_sha = sha256_file(pd_path)
            plot_data_sha256 = actual_pd_sha
            if plot_data_info.get("sha256") and actual_pd_sha != plot_data_info["sha256"]:
                failures.append(
                    f"PLOT_DATA_TAMPERED_OR_STALE: {pd_path.name} sha256 ({actual_pd_sha[:12]}) != spec ({plot_data_info['sha256'][:12]})."
                )
        else:
            failures.append(f"Recorded plotting data CSV missing: {pd_path}")

    # Check exported PNG (including SHA-256 & tEXt freshness!)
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
            expected_sha256=exported["png"].get("sha256"),
            expected_content_sha256=current_content_sha256 if spec.get("figure_content_sha256") else None,
            expected_plot_data_sha256=plot_data_sha256,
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
                    if exported[vfmt].get("sha256") and sha256_file(vp) != exported[vfmt]["sha256"]:
                        failures.append(f"Exported {vfmt} sha256 mismatch (file modified or stale): {vp}")
                    else:
                        vector_ok = True
                else:
                    failures.append(f"Exported {vfmt} header appears invalid: {vp}")
            else:
                failures.append(f"Exported {vfmt} missing or empty: {vp}")
    if not vector_ok:
        warnings.append("No verified vector export (SVG or PDF) present alongside PNG.")

    # Glyph audit recorded during live rendering
    glyph_audit = spec.get("glyph_audit")
    if isinstance(glyph_audit, dict) and glyph_audit.get("status") == "FAIL":
        for rec in glyph_audit.get("missing_glyphs", []):
            failures.append(f"MISSING_FONT_GLYPHS at {rec['locator']}: {rec['missing_codepoints']}.")
        for merr in glyph_audit.get("mathtext_errors", []):
            failures.append(f"MATHTEXT_ERROR: {merr}")

    # Caption check
    cap = spec.get("caption", {})
    cap_text = (cap.get("en", "") + " " + cap.get("zh", "")).strip() if isinstance(cap, dict) else str(cap)
    if len(cap_text) < 40:
        failures.append("Standalone figure caption is missing or too short (<40 chars).")

    # Load source dataframe (and apply declared provenance filter if present)
    prov = spec.get("data_provenance", {})
    eff_source = source_path or (Path(prov["input_path"]) if prov.get("input_path") else None)
    eff_table = table or prov.get("table")
    eff_sql = sql or prov.get("sql")
    raw_df: Optional[pd.DataFrame] = None
    source_df: Optional[pd.DataFrame] = None
    if eff_source and eff_source.is_file():
        try:
            raw_df = _load_source_df(eff_source, table=eff_table, sql=eff_sql)
            source_df = raw_df
            if prov.get("filter_query"):
                source_df = raw_df.query(str(prov["filter_query"])).copy()
        except Exception as exc:
            warnings.append(f"Could not reload source for numeric cross-check: {exc}")
    if raw_source_path and raw_source_path.is_file():
        try:
            raw_df = _load_source_df(raw_source_path, table=eff_table, sql=eff_sql)
        except Exception:
            pass

    panel_audits: List[Dict[str, Any]] = []
    for panel in spec.get("panels", []):
        pa = verify_panel_consistency(
            panel,
            source_df=source_df,
            raw_df=raw_df,
            raw_rows_override=prov.get("raw_rows"),
        )
        panel_audits.append(pa)
        failures.extend([f"[Panel {pa['panel_id']}] {f}" for f in pa["failures"]])
        warnings.extend([f"[Panel {pa['panel_id']}] {w}" for w in pa["warnings"]])
        repair_actions.extend(pa.get("repair_actions", []))

    status = "FAIL" if failures else ("WARN" if warnings else "PASS")
    return {
        "figure_id": spec.get("figure_id"),
        "spec_path": str(spec_path),
        "status": status,
        "vector_export_verified": vector_ok,
        "glyph_audit": glyph_audit,
        "png_audit": png_audit,
        "panel_audits": panel_audits,
        "repair_actions": repair_actions,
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
    parser = argparse.ArgumentParser(description="Stage 4: Audit figures, rendered objects, source consistency, CVD/grayscale, and result.json.")
    parser.add_argument("--spec", action="append", default=[], help="Path to figure .spec.json (can repeat).")
    parser.add_argument("--source", default=None, help="Optional override source CSV/SQLite path for numeric verification.")
    parser.add_argument("--raw-source", default=None, help="Optional raw pre-filter source path to detect stale pre-filter denominators.")
    parser.add_argument("--table", default=None, help="Optional SQLite table name override.")
    parser.add_argument("--result-json", default=None, help="Path to /app/output/result.json to validate.")
    parser.add_argument("--contract-json", default=None, help="Path to /app/work/case_intake.json.")
    parser.add_argument("--out", default=None, help="Path to write full audit_report.json.")
    args = parser.parse_args()

    figure_reports = [
        audit_figure_spec(
            Path(sp),
            source_path=Path(args.source) if args.source else None,
            raw_source_path=Path(args.raw_source) if args.raw_source else None,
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
        "schema_version": "2.0",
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
