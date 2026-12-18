# `plot_job.json` Schema Cheat Sheet (`pub_plot_kit.py`)

Exact keys accepted by `python3 scripts/pub_plot_kit.py --job <plot_job.json>`. Every field matches `run_plot_job()` and `load_source_dataframe()` verbatim.

## 1. Top-Level Fields

| Key | Type | Required | Default | Notes |
|---|---|---|---|---|
| `out_stem` | string | **Yes** | — | Output path without extension (e.g. `"/app/output/figures/fig1"`). Emits `.png`, `.svg`, `.pdf`, `.spec.json`, `.caption.md`, `.plot_data.csv`, `.reproduce.py`. |
| `source` | object | **Yes** | — | See Section 2. |
| `panels` | array | **Yes** | — | List of panel objects (Section 3). |
| `figure_id` | string | No | `"Figure 1"` | Used in caption, PNG `tEXt` metadata, and spec. |
| `title` | string | No | `"Scientific Visualization"` | Caption title (also drawn as `fig.suptitle` only if `show_suptitle: true`). |
| `show_suptitle` | bool | No | `false` | Set `true` to display `title` at the top of the figure canvas. |
| `journal_preset` | string | No | `"nature_double"` | Key from `templates/journal_presets.json` (`nature_single`, `nature_double`, `science_single`, `science_double`, `cell_single`, `cell_double`, `ieee_single`, `ieee_double`, `plos_double`, `report_single`, `report_double`). |
| `nrows` | int | No | `1` | Grid row count. Default figure height scales with row count. |
| `ncols` | int | No | `len(panels)` | Grid column count. |
| `height_mm` | number | No | preset default (`84` if 1×3+) | Explicit figure height in millimeters. |
| `width_ratios` | array[number] | No | auto | Length `ncols`. When omitted on 1-row multi-panel layouts, panels with colorbars/heatmaps get slightly extra width automatically. |
| `dpi` | int | No | preset (`300`) | Enforced `>= 300` for raster formats. |
| `formats` | array[string] | No | `["png","svg","pdf"]` | Final verification requires PNG, SVG and PDF. Optional extra formats include `tif`, `tiff`, `jpg`. |
| `prefer_cjk` | bool | No | auto-detect | Prioritizes installed CJK font when job contains Chinese characters. |

## 2. `source` Object

| Key | Type | Required | Notes |
|---|---|---|---|
| `path` | string | **Yes** | Path to `.csv`, `.tsv`, `.json`, `.jsonl`, `.db`/`.sqlite`/`.sqlite3` (optional `.xlsx`/`.parquet` if engine installed). CSV tries `utf-8-sig`, `utf-8`, `gb18030`, `latin-1`. |
| `table` | string | SQLite (if no `sql`) | Table name (also optional sheet name for Excel). SQLite opens strictly read-only (`?mode=ro` + `PRAGMA query_only = ON`). |
| `sql` | string | No | Read-only `SELECT` query (e.g. `JOIN` across tables). Overrides `table`. |
| `filter_query` | string | No | Pandas `.query(...)` string applied before plotting; both `raw_rows` and `effective_rows` are recorded. |
| `source_label` | string | No | Human-readable label shown in the caption. |
| `hygiene_note` | string | No | Disclosure sentence appended to caption (e.g. exact duplicates retained). |

## 3. Common Panel Fields

- `archetype` (**required**): one of the 6 names below.
- `panel_id` (optional, default `"A"`, `"B"`, ...): bold corner label (shown when `len(panels) > 1`).
- `title` (optional): left-aligned panel title.
- `panel_filter` (optional): `{"col": "<column>", "value": "<match>"}` equality facet filter (string-compared).
- `filter_query` (optional): per-panel pandas `.query(...)` filter.

## 4. Per-Archetype Panel Keys

### `distribution_compare`
Box (when min group `n >= 5`) + deterministic jittered points + mean ± error diamond + assumption-gated omnibus & adjusted pairwise brackets.
- **Required**: `group_col`, `value_col`
- **Optional**: `group_order` (list), `y_unit`, `x_label`, `y_label`, `error_type` (`"ci95"` | `"se"` | `"sd"`, default `"ci95"`), `yscale` (`"linear"` | `"log"`), `show_significance` (bool, default `true`), `seed` (int, default `42`).

