---
name: scientific-data-visualization
description: End-to-end, reproducible, publication-grade scientific data analysis and visualization workflow. Use whenever a task requires inspecting raw tabular or SQLite scientific data, auditing data quality (missing values, exact duplicates, outliers, scale disparity, provenance), selecting perceptually valid chart types with explicit anti-pattern rejections, computing assumption-gated statistics, rendering colorblind- and grayscale-safe journal figures (PNG >=300 dpi + vector SVG/PDF) with standalone captions and reproducible plotting code, and verifying source-to-figure consistency against a structured output_contract.
---

# Scientific Data Visualization Skill

Produce **verifiable, reproducible, publication-grade scientific figures and structured analysis outputs** from raw CSV/TSV/JSON/JSONL/SQLite datasets (plus optional Excel/Parquet when `openpyxl`/`pyarrow` is installed). Every visual element (values, axes, units, legends, error bars, statistical markers, colorbars, and captions) must match the inspected source data 1-to-1 and survive independent re-execution.

## Scope & Boundaries

- **Use for**: Tabular/SQLite scientific data auditing, cleaning-rule documentation, assumption-gated statistics, principled chart selection and encoding, accessible multi-panel journal figure generation (Nature/Science/Cell/IEEE/report), standalone caption synthesis, and automated source-to-figure + colorblind/grayscale verification.
- **Do NOT use for**: Experimental design, novel statistical method invention, full manuscript writing, raster photo retouching, or fabricating missing data/units/metadata.
- **Core Rule**: **Always read actual input files first** (`/input/case.json`, `task.md`, data tables, SQLite schemas). Never assume column names, units, row counts, or dataset variants from labels. Never silently drop duplicates, missing rows, or outliers.

---

## Path Discovery & Runtime Contract

Resolve the Skill directory dynamically at the start of execution:

```bash
SKILL_DIR="/skills/weekly-skill"
[ -d "$SKILL_DIR/scripts" ] || SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || pwd)"
```

Standard runtime paths (adapt if task specifies different paths):
- **Inputs**: `/input/case.json`, `/input/task.md` (or `./task.md`), `/input/*` data files & SQLite DBs, `environment/resources.yaml`.
- **Working scratch**: `/app/work` (profiles, plans, SQL logs, audit reports).
- **Final deliverables**: `/app/output` — MUST contain `/app/output/result.json` with `case_id` and **every field required by `output_contract`**, plus final rendered figures (`.png` >= 300 dpi AND vector `.svg`/`.pdf`), `.spec.json`, captions, summary tables, and reproducible Python code with its Skill dependencies.

**Budget discipline (64 requests / 900 s)**: Save an honest `in_progress` checkpoint on Stage 0, deliver a complete audited figure + `result.json` early (~Turn 6–8), then refine incrementally.

---

## Mandatory 5-Stage Workflow

### Stage 0 — Contract & Environment Intake (Turn 1)

Run `inspect_case.py` first to inventory `/input`, extract exact `case_id` and `output_contract` fields, check `environment/resources.yaml`, probe installed packages and CJK fonts, and create an honest initial checkpoint:

```bash
python3 "$SKILL_DIR/scripts/inspect_case.py" \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --init-checkpoint
```

Immediately read `/input/case.json` and `task.md` in full so every domain question, explicit column/unit note, and `output_contract` field is crystal clear. **Task-specific requirements always override generic defaults.** Explicit `output_contract.required` or `required_fields` arrays take priority over inferred fields. Keep source paths separate from output-relative deliverable paths.

---

### Stage 1 — Forensic Data & SQLite Profiling (Turn 2)

Run `data_profiler.py` on every input data file (CSV, TSV, JSON, JSONL, SQLite; optional Excel/Parquet when an engine such as `openpyxl`/`pyarrow` is installed):

```bash
# Tabular file
python3 "$SKILL_DIR/scripts/data_profiler.py" \
  --input /input/<data_file> \
  --out /app/work/data_profile.json

# SQLite database (strictly read-only; inspects all tables/views/FKs and logs SQL)
python3 "$SKILL_DIR/scripts/data_profiler.py" \
  --input /input/<database.sqlite> \
  --sql "SELECT * FROM <table_name>" \
  --sql-log /app/work/sql_query_log.json \
  --sql-csv-out /app/work/query_result.csv \
  --out /app/work/data_profile.json
```

