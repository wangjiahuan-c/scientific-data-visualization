# Minimal Invocation Example (Synthetic 3-Command Walkthrough)

> **Notice:** This walkthrough uses the 30-row synthetic toy file [`minimal_example_input.csv`](./minimal_example_input.csv) purely to illustrate the Skill's 3-step CLI interface and audited outputs. It is **not** a formal evaluation case or benchmark answer.

## 1. Input Data

[`minimal_example_input.csv`](./minimal_example_input.csv) contains 30 synthetic rows across 3 treatment groups (`Control`, `Low_Dose`, `High_Dose`) with:
- 1 intentional missing value (`S18` in `Low_Dose`, missing `response_u_ml`), and
- 1 intentional exact duplicate row (`S29` repeated in `High_Dose`).

## 2. End-to-End 3-Step Execution

```bash
SKILL_DIR="/skills/weekly-skill"   # or local repo root
WORK_DIR="/tmp/sciviz_v2_demo/work"
OUT_DIR="/tmp/sciviz_v2_demo/output"
mkdir -p "$WORK_DIR" "$OUT_DIR"

# Step 1: All-in-one forensic intake, profiling, dedup sensitivity & viz advising
python3 "$SKILL_DIR/scripts/case_intake_and_profile.py" \
  --input "$SKILL_DIR/examples/minimal_example_input.csv" \
  --work-dir "$WORK_DIR" \
  --output-dir "$OUT_DIR" \
  --journal nature_single

# Step 2: Publication figure + pre-save canvas audit + CVD proof + replay script
cat > "$WORK_DIR/plot_job.json" <<EOF
{
  "figure_id": "Example Figure 1",
  "title": "Synthetic Treatment Response Comparison (Minimal Example)",
  "journal_preset": "nature_single",
  "nrows": 1,
  "ncols": 1,
  "height_mm": 74.0,
  "out_stem": "$OUT_DIR/figures/example_fig1",
  "source": {
    "path": "$SKILL_DIR/examples/minimal_example_input.csv",
    "source_label": "minimal_example_input.csv (SYNTHETIC EXAMPLE, 30 raw rows)",
    "hygiene_note": "1 missing response_u_ml (S18) excluded; 1 exact duplicate row (S29) retained with raw-vs-dedup sensitivity disclosed."
  },
  "panels": [
    {
      "panel_id": "A",
      "archetype": "distribution_compare",
      "group_col": "treatment",
      "value_col": "response_u_ml",
      "group_order": ["Control", "Low_Dose", "High_Dose"],
      "y_unit": "U/mL",
      "x_label": "Treatment Group",
      "y_label": "Enzyme Response",
      "title": "Response Across Synthetic Treatments"
    }
  ]
}
EOF

python3 "$SKILL_DIR/scripts/sciviz_kit.py" \
  --job "$WORK_DIR/plot_job.json" \
  --emit-repro-script "$OUT_DIR/reproduce_figures.py"

# Step 3: Audit, deterministic contract packaging & final combined verification
python3 "$SKILL_DIR/scripts/audit_deliverables.py" \
  --spec "$OUT_DIR/figures/example_fig1.spec.json" \
  --out "$OUT_DIR/audit/visual_and_data_audit.json"

python3 "$SKILL_DIR/scripts/build_result_contract.py" \
  --intake "$WORK_DIR/intake_and_profile.json" \
  --spec "$OUT_DIR/figures/example_fig1.spec.json" \
  --audit "$OUT_DIR/audit/visual_and_data_audit.json" \
  --repro-script "$OUT_DIR/reproduce_figures.py" \
  --output-dir "$OUT_DIR"

python3 "$SKILL_DIR/scripts/audit_deliverables.py" \
  --spec "$OUT_DIR/figures/example_fig1.spec.json" \
  --result-json "$OUT_DIR/result.json" \
  --intake-json "$WORK_DIR/intake_and_profile.json" \
  --out "$OUT_DIR/audit/visual_and_data_audit.json"
```

## 3. Verified Illustrative Output

See [`example_output_summary.json`](./example_output_summary.json) (explicitly marked `"is_example": true`). Key verified measurements:
- Exact physical export: `89.0 mm × 74.0 mm` @ `300.0 dpi` PNG + `89.0 mm × 74.0 mm` TrueType PDF (`type3_detected: false`) + SVG (`20` editable `<text>` nodes).
- Pre-save live canvas audit: `0` text collisions, `0` clipped elements, `0` missing glyphs.
- Source-to-figure numeric recomputation: `6/6` group metrics verified with `max_abs_diff = 0.0`.
- WCAG 2.2 on-white contrast: `5.77:1`, `3.37:1`, `8.73:1` (all $\ge 3.0\text{:1}$); Machado Deuteranopia $\Delta E = 41.18$, Protanopia $\Delta E = 27.35$, Grayscale $\Delta L^* = 11.17$ + distinct markers (`o`, `s`, `^`).
