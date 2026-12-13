# Chart Selection & Honest Visual Encoding Matrix

Map **data structure** and **analytical intent** to the highest-accuracy perceptual encoding (Cleveland & McGill hierarchy) and explicitly document why alternative anti-patterns were rejected.

---

## 1. Perceptual Accuracy Hierarchy

1. **Position on a common aligned scale** (scatter, strip/dot, box+jitter, line, horizontal forest z-score) — *highest precision*.
2. **Position on identical unaligned scales** (faceted small multiples).
3. **Length from a strict zero baseline** (sorted horizontal/vertical bars, histograms).
4. **Slope / Angle** (ordered trend lines; avoid pie/donut slices for $>3$ or unordered categories).
5. **Area** (bubble area $\propto x$, never radius $\propto x$; avoid 3D bars/pies).
6. **Monotonic luminance** (`cividis`/`viridis` sequential, `RdBu_r`/`PuOr_r` diverging).
7. **Hue / shape** (unordered categorical grouping only; never for continuous magnitude).

---

## 2. Data Structure × Intent Decision Matrix

| Data Structure | Analytical Intent | Recommended Archetype (`sciviz_kit.py`) | Required Visual Encodings | Rejected Anti-Pattern(s) & Reason |
|---|---|---|---|---|
| 1 continuous $Y$ × 1 categorical $G$ ($2 \le k \le 8$, $n \ge 5$) | Group comparison & distribution | `distribution_compare` (IQR box + jittered raw points + offset mean $\pm$ 95% CI + assumption-gated brackets) | $X$=Group (with $n$), $Y$=Value (unit), Color+Marker=$G$ | **Bar + SEM dynamite plot** (hides skewness, outliers, multimodality, $n$); **Pie chart** |
| 1 continuous $Y$ × 1 categorical $G$ (any group $n < 5$) | Small-$n$ comparison | `distribution_compare` (auto-omits box/violin, plots all raw points + median bar + mean $\pm$ 95% CI) | Raw observations visible; disclose small-$n$ power limit | **Boxplot/violin for $n < 5$** (quartiles/KDE meaningless on 3–4 points) |
| 1 continuous $Y$ × high-cardinality $G$ ($k > 8$) | Ranked comparison / counts | `bar_summary` (sorted horizontal, strict zero baseline, Top-$K$ + Other) | $Y$=Sorted categories + $n$, $X$=Count/Metric from 0, Hatch+Color | **Pie chart** / **>8 hue categories** / **truncated baseline bar** |
| 2 continuous ($X, Y$) + optional $G$ or 3rd continuous $Z$ | Correlation / regression | `scatter_regression` (OLS + 95% CI ribbon or per-group OLS + Simpson's paradox check) | $X, Y$ with units, Color+Marker=$G$ or `cividis` colorbar=$Z$ | **Binned bar chart** (hides variance/nonlinearity); **rainbow/jet colorbar** |
| Many continuous ($p \ge 4$) | Pairwise collinearity | `correlation_heatmap` (square `RdBu_r` $[-1,1]$; lower triangle = exact $r/\rho$, upper = significance stars) | Diverging scale centered at 0 + luminance-adaptive text | **Rainbow heatmap**; **crowded $p \times p$ scatter grid** for $p > 6$ |
| Many continuous ($p \ge 4$) × $G$ with **scale disparity ($>10\times$)** | Multivariate profile & separation | `multivariate_zscore_horizontal` (sorted horizontal forest z-score mean $\pm$ 95% CI) + `pca_biplot` OR `plot_faceted_small_multiples` | Standardized $z=(x-\mu)/\sigma$ (with raw units/ranges in table) OR independent-unit facets | **Shared unscaled raw y-axis** (large-magnitude variable flattens small-magnitude variables to zero); **radar/spider chart** |
| Continuous $Y$ × ordered time/dose/age $T$ | Trend / trajectory | `timeseries_trend` (**gap-aware**: preserves explicit NaN gaps at missing expected timepoints) | Color + Linestyle + Marker + explicit CI band | **Grouped bar chart** (breaks time continuity); **silent gap-bridging**; **dual y-axis overlay** |
| 1 continuous $Y$ | Distribution shape | `histogram_kde` (strict zero baseline histogram + Silverman KDE + mean/median lines) | $X$=Value (unit), $Y$=Density from 0 | **Truncated density axis**; **undisclosed bin/bandwidth** |

---

## 3. Scale & Transform Guardrails

1. **Zero Baseline Mandate**: Bars, stacked bars, filled areas, and histograms MUST include $0$ on the quantitative axis.
2. **Log Scales**: Consider $\log_{10}$ only for strictly positive values spanning $\ge 2$ orders of magnitude ($\max/\min \ge 100$) or strong multiplicative right-skew. Never silently discard zeros or negatives — declare policy explicitly or use `SymLogNorm`/linear + inset.
3. **Dual Axes**: Avoid dual $y$-axes whenever possible; use vertically stacked aligned panels sharing the $x$-axis instead.
4. **Normalization**: When standardizing ($z$-score or PCA), state exact formula, fit on the proper data partition, and disclose raw units, raw means, and raw ranges in accompanying tables/captions.