Inspect `data_profile.json` and enforce **Data Hygiene Rules**:
1. **Exact provenance**: Record exact file paths, SHA-256 hashes, row/column counts, and any explicit source/variant metadata verbatim from source files or SQLite metadata tables.
2. **Exact duplicates**: Never silently drop duplicates! Retain full raw data as primary unless the task explicitly requires deduplication, AND if duplicates exist, compute a **raw vs. deduplicated sensitivity comparison** and disclose both in `anomalies`, `uncertainty`, and figure captions.
3. **Missing values, sentinels & mixed types**: Check `MISSING_VALUES`, `SENTINEL_NUMERIC_VALUES` (`-999`, `9999`), `SENTINEL_STRINGS`, and `MIXED_NUMERIC_STRING_COLUMN`. Log every cleaning/filtering predicate and affected row count in `cleaning_rules`.
4. **Scale disparity & small-$n$**: Note `MULTI_ORDER_SCALE_DISPARITY` (>10x range ratio -> standardize or facet; never share raw unscaled axis) and `SMALL_GROUP_N` ($n < 5$ -> plot raw points, omit box/violin).
5. **SQL audit**: Every SQL query against SQLite MUST be read-only and logged (including any failed queries—never conceal SQL errors).

---

### Stage 2 — Chart Selection, Encoding & Statistical Planning (Turn 3)

Run `chart_advisor.py` on `data_profile.json` (choosing `--intent` and `--journal` to match the task):

```bash
python3 "$SKILL_DIR/scripts/chart_advisor.py" \
  --profile /app/work/data_profile.json \
  --intent auto \
  --journal nature_double \
  --out /app/work/viz_plan.json
```

Consult detailed rules as needed:
- Chart & encoding matrix: `references/chart_selection_matrix.md`
- Statistical tests & error bars: `references/statistical_annotations_guide.md`
- Accessibility & readability: `references/accessibility_and_readability.md`
- Journal export specs & CJK fonts: `references/publication_export_specs.md`

Lock in these mandatory decisions before plotting:
1. **Chart choice + rejected anti-patterns**: Document WHY the chosen chart fits the data structure & question AND explicitly list rejected anti-patterns (e.g., no pie charts for unordered categories, no bar+SEM dynamite plots for continuous distributions, no truncated zero-baseline bars, no unscaled shared-axis multi-feature plots when scales span >10x, no dual y-axes, no `jet`/`rainbow` colormaps).
2. **Visual encoding & grayscale redundancy**: Use Okabe-Ito (`#0072B2`, `#E69F00`, `#009E73`, `#CC79A7`, `#D55E00`, `#56B4E9`, `#332288`, `#222222`) for <=8 categories paired with distinct marker shapes/linestyles/hatches; `cividis`/`viridis` for sequential; `RdBu_r` centered at 0 for diverging correlations.
3. **Assumption-gated statistics**: Choose parametric (ANOVA / Welch / Student $t$) vs. non-parametric (Kruskal-Wallis / Mann-Whitney U) strictly from Stage 1 Shapiro-Wilk + Levene + $n$ checks. Apply Holm-Bonferroni or Benjamini-Hochberg FDR for >=2 pairwise comparisons. Report both Pearson $r$ and Spearman $\rho$ for bivariate associations, and check for Simpson's paradox when stratifying by group.
4. **Error-bar clarity**: Always state the exact error-bar definition (SD, 95% CI, SE, or IQR) on the figure and in the caption.

---

### Stage 3 — Publication Plotting, Captions & Reproducible Code (Turns 4–6)

Generate figures using `pub_plot_kit.py`—either declaratively via `--job /app/work/plot_job.json` (see **`references/plot_job_schema.md`** for exact per-archetype keys and minimal SQLite/multi-panel JSON) OR by importing `configure_pub_style()` / `save_publication_figure()` inside a short custom Matplotlib script `/app/output/reproduce_figures.py`. **Escape hatch:** scripts are helpers, not cages—if the task requests a chart type outside the 6 archetypes (e.g., residual diagnostics, Bland-Altman, stacked composition, custom gridspec), write a clean short Matplotlib script instead of force-fitting an awkward archetype, and still export PNG (≥300 dpi) + SVG/PDF with caption and verified numbers.

