#!/usr/bin/env python3
"""Step 2: Publication-grade scientific visualization engine & pre-save canvas auditor.

Dual-mode design:
  Mode A (Python API): `with style_context("nature_double") as ctx:` + custom Matplotlib
      or any of the 9 built-in collision-free scientific archetypes + `save_publication_figure()`.
  Mode B (Declarative CLI): `python3 sciviz_kit.py --job plot_job.json [--emit-repro-script ...]`

Key innovations over naive plotting:
- Exact journal physical dimensions (mm -> inches) preserved via layout="constrained" & bbox_inches=None;
- Pre-save Live Canvas Inspector ("eyes for text-only agents"): detects text-to-text bbox
  overlaps, canvas-edge clipping, sub-minimum fonts/lines, and missing TrueType glyphs (tofu boxes);
- WCAG 2.2 on-white verified Okabe-Tol categorical palette paired with redundant cues;
- Gap-aware time series (never silently bridges missing regular dates);
- Least-crowded quadrant placement for stat boxes & external legends;
- Collision-free PCA biplot loading vectors & horizontal z-score forest profiles;
- Square lower-triangle r / upper-triangle significance-stars correlation heatmaps;
- Dual vector (SVG + PDF Type 42) + raster (PNG >= 300 dpi) export + optional 4-panel
  Machado CVD/Grayscale rendered visual proof sheet + standalone EN/ZH captions.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import platform
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager, ft2font
from matplotlib.lines import Line2D

try:
    from scipy import stats as scipy_stats
except Exception:  # pragma: no cover
    scipy_stats = None

try:
    from PIL import Image
except Exception:  # pragma: no cover
    Image = None

MM_PER_INCH = 25.4
SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = SKILL_ROOT / "templates"
ASSETS_DIR = SKILL_ROOT / "assets"

if str(ASSETS_DIR) not in sys.path:
    sys.path.insert(0, str(ASSETS_DIR))

try:
    from palettes import (
        OKABE_TOL_WCAG as DEFAULT_PALETTE,
        REDUNDANT_HATCHES as DEFAULT_HATCHES,
        REDUNDANT_LINESTYLES as DEFAULT_LINESTYLES,
        REDUNDANT_MARKERS as DEFAULT_MARKERS,
    )
except Exception:  # pragma: no cover
    DEFAULT_PALETTE = ["#006BA4", "#C87A00", "#882255", "#008A68", "#2B8CBE", "#222222", "#C04000", "#332288"]
    DEFAULT_MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]
    DEFAULT_LINESTYLES = ["-", "--", "-.", ":", (0, (5, 1)), (0, (3, 1, 1, 1)), (0, (1, 1)), (0, (3, 2, 1, 2))]
    DEFAULT_HATCHES = ["", "//", "..", "xx", "\\\\", "++", "--", "oo"]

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
    "nature_single": {"label": "Nature Single Column", "width_mm": 89.0, "default_height_mm": 68.0, "dpi": 300, "min_font_pt": 6.0, "body_font_pt": 7.5, "title_font_pt": 8.5, "panel_label_pt": 9.5, "min_line_pt": 0.5},
    "nature_double": {"label": "Nature Double Column", "width_mm": 183.0, "default_height_mm": 105.0, "dpi": 300, "min_font_pt": 6.5, "body_font_pt": 8.5, "title_font_pt": 9.5, "panel_label_pt": 10.5, "min_line_pt": 0.55},
    "science_single": {"label": "Science Single Column", "width_mm": 57.0, "default_height_mm": 54.0, "dpi": 300, "min_font_pt": 5.8, "body_font_pt": 7.0, "title_font_pt": 8.0, "panel_label_pt": 9.0, "min_line_pt": 0.5},
    "science_double": {"label": "Science Double Column", "width_mm": 184.0, "default_height_mm": 105.0, "dpi": 300, "min_font_pt": 6.5, "body_font_pt": 8.5, "title_font_pt": 9.5, "panel_label_pt": 10.5, "min_line_pt": 0.55},
    "cell_single": {"label": "Cell Single Column", "width_mm": 85.0, "default_height_mm": 66.0, "dpi": 300, "min_font_pt": 6.0, "body_font_pt": 7.5, "title_font_pt": 8.5, "panel_label_pt": 9.5, "min_line_pt": 0.5},
    "cell_double": {"label": "Cell Double Column", "width_mm": 174.0, "default_height_mm": 102.0, "dpi": 300, "min_font_pt": 6.5, "body_font_pt": 8.5, "title_font_pt": 9.5, "panel_label_pt": 10.5, "min_line_pt": 0.55},
    "ieee_single": {"label": "IEEE Single Column", "width_mm": 88.9, "default_height_mm": 66.0, "dpi": 300, "min_font_pt": 6.5, "body_font_pt": 8.0, "title_font_pt": 9.0, "panel_label_pt": 9.5, "min_line_pt": 0.55},
    "ieee_double": {"label": "IEEE Double Column", "width_mm": 181.9, "default_height_mm": 102.0, "dpi": 300, "min_font_pt": 7.0, "body_font_pt": 8.5, "title_font_pt": 9.5, "panel_label_pt": 10.5, "min_line_pt": 0.55},
    "plos_double": {"label": "PLOS Full Width", "width_mm": 190.5, "default_height_mm": 110.0, "dpi": 300, "min_font_pt": 7.0, "body_font_pt": 9.0, "title_font_pt": 10.0, "panel_label_pt": 11.0, "min_line_pt": 0.55},
    "report_single": {"label": "Technical Report Single", "width_mm": 120.0, "default_height_mm": 85.0, "dpi": 300, "min_font_pt": 7.0, "body_font_pt": 9.0, "title_font_pt": 10.0, "panel_label_pt": 11.0, "min_line_pt": 0.6},
    "report_double": {"label": "Technical Report Multi-Panel", "width_mm": 180.0, "default_height_mm": 115.0, "dpi": 300, "min_font_pt": 7.0, "body_font_pt": 9.0, "title_font_pt": 10.0, "panel_label_pt": 11.0, "min_line_pt": 0.6},
}

MACHADO_MATRICES = {
    "deuteranopia": np.array([[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]], dtype=np.float32),
    "protanopia": np.array([[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]], dtype=np.float32),
    "grayscale": np.array([[0.2126, 0.7152, 0.0722], [0.2126, 0.7152, 0.0722], [0.2126, 0.7152, 0.0722]], dtype=np.float32),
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


def format_unit_clean(unit: Optional[str]) -> Optional[str]:
    """Convert ASCII shorthand units (kg/m^3, ug/L, degC) into clean publication Unicode."""
    if not unit:
        return None
    u = str(unit).strip()
    if u.lower() in ("none", "dimensionless", "count", ""):
        return None
    repl = {
        "^3": "\u00b3",
        "^2": "\u00b2",
        "^-1": "\u207b\u00b9",
        "^-2": "\u207b\u00b2",
        "^-3": "\u207b\u00b3",
        "degC": "\u00b0C",
        "ug/": "\u03bcg/",
        "uL": "\u03bcL",
        "um": "\u03bcm",
    }
    for k, v in repl.items():
        u = u.replace(k, v)
    return u


def format_label_with_unit(label: str, unit: Optional[str]) -> str:
    clean_u = format_unit_clean(unit)
    if not clean_u:
        return str(label)
    if f"({clean_u})" in label or f"[{clean_u}]" in label or (unit and f"({unit})" in label):
        return str(label)
    return f"{label} ({clean_u})"


def _resolve_fonts(prefer_cjk: bool = False) -> Dict[str, Any]:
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
    # Deduplicate preserving order
    seen = set()
    font_chain = [f for f in font_chain if not (f in seen or seen.add(f))]
    return {
        "font_chain": font_chain,
        "selected_latin_font": latin_font,
        "selected_cjk_font": cjk_font,
        "cjk_available": cjk_font is not None,
    }


def _build_rc_dict(preset_name: str = "nature_double", prefer_cjk: bool = False) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    preset = get_journal_preset(preset_name)
    finfo = _resolve_fonts(prefer_cjk=prefer_cjk)
    body_pt = float(preset.get("body_font_pt", 8.5))
    min_pt = float(preset.get("min_font_pt", 6.5))
    title_pt = float(preset.get("title_font_pt", 9.5))
    tick_pt = max(min_pt, round(body_pt - 0.9, 2))
    leg_pt = max(min_pt, round(body_pt - 1.0, 2))
    line_pt = max(0.55, float(preset.get("min_line_pt", 0.55)))

    rc = {
        "font.family": "sans-serif",
        "font.sans-serif": finfo["font_chain"],
        "axes.unicode_minus": False,
        "font.size": body_pt,
        "axes.titlesize": title_pt,
        "axes.titleweight": "bold",
        "axes.labelsize": body_pt,
        "xtick.labelsize": tick_pt,
        "ytick.labelsize": tick_pt,
        "legend.fontsize": leg_pt,
        "legend.title_fontsize": body_pt,
        "legend.frameon": True,
        "legend.framealpha": 0.94,
        "legend.edgecolor": "#CCCCCC",
        "axes.linewidth": max(0.75, line_pt),
        "xtick.major.width": max(0.7, line_pt),
        "ytick.major.width": max(0.7, line_pt),
        "xtick.direction": "out",
        "ytick.direction": "out",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.color": "#D4D4D4",
        "grid.linestyle": "--",
        "grid.linewidth": 0.48,
        "grid.alpha": 0.45,
        "axes.axisbelow": True,
        "axes.prop_cycle": plt.cycler(color=DEFAULT_PALETTE),
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
        "savefig.transparent": False,
        "savefig.dpi": int(preset.get("dpi", 300)),
    }
    style_info = {
        "preset_name": preset_name,
        "preset": preset,
        **finfo,
        "prefer_cjk": prefer_cjk,
        "min_font_pt": min_pt,
        "body_font_pt": body_pt,
        "tick_font_pt": tick_pt,
        "legend_font_pt": leg_pt,
        "panel_label_pt": float(preset.get("panel_label_pt", 10.5)),
        "min_line_pt": line_pt,
        "width_mm": float(preset.get("width_mm", 183.0)),
        "height_mm": float(preset.get("default_height_mm", 105.0)),
    }
    return rc, style_info


def configure_pub_style(preset_name: str = "nature_double", prefer_cjk: bool = False) -> Dict[str, Any]:
    rc, info = _build_rc_dict(preset_name=preset_name, prefer_cjk=prefer_cjk)
    plt.rcParams.update(rc)
    return info


@contextlib.contextmanager
def style_context(preset_name: str = "nature_double", prefer_cjk: bool = False) -> Iterator[Dict[str, Any]]:
    """Scoped Matplotlib style context manager (does not leak global rcParams)."""
    rc, info = _build_rc_dict(preset_name=preset_name, prefer_cjk=prefer_cjk)
    with plt.rc_context(rc):
        yield info


def make_figure_for_preset(
    preset_name: str = "nature_double",
    nrows: int = 1,
    ncols: int = 1,
    height_mm: Optional[float] = None,
    prefer_cjk: bool = False,
    width_ratios: Optional[Sequence[float]] = None,
) -> Tuple[plt.Figure, Any, Dict[str, Any]]:
    style_info = configure_pub_style(preset_name=preset_name, prefer_cjk=prefer_cjk)
    w_mm = style_info["width_mm"]
    h_mm = float(height_mm if height_mm is not None else style_info["height_mm"])
    gridspec_kw = {"width_ratios": list(width_ratios)} if width_ratios else None
    fig, axes = plt.subplots(
        nrows,
        ncols,
        figsize=(w_mm / MM_PER_INCH, h_mm / MM_PER_INCH),
        layout="constrained",
        gridspec_kw=gridspec_kw,
    )
    fig.get_layout_engine().set(w_pad=4 / 72, h_pad=4 / 72, wspace=0.06, hspace=0.08)
    style_info["width_mm"] = w_mm
    style_info["height_mm"] = h_mm
    return fig, axes, style_info


def add_panel_label(ax: plt.Axes, label: str, fontsize: float = 10.5) -> None:
    """Place bold uppercase panel letter in title-left slot WITHOUT resetting center title pad."""
    existing_title = ax.get_title(loc="center")
    # Preserve existing title vertical offset (e.g., pad=24 when external legend sits above axes)
    orig_y = ax.title.get_position()[1]
    pad_pts = getattr(ax, "_sciviz_title_pad", 6.0)
    ax.set_title(str(label), loc="left", fontsize=fontsize, fontweight="bold", color="#111111", pad=pad_pts)
    if existing_title:
        ax.set_title(existing_title, loc="center", pad=pad_pts)
    if orig_y and orig_y > 1.0:
        ax._left_title.set_y(orig_y)


# ---------------------------------------------------------------------------
# Pre-Save Live Canvas Visual Auditor ("Eyes for Text-Only Agents")
# ---------------------------------------------------------------------------

def _font_charmaps(font_names: Sequence[str]) -> set:
    covered: set = set()
    for fname in font_names:
        try:
            fp = font_manager.findfont(font_manager.FontProperties(family=fname), fallback_to_default=False)
            if fp and Path(fp).is_file():
                ft = ft2font.FT2Font(fp)
                covered.update(ft.get_charmap().keys())
        except Exception:
            continue
    return covered


def audit_live_figure(fig: plt.Figure, style_info: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Inspect rendered Matplotlib artists BEFORE closing the figure.

    Catches text-on-text collisions, canvas-edge clipping, sub-minimum font sizes,
    sub-minimum line widths, and missing TrueType glyphs (tofu boxes).
    """
    info = style_info or {}
    min_font_pt = float(info.get("min_font_pt", 6.0))
    min_line_pt = float(info.get("min_line_pt", 0.5))
    font_chain = info.get("font_chain") or list(plt.rcParams.get("font.sans-serif", ["DejaVu Sans"]))

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    fig_w, fig_h = fig.canvas.get_width_height()

    text_boxes: List[Dict[str, Any]] = []
    sub_min_fonts: List[Dict[str, Any]] = []
    clipped_texts: List[Dict[str, Any]] = []
    missing_glyphs: List[Dict[str, Any]] = []
    sub_min_lines: List[Dict[str, Any]] = []

    charmap = _font_charmaps(font_chain)
    # Collect visible text artists
    for ax_idx, ax in enumerate(fig.axes):
        if not ax.get_visible():
            continue
        candidates: List[Tuple[str, Any]] = []
        for t in ax.texts:
            candidates.append(("annotation", t))
        candidates.append(("title_center", ax.title))
        candidates.append(("title_left", ax._left_title))
        candidates.append(("title_right", ax._right_title))
        candidates.append(("xlabel", ax.xaxis.label))
        candidates.append(("ylabel", ax.yaxis.label))
        xlo, xhi = sorted(ax.get_xlim())
        ylo, yhi = sorted(ax.get_ylim())
        for loc, t in zip(ax.get_xticks(), ax.get_xticklabels()):
            if xlo - 1e-9 <= loc <= xhi + 1e-9:
                candidates.append(("xtick", t))
        for loc, t in zip(ax.get_yticks(), ax.get_yticklabels()):
            if ylo - 1e-9 <= loc <= yhi + 1e-9:
                candidates.append(("ytick", t))
        leg = ax.get_legend()
        if leg is not None and leg.get_visible():
            try:
                lb = leg.get_window_extent(renderer=renderer)
                if lb.x0 < -2 or lb.y0 < -2 or lb.x1 > fig_w + 2 or lb.y1 > fig_h + 2:
                    clipped_texts.append({"role": "legend", "text": "<Legend>", "ax_idx": ax_idx})
                text_boxes.append({"ax_idx": ax_idx, "role": "legend_box", "text": "<Legend>", "bb": lb})
            except Exception:
                pass

        for role, artist in candidates:
            if artist is None or not artist.get_visible():
                continue
            txt = str(artist.get_text() or "").strip()
            if not txt:
                continue
            fs = float(artist.get_fontsize())
            if fs < min_font_pt - 0.35:
                sub_min_fonts.append({"role": role, "text": txt[:40], "fontsize_pt": round(fs, 2), "min_pt": min_font_pt})
            # Check missing glyphs for non-ASCII, non-mathtext strings
            if "$" not in txt and charmap:
                bad_chars = [ch for ch in set(txt) if ord(ch) > 127 and ord(ch) not in charmap and ch not in ("\n", "\t", " ")]
                if bad_chars:
                    missing_glyphs.append({"role": role, "text": txt[:40], "missing_chars": bad_chars[:6]})
            try:
                bb = artist.get_window_extent(renderer=renderer)
                if bb.width <= 0 or bb.height <= 0:
                    continue
                if bb.x0 < -2.5 or bb.y0 < -2.5 or bb.x1 > fig_w + 2.5 or bb.y1 > fig_h + 2.5:
                    clipped_texts.append({"role": role, "text": txt[:40], "ax_idx": ax_idx})
                text_boxes.append({"ax_idx": ax_idx, "role": role, "text": txt[:40], "bb": bb})
            except Exception:
                continue

        # Check line widths on data lines
        for line in ax.get_lines():
            if not line.get_visible():
                continue
            lw = float(line.get_linewidth())
            if 0 < lw < min_line_pt - 0.12:
                sub_min_lines.append({"ax_idx": ax_idx, "linewidth_pt": round(lw, 2), "min_pt": min_line_pt})

    # Pairwise text-to-text overlap detection
    collisions: List[Dict[str, Any]] = []
    for i in range(len(text_boxes)):
        for j in range(i + 1, len(text_boxes)):
            a, b = text_boxes[i], text_boxes[j]
            ba, bb = a["bb"], b["bb"]
            ix0, iy0 = max(ba.x0, bb.x0), max(ba.y0, bb.y0)
            ix1, iy1 = min(ba.x1, bb.x1), min(ba.y1, bb.y1)
            if ix1 <= ix0 or iy1 <= iy0:
                continue
            inter = (ix1 - ix0) * (iy1 - iy0)
            min_area = min(ba.width * ba.height, bb.width * bb.height)
            if min_area > 0 and (inter / min_area) > 0.14:
                collisions.append(
                    {
                        "a": f"{a['role']}:{a['text']}",
                        "b": f"{b['role']}:{b['text']}",
                        "overlap_ratio": round(float(inter / min_area), 3),
                    }
                )

    issues = []
    if collisions:
        issues.append(f"{len(collisions)} text-to-text bounding-box collision(s) detected.")
    if clipped_texts:
        issues.append(f"{len(clipped_texts)} text/legend element(s) clipped past figure canvas edge.")
    if missing_glyphs:
        issues.append(f"{len(missing_glyphs)} text element(s) contain glyphs missing from active fonts (tofu risk).")
    if sub_min_fonts:
        issues.append(f"{len(sub_min_fonts)} text element(s) below journal minimum font size ({min_font_pt} pt).")

    status = "FAIL" if (missing_glyphs or clipped_texts or len(collisions) >= 3) else ("WARN" if (collisions or sub_min_fonts or sub_min_lines) else "PASS")
    return {
        "status": status,
        "canvas_px": [int(fig_w), int(fig_h)],
        "checked_text_artists": len(text_boxes),
        "collision_count": len(collisions),
        "collisions": collisions[:10],
        "clipped_count": len(clipped_texts),
        "clipped_elements": clipped_texts[:10],
        "missing_glyph_count": len(missing_glyphs),
        "missing_glyphs": missing_glyphs[:10],
        "sub_min_font_count": len(sub_min_fonts),
        "sub_min_fonts": sub_min_fonts[:10],
        "sub_min_line_count": len(sub_min_lines),
        "issues": issues,
    }


