# Scientific Data Visualization Skill (`scientific-data-visualization`)

A modular, reproducible, publication-grade scientific data analysis and visualization Skill built for autonomous AI agents (Harbor / DeepSeek Harness) and human researchers.

## 1. Purpose & Design Philosophy

Scientific visualization is not "calling `plt.plot()`" — it is an **auditable scientific chain** from raw tabular or SQLite data to publication-ready vector/raster figures whose every visual element matches the source data 1-to-1 and can be re-executed independently.

This Skill converts an error-prone multi-turn plotting workflow into a deterministic **5-stage pipeline**:

1. **Stage 0 (`scripts/inspect_case.py`)**: Inspects `/input/case.json`, `task.md`, `environment/resources.yaml`, all input data/SQLite files, Python packages, and TrueType/CJK fonts; locks in `case_id` and `output_contract` with an early honest checkpoint.
2. **Stage 1 (`scripts/data_profiler.py`)**: Performs read-only forensic profiling of CSV/TSV/JSON/JSONL/Excel/SQLite inputs — SHA-256 provenance, exact duplicates with 0-based indices, missing values, numeric/string sentinels (`-999`, `N/A`), mixed-type tokens, IQR & MAD outliers, scale-disparity ratios (`>10x`/`>100x`), Shapiro-Wilk normality, Levene homoscedasticity, pairwise Pearson/Spearman correlations, and logged read-only SQLite queries.
3. **Stage 2 (`scripts/chart_advisor.py`)**: Deterministic chart-selection and encoding advisor that pairs ranked chart recommendations with **explicitly rejected anti-patterns**, assumption-gated statistical test selection, scale transformation guidance, and journal column presets.
4. **Stage 3 (`scripts/pub_plot_kit.py`)**: Reusable publication plotting library and declarative CLI runner featuring Okabe-Ito / Cividis / RdBu_r palettes + redundant grayscale-safe markers/linestyles/hatches, TrueType vector font embedding (`pdf.fonttype=42`, `svg.fonttype="none"`), CJK font auto-detection with honest fallback, exact statistics + Simpson's paradox detection, dual vector (SVG/PDF) + raster (PNG >= 300 dpi) export, machine-readable `.spec.json`, and standalone bilingual (EN/ZH) caption synthesis.
5. **Stage 4 (`scripts/verify_and_audit.py`)**: Programmatic auditor checking (a) source-to-figure numeric equality within `1e-5`, (b) bar zero-baseline compliance, units, error-bar definitions, sample sizes, and captions, (c) Machado (2009) linearized-sRGB Deuteranopia/Protanopia/Tritanopia + Rec.709 Grayscale CIELAB $\Delta E_{76}$ discriminability, (d) PNG DPI, journal column width, ink coverage, and 2px border-clipping, and (e) `result.json` `output_contract` compliance and secret-leak hygiene.

---

## 2. Directory Layout

```text
.
├── SKILL.md                                 # Agent entrypoint (valid YAML frontmatter)
├── SUBMISSION.md                            # Submission summary (好任务 / 好作品 / 好效果)
├── README.md                                # Full documentation (this file)
├── scripts/
│   ├── __init__.py
│   ├── inspect_case.py                      # Stage 0: Case & environment intake
│   ├── data_profiler.py                     # Stage 1: Tabular & SQLite forensic profiler
│   ├── chart_advisor.py                     # Stage 2: Chart, encoding & stat advisor
│   ├── pub_plot_kit.py                      # Stage 3: Publication plot toolkit & CLI
│   ├── verify_and_audit.py                  # Stage 4: Consistency, CVD/grayscale & contract auditor
│   └── self_test.py                         # Synthetic end-to-end verification suite
├── references/
│   ├── chart_selection_matrix.md
│   ├── statistical_annotations_guide.md
│   ├── accessibility_and_readability.md
│   ├── publication_export_specs.md
│   └── harbor_output_contract.md
├── templates/
│   ├── journal_presets.json                 # Nature/Science/Cell/IEEE/PLOS/Report specs
│   ├── palettes.json                        # Colorblind-safe & grayscale-redundant palettes
│   ├── result_contract_template.json        # Structured result.json template
│   └── caption_template.md                  # Standalone EN/ZH caption specification
└── examples/
    ├── minimal_example_input.csv            # 30-row synthetic example with missing & duplicate
    ├── run_minimal_example.md               # Step-by-step CLI invocation guide
    └── example_output_summary.json          # Clearly marked illustrative example output
```