Available built-in archetypes in `scripts/pub_plot_kit.py`:
- `distribution_compare`: Box + deterministic jittered raw points + mean±(95% CI / SE / SD) diamond + optional log y-axis + assumption-gated omnibus (with `df` & `η²`/`ε²`) & FDR/Holm significance brackets + per-group $n$.
- `scatter_regression`: Scatter with Okabe-Ito+markers (or Cividis colorbar) + OLS fit & 95% CI ribbon (automatically fits against `log10(x)` when `xscale="log"` and `yscale="linear"`; when `fit_per_group: true` and `fit_line: true`, draws per-group OLS lines plus dotted grey pooled OLS reference and flags Simpson's paradox) + optional deterministic downsampling (`sample_n`, `seed`). Log axes require finite positive values before sampling. With `fit_line: false`, no group or pooled fits are drawn.
- `correlation_heatmap`: Square-cell `RdBu_r` `[-1, 1]` annotated matrix with luminance-adaptive text and automatic cell-width scaling (`short_labels` accepts dict or parallel list). A mismatched list emits a warning and falls back to column names. Check `visible_cell_labels` and the caption for dense matrices.
- `timeseries_trend`: Ordered/datetime line chart with distinct color+linestyle+marker + explicit error ribbon + concise date ticks.
- `bar_summary`: Sorted horizontal/vertical bar chart (**key is `cat_col`, not `group_col`**) with **enforced zero baseline**, distinct hatches, explicit error-bar badge, and Top-K + Other handling.
- `multivariate_profile`: `zscore_profile` (standardized group mean ± 95% CI) or `pca_biplot` (pure-NumPy SVD standardized PCA with explained variance % and balanced top loading vectors across PC1/PC2; `short_labels` accepts dict or parallel list).
- **Filtering, Faceting & Layout**: Pass `source.filter_query` for explicit pre-plot filtering (records both `raw_rows` and post-filter `effective_rows`), per-panel `panel_filter` (`{"col": ..., "value": ...}`), optional `width_ratios` (auto-balanced for colorbars/heatmaps), and optional `show_suptitle: true`.

```bash
python3 "$SKILL_DIR/scripts/pub_plot_kit.py" --job /app/work/plot_job.json
```

**Mandatory Stage 3 outputs under `/app/output/`**:
1. **Figures & Provenance**: Export EVERY final figure in **PNG (>=300 dpi, with embedded `tEXt` provenance hashes `figure_content_sha256` & `plot_data_sha256`) + SVG + PDF** (TrueType font embedding `pdf.fonttype=42`, `svg.fonttype="none"`), plus `.spec.json` (including live-extracted Matplotlib `rendered_objects` & `glyph_audit`), `.caption.md`, exact plotting data `.plot_data.csv`, and deterministic `.reproduce.py`.
2. **CJK & Mathtext Font Honesty**: `check_figure_text_glyphs(fig)` validates every visible text artist against the configured font fallback chain while natively parsing Matplotlib mathtext subscripts/superscripts (`CO$_2$`, `$R^2$`, `$\mu$M`). If `cjk_available` is `false`, DO NOT emit `□□□` tofu boxes—log `CJK_FONT_MISSING` in `anomalies`, use clean English axis labels on the plot, and keep original Chinese column mappings in the bilingual caption and data dictionary.
3. **Reproducible Code**: Confirm `.reproduce.py` (or `/app/output/reproduce_figures.py`, pinned `seed=42`, configurable `--source` / `--out-stem`) re-runs cleanly in a fresh directory with exit code `0` and `audit_status == "PASS"`. The generated script imports this Skill. On another machine supply `--skill-scripts /path/to/skill/scripts` together with `--source` and `--out-stem`. PNG validation requires Pillow.
4. **Summary Tables**: Export clean CSV/JSON summary statistics tables (`summary_statistics.csv`, `cleaning_rules.json`, and `sql_query_log.json` if SQLite was used).

---

### Stage 4 — Plotted-Object Audit, Consistency Verification & Final Packaging (Turns 7–9)

Run `verify_and_audit.py` on every generated figure spec (and optionally `--raw-source` if filtering was applied) AND on `/app/output/result.json`. For custom Matplotlib scripts, call `audit_live_figure(fig, panels_spec, panel_axes_map, source_df, raw_df=...)` directly before `plt.close(fig)`:

```bash
python3 "$SKILL_DIR/scripts/verify_and_audit.py" \
  --spec /app/output/figures/fig1.spec.json \
  --source /input/<data_file> \
  --table <optional_sqlite_table> \
  --sql "<optional_select_query>" \
  --raw-source /input/<optional_raw_data_file> \
  --result-json /app/output/result.json \
  --contract-json /app/work/case_intake.json \
  --out /app/output/audit/visual_and_data_audit.json
```
*(Omit `--source`/`--table`/`--sql` to reuse `data_provenance` recorded in `.spec.json`; omit `--raw-source` if no pre-plot filtering was applied. Pass `--strict` only if you want diagnostic `soft_failures` to also exit with code 2.)*

Check every audit gate (and visually inspect every rendered PNG before final sign-off):
- **Real plotted-object verification & zero-check honesty**: Verifies actual Matplotlib artist geometry (`PathCollection` offsets & colors, `BarContainer` heights & zero bases, `ErrorbarContainer` exact segments & half-widths, `Line2D` curves, `PolyCollection` error ribbons, `AxesImage` heatmap matrices, `Legend` handle-color mappings, and rendered `n=`/`N=` text claims) directly against independent source recomputation. Produces an itemized `evidence_checklist` (`VERIFIED` / `FAILED` / `UNVERIFIED`) and **refuses `PASS` whenever `checked_numeric_metrics == 0`**.
- **Critical defect blockers**: Pinpoints and emits structured `repair_actions` for sample-size fabrication (`3` written as `99`), legend handle/data swaps (`LEGEND_SWAP_DETECTED`), error-bar definition mismatches (`SD` plotted while labeled `SE` / `95% CI`, `ERROR_BAR_MISLABELED`), stale pre-filter denominators (`STALE_PREFILTER_DENOMINATOR`), stale/mismatched PNG previews (`STALE_PNG_PREVIEW`), missing font glyphs (`MISSING_FONT_GLYPHS`), collapsed multi-panel axes (`AXES_LAYOUT_COLLAPSED`), and severe legend-data occlusion (`LEGEND_OCCLUSION`).
- **Transformation checks**: Non-bar charts (scatter, line, box/distribution, PCA) permit legitimate non-zero axis ranges; mathtext subscripts/superscripts, normal errorbar-point intersections, jittered strip points, log axes (`>0` domain checked), and explicitly declared downsampling are verified by transformation rules.
- **Exit policy**. Missing, invalid or empty required artifacts, malformed specifications and result contract failures block delivery (exit 2). Require PNG, SVG, PDF and plotting CSV together. Source reload errors, wrong data or labels, layout defects, and hash-only mismatches are reported as soft failures. Use `--strict` to make those failures exit 2. Warnings alone exit 0.
- **Stop condition**: Visually inspect every rendered PNG (check for overlapping text boxes, legends, colorbars, or clipped labels). If hard blockers are empty and the figure looks clean and accurate, stop—do NOT spend budget re-rendering purely for cosmetic palette swaps. If real numeric/visual issues appear in `repair_actions` or visual inspection, run **at most one targeted fix → regenerate → one re-audit**, record any unresolved soft warnings honestly in `uncertainty`, and finish.
- **Contract**: `/app/output/result.json` contains `case_id`, **all `output_contract` fields**, honest `status` (`completed` or `partial` with limits), `sources`, `anomalies`, `uncertainty`, `change_records`, verified relative deliverable paths, and **zero credentials/API keys**. Only the audit report matching this invocation’s `--out` may be pending at validation time. All other referenced files must already exist under the output root.

---

## Quick Reference Index

| Resource | Purpose |
|---|---|
| `scripts/inspect_case.py` | Stage 0 intake, contract extraction, environment/font probe, checkpoint init |
| `scripts/data_profiler.py` | Stage 1 forensic CSV/TSV/JSON/JSONL/SQLite profiler (optional Excel/Parquet) + logged read-only SQL |
| `scripts/chart_advisor.py` | Stage 2 chart selection, anti-pattern rejections, stat & export planning |
| `scripts/pub_plot_kit.py` | Stage 3 publication-grade plot library, dual export, spec & caption engine |
| `scripts/verify_and_audit.py` | Stage 4 source-to-figure numeric, CVD/grayscale, pixel & contract auditor |
| `scripts/self_test.py` | Reproducible synthetic verification suite (6 test scenarios incl. defect catching) |
| `references/plot_job_schema.md` | Exact 1-to-1 `plot_job.json` key reference for all 6 archetypes & SQLite sources |
| `references/*.md` | Deep domain rules for chart selection, stats, accessibility, export, Harbor contract |
| `templates/*.json, *.md` | Reusable journal presets, palettes, result contract template, caption template |
| `examples/` | Minimal synthetic input, CLI invocation guide, and labeled example output |
