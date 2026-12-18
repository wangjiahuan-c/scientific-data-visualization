# 作品说明：科研数据可视化 Skill（`scientific-data-visualization`）

## 一、好任务：解决什么真实问题，为什么值得做？

在科研数据分析与论文投稿中，**「画出一张看起来漂亮的图」和「交付一张能经受同行评审复核的科研图件」之间存在巨大鸿沟**。当前通用 Agent 在面对真实科研数据时，高频出现六类系统性失效：

1. **数据口径黑箱化**：直接读表画图，忽略完全重复记录、缺失值、哨兵编码（如 `-999`）、混合类型字符串或 SQLite 关系表中的来源/变体说明，甚至静默删行导致统计结论悄悄偏移；
2. **图型与数据结构错配**：用柱状图 + SEM（“炸药图”）掩盖偏态/异常值分布、用共享原始纵轴强行对比跨数量级（>100×）的多特征变量、用截断纵轴夸大柱状图差异、或用并列柱状图割裂时间/有序序列；
3. **统计标注缺乏假设检验门控**：未做正态性（Shapiro-Wilk）和方差齐性（Levene）检查即套用参数检验，省略多重比较校正（FDR / Holm），或不写清误差线究竟是 SD、SE、95% CI 还是 IQR，甚至在分组散点中忽视辛普森悖论；
4. **视觉可访问性与可读性缺失**：使用 `jet`/`rainbow` 等非单调亮度色图或红绿冲突配色，在色觉障碍（红绿色盲占男性约 8%）或黑白打印场景下完全失真；未按期刊实际栏宽排版，缩放到单栏后文字糊成不可读像素；
5. **发表级导出不可用**：仅导出低分辨率位图、缺少矢量稿（SVG/PDF）、未嵌入 TrueType 字体（Type 42）、或遇到中文列名时静默输出 `□□□` 方框乱码；
6. **结果与过程不可核验**：图表上的数值、样本量 $n$、图注数字与原始数据表之间缺乏程序化一致性核验，交付脚本无法在他人机器上独立复跑。

本作品围绕上述六大痛点，打造了一套覆盖**「数据取证审计 → 图型与编码决策 → 发表级出图与图注合成 → 源数据一致性与色盲/灰度自动化质检」**全链路的通用科研可视化 Skill，确保每一张交付图件**逻辑正确、视觉可辨、数据一致、可独立复跑**。

---

## 二、好作品：方案怎么用，关键流程、输入输出与适用条件

