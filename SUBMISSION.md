# 作品说明：科研数据可视化 Skill（`scientific-data-visualization` v2.0）

## 一、好任务：解决什么真实问题，为什么值得做？

科研数据可视化远非“调用 `plt.plot()` 画一张图”，而是覆盖**原始数据取证 → 统计假设检验 → 视觉编码决策 → 排版与可访问性控制 → 发表级导出 → 源数据回算核验**的完整可复核证据链。现有通用 Agent 在面对真实科研数据时，高频暴露七类导致结论偏移或稿件退修的系统性失效：

1. **盲人画图导致排版灾难**：纯文本 Agent 看不到渲染结果，高频出现图例遮挡标题或数据点、统计标注框与图例重叠、长特征名倾斜挤压、面板标签越界裁切、无中文字体时静默输出 `□□□` 方框乱码；
2. **数据口径静默失真**：忽略完全重复行且不做去重敏感性分析、未核对 CSV 快照与 SQLite 数据库的一致性、忽略 `-999`/`"<0.1"` 等哨兵与删失值，或在时间序列中**静默跨过缺失日期直接连线**；
3. **图型与编码错配**：用柱状图 + SEM（“炸药图”）掩盖偏态与异常值、截断柱图零基线、把跨 $>100\times$ 量纲的特征强行画在同一原始纵轴、或对 $>8$ 类无序分类使用饼图/彩虹色；
4. **统计标注缺乏假设门控**：未做正态性（Shapiro-Wilk）与方差齐性（Levene）检查即套用参数检验、省略多重比较校正（FDR/Holm）、未定义误差线含义、或忽视分组散点中的辛普森悖论；
5. **色彩可访问性不足**：采用 `jet`/`rainbow` 或低对比度亮黄/浅蓝（在白底上不满足 WCAG 2.2 $\ge 3.0\text{:1}$ 图形对比度），缺乏红绿色盲（Machado CVD）与黑白灰度打印下的冗余编码及渲染验证；
6. **导出规格不满足期刊投稿**：默认 100 dpi、用 `bbox_inches="tight"` 破坏期刊物理栏宽（如 Nature 89/183 mm）、缺少矢量稿或 PDF 误嵌 Type 3 位图字体；
7. **过程不可复核与执行低效**：图上数字与源数据无程序化回算校验、手写 `result.json` 易漏填 `output_contract` 字段、多脚本来回折腾消耗过多轮次与上下文预算。

本作品（v2.0）针对上述七大真实痛点，构建了一套**为纯文本科研 Agent 装上“程序化视觉之眼”与“源数据真理门禁”**的 3 步高效发表级可视化 Skill。

---

## 二、好作品：方案怎么用，关键流程、输入输出与适用条件

### 1. 精简高效的 3 步架构（5–7 轮即可完成全链路高质量交付）
相较早期多脚本碎片化流程，v2.0 将工作流压缩为 **3 步确定性闭环**，并将完整 Python API 与声明式 `plot_job.json` 协议直接内联至 [`SKILL.md`](./SKILL.md)，大幅降低 Agent 摸索与重试开销：

- **Step 1 一键取证、敏感性分析与选型规划（`scripts/case_intake_and_profile.py`）**：
  - 单条命令完成 `/input/case.json`、`task.md`、数据字典及全部 CSV/TSV/JSON/Excel/SQLite（严格只读 `?mode=ro` + SQL 日志）的全面审计；
  - 自动执行 **CSV 与 SQLite 跨源一致性比对**、**原始 vs. 去重敏感性分析**（精确量化均值/中位数/SD/Pearson $r$ 偏移幅度）、缺失/哨兵/混合类型/IQR 与 MAD 异常值检测、量纲倍数比计算、Shapiro-Wilk & Levene 检验；
  - 输出排序图型推荐 + **显式反模式拒绝清单** + 假设门控统计方案，自动初始化诚实 `in_progress` 检查点，仅向 stdout 输出精简摘要避免上下文爆炸。
