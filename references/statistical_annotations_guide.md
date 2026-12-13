# Statistical Annotations, Uncertainty & Assumption-Gating Guide

Every statistical annotation and error bar on a figure must come directly from executed computation on the verified source data — never hardcoded or guessed.

---

## 1. Error Bar & Uncertainty Definitions (Never Leave Ambiguous!)

State the exact interval definition on the figure (subtitle/legend) AND in the standalone caption:

| Interval | Formula | Appropriate Use | Pitfall to Avoid |
|---|---|---|---|
| **SD (Standard Deviation)** | $s = \sqrt{\frac{1}{n-1}\sum(x_i-\bar{x})^2}$ | Sample dispersion for roughly symmetric distributions | Misleading on heavily skewed data (may extend below physically impossible zero) |
| **95% CI of Mean** | $\bar{x} \pm t_{0.975,\,n-1}\frac{s}{\sqrt{n}}$ | Inferential uncertainty of a mean or OLS trend | Never present CI as raw spread without showing individual points or SD/IQR |
| **SE / SEM** | $s/\sqrt{n}$ | Only when explicitly required by field convention | Shrinks with $n$; visually exaggerates precision and hides dispersion |
| **Median + IQR** | Box $[Q_{25}, Q_{75}]$, whiskers $1.5\times\text{IQR}$ | Default robust display for skewed, non-normal, or outlier-prone data ($n \ge 5$) | Omit box/violin when any group has $n < 5$; show raw points + median bar instead |

---

## 2. Assumption-Gated Test Selection Tree

Gate parametric vs. non-parametric inference on Stage 1 Shapiro-Wilk normality ($3 \le n \le 5000$) and median-centered Levene homoscedasticity checks:

1. **Two Independent Groups ($k = 2$)**:
   - All normal ($p \ge 0.05$) & Levene $p \ge 0.05$ & $\min n \ge 15$ $\rightarrow$ **Student's $t$-test** (+ Cohen's $d$).
   - All normal & Levene $p < 0.05$ $\rightarrow$ **Welch's $t$-test** (+ Cohen's $d$).
   - Non-normal, skewed, heavy outliers, or $\min n < 15$ $\rightarrow$ **Mann-Whitney U test**.
2. **Three or More Groups ($k \ge 3$)**:
   - All normal & Levene $p \ge 0.05$ & $\min n \ge 15$ $\rightarrow$ **One-way ANOVA** ($\eta^2$) + pairwise Welch $t$ with **Holm-Bonferroni** adjustment.
   - All normal & Levene $p < 0.05$ $\rightarrow$ **Welch's ANOVA** + pairwise Welch $t$ with **Holm-Bonferroni** adjustment.
   - Otherwise $\rightarrow$ **Kruskal-Wallis H test** ($\varepsilon^2$) + pairwise Mann-Whitney U with **Benjamini-Hochberg FDR** adjustment.
3. **Bivariate Association ($X, Y$)**:
   - Always report **both Pearson $r$** (linear) and **Spearman $\rho$** (monotonic, outlier-robust) with exact $p$-values, OLS $R^2$, slope, and $N$.
   - When grouping variable $G$ is present, compute within-group correlations and check for **Simpson's paradox** (pooled sign opposite to within-group signs).

---

## 3. Multiplicity & Exact $p$-Value Rules

- Any panel displaying $\ge 2$ pairwise comparisons MUST apply multiplicity adjustment (`Benjamini-Hochberg FDR` or `Holm-Bonferroni`) and state the method in the caption.
- Define star thresholds explicitly: `***` $p_{\text{adj}} < 0.001$, `**` $p_{\text{adj}} < 0.01$, `*` $p_{\text{adj}} < 0.05$, `ns` $p_{\text{adj}} \ge 0.05$.
- Always report exact $p$-values alongside significance stars in the figure bracket, `result.json`, and caption.
- When exact duplicates exist in the raw table, retain raw rows as primary unless deduplication is mandated, and disclose the **raw vs. deduplicated sensitivity shift** (`case_intake_and_profile.py` computes this automatically).