### `scatter_regression`
Scatter with optional Okabe-Ito groups (+ distinct markers) OR `cividis` continuous colorbar + OLS fit. When `xscale="log"` and `yscale="linear"`, OLS is fit on `log10(x)`. When `fit_per_group=true` and `fit_line=true`, draws per-group OLS lines plus a dotted grey pooled OLS reference and flags Simpson's paradox sign reversals. Both pooled and group fits follow the same transform. Nonpositive or nonfinite log-axis inputs are rejected before sampling. Setting `fit_line=false` suppresses all regression lines.
- **Required**: `x_col`, `y_col`
- **Optional**: `group_col`, `color_col`, `color_label`, `color_unit`, `x_unit`, `y_unit`, `x_label`, `y_label`, `fit_line` (bool, default `true`), `fit_per_group` (bool, default `false`), `xscale` (`"linear"` | `"log"`), `yscale` (`"linear"` | `"log"`), `sample_n` (int, explicit deterministic subset; stats still computed on full source), `seed` (int, default `42`).

### `correlation_heatmap`
Square-cell `RdBu_r` `[-1, 1]` annotated correlation matrix (cell font/precision adapts automatically to rendered cell width).
- **Required**: `feature_cols` (list of column names)
- **Optional**: `method` (`"pearson"` | `"spearman"`, default `"pearson"`), `short_labels` (either `{"col": "Label"}` dict **or** same-length list `["Label1", ...]`). An unequal list length triggers a warning and falls back to original names. Cell text may be omitted at small sizes and is omitted above 20 features. Check `visible_cell_labels`.

### `timeseries_trend`
Ordered/datetime line chart with distinct color + marker + linestyle + shaded error band.
- **Required**: `time_col`, `value_col`
- **Optional**: `group_col`, `x_unit`, `y_unit`, `x_label`, `y_label`, `error_type` (`"ci95"` | `"sd"` | `"se"` | `"none"`, default `"ci95"`).

### `bar_summary`
Sorted bar chart with **enforced zero baseline** and hatch patterns. Note the key is `cat_col` (not `group_col`).
- **Required**: `cat_col`
- **Optional**: `value_col` (omit or set `agg="count"` for category counts), `agg` (`"mean"` | `"median"` | `"sum"` | `"count"`, default `"mean"`), `error_type` (`"ci95"` | `"sd"` | `"se"` | `"none"`, default `"ci95"`), `horizontal` (bool, default `true`), `top_k` (int, default `10`), `y_unit`, `x_label`, `y_label`.

### `multivariate_profile`
Standardized `(x - mean) / SD` feature profile or pure-NumPy PCA biplot (balanced top loadings across `|PC1|`, `|PC2|`, and norm).
- **Required**: `feature_cols` (list of column names)
- **Optional**: `group_col`, `mode` (`"zscore_profile"` | `"pca_biplot"`, default `"zscore_profile"`), `short_labels` (dict **or** same-length list).

## 5. Minimal SQLite + 2-Panel Example

```json
{
  "figure_id": "Figure 1",
  "title": "Example SQLite JOIN Multi-Panel",
  "journal_preset": "nature_double",
  "nrows": 1,
  "ncols": 2,
  "out_stem": "/app/output/figures/fig1",
  "source": {
    "path": "/input/study.sqlite",
    "sql": "SELECT s.group_name, c.x, c.y FROM samples s JOIN chem c ON s.id = c.id",
    "source_label": "study.sqlite (JOIN samples+chem)"
  },
  "panels": [
    {
      "panel_id": "A",
      "archetype": "scatter_regression",
      "x_col": "x", "y_col": "y", "group_col": "group_name",
      "fit_line": true, "fit_per_group": true,
      "title": "Stratified vs. Pooled Slope"
    },
    {
      "panel_id": "B",
      "archetype": "bar_summary",
      "cat_col": "group_name", "value_col": "y", "agg": "mean",
      "horizontal": false, "title": "Mean y by Group"
    }
  ]
}
```