- **Step 2 双模发表级绘图引擎与保存前画布自检（`scripts/sciviz_kit.py` + `assets/*.mplstyle` + `assets/palettes.py`）**：
  - **双模式兼容**：既支持 Agent 直接用 `with style_context("nature_double")` 编写任意定制科研图脚本，也支持声明式 `--job plot_job.json --emit-repro-script /app/output/reproduce_figures.py` 自动生成独立可复跑脚本；
  - **内置 9 大防重叠科研图型**：分布比较（$n<5$ 自动隐藏箱线仅展示原始点与中位数）、分组/色标回归（自动选最稀疏象限放统计框 + 辛普森悖论告警）、方阵相关热图（下三角精确系数 + 上三角显著性星号）、**断点感知时间序列（绝不静默跨越缺失时间点连线）**、零基线极简柱图、水平森林 z-score 多变量剖面、防重叠排斥式 PCA 双标图、零基线直方图+Silverman KDE、独立单位分面小图；
  - **核心创新——保存前实时画布审计器（`audit_live_figure`）**：在 `fig.canvas.draw()` 后逐一检查所有可见文本与图例的像素边界框，自动捕获**文字重叠、画布边缘裁切、低于期刊最小字号/线宽、以及通过 `FT2Font.get_charmap()` 实测缺失字形（彻底杜绝中文 `□□□` 方框）**；
  - **WCAG 2.2 + 色盲 + 灰度三重色彩保障**：采用经白底对比度数学优化的 `okabe_tol_wcag` 配色（全部 8 色满足 WCAG $\ge 3.0\text{:1}$，前三主色满足绿色盲 $\Delta E=41.2$、红色盲 $27.4$、蓝黄色盲 $27.4$、灰度 $\Delta L^*=11.2$）并强制叠加点形/线型/纹理冗余编码；导出精确物理栏宽 PNG（$\ge 300$ dpi）+ TrueType PDF（Type 42）+ 可编辑 SVG + **2×2 渲染级色盲/灰度视觉验证图（`*_cvd_proof.png`）** + 独立中英图注。
- **Step 3 全能质检门禁与零笔误契约打包（`scripts/audit_deliverables.py` + `scripts/build_result_contract.py`）**：
  - 既可核验 `.spec.json`（覆盖 **8 大图型**从原始 CSV/SQLite 逐项回算统计量，要求 `max_abs_diff <= 1e-4`），也可通过 `--image` 独立核验任意外部脚本产出的 PNG/PDF/SVG；
  - 内置纯 Python **PDF `/TrueType` vs `/Type3` 字体与 MediaBox 物理毫米尺寸检测**及 **SVG `<text>` 可编辑性检测**（零冷门依赖）；
  - `build_result_contract.py` 程序化聚合全链路证据，自动生成 100% 覆盖 `output_contract` 字段且零凭证泄露的 `/app/output/result.json` 与 `/app/output/tables/summary_statistics.csv`。

### 2. 生态复用资源（28 个纯 UTF-8 文本文件，零二进制）
- **即插即用期刊样式表**：`assets/nature_single.mplstyle`、`nature_double.mplstyle`、`science_double.mplstyle`、`ieee_double.mplstyle` 与 `assets/palettes.py`；
- **开源可复用评测基线**：`benchmark/rubric_20checks.json`（20 项 100 分科研可视化质检量表）与 `benchmark/run_ablation_benchmark.py`（6 场景合成对照评测套件 + 负面缺陷注入回归测试）；
- **输入输出与适用边界**：输入为 `/input/case.json`、`task.md` 及任意表格/SQLite 数据；输出写入 `/app/output/`。仅依赖标准 `scientific-python`（`numpy`/`pandas`/`matplotlib`/`sqlite3`，`scipy`/`Pillow` 优雅降级）。不适用于实验设计、新统计理论推导、交互式网页大屏、3D 体渲染或显微照片后期修图。

---

## 三、好效果：可复现本地受控对照评测与价值边界

> **诚实声明**：正式 3 个固定案例上「基础 Agent（白板）vs. 加载本 Skill」的对比评测由平台 DeepSeek Harness 统一运行与评分，本文档**不编造任何平台分数**。以下为本地完全隔离的 6 场景合成受控消融评测结果（运行 `python3 benchmark/run_ablation_benchmark.py` 即可 100% 独立复现，详表见 [`benchmark/BENCHMARK_REPORT.md`](./benchmark/BENCHMARK_REPORT.md)）。