def _choose_least_crowded_corner(xv: np.ndarray, yv: np.ndarray) -> Tuple[float, float, str, str]:
    """Pick the corner (TL, TR, BL, BR) containing the fewest scatter observations."""
    if xv.size == 0:
        return 0.03, 0.97, "left", "top"
    xm = 0.5 * (float(np.min(xv)) + float(np.max(xv)))
    ym = 0.5 * (float(np.min(yv)) + float(np.max(yv)))
    counts = {
        "TL": int(np.sum((xv <= xm) & (yv >= ym))),
        "TR": int(np.sum((xv > xm) & (yv >= ym))),
        "BL": int(np.sum((xv <= xm) & (yv < ym))),
        "BR": int(np.sum((xv > xm) & (yv < ym))),
    }
    best = min(("TL", "TR", "BR", "BL"), key=lambda k: counts[k])
    mapping = {
        "TL": (0.03, 0.97, "left", "top"),
        "TR": (0.97, 0.97, "right", "top"),
        "BL": (0.03, 0.03, "left", "bottom"),
        "BR": (0.97, 0.03, "right", "bottom"),
    }
    return mapping[best]


# ---------------------------------------------------------------------------
# Statistical Helpers
# ---------------------------------------------------------------------------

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
        running_min = min(running_min, p * m / rank)
        adj[orig_idx] = min(1.0, max(0.0, running_min))
    return adj


def holm_adjust(p_values: Sequence[float]) -> List[float]:
    m = len(p_values)
    if m == 0:
        return []
    indexed = sorted(enumerate(p_values), key=lambda x: x[1])
    adj = [0.0] * m
    running_max = 0.0
    for rank_0, (orig_idx, p) in enumerate(indexed):
        running_max = max(running_max, p * (m - rank_0))
        adj[orig_idx] = min(1.0, max(0.0, running_max))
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
    return f"p{s}" if s.startswith("<") else f"p={s}"


