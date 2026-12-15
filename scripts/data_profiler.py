#!/usr/bin/env python3
"""Stage 1: Forensic data profiler for CSV, TSV, JSON/JSONL, Excel, and SQLite inputs.

Performs read-only inspection without mutating source files:
- Exact SHA-256 provenance, raw header & sample row snapshots;
- SQLite schema/table/foreign-key discovery + reproducible logged read-only SQL execution;
- Exact duplicate row detection with 0-based indices;
- Missing values, sentinel codes (-999, NA, ?), mixed-type token detection;
- Numeric descriptive stats (mean, SD, SE, 95% CI, median, IQR, MAD, skewness, IQR & MAD outliers);
- Normality (Shapiro-Wilk) & homoscedasticity (Levene) assumption checks when scipy is installed;
- Scale disparity ratio detection (>10x / >100x) and pairwise Pearson/Spearman correlations;
- Structured anomaly log (never silently modifies or hides issues).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

try:
    from scipy import stats as scipy_stats
except Exception:  # pragma: no cover
    scipy_stats = None

SENTINEL_STRINGS = {"na", "n/a", "nan", "null", "none", "?", "-", "--", "missing", "unknown", ""}
SENTINEL_NUMBERS = {-999.0, -9999.0, 9999.0, 99999.0, -99999.0}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _clean_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, 8)
    except Exception:
        return None


def detect_encoding_and_delimiter(path: Path) -> Tuple[str, str]:
    sample_bytes = path.read_bytes()[:65536]
    chosen_enc = "utf-8"
    decoded = ""
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            decoded = sample_bytes.decode(enc)
            chosen_enc = enc
            break
        except UnicodeDecodeError:
            continue
    if path.suffix.lower() == ".tsv":
        return chosen_enc, "\t"
    try:
        dialect = csv.Sniffer().sniff(decoded[:8192], delimiters=",\t;|")
        return chosen_enc, dialect.delimiter
    except Exception:
        first_line = decoded.splitlines()[0] if decoded else ""
        if first_line.count("\t") > first_line.count(","):
            return chosen_enc, "\t"
        if first_line.count(";") > first_line.count(","):
            return chosen_enc, ";"
        return chosen_enc, ","


def _t_critical_95(df: int) -> float:
    if df <= 0:
        return 1.959964
    if scipy_stats is not None:
        return float(scipy_stats.t.ppf(0.975, df))
    # Accurate lookup/approximation fallback without scipy
    table = {
        1: 12.7062, 2: 4.3027, 3: 3.1824, 4: 2.7764, 5: 2.5706,
        6: 2.4469, 7: 2.3646, 8: 2.3060, 9: 2.2622, 10: 2.2281,
        15: 2.1314, 20: 2.0860, 30: 2.0423, 60: 2.0003, 120: 1.9799,
    }
    if df in table:
        return table[df]
    return 1.959964 + 2.37 / df + 5.2 / (df * df)


def _compute_numeric_stats(series: pd.Series) -> Dict[str, Any]:
    clean = pd.to_numeric(series, errors="coerce").dropna().to_numpy(dtype=float)
    n = int(clean.size)
    if n == 0:
        return {"n_valid": 0}
    mean = float(np.mean(clean))
    sd = float(np.std(clean, ddof=1)) if n > 1 else 0.0
    se = sd / math.sqrt(n) if n > 1 else 0.0
    t_crit = _t_critical_95(n - 1) if n > 1 else 0.0
    q25, med, q75 = [float(x) for x in np.percentile(clean, [25, 50, 75])]
    iqr = q75 - q25
    mad = float(np.median(np.abs(clean - med)))

    # Outliers: Tukey 1.5x IQR and modified Z-score (> 3.5)
    iqr_low = q25 - 1.5 * iqr
    iqr_high = q75 + 1.5 * iqr
    iqr_outliers = int(np.sum((clean < iqr_low) | (clean > iqr_high))) if iqr > 0 else 0

    if mad > 0:
        mod_z = 0.67448975 * (clean - med) / mad
        mad_outliers = int(np.sum(np.abs(mod_z) > 3.5))
    else:
        mad_outliers = 0

    # Sample skewness
    if n >= 3 and sd > 0:
        skew = float(np.mean(((clean - mean) / sd) ** 3))
    else:
        skew = 0.0

    # Shapiro-Wilk normality check
    shapiro_info: Dict[str, Any] = {"tested": False}
    if scipy_stats is not None and 3 <= n <= 5000 and sd > 0:
        try:
            w_stat, p_val = scipy_stats.shapiro(clean)
            shapiro_info = {
                "tested": True,
                "w_statistic": _clean_float(w_stat),
                "p_value": _clean_float(p_val),
                "normal_at_0_05": bool(p_val >= 0.05),
            }
        except Exception as exc:
            shapiro_info = {"tested": False, "note": str(exc)}
    elif n > 5000:
        shapiro_info = {"tested": False, "note": "n > 5000; evaluate skewness/QQ plot directly"}
    elif scipy_stats is None:
        shapiro_info = {"tested": False, "note": "scipy not installed; using skewness heuristic"}

    sentinel_num_hits = {
        str(int(s)): int(np.sum(clean == s))
        for s in SENTINEL_NUMBERS
        if int(np.sum(clean == s)) > 0
    }

    return {
        "n_valid": n,
        "min": _clean_float(np.min(clean)),
        "q25": _clean_float(q25),
        "median": _clean_float(med),
        "q75": _clean_float(q75),
        "max": _clean_float(np.max(clean)),
        "range": _clean_float(np.max(clean) - np.min(clean)),
        "mean": _clean_float(mean),
        "sd": _clean_float(sd),
        "se": _clean_float(se),
        "ci95_low": _clean_float(mean - t_crit * se) if n > 1 else _clean_float(mean),
        "ci95_high": _clean_float(mean + t_crit * se) if n > 1 else _clean_float(mean),
        "iqr": _clean_float(iqr),
        "mad": _clean_float(mad),
        "skewness": _clean_float(skew),
        "zero_count": int(np.sum(clean == 0.0)),
        "negative_count": int(np.sum(clean < 0.0)),
        "iqr_outlier_count": iqr_outliers,
        "mad_outlier_count": mad_outliers,
        "shapiro_wilk": shapiro_info,
        "sentinel_number_hits": sentinel_num_hits,
    }


def _infer_column_profile(df: pd.DataFrame, col: str, anomalies: List[Dict[str, Any]]) -> Dict[str, Any]:
    s = df[col]
    n_total = int(len(s))
    null_mask = s.isna()
    missing_count = int(null_mask.sum())
    missing_pct = round(100.0 * missing_count / n_total, 4) if n_total > 0 else 0.0
    non_null = s[~null_mask]
    n_unique = int(non_null.nunique(dropna=True))

    col_info: Dict[str, Any] = {
        "name": str(col),
        "raw_dtype": str(s.dtype),
        "missing_count": missing_count,
        "missing_pct": missing_pct,
        "n_unique": n_unique,
        "cardinality_ratio": round(n_unique / len(non_null), 4) if len(non_null) > 0 else 0.0,
        "mixed_type_flag": False,
        "sentinel_string_hits": {},
        "inferred_semantic_type": "unknown",
    }

    if missing_count > 0:
        anomalies.append(
            {
                "severity": "warning" if missing_pct < 20 else "critical",
                "code": "MISSING_VALUES",
                "column": str(col),
                "detail": f"{missing_count}/{n_total} ({missing_pct:.2f}%) values are missing/NaN.",
                "recommended_action": "Disclose missing count explicitly; do not silently impute or drop without logging in cleaning_rules.",
            }
        )

    if len(non_null) == 0:
        col_info["inferred_semantic_type"] = "all_null"
        return col_info
    if n_unique == 1:
        col_info["inferred_semantic_type"] = "constant"
        col_info["constant_value"] = str(non_null.iloc[0])
        anomalies.append(
            {
                "severity": "info",
                "code": "CONSTANT_COLUMN",
                "column": str(col),
                "detail": f"Column has only 1 unique value ({non_null.iloc[0]!r}).",
                "recommended_action": "Exclude from variance/correlation axes; preserve as metadata/provenance if informative.",
            }
        )
        return col_info

    is_bool = pd.api.types.is_bool_dtype(s)
    is_numeric = pd.api.types.is_numeric_dtype(s) and not is_bool
    is_datetime = pd.api.types.is_datetime64_any_dtype(s)

    if is_bool:
        col_info["inferred_semantic_type"] = "boolean"
        col_info["value_counts"] = {str(k): int(v) for k, v in non_null.value_counts().items()}
        return col_info

    # Check string columns for sentinels, mixed numeric strings, or datetimes
    if not is_numeric and not is_datetime:
        str_vals = non_null.astype(str).str.strip()
        lower_vals = str_vals.str.lower()
        sent_hits = {
            tok: int((lower_vals == tok).sum())
            for tok in SENTINEL_STRINGS
            if int((lower_vals == tok).sum()) > 0
        }
        col_info["sentinel_string_hits"] = sent_hits
        if sent_hits:
            anomalies.append(
                {
                    "severity": "warning",
                    "code": "SENTINEL_STRINGS",
                    "column": str(col),
                    "detail": f"String sentinel placeholders detected: {sent_hits}",
                    "recommended_action": "Treat explicit placeholders as missing only after documenting rule in cleaning_rules.",
                }
            )

        # Test numeric coercion on object column
        coerced = pd.to_numeric(str_vals, errors="coerce")
        valid_num_ratio = float(coerced.notna().mean()) if len(coerced) > 0 else 0.0
        if 0.5 <= valid_num_ratio < 1.0:
            bad_tokens = sorted(set(str_vals[coerced.isna()].tolist()))[:10]
            col_info["mixed_type_flag"] = True
            col_info["non_numeric_samples"] = bad_tokens
            anomalies.append(
                {
                    "severity": "warning",
                    "code": "MIXED_NUMERIC_STRING_COLUMN",
                    "column": str(col),
                    "detail": f"{valid_num_ratio*100:.1f}% numeric values mixed with non-numeric tokens: {bad_tokens}",
                    "recommended_action": "Coerce to numeric into a working series and explicitly record excluded/invalid tokens.",
                }
            )
            num_stats = _compute_numeric_stats(coerced)
            col_info["numeric_stats"] = num_stats
            col_info["inferred_semantic_type"] = "continuous_numeric"
            if num_stats.get("sentinel_number_hits"):
                anomalies.append(
                    {
                        "severity": "warning",
                        "code": "SENTINEL_NUMERIC_VALUES",
                        "column": str(col),
                        "detail": f"Potential numeric sentinel codes found: {num_stats['sentinel_number_hits']}",
                        "recommended_action": "Verify against data dictionary whether values like -999/9999 represent missing codes.",
                    }
                )
            if num_stats.get("mad_outlier_count", 0) > 0:
                anomalies.append(
                    {
                        "severity": "info",
                        "code": "OUTLIERS_DETECTED",
                        "column": str(col),
                        "detail": (
                            f"Detected {num_stats['iqr_outlier_count']} Tukey IQR outliers and "
                            f"{num_stats['mad_outlier_count']} robust MAD-Z (>3.5) outliers."
                        ),
                        "recommended_action": "Do not silently drop outliers; display raw points or use robust median/IQR & Spearman alongside parametric summaries.",
                    }
                )
            return col_info
        elif valid_num_ratio == 1.0:
            is_numeric = True
            s = coerced
            non_null = coerced.dropna()

        # Test datetime parsing on non-numeric string column
        if not is_numeric:
            sample_dt = str_vals.iloc[: min(50, len(str_vals))]
            try:
                parsed_dt = pd.to_datetime(sample_dt, errors="coerce", format="mixed")
                if float(parsed_dt.notna().mean()) >= 0.85 and sample_dt.str.contains(r"[-/:T]").mean() >= 0.5:
                    full_dt = pd.to_datetime(str_vals, errors="coerce", format="mixed")
                    col_info["inferred_semantic_type"] = "datetime"
                    col_info["datetime_min"] = str(full_dt.min())
                    col_info["datetime_max"] = str(full_dt.max())
                    col_info["datetime_unparseable"] = int(full_dt.isna().sum())
                    return col_info
            except Exception:
                pass

    if is_datetime:
        col_info["inferred_semantic_type"] = "datetime"
        col_info["datetime_min"] = str(non_null.min())
        col_info["datetime_max"] = str(non_null.max())
        return col_info

    if is_numeric:
        num_stats = _compute_numeric_stats(s)
        col_info["numeric_stats"] = num_stats
        # Check if integer-like identifier or low-cardinality class label
        vals = pd.to_numeric(non_null, errors="coerce").dropna().to_numpy(dtype=float)
        all_int = bool(np.all(np.equal(np.mod(vals, 1), 0))) if vals.size > 0 else False
        col_lower = str(col).lower()
        if all_int and n_unique == len(non_null) and any(
            k in col_lower for k in ("id", "index", "idx", "row", "sample_no")
        ):
            col_info["inferred_semantic_type"] = "identifier"
        elif all_int and n_unique <= 10 and (
            any(k in col_lower for k in ("class", "label", "group", "type", "species", "target", "cluster", "grade"))
            or n_unique <= 5
        ):
            col_info["inferred_semantic_type"] = "discrete_categorical_candidate"
            vc = non_null.astype(int).value_counts()
            col_info["value_counts"] = {str(k): int(v) for k, v in vc.head(20).items()}
            min_g = int(vc.min())
            col_info["min_group_n"] = min_g
            if min_g < 5:
                anomalies.append(
                    {
                        "severity": "warning",
                        "code": "SMALL_GROUP_N",
                        "column": str(col),
                        "detail": f"Smallest group has n={min_g} (<5); avoid box/violin density plots and show individual points.",
                        "recommended_action": "Display raw observations explicitly and caution statistical power in caption.",
                    }
                )
        elif all_int and n_unique <= 20:
            col_info["inferred_semantic_type"] = "discrete_numeric"
        else:
            col_info["inferred_semantic_type"] = "continuous_numeric"

        if num_stats.get("sentinel_number_hits"):
            anomalies.append(
                {
                    "severity": "warning",
                    "code": "SENTINEL_NUMERIC_VALUES",
                    "column": str(col),
                    "detail": f"Potential numeric sentinel codes found: {num_stats['sentinel_number_hits']}",
                    "recommended_action": "Verify against data dictionary whether values like -999/9999 represent missing codes.",
                }
            )
        if num_stats.get("mad_outlier_count", 0) > 0:
            anomalies.append(
                {
                    "severity": "info",
                    "code": "OUTLIERS_DETECTED",
                    "column": str(col),
                    "detail": (
                        f"Detected {num_stats['iqr_outlier_count']} Tukey IQR outliers and "
                        f"{num_stats['mad_outlier_count']} robust MAD-Z (>3.5) outliers."
                    ),
                    "recommended_action": "Do not silently drop outliers; display raw points or use robust median/IQR & Spearman alongside parametric summaries.",
                }
            )
        return col_info

    # Categorical / text fallback
    vc = non_null.astype(str).value_counts()
    col_info["value_counts"] = {str(k): int(v) for k, v in vc.head(20).items()}
    min_g = int(vc.min()) if len(vc) > 0 else 0
    col_info["min_group_n"] = min_g

    if n_unique == len(non_null) and len(non_null) > 20:
        col_info["inferred_semantic_type"] = "identifier_or_free_text"
    elif n_unique <= 30 or col_info["cardinality_ratio"] < 0.2:
        col_info["inferred_semantic_type"] = "categorical"
        if n_unique > 8:
            anomalies.append(
                {
                    "severity": "warning",
                    "code": "HIGH_CARDINALITY_CATEGORY",
                    "column": str(col),
                    "detail": f"Categorical column has {n_unique} levels (>8 hue limit).",
                    "recommended_action": "Use sorted horizontal layout, Top-K + Other aggregation, or small-multiples faceting instead of >8 hue colors.",
                }
            )
        if min_g < 5:
            anomalies.append(
                {
                    "severity": "warning",
                    "code": "SMALL_GROUP_N",
                    "column": str(col),
                    "detail": f"Smallest category has n={min_g} (<5).",
                    "recommended_action": "Plot individual points and disclose small group size in caption.",
                }
            )
    else:
        col_info["inferred_semantic_type"] = "text"

    return col_info


def profile_dataframe(
    df: pd.DataFrame,
    source_name: str,
    provenance: Dict[str, Any],
) -> Dict[str, Any]:
    anomalies: List[Dict[str, Any]] = []
    n_rows, n_cols = int(df.shape[0]), int(df.shape[1])

    # Exact duplicate analysis
    dup_mask = df.duplicated(keep=False)
    dup_extra_mask = df.duplicated(keep="first")
    dup_extra_count = int(dup_extra_mask.sum())
    dup_total_involved = int(dup_mask.sum())
    dup_indices = [int(i) for i in np.where(dup_extra_mask.to_numpy())[0][:30]]

    if dup_extra_count > 0:
        anomalies.append(
            {
                "severity": "warning",
                "code": "EXACT_DUPLICATES",
                "column": "__all_columns__",
                "detail": (
                    f"Found {dup_extra_count} exact duplicate rows ({dup_total_involved} rows involved in duplicate groups) "
                    f"out of {n_rows} total rows. Sample duplicate indices (0-based): {dup_indices[:10]}."
                ),
                "recommended_action": (
                    "Never silently drop duplicates; retain full raw snapshot by default unless task mandates deduplication, "
                    "and run a raw vs. deduplicated sensitivity check."
                ),
            }
        )

    # Check Chinese/non-ASCII column names
    non_ascii_cols = [str(c) for c in df.columns if any(ord(ch) > 127 for ch in str(c))]
    if non_ascii_cols:
        anomalies.append(
            {
                "severity": "info",
                "code": "NON_ASCII_COLUMN_NAMES",
                "column": ", ".join(non_ascii_cols[:10]),
                "detail": f"{len(non_ascii_cols)} column name(s) contain non-ASCII/Unicode characters.",
                "recommended_action": "Verify CJK/Unicode font availability via pub_plot_kit.configure_pub_style before rendering.",
            }
        )

    columns_profile: List[Dict[str, Any]] = []
    for col in df.columns:
        columns_profile.append(_infer_column_profile(df, col, anomalies))

    # Scale disparity across continuous numeric columns
    cont_cols = [
        c
        for c in columns_profile
        if c["inferred_semantic_type"] in ("continuous_numeric", "discrete_numeric")
        and c.get("numeric_stats", {}).get("range") is not None
        and c["numeric_stats"]["range"] > 0
    ]
    scale_disparity: Dict[str, Any] = {"evaluated": False}
    if len(cont_cols) >= 2:
        ranges = {c["name"]: c["numeric_stats"]["range"] for c in cont_cols}
        max_col = max(ranges, key=ranges.get)  # type: ignore[arg-type]
        min_col = min(ranges, key=ranges.get)  # type: ignore[arg-type]
        ratio = ranges[max_col] / ranges[min_col] if ranges[min_col] > 0 else float("inf")
        scale_disparity = {
            "evaluated": True,
            "max_range_col": max_col,
            "max_range": _clean_float(ranges[max_col]),
            "min_range_col": min_col,
            "min_range": _clean_float(ranges[min_col]),
            "range_ratio": _clean_float(ratio),
            "needs_scaling_for_multifeature": bool(ratio >= 10.0),
        }
        if ratio >= 10.0:
            anomalies.append(
                {
                    "severity": "warning" if ratio < 100 else "critical",
                    "code": "MULTI_ORDER_SCALE_DISPARITY",
                    "column": f"{max_col} vs {min_col}",
                    "detail": (
                        f"Numeric feature ranges differ by {ratio:.1f}x "
                        f"({max_col}: {ranges[max_col]:.4g} vs {min_col}: {ranges[min_col]:.4g})."
                    ),
                    "recommended_action": "Never plot unscaled features on one shared y-axis; use z-score standardization, log scaling, or faceted independent axes.",
                }
            )

    # Top pairwise correlations among numeric columns
    top_correlations: List[Dict[str, Any]] = []
    num_col_names = [c["name"] for c in cont_cols[:25]]
    if len(num_col_names) >= 2:
        num_df = df[num_col_names].apply(pd.to_numeric, errors="coerce")
        pairs: List[Dict[str, Any]] = []
        for i in range(len(num_col_names)):
            for j in range(i + 1, len(num_col_names)):
                c1, c2 = num_col_names[i], num_col_names[j]
                pair_df = num_df[[c1, c2]].dropna()
                if len(pair_df) < 4:
                    continue
                x, y = pair_df[c1].to_numpy(dtype=float), pair_df[c2].to_numpy(dtype=float)
                if np.std(x) == 0 or np.std(y) == 0:
                    continue
                if scipy_stats is not None:
                    pr, pp = scipy_stats.pearsonr(x, y)
                    sr, sp = scipy_stats.spearmanr(x, y)
                else:
                    pr = float(np.corrcoef(x, y)[0, 1])
                    pp = None
                    rx = pd.Series(x).rank().to_numpy()
                    ry = pd.Series(y).rank().to_numpy()
                    sr = float(np.corrcoef(rx, ry)[0, 1])
                    sp = None
                pairs.append(
                    {
                        "col_x": c1,
                        "col_y": c2,
                        "n": int(len(pair_df)),
                        "pearson_r": _clean_float(pr),
                        "pearson_p": _clean_float(pp),
                        "spearman_rho": _clean_float(sr),
                        "spearman_p": _clean_float(sp),
                    }
                )
        pairs.sort(key=lambda d: abs(d["pearson_r"] or 0.0), reverse=True)
        top_correlations = pairs[:15]

    # Group homoscedasticity check for candidate grouping columns (2..10 levels)
    group_cols = [
        c["name"]
        for c in columns_profile
        if c["inferred_semantic_type"] in ("categorical", "discrete_categorical_candidate", "boolean")
        and 2 <= c["n_unique"] <= 10
    ]
    group_assumptions: Dict[str, Any] = {}
    if group_cols and num_col_names and scipy_stats is not None:
        gcol = group_cols[0]
        g_res: Dict[str, Any] = {"group_column": gcol, "features": {}}
        for ncol in num_col_names[:15]:
            sub = df[[gcol, ncol]].dropna()
            groups = [
                pd.to_numeric(grp[ncol], errors="coerce").dropna().to_numpy(dtype=float)
                for _, grp in sub.groupby(gcol)
            ]
            groups = [g for g in groups if g.size >= 3]
            if len(groups) < 2:
                continue
            try:
                lev_stat, lev_p = scipy_stats.levene(*groups, center="median")
            except Exception:
                lev_stat, lev_p = None, None
            normal_flags = []
            for g in groups:
                if 3 <= g.size <= 5000 and np.std(g) > 0:
                    _, sp_p = scipy_stats.shapiro(g)
                    normal_flags.append(bool(sp_p >= 0.05))
            g_res["features"][ncol] = {
                "n_groups": len(groups),
                "group_sizes": [int(g.size) for g in groups],
                "all_groups_normal_shapiro": all(normal_flags) if normal_flags else None,
                "levene_stat": _clean_float(lev_stat),
                "levene_p": _clean_float(lev_p),
                "equal_variance_at_0_05": bool(lev_p >= 0.05) if lev_p is not None else None,
            }
        group_assumptions = g_res

    # Wide vs long heuristic
    wide_hint = "wide" if len(cont_cols) >= 4 else "long_or_compact"

    # Snapshot first 3 rows safely serialized
    sample_rows = json.loads(df.head(3).to_json(orient="records", date_format="iso"))

    return {
        "source_name": source_name,
        "provenance": provenance,
        "shape": {"n_rows": n_rows, "n_cols": n_cols},
        "columns_raw_order": [str(c) for c in df.columns],
        "table_layout_hint": wide_hint,
        "duplicates": {
            "exact_duplicate_extra_rows": dup_extra_count,
            "rows_involved_in_duplicates": dup_total_involved,
            "unique_rows": n_rows - dup_extra_count,
            "duplicate_fraction": round(dup_extra_count / n_rows, 6) if n_rows > 0 else 0.0,
            "sample_duplicate_indices_0based": dup_indices,
        },
        "sample_rows_head3": sample_rows,
        "columns": columns_profile,
        "scale_disparity": scale_disparity,
        "top_correlations": top_correlations,
        "group_assumptions": group_assumptions,
        "anomalies": anomalies,
    }


def run_logged_sql(
    db_path: Path,
    sql: str,
    sql_log_path: Optional[Path] = None,
    save_csv_path: Optional[Path] = None,
) -> Tuple[Optional[pd.DataFrame], Dict[str, Any]]:
    """Execute a strictly read-only SQL query against SQLite and record full audit log."""
    t0 = time.perf_counter()
    entry: Dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "database": str(db_path),
        "database_sha256": sha256_file(db_path) if db_path.is_file() else None,
        "sql": sql,
        "status": "ok",
        "rows_returned": 0,
        "columns": [],
        "duration_ms": 0.0,
        "output_csv": str(save_csv_path) if save_csv_path else None,
        "output_sha256": None,
        "error": None,
    }
    df: Optional[pd.DataFrame] = None
    try:
        uri = f"file:{db_path.resolve().as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        try:
            df = pd.read_sql_query(sql, conn)
        finally:
            conn.close()
        entry["rows_returned"] = int(len(df))
        entry["columns"] = [str(c) for c in df.columns]
        if save_csv_path is not None:
            save_csv_path.parent.mkdir(parents=True, exist_ok=True)
            df.to_csv(save_csv_path, index=False, encoding="utf-8")
            entry["output_sha256"] = sha256_file(save_csv_path)
        else:
            entry["output_sha256"] = sha256_text(df.to_csv(index=False))
    except Exception as exc:
        entry["status"] = "failed"
        entry["error"] = str(exc)
    finally:
        entry["duration_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)

    if sql_log_path is not None:
        sql_log_path.parent.mkdir(parents=True, exist_ok=True)
        existing: List[Dict[str, Any]] = []
        if sql_log_path.is_file():
            try:
                existing = json.loads(sql_log_path.read_text(encoding="utf-8"))
                if not isinstance(existing, list):
                    existing = [existing]
            except Exception:
                existing = []
        existing.append(entry)
        sql_log_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return df, entry


def profile_input_path(
    input_path: Path,
    table: Optional[str] = None,
    sql: Optional[str] = None,
    sql_log: Optional[Path] = None,
    sql_csv_out: Optional[Path] = None,
) -> Dict[str, Any]:
    if not input_path.is_file():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    ext = input_path.suffix.lower()
    file_hash = sha256_file(input_path)
    file_size = input_path.stat().st_size

    result: Dict[str, Any] = {
        "schema_version": "1.0",
        "profiled_at_utc": datetime.now(timezone.utc).isoformat(),
        "input_path": str(input_path),
        "sha256": file_hash,
        "size_bytes": file_size,
        "format": ext.lstrip("."),
        "tables": [],
        "sql_execution": None,
    }

    if ext in (".db", ".sqlite", ".sqlite3"):
        result["format"] = "sqlite"
        uri = f"file:{input_path.resolve().as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        try:
            cur = conn.cursor()
            objects = cur.execute(
                "SELECT type, name, sql FROM sqlite_master WHERE type IN ('table', 'view') "
                "AND name NOT LIKE 'sqlite_%' ORDER BY type, name"
            ).fetchall()
            schema_summary = []
            for obj_type, name, ddl in objects:
                quoted = '"' + name.replace('"', '""') + '"'
                cols_info = cur.execute(f"PRAGMA table_info({quoted})").fetchall()
                fks = cur.execute(f"PRAGMA foreign_key_list({quoted})").fetchall()
                schema_summary.append(
                    {
                        "type": obj_type,
                        "name": name,
                        "ddl": ddl,
                        "columns": [
                            {"cid": r[0], "name": r[1], "type": r[2], "notnull": bool(r[3]), "pk": bool(r[5])}
                            for r in cols_info
                        ],
                        "foreign_keys": [
                            {"table": fk[2], "from": fk[3], "to": fk[4]} for fk in fks
                        ],
                    }
                )
            result["sqlite_schema"] = schema_summary
            target_tables = [table] if table else [o[1] for o in objects if o[0] == "table"]
            for tbl in target_tables:
                quoted = '"' + tbl.replace('"', '""') + '"'
                df = pd.read_sql_query(f"SELECT * FROM {quoted}", conn)
                prov = {
                    "path": str(input_path),
                    "sha256": file_hash,
                    "format": "sqlite",
                    "table": tbl,
                }
                result["tables"].append(profile_dataframe(df, tbl, prov))
        finally:
            conn.close()

        if sql:
            q_df, q_entry = run_logged_sql(input_path, sql, sql_log_path=sql_log, save_csv_path=sql_csv_out)
            result["sql_execution"] = q_entry
            if q_df is not None:
                prov = {
                    "path": str(input_path),
                    "sha256": file_hash,
                    "format": "sqlite_query",
                    "sql": sql,
                }
                result["tables"].append(profile_dataframe(q_df, "sql_query_result", prov))
        return result

    if ext in (".csv", ".tsv", ".txt"):
        enc, delim = detect_encoding_and_delimiter(input_path)
        df = pd.read_csv(input_path, encoding=enc, sep=delim)
        prov = {
            "path": str(input_path),
            "sha256": file_hash,
            "format": "tsv" if delim == "\t" else "csv",
            "encoding": enc,
            "delimiter": delim,
        }
        result["tables"].append(profile_dataframe(df, input_path.stem, prov))
        return result

    if ext == ".json":
        raw = json.loads(input_path.read_text(encoding="utf-8-sig"))
        if isinstance(raw, list):
            df = pd.DataFrame(raw)
        elif isinstance(raw, dict):
            # Look for tabular list value
            list_keys = [k for k, v in raw.items() if isinstance(v, list) and v and isinstance(v[0], dict)]
            if list_keys:
                df = pd.DataFrame(raw[list_keys[0]])
            else:
                df = pd.json_normalize(raw)
        else:
            raise ValueError("Unsupported JSON root structure for tabular profiling.")
        prov = {"path": str(input_path), "sha256": file_hash, "format": "json"}
        result["tables"].append(profile_dataframe(df, input_path.stem, prov))
        return result

    if ext == ".jsonl":
        records = [json.loads(line) for line in input_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        df = pd.DataFrame(records)
        prov = {"path": str(input_path), "sha256": file_hash, "format": "jsonl"}
        result["tables"].append(profile_dataframe(df, input_path.stem, prov))
        return result

    if ext in (".xlsx", ".xls"):
        sheets = pd.read_excel(input_path, sheet_name=None)
        for sheet_name, df in sheets.items():
            if table and sheet_name != table:
                continue
            prov = {"path": str(input_path), "sha256": file_hash, "format": "excel", "sheet": sheet_name}
            result["tables"].append(profile_dataframe(df, str(sheet_name), prov))
        return result

    if ext == ".parquet":
        df = pd.read_parquet(input_path)
        prov = {"path": str(input_path), "sha256": file_hash, "format": "parquet"}
        result["tables"].append(profile_dataframe(df, input_path.stem, prov))
        return result

    raise ValueError(f"Unsupported file extension for tabular profiling: {ext}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 1: Forensic profiler for tabular & SQLite scientific data.")
    parser.add_argument("--input", required=True, help="Path to CSV/TSV/JSON/JSONL/Excel/Parquet/SQLite file.")
    parser.add_argument("--table", default=None, help="Optional specific SQLite table or Excel sheet name.")
    parser.add_argument("--sql", default=None, help="Optional read-only SQL query to run on a SQLite input.")
    parser.add_argument("--sql-log", default=None, help="Path to append SQL execution audit log JSON.")
    parser.add_argument("--sql-csv-out", default=None, help="Optional CSV path to save SQL query result.")
    parser.add_argument("--out", default=None, help="Path to write full data_profile.json.")
    args = parser.parse_args()

    profile = profile_input_path(
        input_path=Path(args.input),
        table=args.table,
        sql=args.sql,
        sql_log=Path(args.sql_log) if args.sql_log else None,
        sql_csv_out=Path(args.sql_csv_out) if args.sql_csv_out else None,
    )

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Concise stdout summary for agent context efficiency
    brief = {
        "input_path": profile["input_path"],
        "sha256": profile["sha256"],
        "format": profile["format"],
        "tables_profiled": [
            {
                "source_name": t["source_name"],
                "shape": t["shape"],
                "exact_duplicate_extra_rows": t["duplicates"]["exact_duplicate_extra_rows"],
                "scale_disparity_ratio": t["scale_disparity"].get("range_ratio"),
                "anomaly_count": len(t["anomalies"]),
                "anomaly_codes": sorted({a["code"] for a in t["anomalies"]}),
                "columns": [
                    {
                        "name": c["name"],
                        "type": c["inferred_semantic_type"],
                        "missing": c["missing_count"],
                        "n_unique": c["n_unique"],
                    }
                    for c in t["columns"]
                ],
            }
            for t in profile["tables"]
        ],
        "sql_execution": profile["sql_execution"],
        "profile_saved_to": args.out,
    }
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