### 1. 整体架构（24 个纯 UTF-8 文本文件，零外部冷门依赖）
- **入口规范**：[`SKILL.md`](./SKILL.md)（符合规范的 YAML frontmatter，针对 64 步 / 900 秒运行预算设计的紧凑 5 阶段指令流，支持 `/skills/weekly-skill` 自动路径发现，并明确提供自定义 Matplotlib 逃生通道与至多 1 轮定点修复停止条件）；
- **5 个可执行核心脚本**（位于 `scripts/`，兼具独立 CLI 与可导入 Python 工具库双重形态）：
  - **Stage 0 `inspect_case.py`**：读取 `/input/case.json`、`task.md`、`environment/resources.yaml`，自动识别所有 CSV/TSV/JSON/JSONL/SQLite（以及可选 Excel/Parquet，需对应解析引擎）数据源、精确提取 `case_id` 与 `output_contract` 字段清单、探测 Python 科学栈与系统 CJK/拉丁字体，并初始化诚实的 `in_progress` 检查点；
  - **Stage 1 `data_profiler.py`**：只读模式（SQLite `?mode=ro`）深度取证——计算文件 SHA-256 指纹与原始行快照、发现全部表结构/外键并记录可复现 SQL 日志、精确统计完全重复行索引、缺失值、哨兵值与混合类型字段、Tukey IQR & 稳健 MAD 异常值、跨变量量纲倍数比（>10×/100×）、Shapiro-Wilk 正态性与 Levene 方差齐性检验、以及 Pearson/Spearman 相关性；**绝不静默丢弃或篡改任何异常**；
  - **Stage 2 `chart_advisor.py`**：基于实际数据画像与分析意图输出结构化 `viz_plan.json`——给出排序后的推荐图型与视觉编码映射、**明确列出不推荐的反模式图型及原因**、按正态/方差齐性门控的统计检验方案、尺度变换建议（对数/z-score 标准化/分面）及期刊栏宽规格；
  - **Stage 3 `pub_plot_kit.py`**：内置 6 大高频科研图型（`distribution_compare` 支持 `ci95/se/sd`、线性轴完整显示误差区间、全组检验 `df` 与效应量 `η²`/`ε²` 及对数轴；`scatter_regression` 支持在 `xscale="log"` 且 `yscale="linear"` 时自动对 `log10(x)` 执行 OLS 拟合、显式确定性抽样 `sample_n`、分组拟合叠加灰色虚线总体 OLS 参考线与 `[sign reversal]` 辛普森悖论标记；`correlation_heatmap` 支持等比方格、白线分隔与按渲染格宽自适应字号/小数位；`timeseries_trend`；`bar_summary` 强制零基线与纹理；`multivariate_profile` z-score 剖面与纯 NumPy PCA 均衡前 6 载荷箭头防重叠），`short_labels` 同时兼容字典与等长列表，支持 SQLite `PRAGMA query_only = ON`、CSV 编码回退与显式过滤 `source.filter_query` / `panel_filter`；排版后执行 `_post_layout_polish` 自动缩放越界统计框、适配窄幅顶部图例、并将 `A/B/C` 面板标签与实际标题基线对齐；在关闭画布前直接提取真实 Matplotlib 绘图对象几何信息与字形覆盖，同步导出 **PNG（≥300 dpi，内置 `tEXt` 块记录 `figure_content_sha256` 与 `plot_data_sha256`）+ SVG + PDF + `.plot_data.csv` 确切出图数据 + `.reproduce.py` 复跑脚本（依赖本 Skill 的 scripts 目录）（安全 `json.loads` 序列化，支持 `--skill-scripts`）+ `.spec.json` + 中英独立图注**；
  - **Stage 4 `verify_and_audit.py`**：**真实绘图对象级质检与分级门禁**——(1) 直接读取 Matplotlib `Figure`/`Axes` 实际绘出的 `PathCollection`、`BarContainer`、`ErrorbarContainer`、`Line2D`（含 `log10(x)` 变换后的 OLS 曲线核验）、`PolyCollection`、`AxesImage`、`Legend`、居中/左/右对齐标题及图面 `n=`/`N=`（含千分位如 `N=1,030`）文本，与源数据（支持 `--table` / `--sql` 及 `PRAGMA query_only = ON`）或过滤子集的独立分组重算逐项对齐；(2) **拒绝在 `checked_numeric_metrics == 0` 时返回 `PASS`**，输出逐项 `evidence_checklist` 与结构化 `repair_actions`；(3) **按错误来源分级**。缺失、空白或损坏的必交图件、缺失或空的绘图 CSV、无效规格和结果契约错误会写入 `hard_failures` 并退出 2。数值、布局、哈希差异和无法重读数据等问题写入 `soft_failures`，启用 `--strict` 时也退出 2。只有警告时保持退出 0。分组与合并回归按轴变换和组键独立重算。
- **领域规范库、配置模板与最小示例**：`references/`（6 份精炼规则文档，新增 [`plot_job_schema.md`](./references/plot_job_schema.md) 精确字段速查表，与 `load_source_dataframe`/`run_plot_job` 全部输入键 1 对 1 对齐）、`templates/`（期刊规格 JSON、色盲安全配色 JSON、契约模板、双语图注模板）、`examples/`（明确标注为合成示例的 30 行数据、完整 CLI 调用命令与示意输出）。