def compute_group_stats(
    df: pd.DataFrame,
    group_col: str,
    value_col: str,
    group_order: Optional[Sequence[Any]] = None,
) -> Dict[str, Any]:
    sub = df[[group_col, value_col]].copy()
    sub[value_col] = pd.to_numeric(sub[value_col], errors="coerce")
    sub = sub.dropna(subset=[group_col, value_col])

    groups_list = list(group_order) if group_order is not None else sorted(sub[group_col].unique().tolist(), key=lambda v: str(v))
    group_arrays: Dict[str, np.ndarray] = {}
    group_summaries: Dict[str, Dict[str, Any]] = {}
    all_normal_flags: List[bool] = []

    for g in groups_list:
        g_key = str(g)
        arr = sub.loc[sub[group_col].astype(str) == g_key, value_col].to_numpy(dtype=float)
        if arr.size == 0:
            continue
        group_arrays[g_key] = arr
        n = int(arr.size)
        mean = float(np.mean(arr))
        sd = float(np.std(arr, ddof=1)) if n > 1 else 0.0
        se = sd / math.sqrt(n) if n > 1 else 0.0
        ci_half = _t_crit_95(n - 1) * se if n > 1 else 0.0
        q25, med, q75 = [float(x) for x in np.percentile(arr, [25, 50, 75])]
        shapiro_p = None
        if scipy_stats is not None and 3 <= n <= 5000 and sd > 0:
            try:
                _, sp = scipy_stats.shapiro(arr)
                shapiro_p = float(sp)
                all_normal_flags.append(shapiro_p >= 0.05)
            except Exception:
                pass
        group_summaries[g_key] = {
            "n": n, "mean": round(mean, 8), "sd": round(sd, 8), "se": round(se, 8),
            "ci95_half": round(ci_half, 8), "ci95_low": round(mean - ci_half, 8), "ci95_high": round(mean + ci_half, 8),
            "median": round(med, 8), "q25": round(q25, 8), "q75": round(q75, 8), "iqr": round(q75 - q25, 8),
            "min": round(float(np.min(arr)), 8), "max": round(float(np.max(arr)), 8),
            "shapiro_p": round(shapiro_p, 8) if shapiro_p is not None else None,
        }

    valid_keys = [str(g) for g in groups_list if str(g) in group_arrays]
    arrays = [group_arrays[k] for k in valid_keys]
    min_n = min((a.size for a in arrays), default=0)

    levene_p = None
    if scipy_stats is not None and len(arrays) >= 2 and all(a.size >= 2 for a in arrays):
        try:
            _, lp = scipy_stats.levene(*arrays, center="median")
            levene_p = float(lp)
        except Exception:
            pass

    use_parametric = bool(scipy_stats is not None and len(all_normal_flags) == len(arrays) and all(all_normal_flags) and min_n >= 15)
    equal_var = bool(levene_p is not None and levene_p >= 0.05)

    omnibus: Dict[str, Any] = {"test": None, "statistic": None, "p_value": None, "effect_size": None}
    pairwise: List[Dict[str, Any]] = []

    if scipy_stats is not None and len(arrays) >= 2 and all(a.size >= 2 for a in arrays):
        if len(arrays) == 2:
            if use_parametric and equal_var:
                st, pv = scipy_stats.ttest_ind(arrays[0], arrays[1], equal_var=True)
                tname = "Student t-test"
            elif use_parametric:
                st, pv = scipy_stats.ttest_ind(arrays[0], arrays[1], equal_var=False)
                tname = "Welch's t-test"
            else:
                st, pv = scipy_stats.mannwhitneyu(arrays[0], arrays[1], alternative="two-sided")
                tname = "Mann-Whitney U"
            # Cohen's d (effect size)
            s_pool = math.sqrt(((arrays[0].size - 1) * np.var(arrays[0], ddof=1) + (arrays[1].size - 1) * np.var(arrays[1], ddof=1)) / max(1, arrays[0].size + arrays[1].size - 2))
            cohen_d = float((np.mean(arrays[0]) - np.mean(arrays[1])) / s_pool) if s_pool > 0 else 0.0
            omnibus = {"test": tname, "statistic": round(float(st), 6), "p_value": float(pv), "effect_size": {"cohen_d": round(cohen_d, 4)}}
            pairwise.append({
                "group_a": valid_keys[0], "group_b": valid_keys[1], "test": tname,
                "statistic": round(float(st), 6), "p_raw": float(pv), "p_adj": float(pv),
                "correction": "none (single pair)", "stars": p_to_stars(float(pv)),
            })
        else:
            all_vals = np.concatenate(arrays)
            N_tot = len(all_vals)
            if use_parametric and equal_var:
                st, pv = scipy_stats.f_oneway(*arrays)
                ss_between = sum(a.size * (float(np.mean(a)) - float(np.mean(all_vals))) ** 2 for a in arrays)
                ss_tot = float(np.sum((all_vals - np.mean(all_vals)) ** 2))
                eta2 = ss_between / ss_tot if ss_tot > 0 else 0.0
                omnibus = {"test": "One-way ANOVA", "statistic": round(float(st), 6), "p_value": float(pv), "effect_size": {"eta_squared": round(eta2, 4)}}
                pair_test, corr_name = "Welch's t-test", "Holm-Bonferroni"
            else:
                st, pv = scipy_stats.kruskal(*arrays)
                eps2 = float(st) / max(1.0, (N_tot * N_tot - 1.0) / (N_tot + 1.0))
                omnibus = {"test": "Kruskal-Wallis H", "statistic": round(float(st), 6), "p_value": float(pv), "effect_size": {"epsilon_squared": round(eps2, 4)}}
                pair_test, corr_name = "Mann-Whitney U", "Benjamini-Hochberg FDR"

            raw_ps: List[float] = []
            tmp: List[Dict[str, Any]] = []
            for i in range(len(valid_keys)):
                for j in range(i + 1, len(valid_keys)):
                    if pair_test == "Welch's t-test":
                        pst, ppv = scipy_stats.ttest_ind(arrays[i], arrays[j], equal_var=False)
                    else:
                        pst, ppv = scipy_stats.mannwhitneyu(arrays[i], arrays[j], alternative="two-sided")
                    raw_ps.append(float(ppv))
                    tmp.append({"group_a": valid_keys[i], "group_b": valid_keys[j], "test": pair_test, "statistic": round(float(pst), 6), "p_raw": float(ppv)})
            adj_ps = holm_adjust(raw_ps) if corr_name == "Holm-Bonferroni" else bh_fdr_adjust(raw_ps)
            for item, ap in zip(tmp, adj_ps):
                item.update({"p_adj": float(ap), "correction": corr_name, "stars": p_to_stars(ap)})
                pairwise.append(item)

    return {
        "group_col": group_col, "value_col": value_col, "total_n": int(len(sub)),
        "groups_order": valid_keys, "group_summaries": group_summaries,
        "assumptions": {
            "all_groups_normal_shapiro": all(all_normal_flags) if all_normal_flags else None,
            "levene_p": round(levene_p, 8) if levene_p is not None else None,
            "equal_variance_at_0_05": equal_var if levene_p is not None else None,
            "min_group_n": int(min_n),
        },
        "omnibus": omnibus, "pairwise": pairwise,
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
        sr = float(np.corrcoef(pd.Series(xv).rank(), pd.Series(yv).rank())[0, 1])
        sp = None
    return {
        "n": n, "valid": True,
        "pearson_r": round(float(pr), 8), "pearson_p": float(pp) if pp is not None else None,
        "spearman_rho": round(float(sr), 8), "spearman_p": float(sp) if sp is not None else None,
        "ols_slope": round(float(slope), 8), "ols_intercept": round(float(intercept), 8),
        "r_squared": round(float(r2), 8), "residual_se": round(math.sqrt(ss_res / max(1, n - 2)), 8),
    }


def compute_pca_2d(df: pd.DataFrame, feature_cols: Sequence[str]) -> Dict[str, Any]:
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
    loadings = Vt[:2, :].T
    return {
        "valid_index": sub.index[valid_mask].tolist(),
        "n_rows": int(X_raw.shape[0]),
        "n_features": int(X_raw.shape[1]),
        "scores": scores, "loadings": loadings,
        "explained_variance_ratio": [round(float(v), 6) for v in var_explained[: min(5, len(var_explained))]],
        "feature_means": {c: round(float(m), 6) for c, m in zip(feature_cols, means)},
        "feature_stds": {c: round(float(s), 6) for c, s in zip(feature_cols, stds)},
    }


# ---------------------------------------------------------------------------
# 9 High-Craft, Collision-Free Scientific Archetypes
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
    lang: str = "auto",
) -> Dict[str, Any]:
    rng = np.random.default_rng(seed)
    stats_res = compute_group_stats(df, group_col, value_col, group_order=group_order)
    groups = stats_res["groups_order"]
    sub = df[[group_col, value_col]].copy()
    sub[value_col] = pd.to_numeric(sub[value_col], errors="coerce")
    sub = sub.dropna(subset=[group_col, value_col])

    is_zh = (lang == "zh") or (lang == "auto" and has_cjk_chars(f"{title or ''} {x_label or group_col} {y_label or value_col}"))
    positions = np.arange(len(groups))
    palette_used: List[str] = []
    markers_used: List[str] = []
    min_n = stats_res["assumptions"]["min_group_n"]
    box_data = [sub.loc[sub[group_col].astype(str) == g, value_col].to_numpy(dtype=float) for g in groups]

    if min_n >= 5:
        bp = ax.boxplot(
            box_data, positions=positions, widths=0.40, patch_artist=True, showfliers=False, zorder=2,
            medianprops={"color": "#111111", "linewidth": 1.5},
            whiskerprops={"color": "#444444", "linewidth": 0.9},
            capprops={"color": "#444444", "linewidth": 0.9},
            boxprops={"linewidth": 0.9, "edgecolor": "#444444"},
        )
        for idx, patch in enumerate(bp["boxes"]):
            patch.set_facecolor(DEFAULT_PALETTE[idx % len(DEFAULT_PALETTE)])
            patch.set_alpha(0.20)

    for idx, (g, arr) in enumerate(zip(groups, box_data)):
        col = DEFAULT_PALETTE[idx % len(DEFAULT_PALETTE)]
        mk = DEFAULT_MARKERS[idx % len(DEFAULT_MARKERS)]
        palette_used.append(col)
        markers_used.append(mk)
        jitter = rng.uniform(-0.13, 0.13, size=arr.size)
        ax.scatter(
            positions[idx] + jitter, arr, color=col, marker=mk,
            s=18 if arr.size <= 120 else 9, alpha=0.68 if arr.size <= 120 else 0.42,
            edgecolors="white", linewidths=0.35, zorder=3,
        )
        gs = stats_res["group_summaries"][g]
        if min_n < 5:
            ax.hlines(gs["median"], positions[idx] - 0.22, positions[idx] + 0.22, colors="#111111", lw=1.6, zorder=4)
        ax.errorbar(
            positions[idx] + (0.28 if min_n >= 5 else 0.22), gs["mean"], yerr=gs["ci95_half"],
            fmt="D", color="#111111", markerfacecolor=col, markeredgecolor="#111111",
            markersize=4.4, elinewidth=1.2, capsize=2.8, zorder=5,
        )

    y_vals_all = np.concatenate(box_data) if box_data else np.array([0.0, 1.0])
    y_min_d = min(float(np.min(y_vals_all)), min(gs["ci95_low"] for gs in stats_res["group_summaries"].values()))
    y_max_d = max(float(np.max(y_vals_all)), max(gs["ci95_high"] for gs in stats_res["group_summaries"].values()))
    span = max(y_max_d - y_min_d, 1e-6)
    top_y = y_max_d + 0.06 * span

    if show_significance and stats_res["pairwise"]:
        sig_pairs = [p for p in stats_res["pairwise"] if p["stars"] != "ns"]
        chosen_pairs = sig_pairs[:max_sig_brackets] if sig_pairs else stats_res["pairwise"][:1]
        step_h = 0.11 * span
        for k_idx, pair in enumerate(chosen_pairs):
            i, j = groups.index(pair["group_a"]), groups.index(pair["group_b"])
            y_b = top_y + k_idx * step_h
            ax.plot([i, i, j, j], [y_b - 0.015 * span, y_b, y_b, y_b - 0.015 * span], color="#222222", lw=0.85, zorder=4)
            txt = f"{pair['stars']} ({_fmt_p_eq(pair['p_adj'])})"
            ax.text((i + j) / 2.0, y_b + 0.012 * span, txt, ha="center", va="bottom",
                    fontsize=max(6.2, plt.rcParams["xtick.labelsize"] - 0.3), color="#111111")
        ax.set_ylim(y_min_d - 0.08 * span, top_y + len(chosen_pairs) * step_h + 0.10 * span)
    else:
        ax.set_ylim(y_min_d - 0.08 * span, y_max_d + 0.12 * span)

    ax.set_xticks(positions)
    ax.set_xticklabels([f"{g}\n(n={stats_res['group_summaries'][g]['n']})" for g in groups])
    ax.set_xlim(-0.55, len(groups) - 0.45)

    omnibus = stats_res["omnibus"]
    stat_footer = ""
    if omnibus.get("test"):
        if is_zh:
            stat_footer = f"{omnibus['test']}: {_fmt_p_eq(omnibus['p_value'])} | 菱形: 均值±95% CI"
        else:
            stat_footer = f"{omnibus['test']}: {_fmt_p_eq(omnibus['p_value'])} | Diamond: Mean ± 95% CI"
    x_lbl = x_label or group_col
    ax.set_xlabel(f"{x_lbl}\n[{stat_footer}]" if stat_footer else x_lbl)
    ax.set_ylabel(format_label_with_unit(y_label or value_col, y_unit))
    if title:
        ax.set_title(title, pad=6)

    return {
        "chart_type": "distribution_compare", "x_col": group_col, "y_col": value_col,
        "x_label": ax.get_xlabel(), "y_label": ax.get_ylabel(),
        "x_unit": "categorical", "y_unit": format_unit_clean(y_unit) or "unspecified",
        "x_scale": ax.get_xscale(), "y_scale": ax.get_yscale(),
        "x_lim": [round(float(v), 6) for v in ax.get_xlim()], "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
        "zero_baseline_required": False, "zero_baseline_ok": True,
        "error_bar_definition": (
            "Boxes span IQR (Q1-Q3) with median line and 1.5xIQR whiskers; offset diamonds show mean ± 95% CI; overlaid markers are raw observations."
            if min_n >= 5
            else "Horizontal bar shows median; offset diamonds show mean ± 95% CI; all individual raw observations plotted (box omitted for small n < 5)."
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
) -> Dict[str, Any]:
    cols_needed = [x_col, y_col] + ([group_col] if group_col else []) + ([color_col] if color_col else [])
    sub = df[cols_needed].copy()
    sub[x_col] = pd.to_numeric(sub[x_col], errors="coerce")
    sub[y_col] = pd.to_numeric(sub[y_col], errors="coerce")
    if color_col:
        sub[color_col] = pd.to_numeric(sub[color_col], errors="coerce")
    sub = sub.dropna(subset=cols_needed)

    xv, yv = sub[x_col].to_numpy(dtype=float), sub[y_col].to_numpy(dtype=float)
    corr = compute_correlation_stats(xv, yv)

    palette_used: List[str] = []
    markers_used: List[str] = []
    sample_sizes: Dict[str, int] = {}
    within_group_corrs: Dict[str, Any] = {}
    simpsons_flag = False
    has_colorbar = False
    cb_label, cb_range = None, None

    if group_col:
        groups = sorted(sub[group_col].unique().tolist(), key=lambda v: str(v))
        for idx, g in enumerate(groups):
            col = DEFAULT_PALETTE[idx % len(DEFAULT_PALETTE)]
            mk = DEFAULT_MARKERS[idx % len(DEFAULT_MARKERS)]
            palette_used.append(col)
            markers_used.append(mk)
            gsub = sub[sub[group_col] == g]
            sample_sizes[str(g)] = int(len(gsub))
            gx, gy = gsub[x_col].to_numpy(dtype=float), gsub[y_col].to_numpy(dtype=float)
            g_corr = compute_correlation_stats(gx, gy)
            within_group_corrs[str(g)] = g_corr
            ax.scatter(
                gx, gy, color=col, marker=mk, s=22 if len(sub) <= 250 else 11,
                alpha=0.72 if len(sub) <= 250 else 0.50, edgecolors="white", linewidths=0.35,
                zorder=3, label=f"{g} (n={len(gsub)})",
            )
            if fit_per_group and g_corr.get("valid"):
                xg = np.linspace(float(np.min(gx)), float(np.max(gx)), 80)
                ax.plot(xg, g_corr["ols_slope"] * xg + g_corr["ols_intercept"], color=col, lw=1.4,
                        ls=DEFAULT_LINESTYLES[idx % len(DEFAULT_LINESTYLES)], zorder=4)
        if corr.get("valid"):
            ps = 1 if corr["pearson_r"] > 0.1 else (-1 if corr["pearson_r"] < -0.1 else 0)
            gsigns = [1 if gc["pearson_r"] > 0.1 else (-1 if gc["pearson_r"] < -0.1 else 0)
                      for gc in within_group_corrs.values() if gc.get("valid")]
            if ps != 0 and gsigns and all(s == -ps for s in gsigns):
                simpsons_flag = True
        # External legend above plot so it NEVER collides with scatter points or stat box
        ax.legend(
            loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=min(len(groups), 3),
            frameon=True, borderpad=0.28, handletextpad=0.3, columnspacing=0.55,
            fontsize=max(6.0, plt.rcParams["legend.fontsize"] - 0.5),
        )
    elif color_col:
        cv = sub[color_col].to_numpy(dtype=float)
        sc = ax.scatter(xv, yv, c=cv, cmap="cividis", s=20 if len(sub) <= 300 else 11,
                        alpha=0.76 if len(sub) <= 300 else 0.52, edgecolors="none", zorder=3)
        cb = plt.colorbar(sc, ax=ax, pad=0.02, shrink=0.92)
        cb_label = format_label_with_unit(color_label or color_col, color_unit)
        cb.set_label(cb_label)
        has_colorbar = True
        cb_range = [round(float(np.min(cv)), 6), round(float(np.max(cv)), 6)]
        palette_used = ["#00204C", "#7C7B78", "#FFEA46"]
        markers_used = ["o"]
        sample_sizes["all"] = int(len(sub))
    else:
        palette_used = [DEFAULT_PALETTE[0]]
        markers_used = ["o"]
        sample_sizes["all"] = int(len(sub))
        ax.scatter(xv, yv, color=DEFAULT_PALETTE[0], marker="o", s=20 if len(sub) <= 300 else 11,
                   alpha=0.68 if len(sub) <= 300 else 0.45, edgecolors="white", linewidths=0.35, zorder=3)

    error_def = "Per-group OLS trendlines (distinct linestyles)." if (group_col and fit_per_group) else "None (raw observations)"
    tx, ty, ha, va = _choose_least_crowded_corner(xv, yv)
    if fit_line and not fit_per_group and corr.get("valid"):
        xg = np.linspace(float(np.min(xv)), float(np.max(xv)), 150)
        yg = corr["ols_slope"] * xg + corr["ols_intercept"]
        n = corr["n"]
        xm = float(np.mean(xv))
        sxx = float(np.sum((xv - xm) ** 2))
        se_fit = corr["residual_se"] * np.sqrt(1.0 / n + ((xg - xm) ** 2) / max(sxx, 1e-12))
        tc = _t_crit_95(n - 2)
        ax.plot(xg, yg, color="#111111", lw=1.5, ls="-", zorder=4)
        ax.fill_between(xg, yg - tc * se_fit, yg + tc * se_fit, color="#444444", alpha=0.18, zorder=2)
        error_def = "Shaded band represents 95% CI of the OLS mean regression line."
        stat_txt = (
            f"N = {n}\n"
            f"r = {corr['pearson_r']:.3f} ({_fmt_p_eq(corr['pearson_p'])})\n"
            f"rho = {corr['spearman_rho']:.3f} ({_fmt_p_eq(corr['spearman_p'])})\n"
            f"R\u00b2 = {corr['r_squared']:.3f}, slope = {corr['ols_slope']:.3g}"
        )
        if simpsons_flag:
            stat_txt += "\nNote: Simpson's reversal"
        ax.text(tx, ty, stat_txt, transform=ax.transAxes, va=va, ha=ha,
                fontsize=max(6.2, plt.rcParams["xtick.labelsize"] - 0.4),
                bbox={"boxstyle": "round,pad=0.28", "facecolor": "white", "edgecolor": "#CCCCCC", "alpha": 0.94}, zorder=6)
    elif group_col and fit_per_group and within_group_corrs:
        lines = [f"N = {len(sub)} (within-group OLS)"]
        for gk, gc in within_group_corrs.items():
            if gc.get("valid"):
                lines.append(f"{gk}: r={gc['pearson_r']:.2f} ({_fmt_p_eq(gc['pearson_p'])})")
        ax.text(tx, ty, "\n".join(lines), transform=ax.transAxes, va=va, ha=ha,
                fontsize=max(6.0, plt.rcParams["xtick.labelsize"] - 0.5),
                bbox={"boxstyle": "round,pad=0.25", "facecolor": "white", "edgecolor": "#CCCCCC", "alpha": 0.94}, zorder=6)

    ax.set_xlabel(format_label_with_unit(x_label or x_col, x_unit))
    ax.set_ylabel(format_label_with_unit(y_label or y_col, y_unit))
    pad_t = 24.0 if group_col else 6.0
    ax._sciviz_title_pad = pad_t
    if title:
        ax.set_title(title, pad=pad_t)

    return {
        "chart_type": "scatter_regression", "x_col": x_col, "y_col": y_col,
        "x_label": ax.get_xlabel(), "y_label": ax.get_ylabel(),
        "x_unit": format_unit_clean(x_unit) or "unspecified", "y_unit": format_unit_clean(y_unit) or "unspecified",
        "x_scale": ax.get_xscale(), "y_scale": ax.get_yscale(),
        "x_lim": [round(float(v), 6) for v in ax.get_xlim()], "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
        "has_colorbar": has_colorbar, "colorbar_label": cb_label, "colorbar_range": cb_range,
        "zero_baseline_required": False, "zero_baseline_ok": True,
        "error_bar_definition": error_def, "sample_sizes": sample_sizes, "total_n": int(len(sub)),
        "palette_hexes": palette_used, "redundant_encodings": {"markers": markers_used, "colorbar_monotonic_luminance": has_colorbar},
        "plotted_statistics": {"correlation": corr, "within_group_correlations": within_group_corrs, "simpsons_paradox_warning": simpsons_flag},
        "statistical_tests": {"bivariate_association": corr, "within_group_associations": within_group_corrs},
    }


def plot_correlation_heatmap(
    ax: plt.Axes,
    df: pd.DataFrame,
    feature_cols: Sequence[str],
    method: str = "pearson",
    title: Optional[str] = None,
    short_labels: Optional[Dict[str, str]] = None,
    show_stars_upper: bool = True,
) -> Dict[str, Any]:
    """Square RdBu_r [-1, 1] heatmap: lower triangle = exact r/rho, upper triangle = sig stars."""
    sub = df[list(feature_cols)].apply(pd.to_numeric, errors="coerce")
    corr_df = sub.corr(method=method)
    mat = corr_df.to_numpy(dtype=float)
    n_f = len(feature_cols)

    p_mat = np.full((n_f, n_f), np.nan, dtype=float)
    if scipy_stats is not None:
        for i in range(n_f):
            for j in range(i + 1, n_f):
                pair = sub[[feature_cols[i], feature_cols[j]]].dropna()
                if len(pair) >= 4:
                    x, y = pair.iloc[:, 0].to_numpy(dtype=float), pair.iloc[:, 1].to_numpy(dtype=float)
                    if np.std(x) > 0 and np.std(y) > 0:
                        _, pv = scipy_stats.pearsonr(x, y) if method == "pearson" else scipy_stats.spearmanr(x, y)
                        p_mat[i, j] = p_mat[j, i] = float(pv)

    im = ax.imshow(mat, cmap="RdBu_r", vmin=-1.0, vmax=1.0, aspect="equal")
    for spine in ax.spines.values():
        spine.set_visible(True)
        spine.set_linewidth(0.7)
    ax.grid(False)

    labels = [short_labels.get(c, c) if short_labels else c for c in feature_cols]
    tick_fs = max(6.0, min(plt.rcParams["xtick.labelsize"], 72.0 / max(n_f, 1)))
    ax.set_xticks(np.arange(n_f))
    ax.set_yticks(np.arange(n_f))
    ax.set_xticklabels(labels, rotation=40, ha="right", fontsize=tick_fs)
    ax.set_yticklabels(labels, fontsize=tick_fs)

    if n_f <= 14:
        ann_fs = max(6.0, min(7.4, 72.0 / max(n_f, 1)))
        for i in range(n_f):
            for j in range(n_f):
                val = mat[i, j]
                if math.isnan(val):
                    continue
                txt_col = "white" if abs(val) >= 0.55 else "#111111"
                if i == j:
                    lbl = "1.0"
                elif i > j or not show_stars_upper:
                    lbl = f"{val:.2f}"
                else:
                    lbl = p_to_stars(p_mat[i, j]) if not math.isnan(p_mat[i, j]) else f"{val:.2f}"
                ax.text(j, i, lbl, ha="center", va="center", color=txt_col, fontsize=ann_fs)

    cb = plt.colorbar(im, ax=ax, pad=0.02, shrink=0.86)
    cb_lbl = f"{method.capitalize()} ({'r' if method == 'pearson' else 'rho'})"
    cb.set_label(cb_lbl)
    if title:
        ax.set_title(title, pad=6)

    corr_records = {
        f"{feature_cols[i]}__vs__{feature_cols[j]}": round(float(mat[i, j]), 6)
        for i in range(n_f) for j in range(i + 1, n_f) if not math.isnan(mat[i, j])
    }
    return {
        "chart_type": "correlation_heatmap", "features": list(feature_cols),
        "x_label": "Variables", "y_label": "Variables",
        "x_unit": "dimensionless", "y_unit": "dimensionless",
        "x_scale": "categorical", "y_scale": "categorical",
        "x_lim": [round(float(v), 6) for v in ax.get_xlim()], "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
        "has_colorbar": True, "colorbar_label": cb_lbl, "colorbar_range": [-1.0, 1.0],
        "zero_baseline_required": False, "zero_baseline_ok": True,
        "error_bar_definition": (
            "None (lower triangle = exact correlation coefficient; upper triangle = significance stars: *** p<0.001, ** p<0.01, * p<0.05, ns >=0.05)."
            if show_stars_upper else "None (exact correlation coefficients annotated in cells)."
        ),
        "sample_sizes": {"complete_rows": int(sub.dropna().shape[0]), "total_rows": int(len(sub))},
        "total_n": int(len(sub)), "palette_hexes": ["#2166AC", "#F7F7F7", "#B2182B"],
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
    lang: str = "auto",
) -> Dict[str, Any]:
    """Gap-aware ordered/datetime line chart: NEVER silently bridges missing expected timepoints."""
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
    sub = sub.dropna(subset=[time_col] + ([group_col] if group_col else []))
    all_time_grid = sorted(sub[time_col].dropna().unique().tolist())
    sub_valid = sub.dropna(subset=[value_col]).sort_values(time_col)

    is_zh = (lang == "zh") or (lang == "auto" and has_cjk_chars(f"{title or ''} {x_label or time_col} {y_label or value_col}"))
    series_keys = sorted(sub_valid[group_col].unique().tolist(), key=lambda v: str(v)) if group_col else ["All"]
    palette_used, markers_used, linestyles_used = [], [], []
    series_stats: Dict[str, Any] = {}
    sample_sizes: Dict[str, int] = {}
    missing_gap_count = 0

    err_map = (
        {"ci95": "95% 置信区间", "sd": "±1 SD", "se": "±1 SE", "none": "无误差带"}
        if is_zh else {"ci95": "95% CI", "sd": "±1 SD", "se": "±1 SE", "none": "none"}
    )
    err_desc = err_map.get(error_type, err_map["ci95"])

    for idx, sk in enumerate(series_keys):
        col = DEFAULT_PALETTE[idx % len(DEFAULT_PALETTE)]
        mk = DEFAULT_MARKERS[idx % len(DEFAULT_MARKERS)]
        ls = DEFAULT_LINESTYLES[idx % len(DEFAULT_LINESTYLES)]
        palette_used.append(col)
        markers_used.append(mk)
        linestyles_used.append(str(ls))

        sdf = sub_valid[sub_valid[group_col] == sk] if group_col else sub_valid
        sample_sizes[str(sk)] = int(len(sdf))
        grouped = {t: grp.to_numpy(dtype=float) for t, grp in sdf.groupby(time_col, sort=True)[value_col]}

        xs_plot, means_plot, errs_plot, pts = [], [], [], []
        for tval in all_time_grid:
            arr = grouped.get(tval)
            xs_plot.append(tval)
            if arr is None or arr.size == 0:
                means_plot.append(np.nan)
                errs_plot.append(np.nan)
                missing_gap_count += 1
            else:
                m = float(np.mean(arr))
                sd = float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0
                se = sd / math.sqrt(arr.size) if arr.size > 1 else 0.0
                e = sd if error_type == "sd" else (se if error_type == "se" else (0.0 if error_type == "none" else (_t_crit_95(arr.size - 1) * se if arr.size > 1 else 0.0)))
                means_plot.append(m)
                errs_plot.append(e)
                pts.append({"x": str(tval), "n": int(arr.size), "mean": round(m, 6), "err": round(e, 6)})

        m_arr = np.array(means_plot, dtype=float)
        e_arr = np.array(errs_plot, dtype=float)
        ax.plot(xs_plot, m_arr, color=col, marker=mk, linestyle=ls, linewidth=1.6, markersize=4.6,
                label=f"{sk} (n={len(sdf)})", zorder=4)
        if error_type != "none" and np.any(np.nan_to_num(e_arr) > 0):
            ax.fill_between(xs_plot, m_arr - e_arr, m_arr + e_arr, color=col, alpha=0.16, zorder=2)
        series_stats[str(sk)] = pts

    leg_title = (
        (f"{group_col}（阴影：{err_desc}）" if group_col else f"均值（{err_desc}）")
        if is_zh else (f"{group_col} (band: {err_desc})" if group_col else f"Mean ({err_desc})")
    )
    ax.legend(title=leg_title, loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=min(len(series_keys), 3),
              frameon=True, fontsize=max(6.2, plt.rcParams["legend.fontsize"] - 0.2))

    ax.set_xlabel(format_label_with_unit(x_label or time_col, x_unit))
    ax.set_ylabel(format_label_with_unit(y_label or value_col, y_unit))
    ax._sciviz_title_pad = 36.0
    if title:
        ax.set_title(title, pad=36.0)

    if pd.api.types.is_datetime64_any_dtype(sub_valid[time_col]):
        locator = mdates.AutoDateLocator(minticks=3, maxticks=6)
        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(locator))

    return {
        "chart_type": "timeseries_trend", "x_col": time_col, "y_col": value_col,
        "x_label": ax.get_xlabel(), "y_label": ax.get_ylabel(),
        "x_unit": format_unit_clean(x_unit) or "time/ordered", "y_unit": format_unit_clean(y_unit) or "unspecified",
        "x_scale": ax.get_xscale(), "y_scale": ax.get_yscale(),
        "x_lim": [round(float(v), 6) for v in ax.get_xlim()], "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
        "zero_baseline_required": False, "zero_baseline_ok": True,
        "missing_timepoint_gaps_preserved": missing_gap_count,
        "error_bar_definition": f"Lines denote group means with explicit gaps at missing timepoints ({missing_gap_count} gap(s) preserved); shaded bands denote {err_desc}.",
        "sample_sizes": sample_sizes, "total_n": int(len(sub_valid)),
        "palette_hexes": palette_used, "redundant_encodings": {"markers": markers_used, "linestyles": linestyles_used},
        "plotted_statistics": {"series": series_stats}, "statistical_tests": {},
    }


