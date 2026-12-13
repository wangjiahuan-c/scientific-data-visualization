# Standalone Scientific Figure Caption Template

A publication-grade caption must allow a reviewer to verify **what is plotted, sample sizes, units, error-bar meaning, statistical tests, visual encoding, and data hygiene** without reading the main text.

## English Structure

> **Figure N. [Concise informative title describing the scientific finding or relationship].**
> **Source:** [Exact file/SQLite table name, explicit variant/provenance string if present, raw N = ...].
> **(A)** [Chart type] displaying [Y variable (unit)] versus [X variable (unit)] across [groups with exact per-group n]. [Explicit error-bar/ribbon/box definition, e.g., boxes denote IQR with median line and 1.5×IQR whiskers; diamonds and error bars denote mean ± 95% CI; overlaid points are all raw observations]. [Statistical test name, test statistic, exact p-value, multiple-testing correction, and star definitions: *** p < 0.001, ** p < 0.01, * p < 0.05, ns p >= 0.05].
> **(B)** [Repeat structure for each panel, explicitly noting colorbar variable/unit/range or standardization formula if applicable].
> **Accessibility & Data Hygiene:** Plotted using WCAG-verified colorblind-safe palettes paired with redundant visual cues (distinct marker shapes/linestyles/direct labels) for grayscale legibility. [Explicit disclosure of missing values, exact duplicates + raw-vs-deduplicated sensitivity impact, outliers, or CJK font fallback].

## 中文结构

> **图 N：[简明概括科研发现或变量关系的标题]。**
> **数据来源：**[确切文件名/SQLite 表名、原始变体/版本说明、原始样本量 N = ...]。
> **（A）**[图型]展示[纵轴变量（单位）]随[横轴变量（单位）]的分布/变化（各组样本量 n = ...）。[明确定义误差线/阴影带/箱线含义，例如箱体为四分位距 IQR 与中位数线，须线为 1.5×IQR，菱形与误差线为均值 ± 95% 置信区间，散点为全部原始观测]。[统计检验方法、统计量、精确 p 值、多重比较校正方法及星号定义：*** p < 0.001，** p < 0.01，* p < 0.05，ns 表示无显著差异]。
> **（B）**[逐面板说明；若涉及标准化或色标，须写明变换公式、单位及色标范围]。
> **可访问性与数据口径：**采用经 WCAG 对比度与色觉障碍（红绿色盲/灰度）核验的配色方案并叠加形状/线型冗余编码。[明确披露缺失值、完全重复行及其去重敏感性影响、异常值或字体回退说明]。
