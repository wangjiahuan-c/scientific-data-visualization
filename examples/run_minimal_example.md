# Minimal Invocation Example (Synthetic Demonstration)

> **Notice:** This walkthrough uses the synthetic 30-row toy file [`minimal_example_input.csv`](./minimal_example_input.csv) purely to illustrate the Skill's CLI interface, workflow, and output format. It is **not** a formal evaluation case or benchmark result.

## 1. Input Data

[`minimal_example_input.csv`](./minimal_example_input.csv) contains 30 rows across 3 synthetic treatment groups (`Control`, `Low_Dose`, `High_Dose`) with:
- 1 intentional missing value (`S18` in `Low_Dose`, missing `response_u_ml`), and
- 1 intentional exact duplicate row (`S29` repeated in `High_Dose`).

## 2. Step-by-Step Invocation

Set `SKILL_DIR` to the installed Skill directory (e.g., `/skills/weekly-skill` inside Harbor, or `.` locally):

```bash
SKILL_DIR=/skills/weekly-skill   # or local repo root
WORK_DIR=/tmp/sciviz_demo/work
OUT_DIR=/tmp/sciviz_demo/output
mkdir -p "$WORK_DIR" "$OUT_DIR"

# Stage 1: Forensic Data Profiling (detects 1 missing value + 1 exact duplicate automatically)
python3 "$SKILL_DIR/scripts/data_profiler.py" \
  --input "$SKILL_DIR/examples/minimal_example_input.csv" \
  --out "$WORK_DIR/profile.json"

# Stage 2: Chart Selection, Anti-Pattern Rejection & Statistical Plan
python3 "$SKILL_DIR/scripts/chart_advisor.py" \
  --profile "$WORK_DIR/profile.json" \
  --intent comparison \
  --group treatment \
  --y response_u_ml \
  --journal nature_single \
  --out "$WORK_DIR/viz_plan.json"

# Stage 3: Publication-Grade Figure Generation (PNG 300 dpi + SVG + PDF + spec + caption)
cat > "$WORK_DIR/plot_job.json" <<EOF
{
  "figure_id": "Example Figure 1",
  "title": "Synthetic Treatment Response Comparison (Minimal Example)",
  "journal_preset": "nature_single",
  "nrows": 1,
  "ncols": 1,
  "out_stem": "$OUT_DIR/example_fig1",
  "source": {
    "path": "$SKILL_DIR/examples/minimal_example_input.csv",
    "source_label": "minimal_example_input.csv (SYNTHETIC EXAMPLE, 30 raw rows)",
    "hygiene_note": "1 missing response_u_ml (S18) excluded; 1 exact duplicate row (S29) retained with explicit disclosure."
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

python3 "$SKILL_DIR/scripts/pub_plot_kit.py" --job "$WORK_DIR/plot_job.json"

# Stage 4: Automated Source-to-Figure Consistency, CVD/Grayscale & Export Audit
python3 "$SKILL_DIR/scripts/verify_and_audit.py" \
  --spec "$OUT_DIR/example_fig1.spec.json" \
  --source "$SKILL_DIR/examples/minimal_example_input.csv" \
  --out "$WORK_DIR/audit_report.json"
```

## 3. Illustrative Example Output

See [`example_output_summary.json`](./example_output_summary.json) (explicitly marked `"is_example": true`) for the verified output metadata, statistical summary (`Kruskal-Wallis H = 24.9, p = 3.91e-06`), source-to-figure numeric audit (`max_abs_diff = 0.0`), physical width verification (`91.0 mm` vs `89.0 mm` Nature single-column target at `300 dpi`), and colorblind/grayscale $\Delta E$ audit (`Deuteranopia min Delta-E = 55.69`, `Protanopia = 51.56`, redundant markers verified). The hash covers the packaged CSV bytes (CRLF). Line-ending conversion changes it. Physical dimensions reflect the local Python 3.12 / Matplotlib 3.11.2 environment and may vary with the renderer and fonts.