def plot_bar_summary(
    ax: plt.Axes,
    df: pd.DataFrame,
    cat_col: str,
    value_col: Optional[str] = None,
    y_unit: Optional[str] = None,
    agg: str = "count",
    error_type: str = "ci95",
    horizontal: bool = True,
    top_k: int = 10,
    x_label: Optional[str] = None,
    y_label: Optional[str] = None,
    title: Optional[str] = None,
    lang: str = "auto",
) -> Dict[str, Any]:
    """Sorted bar chart with strict zero-baseline, Top-K + Other, subtle hatches, language-consistent badge."""
    is_zh = (lang == "zh") or (lang == "auto" and has_cjk_chars(f"{title or ''} {x_label or cat_col} {y_label or (value_col or '')}"))
    if value_col is None or agg == "count":
        vc = df[cat_col].dropna().astype(str).value_counts()
        if len(vc) > top_k:
            other_lbl = "其他" if is_zh else "Other"
            vc = pd.concat([vc.iloc[:top_k], pd.Series({other_lbl: int(vc.iloc[top_k:].sum())})])
        cats = vc.index.tolist()
        vals = vc.to_numpy(dtype=float)
        errs = np.zeros_like(vals)
        ns = [int(v) for v in vals]
        err_def = "None (exact category counts; strict zero baseline)."
        metric_name = "样本数" if is_zh else "Count"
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
            e = sd if error_type == "sd" else (se if error_type == "se" else (0.0 if (agg == "sum" or error_type == "none") else (_t_crit_95(arr.size - 1) * se if arr.size > 1 else 0.0)))
            rows_s.append((str(c_val), m, e, int(arr.size)))
        rows_s.sort(key=lambda r: r[1], reverse=True)
        rows_s = rows_s[:top_k]
        cats = [r[0] for r in rows_s]
        vals = np.array([r[1] for r in rows_s], dtype=float)
        errs = np.array([r[2] for r in rows_s], dtype=float)
        ns = [r[3] for r in rows_s]
        err_txt = {"ci95": "95% CI", "sd": "±1 SD", "se": "±1 SE", "none": "none"}.get(error_type, "95% CI")
        err_def = f"Bar lengths denote group {agg} from strict zero baseline; error bars denote {err_txt}." if np.any(errs > 0) else f"Bar lengths denote group {agg} from strict zero baseline."
        metric_name = format_label_with_unit(f"{agg.capitalize()} {value_col}", y_unit)

    pos = np.arange(len(cats))
    if len(cats) > 4:
        # Clean minimalist single-accent palette for ranked >4 bars (+ muted slate for 'Other')
        palette_used = ["#6E7B8B" if c in ("Other", "其他") else DEFAULT_PALETTE[0] for c in cats]
        hatches_used = ["//" if c in ("Other", "其他") else "" for c in cats]
        unique_pal = sorted(set(palette_used))
    else:
        palette_used = [DEFAULT_PALETTE[i % len(DEFAULT_PALETTE)] for i in range(len(cats))]
        hatches_used = [DEFAULT_HATCHES[i % len(DEFAULT_HATCHES)] for i in range(len(cats))]
        unique_pal = palette_used

    if horizontal:
        bars = ax.barh(pos, vals, xerr=errs if np.any(errs > 0) else None, color=palette_used, alpha=0.88,
                       edgecolor="#222222", linewidth=0.75, capsize=2.5 if np.any(errs > 0) else 0,
                       error_kw={"elinewidth": 1.0, "ecolor": "#222222"}, zorder=3)
        for b, h in zip(bars, hatches_used):
            if h:
                b.set_hatch(h)
        ax.set_yticks(pos)
        ax.set_yticklabels([f"{c} (n={n})" for c, n in zip(cats, ns)])
        ax.invert_yaxis()
        x0, x1 = ax.get_xlim()
        ax.set_xlim(min(0.0, x0), max(0.0, x1) * 1.14 if x1 > 0 else 0.0)
        ax.set_xlabel(x_label or metric_name)
        ax.set_ylabel(y_label or cat_col)
        zero_ok = bool(ax.get_xlim()[0] <= 0.0 <= ax.get_xlim()[1])
    else:
        bars = ax.bar(pos, vals, yerr=errs if np.any(errs > 0) else None, color=palette_used, alpha=0.88,
                      edgecolor="#222222", linewidth=0.75, capsize=2.5 if np.any(errs > 0) else 0,
                      error_kw={"elinewidth": 1.0, "ecolor": "#222222"}, zorder=3)
        for b, h in zip(bars, hatches_used):
            if h:
                b.set_hatch(h)
        ax.set_xticks(pos)
        ax.set_xticklabels([f"{c}\n(n={n})" for c, n in zip(cats, ns)])
        y0, y1 = ax.get_ylim()
        ax.set_ylim(min(0.0, y0), max(0.0, y1) * 1.16 if y1 > 0 else 0.0)
        ax.set_xlabel(x_label or cat_col)
        ax.set_ylabel(y_label or metric_name)
        zero_ok = bool(ax.get_ylim()[0] <= 0.0 <= ax.get_ylim()[1])

    if np.any(errs > 0):
        badge = (
            {"ci95": "误差线：95% 置信区间", "sd": "误差线：±1 SD", "se": "误差线：±1 SE"}.get(error_type, "误差线：95% 置信区间")
            if is_zh else
            {"ci95": "Error bars: 95% CI", "sd": "Error bars: ±1 SD", "se": "Error bars: ±1 SE"}.get(error_type, "Error bars: 95% CI")
        )
        title_str = f"{title}\n({badge})" if title else badge
        ax.set_title(title_str, pad=6)
    elif title:
        ax.set_title(title, pad=6)

    bar_stats = {c: {"value": round(float(v), 8), "error": round(float(e), 8), "n": int(n)} for c, v, e, n in zip(cats, vals, errs, ns)}
    return {
        "chart_type": "bar_summary", "cat_col": cat_col, "value_col": value_col,
        "x_label": ax.get_xlabel(), "y_label": ax.get_ylabel(),
        "x_unit": (format_unit_clean(y_unit) or "count") if horizontal else "categorical",
        "y_unit": "categorical" if horizontal else (format_unit_clean(y_unit) or "count"),
        "x_scale": ax.get_xscale(), "y_scale": ax.get_yscale(),
        "x_lim": [round(float(v), 6) for v in ax.get_xlim()], "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
        "zero_baseline_required": True, "zero_baseline_ok": zero_ok,
        "error_bar_definition": err_def, "sample_sizes": {c: int(n) for c, n in zip(cats, ns)}, "total_n": int(sum(ns)),
        "palette_hexes": unique_pal, "redundant_encodings": {"hatches": hatches_used, "direct_axis_labels": True},
        "plotted_statistics": {"bars": bar_stats, "agg": agg}, "statistical_tests": {},
    }


