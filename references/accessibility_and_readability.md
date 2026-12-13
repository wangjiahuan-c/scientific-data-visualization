# Accessibility, Colorblind Safety & Readability Standards

## 1. Color Vision Deficiency (CVD) & Grayscale Print Guarantee

Approximately 8% of male and 0.5% of female readers experience color vision deficiency (primarily Deuteranopia and Protanopia), and many reviewers print manuscripts in grayscale. Every scientific figure produced by this Skill MUST pass two checks:

1. **Perceptually Safe Palettes Only**:
   - **Categorical ($\le 8$ classes)**: Use **Okabe-Ito** (`#0072B2`, `#E69F00`, `#009E73`, `#CC79A7`, `#D55E00`, `#56B4E9`, `#332288`, `#222222`). Never use default red-green pairs (`#ff0000` vs `#00ff00`).
   - **Sequential (continuous $\ge 0$)**: Use `cividis` or `viridis` (strictly monotonic luminance — preserves quantitative order in grayscale and all CVD modes).
   - **Diverging (centered around 0 / neutral)**: Use `RdBu_r`, `PuOr_r`, or `BrBG`.
   - **STRICTLY PROHIBITED**: `jet`, `rainbow`, `hsv`, `gist_rainbow`, `nipy_spectral`.

2. **Double / Redundant Visual Encoding (Grayscale Insurance)**:
   - Never rely on color hue alone to separate series!
   - **Scatter plots**: Pair distinct Okabe-Ito colors with distinct marker shapes (`o`, `s`, `^`, `D`, `v`, `P`, `X`, `*`) and subtle dark/white marker edges (`edgecolor="white"` or `"#222222"`).
   - **Line plots**: Pair distinct colors with distinct linestyles (`-`, `--`, `-.`, `:`) and distinct point markers.
   - **Bar plots**: Pair distinct colors with subtle hatch patterns (`""`, `"///"`, `"..."`, `"xxx"`) or direct group labels along the axis.
   - **Heatmaps**: Print exact cell values inside cells when grid size $\le 14 \times 14$, dynamically switching text color to white on dark cells (`luminance < 0.45`) and dark charcoal on light cells (`luminance >= 0.45`).

3. **Quantitative $\Delta E$ Audit Thresholds** (enforced by `scripts/verify_and_audit.py`):
   - Uses Machado et al. (2009) linearized-sRGB severity-1.0 simulation matrices for **Deuteranopia**, **Protanopia**, and **Tritanopia**, plus **Rec. 709 Luminance** for Grayscale.
   - Computes pairwise CIELAB $\Delta E_{76}$ among all used series colors:
     - Normal vision minimum $\Delta E \ge 20$
     - Deuteranopia & Protanopia minimum $\Delta E \ge 12$ (target $\ge 18$)
     - Grayscale luminance separation: $\Delta E \ge 12$ OR verified redundant encoding (marker/linestyle/hatch/direct-axis-label).

---

## 2. Typography, Whitespace & Single-Column Legibility

- **Minimum Font Size**: At final physical print width (e.g., 89 mm Nature single column), NO text element (tick labels, legend entries, annotations) may fall below **6.0–6.5 pt**; target **7.5–9.0 pt** for axis titles and **9.5–11.0 pt bold** for uppercase panel letters (`A`, `B`, `C`).
- **Spines & Gridlines**:
  - Remove top and right spines (`ax.spines["top"].set_visible(False)`, `ax.spines["right"].set_visible(False)`) on Cartesian plots (keep full box on heatmaps and framed maps).
  - Use subtle dashed horizontal or light major gridlines (`alpha=0.25`, `linewidth=0.5`, `color="#CCCCCC"`, `zorder=0`) — never heavy black grids.
- **Line Widths**: Axis spines `0.8 pt`, tick lines `0.7 pt`, data curves `1.5–2.0 pt`, error bars `1.0–1.2 pt`. Never below `0.5 pt` (hairlines vanish in print).
- **Panel Labeling & Reading Order**:
  - Order multi-panel figures left-to-right, top-to-bottom (`A`, `B`, `C`, `D`).
  - Place bold sans-serif uppercase panel letters outside the top-left corner of each axes (`x=-0.12, y=1.06` in axes coordinates, adjusted to prevent overlap with y-axis labels or figure edges).
- **Layout & Clipping Prevention**:
  - Always use `constrained_layout=True` (or explicit `gridspec` margins) + `bbox_inches="tight"`, `pad_inches=0.06` when exporting.
  - Check via `verify_and_audit.py` that no text touches the outer 2-pixel border of the PNG!
