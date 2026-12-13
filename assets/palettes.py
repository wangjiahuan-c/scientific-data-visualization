"""Reusable colorblind-safe, WCAG 2.2 on-white verified scientific palettes.

All colors in OKABE_TOL_WCAG achieve WCAG 2.2 SC 1.4.11 graphical contrast >= 3.0:1
on pure white (#FFFFFF), high Machado (2009) Deuteranopia/Protanopia/Tritanopia
Delta-E, and >= 11 CIE L* grayscale separation across the first three primary groups.
Always pair categorical hues with redundant markers, linestyles, hatches, or labels.
"""
from __future__ import annotations

from typing import Dict, List, Tuple, Union

OKABE_TOL_WCAG: List[str] = [
    "#006BA4",  # Blue        (WCAG 5.77:1, L* 43.1)
    "#C87A00",  # Warm Amber  (WCAG 3.37:1, L* 58.2)
    "#882255",  # Deep Wine   (WCAG 8.73:1, L* 31.9)
    "#008A68",  # Teal Green  (WCAG 4.34:1, L* 50.9)
    "#2B8CBE",  # Cerulean    (WCAG 3.75:1, L* 55.1)
    "#222222",  # Charcoal    (WCAG 15.91:1, L* 13.2)
    "#C04000",  # Vermilion   (WCAG 5.28:1, L* 45.5)
    "#332288",  # Indigo      (WCAG 12.17:1, L* 22.4)
]

OKABE_ITO_CLASSIC: List[str] = [
    "#0072B2",  # Blue
    "#D55E00",  # Vermilion
    "#009E73",  # Bluish Green
    "#CC79A7",  # Reddish Purple
    "#E69F00",  # Orange (note: 2.14:1 on white; use dark edge for thin marks)
    "#56B4E9",  # Sky Blue (note: 2.34:1 on white; use dark edge for thin marks)
    "#332288",  # Indigo
    "#222222",  # Charcoal
]

PAUL_TOL_MUTED: List[str] = [
    "#332288",
    "#88CCEE",
    "#44AA99",
    "#117733",
    "#999933",
    "#DDCC77",
    "#CC6677",
    "#882255",
    "#AA4499",
]

PALETTES: Dict[str, List[str]] = {
    "okabe_tol_wcag": OKABE_TOL_WCAG,
    "okabe_ito_classic": OKABE_ITO_CLASSIC,
    "paul_tol_muted": PAUL_TOL_MUTED,
}

SEQUENTIAL_CMAPS: Dict[str, str] = {
    "cividis": "cividis",
    "viridis": "viridis",
    "magma": "magma",
    "inferno": "inferno",
}

DIVERGING_CMAPS: Dict[str, str] = {
    "rdbu_r": "RdBu_r",
    "puor_r": "PuOr_r",
    "brbg": "BrBG",
}

PROHIBITED_COLORMAPS: Tuple[str, ...] = (
    "jet",
    "rainbow",
    "hsv",
    "gist_rainbow",
    "nipy_spectral",
    "flag",
    "prism",
)

REDUNDANT_MARKERS: List[str] = ["o", "s", "^", "D", "v", "P", "X", "*", "h"]

REDUNDANT_LINESTYLES: List[Union[str, Tuple[int, Tuple[int, ...]]]] = [
    "-",
    "--",
    "-.",
    ":",
    (0, (5, 1)),
    (0, (3, 1, 1, 1)),
    (0, (1, 1)),
    (0, (3, 2, 1, 2)),
]

REDUNDANT_HATCHES: List[str] = [
    "",
    "//",
    "..",
    "xx",
    "\\\\",
    "++",
    "--",
    "oo",
]


def get_palette(name: str = "okabe_tol_wcag", n: int | None = None) -> List[str]:
    """Return a colorblind-safe categorical palette by name."""
    base = PALETTES.get(name, OKABE_TOL_WCAG)
    if n is None:
        return list(base)
    return [base[i % len(base)] for i in range(n)]