### 2. 输入、输出与适用条件
- **输入**：`/input/case.json`、`task.md` 以及 CSV / TSV / JSON / JSONL / SQLite 科研数据与数据字典（Excel/Parquet 为可选格式，需运行环境已安装 `openpyxl`/`pyarrow` 等对应引擎）。
- **运行时输出**（写入 `/app/output/`）：符合 `output_contract` 的 `result.json`（含诚实 `status`、`sources`、`anomalies`、`uncertainty`、`change_records`）、双格式发表级图件（PNG ≥ 300 dpi + SVG + PDF）、`.spec.json` 溯源清单、独立图注、统计汇总表、清洗规则与 SQL 日志、以及可独立复跑的确定性绘图脚本。
- **适用边界与依赖**：核心仅依赖标准 `scientific-python`（`numpy`、`pandas`、`matplotlib`，内置 `sqlite3`；PNG 完整性与像素核验需要 `Pillow`，完整统计检验需要 `scipy`；Excel/Parquet 读取为可选）。不适用于实验设计、新统计理论推导、论文全文撰写或显微/电泳等原生位图影像后期处理。

---

## 三、好效果：本地可复核验证与对照说明

> **诚实声明**：正式 3 个固定案例上「基础 Agent vs. 加载本 Skill」的对比评测与分数由平台 DeepSeek Harness 统一运行并生成，本文档**不编造任何平台基准分数**。以下仅汇报在本地独立合成测试集（`scripts/self_test.py` 及 4 组包外独立合成夹具，均与正式测试案例隔离）上实际运行并可复跑的验证结果；包内 `examples/` 另提供 30 行合成最小示例供调用参考。

### 1. 端到端合成测试套件结果（`python3 scripts/self_test.py`，6/6 全部通过）

| 测试场景（纯本地合成数据） | 核心考察能力 | 实际运行观测结果 |
|---|---|---|
| **Case A：多元回归 + 重复行 + 极端异常值**（186 行含 6 行完全重复与极端离群点） | 重复行取证、Cividis 连续色标、Spearman 热力图、源数据数值一致性 | 精准检出 `6` 行完全重复与异常值；生成 Nature 双栏 300 dpi PNG + SVG + PDF + `.plot_data.csv` + `.reproduce.py`；审计 `PASS`，0 项失败 |
| **Case B：三组形态学分布比较（方差不齐）**（135 行，3 组异方差） | 假设检验自动门控、组内回归防辛普森悖论、色盲可辨性 | 自动由 Levene 检验识别异方差并切换稳健检验；Okabe-Ito 配色在绿色盲下最小 $\Delta E = 55.69$ 且具备点形冗余；审计 `PASS` |
| **Case C：关系型 SQLite 数据库 + 跨量纲特征**（真实 SQLite 双表，最大/最小特征量程比 `2973.4×`） | 只读 SQL 执行与日志、自动识别量纲悬殊、z-score 剖面 + 纯 NumPy PCA 双标图 | 自动检出 `2973.4×` 量纲差异并触发 `multivariate` 标准化方案；完整记录 SQL 日志；审计 `PASS` |
| **Case D：脏中文表时间序列 + 零基线柱图**（中文列名 + 缺失值 + `"<0.1"` 混合字符 + `-999` 哨兵值） | 脏数据异常不静默掩盖、CJK 字体自动适配、日期刻度与零基线校验 | 自动识别全部 6 类异常码；自动启用 CJK 字体无乱码渲染并验证真实折线/误差带；审计 `PASS` |
| **Case E：负面缺陷回归测试（故意注入缺陷）** | 验证自动化审计器能真正拦截错误图件与不合规契约 | 注入截断柱图基线、缺失误差线定义、篡改 Pearson $r$、清空图注及错误 `case_id` 后，`verify_and_audit.py` 检出注入缺陷（捕获 5 项图件 `FAIL` + 6 项契约 `FAIL`） |
| **Case F：真实绘图对象级核验与零核验诚实门禁** | 3 行表误写 `total_n=99` 且缺统计量、真实 Matplotlib 图例交换、SD 冒充 SE | 用例检出 `SAMPLE_SIZE_MISMATCH`、`ZERO_VERIFIED_METRICS`、`LEGEND_SWAP_DETECTED`、`ERROR_BAR_MISLABELED (SD vs SE)`；旧版仅查 `plotted_statistics` 均漏放 |