### 1. 本地 6 场景受控消融对照（同一套 20 项 100 分客观质检量表）

| 本地合成测试场景 | 朴素 Baseline 得分（默认 Matplotlib） | 本 Skill v2.0 得分 | 质量增益 | 关键可核验实测证据 |
|---|---:|---:|---:|---|
| **Case 1：多元回归 + 6 条重复行 + 极端异常值**（`N=186`） | 20 / 100 | **100 / 100** | **+80** | `183.0 mm @ 300 dpi`，PDF Type 42，`0` 碰撞，`7/7` 回算最大误差 `4.8e-7`，自动计算去重敏感性 |
| **Case 2：三组异方差形态学分布比较**（`N=135`） | 15 / 100 | **100 / 100** | **+85** | 拒绝截断炸药图，`183.0 mm @ 300 dpi`，`0` 碰撞，`7/7` 回算误差 `0.0`，生成 4 联 CVD 验证图 |
| **Case 3：SQLite 多量纲（`>2500×`）化学谱**（`N=150`） | 10 / 100 | **100 / 100** | **+90** | 只读 SQL 日志，水平 z-score + 防重叠 PCA，`0` 碰撞（Baseline 为 `3` 处碰撞），`20/20` 回算误差 `4.5e-7` |
| **Case 4：脏中文时间序列（缺失断点 + `"<0.1"` + `-999`）** | 10 / 100 | **100 / 100** | **+90** | `0` 缺字方框（Baseline 触发 `2` 处缺字乱码），缺失日期保留真实断点绝不静默连线，`5/5` 回算误差 `0.0` |
| **Case 5：高基数 14 分类排名 + 偏态分布**（`N=210`） | 15 / 100 | **100 / 100** | **+85** | 拒绝 14 瓣饼图，Top-8 + Other 极简零基线横柱图 + KDE，`0` 碰撞，`10/10` 回算误差 `0.0` |
| **Case 6：超小样本生物重复（`n=3`/组）** | 20 / 100 | **100 / 100** | **+80** | 自动省略无意义箱线仅绘原始点+中位数+CI，`89.0 mm` 精确单栏，`0` 碰撞，`6/6` 回算误差 `0.0` |
| **6 场景均值** | **15.0 / 100** | **100.0 / 100** | **+85.0** | **全场景 0 碰撞、0 裁切、0 乱码、100% TrueType PDF、最大数值偏差 $\le 4.8\times 10^{-7}$** |

### 2. 负面缺陷注入回归测试 & 最小示例实测
- **负面拦截率 100%（Case 7）**：人为注入截断零基线、缺失误差线定义、篡改 Pearson $r=0.9999$、清空图注、缺字方框、错误 `case_id` + 泄露 `sk-...` 密钥及 `/Subtype /Type3` 位图 PDF 后，`audit_deliverables.py` 全部精准拦截（`5` 项图件 `FAIL` + `7` 项契约 `FAIL` + Type 3 PDF `FAIL`）。
- **最小示例实测（`examples/minimal_example_input.csv`）**：输出精确 `89.0 mm × 74.0 mm @ 300.0 dpi` PNG + TrueType PDF + 20 节点可编辑 SVG，`6/6` 统计量回算 `max_abs_diff = 0.0`，生成的 `reproduce_figures.py` 独立复跑返回码 `0`。

### 3. 相对通用工具与开源 Skill 的价值边界
相较原生 Matplotlib/Seaborn（缺乏取证审计、统计门控与导出校验）以及专注样式/元数据的开源 Skill（如 `cnsplots` 与 K-Dense `scientific-visualization`），本作品的核心差异化增量在于打通了**「数据取证与去重敏感性 → 保存前实时画布碰撞与缺字自检 → 8 大图型源数据回算真理验证 → 零笔误 `result.json` 契约打包」**的全自动闭环，使纯文本科研 Agent 在有限预算内稳定产出可直接投稿与复核的高质量图件。
