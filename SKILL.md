---
name: scientific-data-visualization
description: End-to-end, reproducible, publication-grade scientific data analysis and visualization workflow. Use whenever a task requires inspecting raw CSV/TSV/JSON/Excel/SQLite data, auditing data quality (missing values, exact duplicates + raw-vs-dedup sensitivity, sentinels, outliers, multi-order scale disparity, cross-source parity, verbatim provenance), selecting perceptually valid chart types with anti-pattern rejections, computing assumption-gated statistics, rendering WCAG 2.2 + colorblind + grayscale verified journal figures (exact-width PNG >=300 dpi + TrueType PDF + editable SVG + CVD proof sheet + standalone EN/ZH captions) with pre-save live canvas collision/glyph auditing, and packaging a verified Harbor output_contract result.json.
---

# Scientific Data Visualization Skill (`v2.0`)

Produce **verifiable, collision-free, publication-grade scientific figures and structured outputs** from raw tabular or SQLite datasets in **5–7 deterministic turns**. Every plotted value, axis, unit, legend, error bar, statistical marker, colorbar, and caption must match the inspected source data 1-to-1 and re-execute cleanly.

## Non-Negotiable Guardrails

1. **Read Actual Files First**: Never infer column names, units, row counts, or dataset variants from labels. Inspect `/input/case.json`, `task.md`, data dictionaries, and SQLite metadata tables verbatim.
2. **Never Silently Mutate Data**: Keep inputs read-only (`?mode=ro` for SQLite). Never silently drop exact duplicates, missing rows, sentinels (`-999`, `"<0.1"`), or outliers. Keep full raw rows as primary unless deduplication is mandated, and disclose raw-vs-deduplicated sensitivity.
3. **Never Silently Bridge Missing Timepoints**: Preserve missing expected timepoints as explicit `NaN` gaps.
4. **Honest Limits & Non-Overclaiming**: Never fabricate missing data, units, or benchmark scores. Automated checks catch objective defects but do not replace live target-journal review.
5. **Scope Boundary**: Use for tabular/SQLite scientific analysis, chart selection, encoding, statistical annotation, accessibility auditing, and journal export. Do NOT use for experimental design, novel estimator theory, manuscript prose writing, or microscopy/gel raster photo retouching.

---

## Path Discovery & Fast 3-Step Workflow (64-Request / 900 s Budget)

Resolve the installed Skill directory once at the start of each shell session:

```bash
SKILL_DIR="/skills/weekly-skill"
[ -d "$SKILL_DIR/scripts" ] || SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || pwd)"
```

Standard runtime paths:
- **Inputs (RO)**: `/input/case.json`, `/input/task.md` (or `./task.md`), `/input/*` data files & SQLite DBs, `environment/resources.yaml`.
- **Scratch**: `/app/work` (`intake_and_profile.json`, `viz_plan.json`, `sql_query_log.json`).
- **Final Deliverables**: `/app/output` — `result.json` (with `case_id` and **every `output_contract` field**), `figures/*.{png,svg,pdf,spec.json,caption.md}` + `*_cvd_proof.png`, `reproduce_figures.py`, `tables/summary_statistics.csv`, `audit/visual_and_data_audit.json`.

---

### Step 1 — All-in-One Forensic Intake, Profiling, Sensitivity & Checkpoint (Turn 1)

Run ONE command to inspect `/input`, extract `case_id` & `output_contract`, probe Python/fonts, profile **all** CSV/TSV/JSON/Excel/SQLite tables (read-only + logged SQL), check CSV-vs-SQLite parity, compute raw-vs-deduplicated sensitivity, generate ranked chart + assumption-gated stat recommendations, and save an honest `in_progress` checkpoint:

```bash
python3 "$SKILL_DIR/scripts/case_intake_and_profile.py" \
  --input-dir /input \
  --work-dir /app/work \
  --output-dir /app/output \
  --journal nature_double \
  --init-checkpoint
```

Also read `/input/case.json` and `/input/task.md` in full on Turn 1. **Task-specific domain questions, units, and `output_contract` fields always override generic defaults.**

Check the compact JSON summary printed to stdout:
- Exact `required_output_contract_fields` and `sqlite_metadata_tables` (preserve variant/provenance strings verbatim!).
- `exact_dup_extra_rows` & `dedup_max_mean_shift_pct` (disclose in caption, `anomalies`, and `uncertainty`).
- `scale_ratio` (`>= 10x` $\rightarrow$ never share raw y-axis; use `multivariate_zscore_horizontal`, `pca_biplot`, or `plot_faceted_small_multiples`).
- `cjk_font`: if `null` and task/columns contain Chinese, DO NOT emit tofu boxes (`□□□`) — log `CJK_FONT_MISSING`, plot clean English labels on canvas, and preserve exact Chinese column mappings in bilingual `.caption.md` and `result.json`.

