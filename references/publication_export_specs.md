# Publication-Grade Export Specifications & Font Handling

## 1. Journal Physical Width Presets

Always build Matplotlib figures at their **exact physical target print width** (do NOT render a giant 12×8 inch canvas with 10 pt text and expect a journal to shrink it to 89 mm — that shrinks text to 2.9 pt and ruins legibility!):

| Preset Key | Journal / Target | Width (mm) | Width (in) | Target DPI | Min Font (pt) | Min Line (pt) |
|---|---|---:|---:|---:|---:|---:|
| `nature_single` | Nature / Nature Portfolio 1-col | 89.0 | 3.50 | 300 | 6.5 | 0.5 |
| `nature_double` | Nature / Nature Portfolio 2-col | 183.0 | 7.20 | 300 | 7.0 | 0.6 |
| `science_single` | Science 1-col | 57.0 | 2.24 | 300 | 6.0 | 0.5 |
| `science_double` | Science 2-col | 184.0 | 7.24 | 300 | 7.0 | 0.6 |
| `cell_single` | Cell Press 1-col | 85.0 | 3.35 | 300 | 6.5 | 0.5 |
| `cell_double` | Cell Press 2-col | 174.0 | 6.85 | 300 | 7.0 | 0.6 |
| `ieee_single` | IEEE 1-col | 88.9 | 3.50 | 300 | 7.0 | 0.6 |
| `ieee_double` | IEEE 2-col | 181.9 | 7.16 | 300 | 7.5 | 0.6 |
| `plos_double` | PLOS Full Width | 190.5 | 7.50 | 300 | 8.0 | 0.6 |
| `report_single` | Report Single Panel | 120.0 | 4.72 | 300 | 8.0 | 0.75 |
| `report_double` | Report Multi-Panel | 180.0 | 7.09 | 300 | 8.0 | 0.75 |

Machine-readable presets live in `templates/journal_presets.json`.

---

## 2. Vector + Raster Dual Export Mandate

Deliver **both** publication-ready vector formats AND high-resolution raster previews for every final figure:

1. **PNG (`.png`)**: `dpi=300` (or higher if requested, e.g., `600` for line art), opaque white background (`facecolor="white"`), `bbox_inches="tight"`, `pad_inches=0.06`. Guarantees immediate visual preview and pixel audit.
2. **SVG (`.svg`)**: `rcParams["svg.fonttype"] = "none"` so text stays editable as text nodes (not broken into uneditable paths) in vector editors (Inkscape/Illustrator).
3. **PDF (`.pdf`)**: `rcParams["pdf.fonttype"] = 42` and `rcParams["ps.fonttype"] = 42` to embed **TrueType (Type 42)** fonts instead of Type 3 bitmaps (required by Nature, IEEE, Springer, Elsevier, and ACM PDF check tools!).

---

## 3. Chinese (CJK) & Special Unicode Symbol Handling

Matplotlib's default `DejaVu Sans` lacks CJK glyphs and silently prints empty boxes (`□□□`) when Chinese column names or Chinese axis titles are plotted!

### Automated Detection & Fallback Policy (`pub_plot_kit.configure_pub_style`)
1. Always set `rcParams["axes.unicode_minus"] = False` so negative tick values render with ASCII `-` instead of missing glyph boxes under CJK fonts.
2. Probe `matplotlib.font_manager` in priority order:
   - CJK sans-serif candidates: `Noto Sans CJK SC`, `Noto Sans SC`, `Source Han Sans SC`, `WenQuanYi Micro Hei`, `WenQuanYi Zen Hei`, `Microsoft YaHei`, `SimHei`, `PingFang SC`, `Hiragino Sans GB`, `STHeiti`, `Droid Sans Fallback`, `Arial Unicode MS`.
   - Latin sans-serif candidates: `Arial`, `Helvetica`, `Liberation Sans`, `DejaVu Sans`.
3. Place detected CJK font in `font.sans-serif` fallback chain (for Chinese figures, put CJK font first; for English figures with occasional CJK labels, put clean Latin font first + CJK font second).
4. **Honest Fallback when ZERO CJK fonts exist in container**:
   - Do NOT silently ship a figure full of `□□□` tofu boxes!
   - Log a `CJK_FONT_MISSING` anomaly in `result.json` and `figure_spec.json`.
   - Use clean English labels with ASCII-safe scientific notation (and preserve the exact original Chinese column name mapping in the bilingual caption and `data_dictionary` table!).
5. Special symbols ($\mu$, $\pm$, $\le$, $\ge$, $\times$, $\rho$, $\Delta$, $R^2$, $^{\circ}\text{C}$, $\text{m}^3$): use Matplotlib mathtext (`r"$\mu\mathrm{g/L}$"`, `r"$\mathrm{kg/m}^3$"`, `r"$\mathrm{MPa}$"`) or verified Unicode characters present in DejaVu Sans so units render crisply across all platforms.