def plot_multivariate_zscore_horizontal(
    ax: plt.Axes,
    df: pd.DataFrame,
    feature_cols: Sequence[str],
    group_col: Optional[str] = None,
    title: Optional[str] = None,
    short_labels: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Horizontal standardized z-score forest profile (eliminates rotated x-label collisions)."""
    cols = list(feature_cols) + ([group_col] if group_col else [])
    sub = df[cols].copy()
    for c in feature_cols:
        sub[c] = pd.to_numeric(sub[c], errors="coerce")
    sub = sub.dropna(subset=cols)

    X_raw = sub[list(feature_cols)].to_numpy(dtype=float)
    g_means = np.mean(X_raw, axis=0)
    g_stds = np.std(X_raw, axis=0, ddof=1)
    g_stds[g_stds == 0] = 1.0
    Z_df = pd.DataFrame((X_raw - g_means) / g_stds, columns=list(feature_cols), index=sub.index)
    if group_col:
        Z_df[group_col] = sub[group_col].values

    groups = sorted(sub[group_col].unique().tolist(), key=lambda v: str(v)) if group_col else ["All"]
    # Sort features by inter-group mean spread (most discriminative at top)
    if len(groups) > 1:
        spreads = {}
        for fc in feature_cols:
            gm = [float(Z_df.loc[Z_df[group_col] == g, fc].mean()) for g in groups]
            spreads[fc] = max(gm) - min(gm)
        ordered_feats = sorted(feature_cols, key=lambda c: spreads[c], reverse=True)
    else:
        ordered_feats = list(feature_cols)

    y_pos = np.arange(len(ordered_feats))
    palette_used, markers_used, linestyles_used = [], [], []
    sample_sizes: Dict[str, int] = {}
    profile_stats: Dict[str, Dict[str, Any]] = {}

    for idx, g in enumerate(groups):
        col = DEFAULT_PALETTE[idx % len(DEFAULT_PALETTE)]
        mk = DEFAULT_MARKERS[idx % len(DEFAULT_MARKERS)]
        ls = DEFAULT_LINESTYLES[idx % len(DEFAULT_LINESTYLES)]
        palette_used.append(col)
        markers_used.append(mk)
        linestyles_used.append(str(ls))
        gdf = Z_df[Z_df[group_col] == g] if group_col else Z_df
        sample_sizes[str(g)] = int(len(gdf))
        z_means, z_cis, g_rec = [], [], {}
        for fc in ordered_feats:
            arr = gdf[fc].to_numpy(dtype=float)
            m = float(np.mean(arr))
            sd = float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0
            ci = _t_crit_95(arr.size - 1) * (sd / math.sqrt(arr.size)) if arr.size > 1 else 0.0
            z_means.append(m)
            z_cis.append(ci)
            g_rec[fc] = {"z_mean": round(m, 6), "z_ci95_half": round(ci, 6), "n": int(arr.size)}
        profile_stats[str(g)] = g_rec
        offset = (idx - (len(groups) - 1) / 2.0) * 0.22
        ax.errorbar(
            z_means, y_pos + offset, xerr=z_cis, color=col, marker=mk, linestyle="none",
            markersize=4.4, capsize=2.2, elinewidth=1.1, label=f"{g} (n={len(gdf)})", zorder=4,
        )

    ax.axvline(0.0, color="#666666", lw=0.8, ls=":", zorder=1)
    for y_i in range(len(ordered_feats) - 1):
        ax.axhline(y_i + 0.5, color="#EEEEEE", lw=0.6, zorder=0)
    labels = [short_labels.get(c, c) if short_labels else c for c in ordered_feats]
    ax.set_yticks(y_pos)
    ax.set_yticklabels(labels, fontsize=max(6.2, min(plt.rcParams["ytick.labelsize"], 95.0 / max(len(ordered_feats), 1))))
    ax.invert_yaxis()
    ax.set_xlabel("Standardized Value (z-score, Mean ± 95% CI)")
    ax.set_ylabel("Features (ordered by group separation)")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=min(len(groups), 2),
              frameon=True, fontsize=max(6.0, plt.rcParams["legend.fontsize"] - 0.5),
              handletextpad=0.35, columnspacing=0.6)
    pad_z = 32.0 if len(groups) > 2 else 22.0
    ax._sciviz_title_pad = pad_z
    if title:
        ax.set_title(title, pad=pad_z)

    raw_scaling = {c: {"raw_mean": round(float(m), 6), "raw_sd": round(float(s), 6)} for c, m, s in zip(feature_cols, g_means, g_stds)}
    return {
        "chart_type": "multivariate_zscore_horizontal", "features": list(ordered_feats),
        "group_col": group_col, "x_label": ax.get_xlabel(), "y_label": ax.get_ylabel(),
        "x_unit": "z-score (SD units)", "y_unit": "features",
        "x_scale": "linear", "y_scale": "categorical",
        "x_lim": [round(float(v), 6) for v in ax.get_xlim()], "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
        "zero_baseline_required": False, "zero_baseline_ok": True,
        "error_bar_definition": "Markers denote group mean z-scores ((x - global mean)/SD); horizontal bars denote 95% CI.",
        "sample_sizes": sample_sizes, "total_n": int(len(sub)),
        "palette_hexes": palette_used, "redundant_encodings": {"markers": markers_used, "direct_axis_labels": True},
        "plotted_statistics": {"zscore_group_profiles": profile_stats, "raw_feature_scaling": raw_scaling},
        "statistical_tests": {},
    }


def plot_pca_biplot(
    ax: plt.Axes,
    df: pd.DataFrame,
    feature_cols: Sequence[str],
    group_col: Optional[str] = None,
    title: Optional[str] = None,
    short_labels: Optional[Dict[str, str]] = None,
    top_loadings: int = 5,
) -> Dict[str, Any]:
    """Standardized SVD PCA biplot with greedy repulsive collision-free loading labels."""
    cols = list(feature_cols) + ([group_col] if group_col else [])
    sub = df[cols].copy()
    for c in feature_cols:
        sub[c] = pd.to_numeric(sub[c], errors="coerce")
    sub = sub.dropna(subset=cols)

    pca = compute_pca_2d(sub, feature_cols)
    scores, loadings, ev = pca["scores"], pca["loadings"], pca["explained_variance_ratio"]
    sub_valid = sub.loc[pca["valid_index"]]

    palette_used, markers_used = [], []
    sample_sizes: Dict[str, int] = {}

    if group_col:
        groups = sorted(sub_valid[group_col].unique().tolist(), key=lambda v: str(v))
        for idx, g in enumerate(groups):
            col = DEFAULT_PALETTE[idx % len(DEFAULT_PALETTE)]
            mk = DEFAULT_MARKERS[idx % len(DEFAULT_MARKERS)]
            palette_used.append(col)
            markers_used.append(mk)
            mask = (sub_valid[group_col] == g).to_numpy()
            sample_sizes[str(g)] = int(np.sum(mask))
            ax.scatter(scores[mask, 0], scores[mask, 1], color=col, marker=mk, s=22, alpha=0.72,
                       edgecolors="white", linewidths=0.35, zorder=3, label=f"{g} (n={int(np.sum(mask))})")
        ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=min(len(groups), 2),
                  frameon=True, fontsize=max(6.0, plt.rcParams["legend.fontsize"] - 0.5),
                  handletextpad=0.35, columnspacing=0.6)
    else:
        palette_used, markers_used = [DEFAULT_PALETTE[0]], ["o"]
        sample_sizes["all"] = pca["n_rows"]
        ax.scatter(scores[:, 0], scores[:, 1], color=DEFAULT_PALETTE[0], s=20, alpha=0.7, zorder=3)

    # Collision-free loading arrows + multi-candidate repulsive label placement
    load_norms = np.linalg.norm(loadings, axis=1)
    top_idx = np.argsort(load_norms)[::-1][: min(top_loadings, len(feature_cols))]
    x_span = max(float(np.max(np.abs(scores[:, 0]))), 1.0)
    y_span = max(float(np.max(np.abs(scores[:, 1]))), 1.0)
    scale_factor = 0.65 * min(x_span, y_span)
    max_norm = max(float(np.max(load_norms)), 1e-6)

    placed_xy: List[Tuple[float, float]] = []
    min_sep_x, min_sep_y = 0.50 * x_span, 0.24 * y_span
    for fi in top_idx:
        dx = loadings[fi, 0] / max_norm * scale_factor
        dy = loadings[fi, 1] / max_norm * scale_factor
        ax.annotate("", xy=(dx, dy), xytext=(0, 0),
                    arrowprops={"arrowstyle": "->", "color": "#222222", "lw": 0.95, "alpha": 0.8}, zorder=5)
        base_x, base_y = dx * 1.18, dy * 1.18
        candidates = [
            (base_x, base_y),
            (base_x + 0.35 * x_span, base_y),
            (base_x - 0.35 * x_span, base_y),
            (base_x, base_y + 0.26 * y_span),
            (base_x, base_y - 0.26 * y_span),
            (base_x + 0.42 * x_span, base_y - 0.22 * y_span),
            (base_x - 0.42 * x_span, base_y - 0.22 * y_span),
            (base_x + 0.42 * x_span, base_y + 0.22 * y_span),
            (base_x - 0.42 * x_span, base_y + 0.22 * y_span),
        ]
        lx, ly = base_x, base_y
        for cx, cy in candidates:
            if not any(abs(cx - px) < min_sep_x and abs(cy - py) < min_sep_y for px, py in placed_xy):
                lx, ly = cx, cy
                break
        placed_xy.append((lx, ly))
        lbl = short_labels.get(feature_cols[fi], feature_cols[fi]) if short_labels else feature_cols[fi]
        ax.text(lx, ly, lbl, fontsize=max(6.2, plt.rcParams["xtick.labelsize"] - 0.5), color="#111111",
                fontweight="bold", ha="center", va="center",
                bbox={"boxstyle": "round,pad=0.14", "facecolor": "white", "edgecolor": "#DDDDDD", "alpha": 0.90}, zorder=6)

    ax.axhline(0, color="#999999", lw=0.6, ls=":")
    ax.axvline(0, color="#999999", lw=0.6, ls=":")
    ax.margins(0.18)
    ax.set_xlabel(f"PC1 ({ev[0]*100:.1f}% variance, standardized)")
    ax.set_ylabel(f"PC2 ({ev[1]*100:.1f}% variance, standardized)")
    pad_p = (32.0 if (group_col and len(sample_sizes) > 2) else 22.0) if group_col else 6.0
    ax._sciviz_title_pad = pad_p
    if title:
        ax.set_title(title, pad=pad_p)

    return {
        "chart_type": "pca_biplot", "features": list(feature_cols), "group_col": group_col,
        "x_label": ax.get_xlabel(), "y_label": ax.get_ylabel(),
        "x_unit": "standardized PC1 score (SD)", "y_unit": "standardized PC2 score (SD)",
        "x_scale": "linear", "y_scale": "linear",
        "x_lim": [round(float(v), 6) for v in ax.get_xlim()], "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
        "zero_baseline_required": False, "zero_baseline_ok": True,
        "error_bar_definition": "None (individual standardized PCA scores with top feature loading vectors).",
        "sample_sizes": sample_sizes, "total_n": pca["n_rows"],
        "palette_hexes": palette_used, "redundant_encodings": {"markers": markers_used},
        "plotted_statistics": {"explained_variance_ratio": ev, "feature_raw_means": pca["feature_means"], "feature_raw_stds": pca["feature_stds"]},
        "statistical_tests": {"pca_pc1_pc2_cum_var": round(ev[0] + ev[1], 6)},
    }


def plot_histogram_kde(
    ax: plt.Axes,
    df: pd.DataFrame,
    value_col: str,
    x_unit: Optional[str] = None,
    x_label: Optional[str] = None,
    title: Optional[str] = None,
    bins: str = "auto",
) -> Dict[str, Any]:
    """Histogram + pure-NumPy Gaussian KDE + mean/median markers + strict zero density baseline."""
    arr = pd.to_numeric(df[value_col], errors="coerce").dropna().to_numpy(dtype=float)
    n = int(arr.size)
    mean = float(np.mean(arr))
    med = float(np.median(arr))
    sd = float(np.std(arr, ddof=1)) if n > 1 else 0.0
    q25, q75 = [float(x) for x in np.percentile(arr, [25, 75])]

    counts, edges, _ = ax.hist(arr, bins=bins, density=True, color=DEFAULT_PALETTE[0], alpha=0.35, edgecolor="#222222", lw=0.6, zorder=2)
    # Pure-NumPy Gaussian KDE (Silverman bandwidth)
    if n >= 5 and sd > 0:
        bw = 1.06 * min(sd, (q75 - q25) / 1.34 if q75 > q25 else sd) * (n ** (-0.2))
        bw = max(bw, 1e-6)
        grid = np.linspace(float(np.min(arr)), float(np.max(arr)), 180)
        diffs = (grid[:, None] - arr[None, :]) / bw
        kde = np.mean(np.exp(-0.5 * diffs * diffs), axis=1) / (bw * math.sqrt(2.0 * math.pi))
        ax.plot(grid, kde, color=DEFAULT_PALETTE[0], lw=1.6, zorder=4, label="Gaussian KDE")

    ax.axvline(mean, color=DEFAULT_PALETTE[1], lw=1.4, ls="--", zorder=5, label=f"Mean = {mean:.3g}")
    ax.axvline(med, color=DEFAULT_PALETTE[2], lw=1.4, ls="-.", zorder=5, label=f"Median = {med:.3g}")
    ax.set_ylim(0.0, ax.get_ylim()[1] * 1.15)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.01), ncol=3, frameon=True,
              fontsize=max(6.0, plt.rcParams["legend.fontsize"] - 0.4), handletextpad=0.35, columnspacing=0.6)
    ax.set_xlabel(format_label_with_unit(x_label or value_col, x_unit))
    ax.set_ylabel("Probability Density")
    ax._sciviz_title_pad = 24.0
    if title:
        ax.set_title(title, pad=24.0)

    return {
        "chart_type": "histogram_kde", "x_col": value_col, "y_col": "density",
        "x_label": ax.get_xlabel(), "y_label": ax.get_ylabel(),
        "x_unit": format_unit_clean(x_unit) or "unspecified", "y_unit": "density",
        "x_scale": "linear", "y_scale": "linear",
        "x_lim": [round(float(v), 6) for v in ax.get_xlim()], "y_lim": [round(float(v), 6) for v in ax.get_ylim()],
        "zero_baseline_required": True, "zero_baseline_ok": bool(ax.get_ylim()[0] <= 0.0),
        "error_bar_definition": f"Histogram ({len(counts)} bins, strict zero baseline) + Silverman Gaussian KDE; mean={mean:.4g} ± {sd:.4g} (SD), median={med:.4g} [IQR {q25:.4g}-{q75:.4g}].",
        "sample_sizes": {"all": n}, "total_n": n,
        "palette_hexes": DEFAULT_PALETTE[:3], "redundant_encodings": {"linestyles": ["-", "--", "-."]},
        "plotted_statistics": {"mean": round(mean, 8), "median": round(med, 8), "sd": round(sd, 8), "n": n, "n_bins": int(len(counts))},
        "statistical_tests": {},
    }


def plot_faceted_small_multiples(
    fig: plt.Figure,
    axes_list: Sequence[plt.Axes],
    df: pd.DataFrame,
    group_col: str,
    feature_cols: Sequence[str],
    units: Optional[Dict[str, str]] = None,
    short_labels: Optional[Dict[str, str]] = None,
    seed: int = 42,
) -> List[Dict[str, Any]]:
    """Plot multiple features with independent physical y-axes & units across faceted panels."""
    panel_metas: List[Dict[str, Any]] = []
    for idx, fc in enumerate(feature_cols[: len(axes_list)]):
        ax = axes_list[idx]
        lbl = short_labels.get(fc, fc) if short_labels else fc
        unit = units.get(fc) if units else None
        meta = plot_distribution_compare(
            ax, df, group_col=group_col, value_col=fc, y_unit=unit,
            x_label=group_col if idx >= len(feature_cols) - 2 else "",
            y_label=lbl, title=lbl, seed=seed + idx, show_significance=True, max_sig_brackets=2,
        )
        pid = chr(ord("A") + idx)
        meta["panel_id"] = pid
        add_panel_label(ax, pid, fontsize=plt.rcParams["axes.titlesize"] + 0.8)
        panel_metas.append(meta)
    return panel_metas


# ---------------------------------------------------------------------------
# Rendered 4-Panel CVD & Grayscale Proof Sheet Generator
# ---------------------------------------------------------------------------

def render_cvd_proof_sheet(png_path: Path, out_proof_path: Path) -> Optional[Dict[str, Any]]:
    """Generate 2x2 visual accessibility proof (Original | Deuteranopia | Protanopia | Grayscale)."""
    if Image is None or not png_path.is_file():
        return None
    with Image.open(png_path) as im:
        rgb_img = im.convert("RGB")
        # Downsample slightly for compact proof sheet if very large
        max_w = 1000
        if rgb_img.width > max_w:
            scale = max_w / rgb_img.width
            rgb_img = rgb_img.resize((max_w, max(1, int(rgb_img.height * scale))), Image.Resampling.LANCZOS)
        srgb = np.asarray(rgb_img, dtype=np.float32) / 255.0

    lin = np.where(srgb <= 0.04045, srgb / 12.92, ((srgb + 0.055) / 1.055) ** 2.4)

    def _apply(mat: np.ndarray) -> np.ndarray:
        sim_lin = np.clip(np.tensordot(lin, mat.T, axes=1), 0.0, 1.0)
        sim_srgb = np.where(sim_lin <= 0.0031308, 12.92 * sim_lin, 1.055 * np.power(sim_lin, 1.0 / 2.4) - 0.055)
        return np.clip(sim_srgb, 0.0, 1.0)

    panels = [
        ("Original (sRGB)", srgb),
        ("Deuteranopia (Machado 2009)", _apply(MACHADO_MATRICES["deuteranopia"])),
        ("Protanopia (Machado 2009)", _apply(MACHADO_MATRICES["protanopia"])),
        ("Grayscale Print (Rec.709)", _apply(MACHADO_MATRICES["grayscale"])),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(8.0, 5.2), layout="constrained")
    for ax, (lbl, img_arr) in zip(axes.ravel(), panels):
        ax.imshow(img_arr)
        ax.set_title(lbl, fontsize=9, fontweight="bold")
        ax.set_xticks([])
        ax.set_yticks([])
        for sp in ax.spines.values():
            sp.set_visible(True)
            sp.set_edgecolor("#CCCCCC")
            sp.set_linewidth(0.7)
    out_proof_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_proof_path, dpi=180, facecolor="white")
    plt.close(fig)
    return {"path": str(out_proof_path), "filename": out_proof_path.name, "sha256": sha256_file(out_proof_path)}


# ---------------------------------------------------------------------------
# Caption Synthesis & Exact-Width Dual Export
# ---------------------------------------------------------------------------

def synthesize_caption(spec: Dict[str, Any]) -> Dict[str, str]:
    fig_id = spec.get("figure_id", "Figure 1")
    title = spec.get("title", "Scientific Visualization")
    prov = spec.get("data_provenance", {})
    src_desc = prov.get("source_label") or prov.get("input_path") or "input dataset"
    raw_n = prov.get("raw_rows")
    hygiene_note = prov.get("hygiene_note") or "Full inspected dataset retained; no silent exclusions."
    panels = spec.get("panels", [])

    en_parts = [f"**{fig_id}. {title}.** Source: {src_desc}" + (f" (raw N = {raw_n})." if raw_n else ".")]
    zh_parts = [f"**{fig_id}：{title}。** 数据来源：{src_desc}" + (f"（原始样本量 N = {raw_n}）。" if raw_n else "。")]

    for p in panels:
        pid = p.get("panel_id", "A")
        ctype = p.get("chart_type", "plot")
        xl, yl = p.get("x_label", "").replace("\n", " "), p.get("y_label", "").replace("\n", " ")
        ss = p.get("sample_sizes", {})
        ss_str = ", ".join(f"{k}: n={v}" for k, v in ss.items()) if ss else f"N={p.get('total_n')}"
        edef = p.get("error_bar_definition", "None")
        st_en = st_zh = ""
        tests = p.get("statistical_tests", {})
        if tests.get("omnibus", {}).get("test"):
            ob = tests["omnibus"]
            st_en = f" Statistics: {ob['test']} (stat={ob['statistic']:.3g}, p={fmt_p(ob['p_value'])})."
            st_zh = f" 统计检验：{ob['test']}（统计量={ob['statistic']:.3g}，p={fmt_p(ob['p_value'])}）。"
            if tests.get("pairwise"):
                corr = tests["pairwise"][0].get("correction", "adjusted")
                st_en += f" Pairwise {tests['pairwise'][0]['test']} with {corr} adjustment (*** p<0.001, ** p<0.01, * p<0.05, ns >=0.05)."
                st_zh += f" 两两比较采用 {tests['pairwise'][0]['test']} 并行 {corr} 校正（*** p<0.001，** p<0.01，* p<0.05，ns 无显著差异）。"
        elif tests.get("bivariate_association", {}).get("valid"):
            ba = tests["bivariate_association"]
            st_en = f" Association (N={ba['n']}): Pearson r={ba['pearson_r']:.3f} (p={fmt_p(ba['pearson_p'])}), Spearman rho={ba['spearman_rho']:.3f} (p={fmt_p(ba['spearman_p'])}), OLS R^2={ba['r_squared']:.3f}."
            st_zh = f" 相关性与回归（N={ba['n']}）：Pearson r={ba['pearson_r']:.3f}（p={fmt_p(ba['pearson_p'])}），Spearman rho={ba['spearman_rho']:.3f}（p={fmt_p(ba['spearman_p'])}），OLS R^2={ba['r_squared']:.3f}。"
        en_parts.append(f"({pid}) {ctype} of {yl} vs {xl} ({ss_str}). {edef} Rendered with WCAG-verified colorblind-safe palette and redundant visual cues.{st_en}")
        zh_parts.append(f"（{pid}）{ctype}，展示 {yl} 与 {xl}（{ss_str}）。{edef} 采用经 WCAG 对比度与色盲/灰度核验的配色及冗余视觉编码。{st_zh}")

    en_parts.append(f"Data hygiene & reproducibility: {hygiene_note}")
    zh_parts.append(f"数据口径与复现说明：{hygiene_note}")
    return {"en": " ".join(en_parts), "zh": " ".join(zh_parts)}


def save_publication_figure(
    fig: plt.Figure,
    out_stem: Path,
    spec_data: Dict[str, Any],
    dpi: int = 300,
    formats: Sequence[str] = ("png", "svg", "pdf"),
    preserve_exact_width: bool = True,
    emit_cvd_proof: bool = True,
) -> Dict[str, Any]:
    """Audit live canvas, export exact-width PNG+SVG+PDF, render CVD proof, write spec & caption."""
    out_stem = Path(out_stem)
    out_stem.parent.mkdir(parents=True, exist_ok=True)

    # Pre-save live canvas inspection ("eyes for text-only agents")
    canvas_audit = audit_live_figure(fig, style_info=spec_data.get("font_audit"))

    exported: Dict[str, Dict[str, Any]] = {}
    for fmt in formats:
        ext = fmt.lower().lstrip(".")
        fpath = out_stem.with_suffix(f".{ext}")
        save_kwargs: Dict[str, Any] = {"facecolor": "white", "transparent": False}
        if not preserve_exact_width:
            save_kwargs["bbox_inches"] = "tight"
            save_kwargs["pad_inches"] = 0.05
        if ext in ("png", "tif", "tiff", "jpg"):
            save_kwargs["dpi"] = max(300, int(dpi))
        fig.savefig(fpath, **save_kwargs)
        exported[ext] = {
            "path": str(fpath), "filename": fpath.name,
            "size_bytes": fpath.stat().st_size, "sha256": sha256_file(fpath),
        }

    cvd_proof_info = None
    if emit_cvd_proof and "png" in exported:
        proof_path = out_stem.parent / f"{out_stem.name}_cvd_proof.png"
        cvd_proof_info = render_cvd_proof_sheet(Path(exported["png"]["path"]), proof_path)

    spec_full = dict(spec_data)
    spec_full["schema_version"] = "2.0"
    spec_full["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    spec_full["target_dpi"] = max(300, int(dpi))
    spec_full["exact_width_preserved"] = preserve_exact_width
    spec_full["canvas_audit"] = canvas_audit
    spec_full["exported_files"] = exported
    if cvd_proof_info:
        spec_full["cvd_proof_sheet"] = cvd_proof_info
    spec_full["runtime"] = {
        "python": platform.python_version(),
        "matplotlib": matplotlib.__version__,
        "numpy": np.__version__,
        "pandas": pd.__version__,
    }
    if not spec_full.get("caption"):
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
# Declarative JSON Job Runner + Standalone Reproduction Script Emitter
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
                df = pd.read_sql_query(src_cfg["sql"], conn)
            else:
                tbl = src_cfg["table"]
                quoted = '"' + tbl.replace('"', '""') + '"'
                df = pd.read_sql_query(f"SELECT * FROM {quoted}", conn)
        finally:
            conn.close()
    elif ext == ".tsv":
        df = pd.read_csv(path, sep="\t")
    elif ext == ".json":
        df = pd.read_json(path)
    else:
        df = pd.read_csv(path)
    prov = {
        "input_path": str(path), "sha256": fhash,
        "source_label": src_cfg.get("source_label", path.name),
        "table": src_cfg.get("table"), "sql": src_cfg.get("sql"),
        "raw_rows": int(len(df)),
        "hygiene_note": src_cfg.get("hygiene_note", "Full raw table loaded read-only; no silent exclusions."),
    }
    return df, prov


def run_plot_job(job_cfg: Dict[str, Any]) -> Dict[str, Any]:
    df, prov = load_source_dataframe(job_cfg["source"])
    preset = job_cfg.get("journal_preset", "nature_double")
    panels_cfg = job_cfg["panels"]
    nrows = int(job_cfg.get("nrows", 1))
    ncols = int(job_cfg.get("ncols", len(panels_cfg)))
    height_mm = job_cfg.get("height_mm")
    width_ratios = job_cfg.get("width_ratios")
    title = job_cfg.get("title", "Scientific Visualization")
    prefer_cjk = bool(job_cfg.get("prefer_cjk", has_cjk_chars(json.dumps(job_cfg, ensure_ascii=False))))

    fig, axes_raw, style_info = make_figure_for_preset(
        preset_name=preset, nrows=nrows, ncols=ncols, height_mm=height_mm,
        prefer_cjk=prefer_cjk, width_ratios=width_ratios,
    )
    axes_list = axes_raw.ravel().tolist() if isinstance(axes_raw, np.ndarray) else [axes_raw]

    panel_specs: List[Dict[str, Any]] = []
    for idx, pcfg in enumerate(panels_cfg):
        ax = axes_list[idx]
        pid = pcfg.get("panel_id", chr(ord("A") + idx))
        kind = pcfg["archetype"]
        if kind == "distribution_compare":
            p_meta = plot_distribution_compare(
                ax, df, group_col=pcfg["group_col"], value_col=pcfg["value_col"],
                y_unit=pcfg.get("y_unit"), x_label=pcfg.get("x_label"), y_label=pcfg.get("y_label"),
                title=pcfg.get("title"), group_order=pcfg.get("group_order"),
                seed=int(pcfg.get("seed", 42)), show_significance=bool(pcfg.get("show_significance", True)),
            )
        elif kind == "scatter_regression":
            p_meta = plot_scatter_regression(
                ax, df, x_col=pcfg["x_col"], y_col=pcfg["y_col"],
                x_unit=pcfg.get("x_unit"), y_unit=pcfg.get("y_unit"),
                group_col=pcfg.get("group_col"), color_col=pcfg.get("color_col"),
                color_label=pcfg.get("color_label"), color_unit=pcfg.get("color_unit"),
                x_label=pcfg.get("x_label"), y_label=pcfg.get("y_label"),
                title=pcfg.get("title"), fit_line=bool(pcfg.get("fit_line", True)),
                fit_per_group=bool(pcfg.get("fit_per_group", False)),
            )
        elif kind == "correlation_heatmap":
            p_meta = plot_correlation_heatmap(
                ax, df, feature_cols=pcfg["feature_cols"], method=pcfg.get("method", "pearson"),
                title=pcfg.get("title"), short_labels=pcfg.get("short_labels"),
                show_stars_upper=bool(pcfg.get("show_stars_upper", True)),
            )
        elif kind == "timeseries_trend":
            p_meta = plot_timeseries_trend(
                ax, df, time_col=pcfg["time_col"], value_col=pcfg["value_col"],
                group_col=pcfg.get("group_col"), x_unit=pcfg.get("x_unit"), y_unit=pcfg.get("y_unit"),
                error_type=pcfg.get("error_type", "ci95"), x_label=pcfg.get("x_label"),
                y_label=pcfg.get("y_label"), title=pcfg.get("title"),
            )
        elif kind == "bar_summary":
            p_meta = plot_bar_summary(
                ax, df, cat_col=pcfg["cat_col"], value_col=pcfg.get("value_col"),
                y_unit=pcfg.get("y_unit"), agg=pcfg.get("agg", "count"),
                error_type=pcfg.get("error_type", "ci95"), horizontal=bool(pcfg.get("horizontal", True)),
                top_k=int(pcfg.get("top_k", 10)), x_label=pcfg.get("x_label"),
                y_label=pcfg.get("y_label"), title=pcfg.get("title"),
            )
        elif kind in ("multivariate_zscore_horizontal", "multivariate_profile"):
            mode = pcfg.get("mode", "zscore_profile")
            if mode == "pca_biplot":
                p_meta = plot_pca_biplot(
                    ax, df, feature_cols=pcfg["feature_cols"], group_col=pcfg.get("group_col"),
                    title=pcfg.get("title"), short_labels=pcfg.get("short_labels"),
                )
            else:
                p_meta = plot_multivariate_zscore_horizontal(
                    ax, df, feature_cols=pcfg["feature_cols"], group_col=pcfg.get("group_col"),
                    title=pcfg.get("title"), short_labels=pcfg.get("short_labels"),
                )
        elif kind == "pca_biplot":
            p_meta = plot_pca_biplot(
                ax, df, feature_cols=pcfg["feature_cols"], group_col=pcfg.get("group_col"),
                title=pcfg.get("title"), short_labels=pcfg.get("short_labels"),
            )
        elif kind == "histogram_kde":
            p_meta = plot_histogram_kde(
                ax, df, value_col=pcfg["value_col"], x_unit=pcfg.get("x_unit"),
                x_label=pcfg.get("x_label"), title=pcfg.get("title"), bins=pcfg.get("bins", "auto"),
            )
        else:
            raise ValueError(f"Unknown panel archetype: {kind}")

        p_meta["panel_id"] = pid
        if len(panels_cfg) > 1:
            add_panel_label(ax, pid, fontsize=style_info["panel_label_pt"])
        panel_specs.append(p_meta)

    for extra_ax in axes_list[len(panels_cfg) :]:
        extra_ax.set_visible(False)

    spec_data = {
        "figure_id": job_cfg.get("figure_id", "Figure 1"),
        "title": title,
        "journal_preset": preset,
        "target_width_mm": style_info["width_mm"],
        "target_height_mm": style_info["height_mm"],
        "font_audit": style_info,
        "data_provenance": prov,
        "panels": panel_specs,
    }
    saved = save_publication_figure(
        fig,
        out_stem=Path(job_cfg["out_stem"]),
        spec_data=spec_data,
        dpi=int(job_cfg.get("dpi", style_info["preset"].get("dpi", 300))),
        formats=job_cfg.get("formats", ["png", "svg", "pdf"]),
        preserve_exact_width=bool(job_cfg.get("preserve_exact_width", True)),
        emit_cvd_proof=bool(job_cfg.get("emit_cvd_proof", True)),
    )
    plt.close(fig)
    return saved


def emit_reproducible_runner(job_cfg: Dict[str, Any], script_path: Path) -> Path:
    """Emit a deterministic, re-runnable Python script reproducing the figure job."""
    script_path.parent.mkdir(parents=True, exist_ok=True)
    embedded_json = json.dumps(job_cfg, ensure_ascii=False, indent=2)
    origin_scripts = (SKILL_ROOT / "scripts").resolve().as_posix()
    code = f'''#!/usr/bin/env python3
"""Deterministic reproduction script for {job_cfg.get("figure_id", "Figure")}.

Re-runs cleanly with pinned seed=42. Override --input-path or --out-stem if relocating.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

JOB_SPEC = json.loads(r"""{embedded_json}""")


def _find_sciviz_scripts() -> Path:
    env_dir = os.environ.get("SCIVIZ_SKILL_DIR")
    candidates = [
        Path("/skills/weekly-skill/scripts"),
        Path(env_dir) / "scripts" if env_dir else Path("__none__"),
        Path(__file__).resolve().parent / "scripts",
        Path(__file__).resolve().parent.parent / "scripts",
        Path.cwd() / "scripts",
        Path(r"{origin_scripts}"),
    ]
    for c in candidates:
        if (c / "sciviz_kit.py").is_file():
            return c
    raise FileNotFoundError("Cannot locate sciviz_kit.py; set SCIVIZ_SKILL_DIR or PYTHONPATH to Skill scripts/.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Reproduce publication figure deterministically.")
    parser.add_argument("--input-path", default=None, help="Optional override path to source data file.")
    parser.add_argument("--out-stem", default=None, help="Optional override output stem path.")
    args = parser.parse_args()

    sys.path.insert(0, str(_find_sciviz_scripts()))
    from sciviz_kit import run_plot_job

    cfg = dict(JOB_SPEC)
    if args.input_path:
        cfg["source"] = dict(cfg["source"], path=args.input_path)
    if args.out_stem:
        cfg["out_stem"] = args.out_stem
    saved = run_plot_job(cfg)
    print(json.dumps({{
        "figure_id": saved["figure_id"],
        "canvas_audit_status": saved["canvas_audit"]["status"],
        "exported_files": {{k: v["filename"] for k, v in saved["exported_files"].items()}},
    }}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''
    script_path.write_text(code, encoding="utf-8")
    return script_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Step 2: Run declarative publication figure job with pre-save canvas audit.")
    parser.add_argument("--job", required=True, help="Path to plot_job.json.")
    parser.add_argument("--emit-repro-script", default=None, help="Optional path to emit deterministic reproduction script.")
    args = parser.parse_args()

    job_cfg = json.loads(Path(args.job).read_text(encoding="utf-8-sig"))
    saved = run_plot_job(job_cfg)
    if args.emit_repro_script:
        emit_reproducible_runner(job_cfg, Path(args.emit_repro_script))

    print(
        json.dumps(
            {
                "figure_id": saved["figure_id"],
                "canvas_audit": {
                    "status": saved["canvas_audit"]["status"],
                    "collisions": saved["canvas_audit"]["collision_count"],
                    "clipped": saved["canvas_audit"]["clipped_count"],
                    "missing_glyphs": saved["canvas_audit"]["missing_glyph_count"],
                    "issues": saved["canvas_audit"]["issues"],
                },
                "exported_files": {k: v["path"] for k, v in saved["exported_files"].items()},
                "cvd_proof_sheet": saved.get("cvd_proof_sheet", {}).get("path"),
                "spec_json_path": saved["spec_json_path"],
                "caption_md_path": saved["caption_md_path"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