### 2. 扩充多面板合成夹具实测（均在包外独立目录运行，不冒充正式案例）
为覆盖大规模、关系型 SQLite、辛普森悖论及中文脏表场景，额外构建了 4 组纯合成测试夹具（与正式测试数据完全隔离）并执行全流程绘图、`--strict` 审计、独立目录 `.reproduce.py` 复跑与人工目检：
- **Concrete 规模合成夹具**（1,030 行，含 25 条完全重复，SQLite 单表）：3 面板（双 Cividis 散点含 `log10(x)` 回归 + 7×7 Spearman 热力图，热力图 `short_labels` 以列表传入），`verify_and_audit.py --strict`（含显式 `--source ...sqlite --table concrete_mixes`）返回 `PASS`（0 失败、0 警告）；`N=1,030` 千分位与 `r(log10 x)` 均无缺字/误报；`.reproduce.py` 在干净目录独立复跑 `PASS`；
- **Iris 规模合成夹具**（150 行，147 条唯一记录，另有 3 条完全重复，含辛普森悖论，CSV）：3 面板（Kruskal-Wallis + `ε²`、ANOVA + `η²`、分层散点叠加灰色虚线总体 OLS 参考线），`--strict` 返回 `PASS`；
- **Wine 规模合成夹具**（178 行，13 个跨 >1000× 量纲特征，SQLite 双表 `INNER JOIN`）：2 面板（z-score 剖面 + PCA 双标图均衡前 6 载荷箭头，两面板 `short_labels` 均以列表传入），`--strict`（含显式 `--sql` 只读连接查询）返回 `PASS`（0 失败、0 警告）；
- **中文时间序列 + 零基线柱图合成夹具**（144 行，中文列名 `日期`/`分组`/`产率_mg_L`，CSV）：2 面板（`timeseries_trend` + `bar_summary`），`--strict` 返回 `PASS`，CJK 字体渲染无方框；
- **退出码与异常 JSON 边界测试**：仅含软门禁失败（图注过短）时默认退出码 `0`、`--strict` 退出码 `2`；`result.json` 含 `NaN` 时默认退出码 `2`。

### 3. 相比基础 Agent 的关键设计增益点
- **规范与正确性增益**：以程序化规则和自动化门禁替代临场手写，系统消除「无单位、无误差线定义、无样本量、截断基线、未标准化强行共轴、对数轴误做线性 OLS、忽略重复行与异常值、忽略辛普森悖论、色盲/灰度不可辨、中文或特殊下标缺字方框」等常见缺陷；
- **预算稳定性与防死循环设计**：将绘图流程收敛为 5 阶段确定性脚本链路，配合 `references/plot_job_schema.md` 精确字段速查、Stage 0 早存检查点、硬/软门禁分级与“至多 1 轮定点修复”停止条件，降低在 64 步 / 900 秒预算下因猜错参数或反复微调样式导致超时的风险（具体平台轮次与耗时由 DeepSeek Harness 实测记录，本文不预设数字）；
- **可核验与生态复用增益**：所有图件附带 `.spec.json` 机器溯源清单、SHA-256 指纹、可独立复跑脚本与 `verify_and_audit.py` 质检报告，任何研究者或其他 Agent 均可直接复用脚本、配色模板与期刊预设；
- **已知边界**：不同面板的 `bar_summary` 若按柱高独立排序，默认色序各自按柱位分配而非跨面板按组名锁定（如需跨面板同组同色，请使用自定义 Matplotlib 绘图脚本并按组名固定颜色映射）；Excel/Parquet 读取依赖可选外部引擎。
