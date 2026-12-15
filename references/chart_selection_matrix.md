# Chart Selection & Visual Encoding Matrix

This reference provides the deterministic mapping between **data structure**, **analytical intent**, **recommended chart types**, **visual encoding rules**, and **explicitly rejected anti-patterns**.

---

## 1. Perceptual Accuracy Hierarchy (Cleveland & McGill)

Always assign the primary quantitative variable to the highest-accuracy visual channel:

1. **Position on a common aligned scale** (scatter, dot plot, box/violin, line chart) — *Highest accuracy*
2. **Position on non-aligned identical scales** (small-multiples facets)
3. **Length from a common zero baseline** (bar chart — MUST include zero baseline!)
4. **Slope / Angle** (line trends; avoid pie slices for precise comparison)
5. **Area** (bubble size — always scale area $\propto x$, never radius $\propto x$, and annotate scale legend)
6. **Color luminance / saturation** (continuous sequential/diverging heatmaps — use monotonic luminance maps)
7. **Color hue / shape** (categorical grouping only — NEVER for continuous quantitative values!)

---

## 2. Data Structure × Analytical Intent Matrix

| Data Structure | Analytical Intent | Recommended Chart(s) | Visual Encoding | Rejected Anti-Pattern(s) & Reason |
|---|---|---|---|---|
| 1 continuous $Y$ × 1 categorical $G$ ($2 \le k \le 8$) | Group distribution & comparison | **Box/violin + jittered raw points + mean±95% CI diamond** (`distribution_compare`) | $X$=Group (with $n$), $Y$=Value (unit), Color+Shape=Group | **Dynamite bar+SEM plot**: hides skewness, multimodality, outliers, and $n$; **Pie chart**: meaningless for continuous distributions |
| 1 continuous $Y$ × 1 categorical $G$ ($k > 8$) | High-cardinality comparison | **Sorted horizontal Cleveland dot/box plot** or **Top-$K$ + "Other"** / **Faceted small multiples** | $Y$=Sorted categories, $X$=Value (unit) | **Crowded vertical bar/box with rotated overlapping labels** or **>8 hue colors** (exceeds human pre-attentive color discrimination) |
| 2 continuous ($X, Y$), optional group $G$ or 3rd continuous $Z$ | Correlation / regression / relationship | **Scatter + fitted regression line & 95% CI ribbon** (`scatter_regression`) | $X, Y$=Continuous (units), Color+Shape=$G$ OR Cividis colorbar=$Z$ | **Binned bar chart** (destroys continuous variance & hides nonlinearity/leverage points); **Connected line on unsorted $X$** |
| Many continuous ($p \ge 4$) | Pairwise correlation structure | **Annotated diverging correlation heatmap** (`correlation_heatmap`) | Row/Col=Variables, Color=`RdBu_r` centered at 0 (`[-1, 1]`), Text=exact $r$ & significance | **Unreadable $p \times p$ dense scatter grid** when $p > 6$; **Rainbow/jet heatmap** (false perceptual boundaries) |
| Many continuous ($p \ge 4$) × categorical $G$ with **scale disparity (>10×)** | Multivariate class profile / separation | **Standardized z-score mean±95% CI profile** OR **PCA biplot (standardized)** OR **Small-multiples with independent $Y$ units** (`multivariate_profile`) | Standardized axes (with raw unit/range table disclosed) + Color+Shape=$G$ | **Raw unscaled grouped bars / boxplots sharing one $Y$ axis**: large-scale variable (e.g., 1000s) flattens small-scale variables (e.g., 0.1–1) to invisible slivers |
| Continuous $Y$ × Ordered time / dose / age $T$ | Trend / trajectory | **Line chart with distinct markers, linestyles & explicit error band** (`timeseries_trend`) | $X$=Time/Age (unit), $Y$=Value (unit), Color+Linestyle+Marker=Series | **Grouped side-by-side bar chart**: breaks visual continuity of time/ordered spacing and hides uneven intervals |
| Categorical counts / strictly-ratio totals | Part-to-whole / count comparison | **Sorted horizontal bar chart with zero baseline** (`bar_summary`) or **100% stacked bar** ($\le 4$ parts) | Length from 0=Count/Proportion, Hatch+Color=Category | **Pie chart / 3D pie / donut** for $> 3$ or unordered categories (angle/area errors); **Truncated $Y$-axis bar chart** (visually exaggerates ratios) |
| 2 continuous $Y_1, Y_2$ with different units × $X$ | Co-evolution | **Stacked vertically-aligned panels sharing $X$-axis** or **Z-score overlay** | Shared $X$, independent aligned $Y$ panels with clear units | **Dual $Y$-axis overlay**: arbitrary scale ratios create illusory crossings and misleading slopes |

---

## 3. Scale Transformation Rules

1. **Zero Baseline Mandate**: Any chart encoding magnitude by **bar length** or **filled area** MUST include $0$ on the quantitative axis. Never truncate a bar axis.
2. **Linear vs. Log Scale**:
   - Consider $\log_{10}$ axis when values are strictly positive ($> 0$), span $\ge 2$ orders of magnitude ($\max/\min \ge 100$), or exhibit strong right-skewness ($|\text{skew}| > 2$) / multiplicative dynamics.
   - NEVER apply log scale silently if zeros or negatives exist; either use symlog (explicitly labeled), $\log_{10}(x + c)$ with explicit offset $c$ disclosed in label and caption, or keep linear scale + outlier inset.
   - Always label log axes explicitly (e.g., `Concentration (mg/L, log10 scale)`) and show minor log ticks.
3. **Standardization for Multivariate Comparisons**:
   - When comparing features with different physical units or range ratios $> 10\times$, standardize via $z = (x - \mu)/\sigma$ (or robust $(x - \text{median})/\text{IQR}$ when heavy outliers exist) AND preserve original units, raw means, and raw ranges in the accompanying summary table and caption.
