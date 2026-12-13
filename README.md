# Scientific Data Visualization Skill (`scientific-data-visualization`, v2.0)

An end-to-end, reproducible, publication-grade scientific data analysis and visualization Skill engineered for autonomous research agents (Harbor / DeepSeek Harness) and human researchers.

---

## 1. Architecture & 3-Step Fast Workflow

This Skill replaces fragile ad-hoc plotting with a compact **3-step, 5–7 turn deterministic pipeline**:

1. **Step 1 — Forensic Intake, Profiling, Sensitivity & Advising (`scripts/case_intake_and_profile.py`)**:
   - Inspects `/input/case.json`, `task.md`, data dictionaries, `environment/resources.yaml`, and **all** CSV/TSV/JSON/JSONL/Excel/Parquet/SQLite inputs (strictly read-only `?mode=ro` with logged SQL).
   - Verifies CSV-vs-SQLite cross-source parity when both exist.
   - Detects exact duplicates (with 0-based indices) and automatically computes **raw vs. deduplicated sensitivity shifts** (mean, median, SD, Pearson $r$).
   - Audits missingness, numeric/string sentinels (`-999`, `"<0.1"`, `"NA"`), mixed types, Tukey IQR & MAD outliers, multi-order scale disparity ($>10\times$), Shapiro-Wilk normality, and Levene homoscedasticity.
   - Emits ranked chart recommendations with explicit anti-pattern rejections, saves full JSON to `/app/work/intake_and_profile.json`, initializes an honest `in_progress` checkpoint, and prints a concise summary to stdout.
2. **Step 2 — Publication Plotting, Pre-Save Canvas Audit & Replay Script (`scripts/sciviz_kit.py`)**:
   - **Dual-Mode**: Import scoped `style_context()` + 9 archetypes directly inside a custom `/app/output/reproduce_figures.py` **OR** run declaratively via `--job plot_job.json --emit-repro-script /app/output/reproduce_figures.py`.
   - **Pre-Save Live Canvas Inspector ("Eyes for Text-Only Agents")**: Calls `fig.canvas.draw()` before export to detect text-to-text bounding-box collisions, canvas-edge clipping, sub-minimum font sizes/line widths, and missing TrueType glyphs (tofu `□□□` prevention via `FT2Font.get_charmap()`).
   - **Perceptual & Scientific Rigor**: WCAG 2.2 on-white verified `okabe_tol_wcag` palette (`>= 3.0:1` contrast, high Machado CVD $\Delta E$, grayscale $\Delta L^* \ge 11$ for primary 3 groups) paired with redundant markers/linestyles/hatches; gap-aware time series (never silently bridges missing dates); collision-free PCA loading labels; horizontal z-score forest profiles; square lower-$r$/upper-stars correlation heatmaps; exact physical journal mm dimensions (`layout="constrained"`, `bbox_inches=None`).
   - **Multi-Format Deliverables**: PNG ($\ge 300$ dpi) + TrueType PDF (`pdf.fonttype=42`) + editable SVG (`svg.fonttype="none"`) + 4-panel rendered CVD/Grayscale proof sheet (`*_cvd_proof.png`) + `.spec.json` + standalone EN/ZH `.caption.md`.
3. **Step 3 — Universal Audit & Zero-Typo Contract Packaging (`scripts/audit_deliverables.py`, `scripts/build_result_contract.py`)**:
   - Works on both `.spec.json` figures (recomputing plotted stats from raw CSV/SQLite across 8 archetypes within `1e-4`) AND arbitrary standalone PNG/PDF/SVG files (`--image`).
   - Pure-Python PDF `/TrueType` vs `/Type3` & MediaBox mm inspector + SVG `<text>` & viewBox inspector + PNG DPI/pixel/border-clipping inspector + WCAG/Machado CVD audit.
   - Deterministically builds `/app/output/result.json` (100% `output_contract` coverage, SHA-256 provenance, zero credentials) + `/app/output/tables/summary_statistics.csv`.

---

## 2. Directory Layout (28 Pure UTF-8 Text Files)