---

### Step 2 — Publication Plotting, Pre-Save Canvas Audit & Reproduction Script (Turns 2–3)

Choose **Mode A (Python API — recommended when writing custom multi-panel domain figures directly in `/app/output/reproduce_figures.py`)** OR **Mode B (Declarative `--job` JSON runner + `--emit-repro-script`)**. Both preserve exact journal width (`layout="constrained"`, `bbox_inches=None`), run the **live pre-save canvas collision/clipping/glyph auditor**, export **PNG ($\ge 300$ dpi) + TrueType PDF (`fonttype=42`) + editable SVG (`fonttype="none"`) + `.spec.json` + `.caption.md` + 4-panel `*_cvd_proof.png`**, and enforce WCAG 2.2 on-white verified colorblind-safe palettes (`#006BA4`, `#C87A00`, `#882255`, `#008A68`, `#2B8CBE`, `#222222`, `#C04000`, `#332288`) paired with redundant shapes/linestyles/hatches.

#### Mode A — Direct Python API inside `/app/output/reproduce_figures.py`

```python
import sys
from pathlib import Path
import pandas as pd

sys.path.insert(0, "/skills/weekly-skill/scripts")
import sciviz_kit as sv

df = pd.read_csv("/input/data.csv")
fig, axes, style = sv.make_figure_for_preset("nature_double", nrows=1, ncols=2, height_mm=105)
pA = sv.plot_distribution_compare(
    axes[0], df, group_col="group", value_col="value",
    y_unit="MPa", x_label="Group", y_label="Strength", title="Group Comparison",
)
pA["panel_id"] = "A"; sv.add_panel_label(axes[0], "A", style["panel_label_pt"])

pB = sv.plot_scatter_regression(
    axes[1], df, x_col="x", y_col="value", group_col="group",
    x_unit="kg/m^3", y_unit="MPa", x_label="Binder", y_label="Strength",
    title="Bivariate Relationship", fit_per_group=True,
)
pB["panel_id"] = "B"; sv.add_panel_label(axes[1], "B", style["panel_label_pt"])

spec = sv.save_publication_figure(
    fig, out_stem=Path("/app/output/figures/fig1"),
    spec_data={
        "figure_id": "Figure 1", "title": "Main Scientific Figure",
        "journal_preset": "nature_double",
        "target_width_mm": style["width_mm"], "target_height_mm": style["height_mm"],
        "font_audit": style,
        "data_provenance": {"input_path": "/input/data.csv", "raw_rows": len(df), "hygiene_note": "..."},
        "panels": [pA, pB],
    },
)
```

Available archetypes in `sciviz_kit.py`:
1. `distribution_compare` — IQR box (auto-omitted if min $n < 5$) + jittered raw points + offset mean $\pm$ 95% CI + assumption-gated omnibus & FDR/Holm brackets.
2. `scatter_regression` — Grouped Okabe-Tol+markers OR `cividis` colorbar + OLS 95% CI ribbon (or `fit_per_group=True`) + least-crowded-quadrant stats + Simpson's paradox warning.
3. `correlation_heatmap` — Square `RdBu_r` $[-1,1]$ matrix: lower triangle = exact $r/\rho$, upper triangle = significance stars (`***`/`**`/`*`/`ns`).
4. `timeseries_trend` — **Gap-aware** ordered/datetime lines (never bridges missing dates) + distinct color/linestyle/marker + explicit CI band.
5. `bar_summary` — Sorted horizontal/vertical bars with **strict zero baseline**, Top-$K$ + Other, minimalist single-accent palette for $>4$ bars.
6. `multivariate_zscore_horizontal` — Sorted horizontal forest z-score mean $\pm$ 95% CI profile (ideal for 4–20 multi-scale features without rotated label clutter).
7. `pca_biplot` — Pure-NumPy SVD standardized PCA with repulsive collision-free feature loading labels.
8. `histogram_kde` — Strict zero-baseline histogram + Silverman Gaussian KDE + mean/median lines.
9. `plot_faceted_small_multiples` — Independent-unit multi-feature small multiples.

#### Mode B — Declarative JSON Runner (Auto-Emits `reproduce_figures.py`)

```bash
python3 "$SKILL_DIR/scripts/sciviz_kit.py" \
  --job /app/work/plot_job.json \
  --emit-repro-script /app/output/reproduce_figures.py
```

