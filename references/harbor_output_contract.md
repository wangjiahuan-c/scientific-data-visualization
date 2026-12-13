# Harbor Runtime Contract, Edge Cases & Reproducibility Protocol

## 1. Runtime Paths & Execution Discipline

When executed inside the Harbor evaluation harness:
- **Skill installation path**: `/skills/weekly-skill` (resolve dynamically via script location or `SKILL_DIR` fallback).
- **Inputs**: `/input/case.json`, `/input/task.md` (or `./task.md`), plus any data files / SQLite databases under `/input/` and `environment/resources.yaml`.
- **Scratch workspace**: `/app/work` (store intermediate profiles, plans, SQL logs, audit reports).
- **Final deliverables**: `/app/output` — MUST include:
  - `/app/output/result.json` containing `case_id` and **every required field** specified in `output_contract` (from `/input/case.json` or `task.md`), plus honest `status`, `sources`, `anomalies`, `uncertainty`, and `change_records`.
  - Final figures in BOTH vector (`.svg` / `.pdf`) and raster (`.png`, $\ge 300\text{ dpi}$) formats, plus their `.spec.json` metadata and standalone captions.
  - Standalone reproducible Python script(s) (e.g., `/app/output/reproduce_figures.py`) that re-run cleanly from `/input` to reproduce all figures and numeric tables.
  - Summary statistical tables (`.csv` / `.json`), cleaning rules log, and SQL query log (when SQLite inputs exist).

### Early-Checkpoint Discipline (Budget Protection)
Execution budget is **64 requests / 900 seconds**. Always:
1. Run `inspect_case.py --init-checkpoint` on Turn 1 to lock in exact `case_id` and `output_contract` schema.
2. Produce a clean, verified initial deliverable early (by Turn 6–8), then refine panels/annotations incrementally — never wait until the final turn to write `/app/output/result.json`.

---

## 2. Mandatory Ground-Truth & Honesty Rules

1. **Read Actual Files First**: Never assume column names, row counts, units, dataset variants, or table schemas from a dataset's name or domain label. Always inspect the actual files under `/input/` and SQLite `sqlite_master` / `PRAGMA table_info`.
2. **Preserve Source Provenance Verbatim**: Record exact file paths, SHA-256 checksums, and any explicit source/variant metadata (e.g., dataset version or explicit variant identifier found in README/JSON/DB metadata tables).
3. **Never Silently Modify Data**:
   - **Exact Duplicates**: Report exact count and 0-based row indices. Keep raw data as primary unless the task explicitly mandates deduplication; when duplicates are substantial (e.g., $>1\%$ of rows), report a **sensitivity comparison** (raw vs. deduplicated summary statistics) in `anomalies` / `uncertainty` and the caption!
   - **Missing Values & Sentinels**: Report exact missing count and percentage per column; flag sentinel codes (`-999`, `9999`, `"NA"`, `"?"`, blank strings). Never silently impute or drop without logging affected row counts in `cleaning_rules`.
   - **Outliers**: Flag via both Tukey IQR ($1.5 \times \text{IQR}$) and robust modified Z-score ($|\text{MAD-Z}| > 3.5$). Never silently delete extreme points — retain them in plots (using robust box/Spearman summaries if needed) and disclose them explicitly.
   - **Mixed Types / Dirty Formatting**: Coerce non-numeric strings cleanly into a parsed working column while logging exact unparseable tokens and row indices; never crash or drop silently.
   - **SQLite Databases**: Always open **read-only** (`?mode=ro`), inspect ALL tables/views/foreign keys, log every SQL query executed + row counts + any failed queries (never hide SQL errors!).
   - **Missing Files / Partial Results / Environment Limits**: If an expected file, column, unit, or font is missing, set honest `status` (`partial` or `blocked` when critical inputs are missing; `completed` with explicit `anomalies` / `uncertainty` when recoverable) — NEVER fabricate missing scientific data, units, or software outputs.

---

## 3. End-to-End Reproducibility Checklist

Before finalizing `/app/output/result.json`, verify every item:
- [ ] Re-ran the delivered standalone script in `/app/output/` cleanly with a pinned random seed (`seed=42`) and confirmed exit code `0`.
- [ ] Executed `verify_and_audit.py` on every delivered figure and confirmed `status == "PASS"` (or resolved every `FAIL` and documented every residual `WARN`).
- [ ] Confirmed source-to-figure numeric consistency (`max_abs_diff <= 1e-6`).
- [ ] Confirmed zero-baseline compliance on all bar/area charts and explicit definitions on all error bars.
- [ ] Confirmed colorblind (Deuteranopia / Protanopia / Tritanopia) & grayscale readability checks.
- [ ] Confirmed all `output_contract` fields and `case_id` are present in `/app/output/result.json`, and every referenced file path exists under `/app/output/`.
- [ ] Confirmed zero credentials, tokens, or API keys exist in any output file.
