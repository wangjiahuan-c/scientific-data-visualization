# Statistical Annotations, Error Bars & Caption Rigor Guide

## 1. Error Bar Selection Rules (Never Leave Undefined!)

Every figure with error bars or shaded bands MUST explicitly state what the bar represents in both the legend/subtitle and the standalone caption:

| Metric | Formula | When to Use | When NOT to Use |
|---|---|---|---|
| **SD (Standard Deviation)** | $s = \sqrt{\frac{1}{n-1}\sum (x_i - \bar{x})^2}$ | Describing biological/experimental dispersion of **approximately symmetric/normal** data | Skewed or bimodal data (implies impossible values like negative concentration) |
| **95% CI of the Mean** | $\bar{x} \pm t_{0.975,\,n-1} \cdot \frac{s}{\sqrt{n}}$ (or bootstrap CI) | Visualizing **inferential uncertainty** around the group mean or regression trend | Never confuse CI with raw sample dispersion; always pair with raw points or SD/IQR |
| **SE / SEM (Standard Error)** | $s / \sqrt{n}$ | Only when explicitly requested by domain convention; prefer **95% CI** instead | Never use SE without raw data or $n$ — it shrinks with $n$ and visually exaggerates group differences |
| **Median + IQR (Q1–Q3)** | Box = $[Q_{25}, Q_{75}]$, whiskers = $1.5 \times \text{IQR}$ | **Skewed, non-normal, ordinal, or outlier-prone** continuous data (default safest choice for box+jitter plots) | Small sample $n < 5$ (show individual raw points + median/mean bar only; avoid box/violin!) |

**Small-$n$ Rule**: When any group has $n < 10$, ALWAYS plot individual raw data points. When $n < 5$, avoid violin/KDE plots and boxplots; plot raw points with horizontal median/mean bars and explicitly note the small-$n$ limitation in `anomalies` and caption.

---

## 2. Assumption-Gated Statistical Test Selection

Before placing any $p$-value or significance bracket on a figure, run assumption checks from Stage 1 (`data_profiler.py`):

1. **Normality**: Shapiro-Wilk test per group (for $3 \le n \le 5000$); also inspect skewness ($|\text{skew}| > 1$) and sample size ($n < 15$ favors non-parametric).
2. **Homoscedasticity**: Levene's test (median-centered, robust) across groups.

### Decision Tree

- **Two Independent Groups ($k = 2$)**:
  - Both normal ($p \ge 0.05$) AND equal variance (Levene $p \ge 0.05$) AND $n \ge 15$ → **Student's two-sample $t$-test** (report $t$, $df$, exact $p$, Cohen's $d$).
  - Both normal AND unequal variance (Levene $p < 0.05$) → **Welch's $t$-test** (default safe parametric choice; report $t$, $df$, exact $p$).
  - Non-normal OR small $n$ OR ordinal → **Mann-Whitney U test** (report $U$, exact/asymptotic $p$, rank-biserial effect size).
- **Three or More Independent Groups ($k \ge 3$)**:
  - All groups normal AND Levene $p \ge 0.05$ → **One-way ANOVA** ($F, p$) + **Tukey HSD** (or pairwise Welch $t$ with Holm-Bonferroni correction).
  - All groups normal AND Levene $p < 0.05$ → **Welch's one-way ANOVA** + pairwise **Welch's $t$-test with Holm-Bonferroni correction**.
  - Any group non-normal OR skewed/outliers → **Kruskal-Wallis H test** ($H, p$) + pairwise **Mann-Whitney U tests with Benjamini-Hochberg FDR** (or Holm-Bonferroni) adjustment!
- **Bivariate Association ($X, Y$)**:
  - Always compute **both Pearson $r$** (linear association) and **Spearman $\rho$** (monotonic, robust to outliers & nonlinear scaling).
  - If $|\text{skew}| > 1$ or outliers exist or nonlinearity is visible, highlight Spearman $\rho$ alongside Pearson $r$ and note the discrepancy honestly!
  - For linear regression fits, report $R^2$, slope, intercept, exact $p$-value, 95% confidence band, and sample size $n$.

---

## 3. Multiple-Testing & Significance Notation Rules

- Whenever performing $\ge 2$ pairwise comparisons on a figure, ALWAYS apply multiple-testing correction (`Benjamini-Hochberg FDR` or `Holm-Bonferroni`) and state the correction method in the caption.
- Standard star mapping (MUST be defined in caption):
  - `***`: $p_{\text{adj}} < 0.001$
  - `**`: $p_{\text{adj}} < 0.01$
  - `*`: $p_{\text{adj}} < 0.05$
  - `ns`: $p_{\text{adj}} \ge 0.05$
- Prefer reporting **exact $p$-values** (e.g., `p = 0.0032` or `p < 1e-4`) in both `stats_summary.json` and the caption — never omit exact values when stars are drawn.
- **Never** invent or hardcode $p$-values; every annotation must come directly from the executed statistical function on the verified dataset.
