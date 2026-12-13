# Standalone Publication Figure Caption Template

A scientific figure caption MUST be fully understandable **without reading the main body text**. Every caption should contain the following 6 mandatory elements in order:

1. **Title Sentence**: Concise declarative or descriptive summary of the figure's main comparison/relationship.
2. **Panel-by-Panel Encoding Description**: For every panel (`A`, `B`, `C`, ...), state what is mapped to the x-axis, y-axis, color, shape/linestyle, colorbar, and facets, **including exact units**.
3. **Sample Size ($n$) & Data Provenance**: Exact total $N$, per-group $n$, dataset name/version/variant (verbatim from source files), and whether duplicates/missing records were retained or filtered (with exact counts).
4. **Error Bars, Center Lines & Regions**: Explicit definition of every summary mark (e.g., "boxes span interquartile range [Q1–Q3], horizontal line indicates median, whiskers extend to 1.5×IQR, diamonds show mean ± 95% CI, overlaid points show all individual observations"). Never write bare "error bars".
5. **Statistical Methods & Thresholds**: Exact statistical tests used (including normality/variance justification), multiple-testing adjustment method (e.g., Holm-Bonferroni or Benjamini-Hochberg FDR), exact $p$-values or explicit star legend (`* p < 0.05`, `** p < 0.01`, `*** p < 0.001`, `ns: not significant`).
6. **Anomalies & Sensitivity Disclosure**: Any data exclusions, outliers retained, log/z-score transformations, or sensitivity results (e.g., "Results remain consistent after removing $k$ exact duplicate rows").

---

## English Template

> **Figure X. {Concise title describing variables and scientific context}.**
> **(A)** {Chart type} of {Y variable (unit)} across {X variable / groups (unit)} from {Source dataset / version / table} (total $N = \dots$; group sizes: {group_1 $n = \dots$}, {group_2 $n = \dots$}). {Visual encoding: colors (Okabe-Ito colorblind-safe palette) and distinct marker shapes/linestyles denote groups.} {Summary & error definition: e.g., Boxes indicate IQR (25th–75th percentile), horizontal bars show medians, whiskers extend to 1.5×IQR, and diamonds with vertical bars represent mean ± 95% CI.} {Statistical test: e.g., Omnibus differences were evaluated using Kruskal-Wallis test ($H = \dots, p = \dots$), followed by pairwise Mann-Whitney U tests with Benjamini-Hochberg FDR correction (`*** p < 0.001`, `** p < 0.01`, `* p < 0.05`, `ns`: $p \ge 0.05$).}
> **(B)** {Repeat for Panel B...}
> **Data hygiene & reproducibility note:** {State missing counts, exact duplicate counts and retention/sensitivity policy, scaling/transforms, and software/reproducibility note.}

## 中文模板

> **图 X. {简明图题：说明核心变量、比较关系与科学背景}。**
> **（A）** 基于 {数据来源/版本/表名}（总样本量 $N = \dots$；各组样本量：{组1 $n = \dots$}，{组2 $n = \dots$}），展示 {Y 变量（单位）} 随 {X 变量/分组（单位）} 的 {图表类型}。{编码说明：采用色盲友好配色（Okabe-Ito）并辅以不同点形/线型区分各组，兼顾灰度打印可读性。}{统计量与误差线定义：例如，箱体表示四分位距（IQR，P25–P75），箱内横线为中位数，须线延伸至 1.5×IQR，菱形及误差线表示均值 ± 95% 置信区间，散点为全部原始观测值。}{统计检验与显著性说明：例如，经 Shapiro-Wilk 正态性检验与 Levene 方差齐性检验后，采用 Kruskal-Wallis 检验（$H = \dots, p = \dots$）及两两 Mann-Whitney U 检验（Benjamini-Hochberg FDR 校正；`***` $p < 0.001$，`**` $p < 0.01$，`*` $p < 0.05$，`ns` 表示无统计学显著差异）。}
> **（B）** {按相同要素描述分图 B……}
> **数据口径与复现说明：** {明确交代缺失值数量、完全重复记录条数及保留/去重敏感性核验结果、坐标变换或标准化口径。}