```text
.
├── SKILL.md                                 # Agent entrypoint (valid YAML frontmatter + full API/JSON schema)
├── SUBMISSION.md                            # Submission summary (好任务 / 好作品 / 好效果)
├── README.md                                # Full documentation (this file)
├── GITHUB_URL.txt                           # Public GitHub repository link
├── assets/
│   ├── nature_single.mplstyle               # Drop-in Nature 1-col (89 mm) stylesheet
│   ├── nature_double.mplstyle               # Drop-in Nature 2-col (183 mm) stylesheet
│   ├── science_double.mplstyle              # Drop-in Science 2-col (184 mm) stylesheet
│   ├── ieee_double.mplstyle                 # Drop-in IEEE 2-col (181.9 mm) stylesheet
│   └── palettes.py                          # Importable WCAG-verified Okabe-Tol palettes & redundant cues
├── scripts/
│   ├── __init__.py
│   ├── case_intake_and_profile.py           # Step 1: All-in-one intake, profiler, sensitivity & advisor
│   ├── sciviz_kit.py                        # Step 2: Scoped style engine, 9 archetypes, live canvas auditor & exporter
│   ├── audit_deliverables.py                # Step 3: Universal PNG/PDF/SVG, WCAG/CVD, source-truth & contract auditor
│   └── build_result_contract.py             # Step 3b: Deterministic result.json & summary CSV packager
├── references/
│   ├── chart_selection_matrix.md
│   ├── statistical_annotations_guide.md
│   ├── accessibility_and_export.md
│   └── harbor_runtime_contract.md
├── templates/
│   ├── journal_presets.json                 # Dated physical width/font specs for 11 journal/report presets
│   ├── palettes.json
│   ├── result_contract_template.json
│   └── caption_template.md
├── examples/
│   ├── minimal_example_input.csv            # 30-row synthetic toy CSV (1 missing + 1 exact duplicate)
│   ├── run_minimal_example.md               # Complete 3-step CLI walkthrough
│   └── example_output_summary.json          # Explicitly labeled illustrative example output
└── benchmark/
    ├── rubric_20checks.json                 # Reusable 20-check (100-pt) scientific visualization rubric
    ├── run_ablation_benchmark.py            # Reproducible 6-case Baseline vs Skill v2.0 ablation + negative tests
    └── BENCHMARK_REPORT.md                  # Honest local synthetic ablation report & tool value-boundary matrix
```

---

## 3. Dependencies & Installation

- **Python**: `>= 3.9` (verified on Python `3.12` + Matplotlib `3.11`).
- **Required (`scientific-python` preinstalled)**: `numpy`, `pandas`, `matplotlib`, built-in `sqlite3`.
- **Optional (graceful degradation if absent)**:
  - `scipy` — exact Shapiro-Wilk, Levene, $t$/ANOVA/Kruskal-Wallis/Mann-Whitney $p$-values (clean NumPy fallback if absent).
  - `Pillow` — PNG pixel ink/clipping audit and 4-panel CVD visual proof sheet (pure-stdlib PNG header fallback if absent).
  - `openpyxl` — only required for `.xlsx` files.

```bash
pip install numpy pandas matplotlib scipy pillow
```

### Drop-in Reusable Stylesheets (for any external Python script)

```python
import matplotlib.pyplot as plt
plt.style.use("assets/nature_double.mplstyle")
```

---

## 4. Local Verification & Reproducible Ablation Benchmark

Run the 6-case synthetic Baseline vs. Skill v2.0 controlled ablation + negative defect regression suite:

```bash
python3 benchmark/run_ablation_benchmark.py --keep-dir /tmp/sciviz_v2_bench
```

See [`examples/run_minimal_example.md`](./examples/run_minimal_example.md) for a 3-command minimal example and [`benchmark/BENCHMARK_REPORT.md`](./benchmark/BENCHMARK_REPORT.md) for full verified results and value-boundary analysis.

---

## 5. Applicable Scope, Limitations & Troubleshooting

- **Applicable Scope**: Scientific CSV/TSV/JSON/JSONL/Excel/Parquet tables and read-only SQLite databases; distribution comparisons, bivariate/multivariate regressions, correlation matrices, gap-aware time series, high-cardinality rankings, small-$n$ replicates, and multi-scale high-dimensional profiles.
- **Explicit Out-of-Scope**: Experimental design, novel estimator theory, full manuscript writing, interactive web dashboards (use Plotly/Altair), 3D volumetric rendering, or microscopy/gel photographic retouching.
- **Known Environment Limits**:
  - In minimal Linux containers without CJK TrueType fonts, Chinese canvas text would render as `□□□` tofu boxes; `case_intake_and_profile.py` and `audit_live_figure()` detect this automatically, log `CJK_FONT_MISSING`, and guide clean English plot labels paired with bilingual captions and verbatim column dictionaries.
  - Automated checks verify objective metrics (DPI, physical mm width, Type 42 PDF, WCAG/CVD math, source-to-figure numeric equality, canvas collisions) but do not replace checking live target-journal author instructions prior to camera-ready upload.
- **Maintenance & Credits**: Design informed by published perceptual visualization research (Cleveland & McGill; Okabe & Ito; Paul Tol; Machado et al. 2009; WCAG 2.2) and open-source scientific skill patterns (including scoped styling and non-overclaiming principles popularized by K-Dense `scientific-agent-skills`, MIT). Maintained at `https://github.com/wangjiahuan-c/scientific-data-visualization`.