Exact `plot_job.json` schema:
```json
{
  "figure_id": "Figure 1",
  "title": "Informative Scientific Title",
  "journal_preset": "nature_double",
  "nrows": 1, "ncols": 2, "height_mm": 105.0,
  "out_stem": "/app/output/figures/fig1",
  "source": {
    "path": "/input/data.sqlite",
    "table": "samples",
    "sql": "SELECT * FROM samples",
    "source_label": "data.sqlite (samples, N=178)",
    "hygiene_note": "Full raw snapshot retained; read-only SQL logged."
  },
  "panels": [
    {"panel_id": "A", "archetype": "multivariate_zscore_horizontal", "group_col": "cultivar", "feature_cols": ["f1", "f2"], "title": "Profile"},
    {"panel_id": "B", "archetype": "pca_biplot", "group_col": "cultivar", "feature_cols": ["f1", "f2"], "title": "PCA Biplot"}
  ]
}
```

Inspect `canvas_audit` printed by Step 2: if `collisions > 0`, `clipped > 0`, or `missing_glyphs > 0`, adjust `height_mm`, `short_labels`, or font fallback immediately and re-run!

---

### Step 3 — Contract Packaging, Full Verification & Clean Replay (Turns 4–5)

1. Re-run `/app/output/reproduce_figures.py` cleanly to verify exit code `0`.
2. Run initial figure audit, assemble `/app/output/result.json` + `/app/output/tables/summary_statistics.csv` deterministically via `build_result_contract.py`, then run the final combined audit:

```bash
# Audit figures + source-to-figure numeric recomputation + PDF Type42 / SVG / PNG / WCAG+CVD
python3 "$SKILL_DIR/scripts/audit_deliverables.py" \
  --spec /app/output/figures/fig1.spec.json \
  --out /app/output/audit/visual_and_data_audit.json

# Deterministically assemble 100%-contract-compliant /app/output/result.json & summary CSV
python3 "$SKILL_DIR/scripts/build_result_contract.py" \
  --intake /app/work/intake_and_profile.json \
  --spec /app/output/figures/fig1.spec.json \
  --audit /app/output/audit/visual_and_data_audit.json \
  --repro-script /app/output/reproduce_figures.py \
  --summary "<concise factual summary grounded in verified results>" \
  --output-dir /app/output

# Final combined gate (figures + result.json contract + zero credentials)
python3 "$SKILL_DIR/scripts/audit_deliverables.py" \
  --spec /app/output/figures/fig1.spec.json \
  --result-json /app/output/result.json \
  --intake-json /app/work/intake_and_profile.json \
  --out /app/output/audit/visual_and_data_audit.json
```

(For custom figures without `.spec.json`, pass `--image /app/output/figures/fig1.png --image /app/output/figures/fig1.pdf --image /app/output/figures/fig1.svg --target-width-mm 183` to `audit_deliverables.py`!)

Confirm `overall_status != "FAIL"`, zero `actionable_fixes`, `max_abs_diff <= 1e-4`, `canvas_audit.collisions == 0`, `canvas_audit.clipped == 0`, `canvas_audit.missing_glyphs == 0`, and all `output_contract` fields populated.

---

## Resource Index

| Path | Purpose |
|---|---|
| `scripts/case_intake_and_profile.py` | Step 1: All-in-one case intake, CSV/SQLite profiling, parity, dedup sensitivity, viz advisor, checkpoint |
| `scripts/sciviz_kit.py` | Step 2: Scoped `style_context`, 9 archetypes, live canvas collision/glyph auditor, dual export, CVD proof sheet |
| `scripts/audit_deliverables.py` | Step 3: Universal PNG/PDF(Type42)/SVG inspector, WCAG+Machado CVD audit, 8-archetype numeric recomputation, contract check |
| `scripts/build_result_contract.py` | Step 3b: Zero-typo `result.json` contract packager + `summary_statistics.csv` exporter |
| `assets/*.mplstyle`, `assets/palettes.py` | Drop-in Nature/Science/IEEE Matplotlib stylesheets + WCAG-verified Okabe-Tol palettes |
| `references/*.md` | Domain rules: chart matrix, statistical annotations, accessibility/export, Harbor contract |
| `templates/*.json, *.md` | Journal presets, palettes, `result.json` contract template, EN/ZH caption template |
| `benchmark/` | Reusable 20-check rubric (`rubric_20checks.json`) + 6-case Baseline vs Skill ablation suite |
| `examples/` | Minimal synthetic walkthrough (`minimal_example_input.csv`, CLI commands, labeled example output) |