---

## 3. Requirements & Installation

- **Python**: `>= 3.9` (tested on Python 3.12).
- **Required packages** (preinstalled in `scientific-python` environments):
  - `numpy >= 1.24`
  - `pandas >= 2.0`
  - `matplotlib >= 3.7`
  - Built-in `sqlite3`
- **Optional packages (graceful fallback if absent)**:
  - `scipy >= 1.10` — enables Shapiro-Wilk, Levene, exact Student/Welch/ANOVA/Kruskal-Wallis/Mann-Whitney $p$-values, and exact $t$-distribution quantiles (falls back cleanly to NumPy statistics + analytic $t$ approximation if absent).
  - `Pillow >= 9.0` — enables rendered PNG pixel ink-ratio and border-clipping inspection (falls back cleanly to pure-stdlib PNG `IHDR`/`pHYs` DPI & dimension inspection if absent).
  - `openpyxl` — only needed if ingesting `.xlsx` files.

Install locally if needed:

```bash
pip install numpy pandas matplotlib scipy pillow
```

---

## 4. Local Self-Verification

Run the self-contained synthetic verification suite (creates temporary synthetic datasets in a scratch directory, tests all 6 chart archetypes, SQLite read-only logging, CJK handling, and negative defect detection):

```bash
python3 scripts/self_test.py
```

To also inspect rendered test PNG/SVG/PDF files in a specific directory:

```bash
python3 scripts/self_test.py --keep-dir /tmp/sciviz_selftest_out
```

See [`examples/run_minimal_example.md`](./examples/run_minimal_example.md) for a minimal 4-command walkthrough on a synthetic 30-row dataset.

---

## 5. Applicable Scope, Known Limitations & Troubleshooting

### Applicable Scope
- Tabular scientific datasets (CSV, TSV, JSON, JSONL, Excel, Parquet) and relational SQLite databases.
- Statistical comparison, distribution analysis, bivariate/multivariate correlation & regression, ordered/temporal trends, categorical composition, and high-dimensional multi-scale profiling (z-score / PCA).
- Publication targeting Nature, Science, Cell, IEEE, PLOS, or technical reports.

### Explicit Limitations (Out of Scope)
- Does not design experiments, invent novel estimators, write full scientific papers, or edit photographic/microscopy raster images (e.g., Western blots or microscopy scale-bar segmentation).
- Extremely large datasets ($> 10^6$ rows) may require SQL aggregation or downsampling prior to scatter rendering (disclosed explicitly in `cleaning_rules`).
- In minimal Linux containers without CJK TrueType fonts installed, Chinese text cannot be rasterized directly onto Matplotlib canvases without tofu boxes (`□□□`); the Skill detects this automatically, logs `CJK_FONT_MISSING`, and guides fallback to English plot labels paired with bilingual captions and exact column-name dictionaries.

### Troubleshooting
- **UTF-8 BOM JSON errors**: All CLI tools decode JSON using `utf-8-sig` to tolerate BOM headers.
- **`verify_and_audit.py` returns `FAIL`**: Read the `actionable_fixes` array in stdout/JSON — each entry pinpoints the exact panel or `result.json` field that failed (e.g., truncated bar baseline, missing unit, numeric mismatch, missing `case_id`, or low CVD $\Delta E$).
- **SQLite locked or write-protected**: All SQLite access uses strict read-only URI mode (`?mode=ro`) and never attempts to write to `/input`.
