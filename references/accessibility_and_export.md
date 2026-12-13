# Accessibility, Typography & Publication-Grade Export Standards

No single palette, DPI value, or automated check alone certifies journal acceptance or universal accessibility; combine quantitative screening with redundant visual cues, exact physical sizing, and delivered-file verification.

---

## 1. WCAG 2.2 Contrast + Colorblind Safety + Grayscale Redundancy

1. **Default Categorical Palette (`okabe_tol_wcag` in `assets/palettes.py`)**:
   - `#006BA4` (Blue, WCAG `5.77:1`, $L^*=43.1$)
   - `#C87A00` (Warm Amber, WCAG `3.37:1`, $L^*=58.2$)
   - `#882255` (Deep Wine, WCAG `8.73:1`, $L^*=31.9$)
   - `#008A68` (Teal Green, WCAG `4.34:1`, $L^*=50.9$)
   - `#2B8CBE` (Cerulean, WCAG `3.75:1`, $L^*=55.1$)
   - `#222222` (Charcoal, WCAG `15.91:1`, $L^*=13.2$)
   - `#C04000` (Vermilion, WCAG `5.28:1`, $L^*=45.5$)
   - `#332288` (Indigo, WCAG `12.17:1`, $L^*=22.4$)
   - Every color passes **WCAG 2.2 SC 1.4.11 ($\ge 3.0\text{:1}$)** on pure white (`#FFFFFF`); the first 3 colors achieve Deuteranopia $\Delta E = 41.2$, Protanopia $\Delta E = 27.4$, Tritanopia $\Delta E = 27.4$, and grayscale $\Delta L^* = 11.2$.
2. **Sequential & Diverging**: `cividis` / `viridis` (monotonic luminance) for sequential data; `RdBu_r` / `PuOr_r` / `BrBG` centered at 0 for diverging data. **Strictly prohibited**: `jet`, `rainbow`, `hsv`, `gist_rainbow`, `nipy_spectral`.
3. **Mandatory Double Encoding**: Always pair hue with distinct markers (`o`, `s`, `^`, `D`), linestyles (`-`, `--`, `-.`, `:`), subtle hatches (`//`, `..`, `xx`), direct labels, or luminance-adaptive cell values.
4. **Rendered Visual Proof**: `sciviz_kit.save_publication_figure()` generates a 2×2 `*_cvd_proof.png` contact sheet (Original | Deuteranopia | Protanopia | Rec.709 Grayscale) directly from the exported PNG pixels.

---

## 2. Exact Journal Physical Dimensions & Typography

Design at the **exact physical print width** (never shrink a 12×8 in plot to 89 mm!) and export with `layout="constrained"` and `bbox_inches=None` so exported page width matches the journal preset within $<1\%$:

| Preset Key | Target | Width (mm) | DPI | Min Font (pt) | Min Line (pt) | Stylesheet |
|---|---|---:|---:|---:|---:|---|
| `nature_single` | Nature 1-col | 89.0 | 300 | 6.0 | 0.50 | `assets/nature_single.mplstyle` |
| `nature_double` | Nature 2-col | 183.0 | 300 | 6.5 | 0.55 | `assets/nature_double.mplstyle` |
| `science_single` | Science 1-col | 57.0 | 300 | 5.8 | 0.50 | `sciviz_kit.style_context` |
| `science_double` | Science 2-col | 184.0 | 300 | 6.5 | 0.55 | `assets/science_double.mplstyle` |
| `cell_double` | Cell 2-col | 174.0 | 300 | 6.5 | 0.55 | `sciviz_kit.style_context` |
| `ieee_double` | IEEE 2-col | 181.9 | 300 | 7.0 | 0.55 | `assets/ieee_double.mplstyle` |
| `report_double` | Report 2-col | 180.0 | 300 | 7.0 | 0.60 | `sciviz_kit.style_context` |

---

## 3. Dual Vector + Raster Export & CJK Font Policy

- **PNG**: $\ge 300\text{ dpi}$, opaque white canvas (`facecolor="white"`, `transparent=False`).
- **PDF**: `pdf.fonttype = 42` & `ps.fonttype = 42` (TrueType embedding — verified by `audit_deliverables.py` to reject bitmap `/Type3` fonts).
- **SVG**: `svg.fonttype = "none"` (preserves editable `<text>` nodes — verified by `audit_deliverables.py`).
- **CJK & Special Symbols**: Always set `axes.unicode_minus = False`. Probe TrueType CJK fonts (`Noto Sans CJK SC`, `Noto Sans SC`, `Source Han Sans SC`, `WenQuanYi Micro Hei`, `Microsoft YaHei`, `SimHei`) before plotting Chinese labels.
  - **If ZERO CJK fonts are installed**: Do NOT emit `□□□` tofu boxes (`audit_live_figure` catches missing glyphs via `FT2Font.get_charmap()`!). Log `CJK_FONT_MISSING` in `anomalies`, render clean English axis labels on the canvas, and preserve the exact original Chinese column mapping in the bilingual `.caption.md` and `result.json`.
  - **Language consistency**: Never mix English error-bar/legend badges inside a Chinese chart or vice versa.
