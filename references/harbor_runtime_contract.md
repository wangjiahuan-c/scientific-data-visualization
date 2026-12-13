# Harbor Runtime Contract, Honesty & Fast 5-Turn Execution Playbook

## 1. Standard Runtime Paths

- **Installed Skill**: `/skills/weekly-skill` (resolve dynamically with fallback to script directory).
- **Inputs (Read-Only)**: `/input/case.json`, `/input/task.md` (or `./task.md`), `/input/*` tabular files, data dictionaries, and SQLite databases; `environment/resources.yaml`.
- **Working Scratch**: `/app/work` (`intake_and_profile.json`, `viz_plan.json`, `sql_query_log.json`, `plot_job.json`).
- **Final Deliverables**: `/app/output`:
  - `/app/output/result.json` with exact `case_id` and **100% of `output_contract` fields** populated (non-null), plus `status`, `sources`, `anomalies`, `uncertainty`, `change_records`, `deliverables`.
  - `/app/output/figures/<name>.{png,svg,pdf,spec.json,caption.md}` + `*_cvd_proof.png`.
  - `/app/output/reproduce_figures.py` (deterministic, re-run verified exit code `0`).
  - `/app/output/tables/summary_statistics.csv` (and `sql_query_log.json` when SQLite used).
  - `/app/output/audit/visual_and_data_audit.json`.

---

## 2. Budget & Fast 5–7 Turn Discipline (64 Requests / 900 s)

Do NOT waste turns running fragmented scripts or hand-typing 150-line JSON files:
1. **Turn 1**: Run `case_intake_and_profile.py --input-dir /input --work-dir /app/work --output-dir /app/output --init-checkpoint` AND read `/input/case.json` + `/input/task.md`.
2. **Turn 2–3**: Write ONE clean `/app/output/reproduce_figures.py` (either importing `sciviz_kit` Python API directly for custom domain panels OR executing `sciviz_kit.run_plot_job`) and run it to produce PNG + SVG + PDF + `.spec.json` + `.caption.md` + `*_cvd_proof.png`.
3. **Turn 4**: Run `audit_deliverables.py` on all `.spec.json` files. If `overall_status == "FAIL"` or `canvas_audit` reports collisions/clipping/missing glyphs, fix immediately and re-run `reproduce_figures.py`.
4. **Turn 5**: Run `build_result_contract.py` to deterministically assemble `/app/output/result.json` + `/app/output/tables/summary_statistics.csv`, then run final `audit_deliverables.py --spec ... --result-json /app/output/result.json --intake-json /app/work/intake_and_profile.json --out /app/output/audit/visual_and_data_audit.json` to confirm `PASS`.

---

## 3. Non-Negotiable Ground-Truth & Honesty Guardrails

1. **Read Actual Files First**: Never infer column names, row counts, physical units, or dataset variant labels from generic names. Always inspect `/input/*` and SQLite metadata tables verbatim.
2. **Never Silently Mutate Data**: Keep raw data read-only (`?mode=ro` for SQLite). Never silently drop exact duplicates, missing values, sentinels, or outliers. Always disclose raw-vs-deduplicated sensitivity when duplicates exist.
3. **Cross-Source Consistency**: When both a CSV snapshot and a SQLite DB exist under `/input/`, verify row/column parity (`cross_source_parity` in `intake_and_profile.json`) and disclose any difference honestly.
4. **Honest Limits & Partial Results**: If an expected file, column, physical unit, or CJK font is missing, set honest `status` (`partial` / `blocked` if core inputs are absent; `completed` with explicit `anomalies`/`uncertainty` if recoverable). Never fabricate missing scientific data or benchmark scores.
5. **Zero Credentials**: Never write tokens, passwords, or API keys into any deliverable.
