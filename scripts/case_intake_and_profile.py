#!/usr/bin/env python3
"""Step 1 (All-in-One): Case intake, forensic tabular/SQLite profiling, raw-vs-dedup
sensitivity analysis, CSV-vs-SQLite parity check, chart/stat advising, and early checkpoint.

Replaces 3 separate CLI turns with a single deterministic command that writes full
machine-readable artifacts to --work-dir and prints a compact executive summary to stdout.
Strictly read-only on all input files and SQLite databases (?mode=ro).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import math
import platform
import re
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

SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = SKILL_ROOT / "templates"
ASSETS_DIR = SKILL_ROOT / "assets"

DATA_EXTENSIONS = {
    ".csv": "csv",
    ".tsv": "tsv",
    ".txt": "text",
    ".json": "json",
    ".jsonl": "jsonl",
    ".db": "sqlite",
    ".sqlite": "sqlite",
    ".sqlite3": "sqlite",
    ".xlsx": "excel",
    ".xls": "excel",
    ".parquet": "parquet",
    ".md": "markdown",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".pdf": "pdf",
}

TABULAR_KINDS = {"csv", "tsv", "json", "jsonl", "sqlite", "excel", "parquet"}
DOC_KINDS = {"markdown", "text", "yaml"}

SENTINEL_STRINGS = {
    "na", "n/a", "nan", "null", "none", "?", "-", "--", "missing", "unknown", "nd", "bdl", "",
}
SENTINEL_NUMBERS = {-999.0, -9999.0, 9999.0, 99999.0, -99999.0, -99.0}

CJK_FONT_CANDIDATES = [
    "Noto Sans CJK SC",
    "Noto Sans SC",
    "Source Han Sans SC",
    "Source Han Sans CN",
    "WenQuanYi Micro Hei",
    "WenQuanYi Zen Hei",
    "Microsoft YaHei",
    "SimHei",
    "PingFang SC",
    "Hiragino Sans GB",
    "STHeiti",
    "Droid Sans Fallback",
    "Arial Unicode MS",
]
LATIN_FONT_CANDIDATES = ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def read_text_safe(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "latin-1"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    return None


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


def _t_critical_95(df: int) -> float:
    if df <= 0:
        return 1.959964
    if scipy_stats is not None:
        return float(scipy_stats.t.ppf(0.975, df))
    table = {
        1: 12.7062, 2: 4.3027, 3: 3.1824, 4: 2.7764, 5: 2.5706,
        6: 2.4469, 7: 2.3646, 8: 2.3060, 9: 2.2622, 10: 2.2281,
        15: 2.1314, 20: 2.0860, 30: 2.0423, 60: 2.0003, 120: 1.9799,
    }
    return table.get(df, 1.959964 + 2.37 / df + 5.2 / (df * df))


def probe_python_stack() -> Dict[str, Optional[str]]:
    pkgs = ["numpy", "pandas", "scipy", "matplotlib", "seaborn", "PIL", "statsmodels", "sklearn", "openpyxl", "yaml"]
    versions: Dict[str, Optional[str]] = {
        "python": platform.python_version(),
        "sqlite3": sqlite3.sqlite_version,
    }
    for pkg in pkgs:
        if importlib.util.find_spec(pkg) is not None:
            try:
                mod = __import__(pkg)
                versions[pkg] = getattr(mod, "__version__", "installed")
            except Exception as exc:  # pragma: no cover
                versions[pkg] = f"import_error: {exc}"
        else:
            versions[pkg] = None
    return versions


def probe_fonts() -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "matplotlib_available": False,
        "cjk_fonts_found": [],
        "latin_fonts_found": [],
        "recommended_cjk_font": None,
        "recommended_latin_font": "DejaVu Sans",
        "total_ttf_fonts": 0,
    }
    if importlib.util.find_spec("matplotlib") is None:
        return out
    try:
        import matplotlib

        matplotlib.use("Agg")
        from matplotlib import font_manager

        names = sorted({f.name for f in font_manager.fontManager.ttflist})
        lower_map = {n.lower(): n for n in names}
        cjk_found: List[str] = []
        for cand in CJK_FONT_CANDIDATES:
            if cand.lower() in lower_map:
                cjk_found.append(lower_map[cand.lower()])
            else:
                for n in names:
                    if cand.lower() in n.lower() and n not in cjk_found:
                        cjk_found.append(n)
        latin_found = [lower_map[c.lower()] for c in LATIN_FONT_CANDIDATES if c.lower() in lower_map]
        out.update(
            {
                "matplotlib_available": True,
                "cjk_fonts_found": cjk_found,
                "latin_fonts_found": latin_found,
                "recommended_cjk_font": cjk_found[0] if cjk_found else None,
                "recommended_latin_font": latin_found[0] if latin_found else "DejaVu Sans",
                "total_ttf_fonts": len(names),
            }
        )
    except Exception as exc:
        out["font_probe_error"] = str(exc)
    return out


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

    iqr_outliers = int(np.sum((clean < q25 - 1.5 * iqr) | (clean > q75 + 1.5 * iqr))) if iqr > 0 else 0
    if mad > 0:
        mod_z = 0.67448975 * (clean - med) / mad
        mad_outliers = int(np.sum(np.abs(mod_z) > 3.5))
    else:
        mad_outliers = 0
    skew = float(np.mean(((clean - mean) / sd) ** 3)) if (n >= 3 and sd > 0) else 0.0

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
        shapiro_info = {"tested": False, "note": "n > 5000; assess skewness/QQ directly"}

    sentinel_hits = {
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
        "sentinel_number_hits": sentinel_hits,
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
                "recommended_action": "Disclose missingness explicitly; do not silently impute, drop, or bridge across gaps.",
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
                "detail": f"Single unique value ({non_null.iloc[0]!r}); preserve as provenance metadata if informative.",
                "recommended_action": "Exclude from variance/correlation axes; retain value in source notes.",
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

    if not is_numeric and not is_datetime:
        str_vals = non_null.astype(str).str.strip()
        lower_vals = str_vals.str.lower()
        sent_hits = {tok: int((lower_vals == tok).sum()) for tok in SENTINEL_STRINGS if int((lower_vals == tok).sum()) > 0}
        col_info["sentinel_string_hits"] = sent_hits
        if sent_hits:
            anomalies.append(
                {
                    "severity": "warning",
                    "code": "SENTINEL_STRINGS",
                    "column": str(col),
                    "detail": f"String sentinel/censored placeholders detected: {sent_hits}",
                    "recommended_action": "Distinguish censored/below-detection tokens from missingness; log rule explicitly.",
                }
            )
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
                    "detail": f"{valid_num_ratio*100:.1f}% numeric mixed with non-numeric tokens: {bad_tokens}",
                    "recommended_action": "Coerce into working numeric series while logging excluded/censored rows.",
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
                        "detail": f"Potential numeric sentinel codes: {num_stats['sentinel_number_hits']}",
                        "recommended_action": "Verify sentinel codes (-999/9999) against data dictionary before plotting.",
                    }
                )
            if num_stats.get("mad_outlier_count", 0) > 0:
                anomalies.append(
                    {
                        "severity": "info",
                        "code": "OUTLIERS_DETECTED",
                        "column": str(col),
                        "detail": f"{num_stats['iqr_outlier_count']} IQR outliers, {num_stats['mad_outlier_count']} MAD-Z (>3.5) outliers.",
                        "recommended_action": "Retain raw points; report robust median/IQR and Spearman alongside parametric stats.",
                    }
                )
            return col_info
        elif valid_num_ratio == 1.0:
            is_numeric = True
            s = coerced
            non_null = coerced.dropna()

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
        vals = pd.to_numeric(non_null, errors="coerce").dropna().to_numpy(dtype=float)
        all_int = bool(np.all(np.equal(np.mod(vals, 1), 0))) if vals.size > 0 else False
        col_lower = str(col).lower()
        if all_int and n_unique == len(non_null) and any(k in col_lower for k in ("id", "index", "idx", "row", "sample_no")):
            col_info["inferred_semantic_type"] = "identifier"
        elif all_int and n_unique <= 10 and (
            any(k in col_lower for k in ("class", "label", "group", "type", "species", "target", "cluster", "grade", "cultivar"))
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
                        "detail": f"Smallest group has n={min_g} (<5); show individual raw points and omit box/violin.",
                        "recommended_action": "Display raw observations with median/mean bar and disclose small-n limits.",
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
                    "detail": f"Potential numeric sentinel codes: {num_stats['sentinel_number_hits']}",
                    "recommended_action": "Verify against data dictionary before excluding.",
                }
            )
        if num_stats.get("mad_outlier_count", 0) > 0:
            anomalies.append(
                {
                    "severity": "info",
                    "code": "OUTLIERS_DETECTED",
                    "column": str(col),
                    "detail": f"{num_stats['iqr_outlier_count']} IQR outliers, {num_stats['mad_outlier_count']} MAD-Z (>3.5) outliers.",
                    "recommended_action": "Retain raw points; pair parametric summaries with robust median/IQR and Spearman.",
                }
            )
        return col_info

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
                    "detail": f"Category column has {n_unique} levels (>8 hue limit).",
                    "recommended_action": "Use sorted horizontal bar/dot layout with Top-K + Other or small-multiples.",
                }
            )
        if min_g < 5:
            anomalies.append(
                {
                    "severity": "warning",
                    "code": "SMALL_GROUP_N",
                    "column": str(col),
                    "detail": f"Smallest category has n={min_g} (<5).",
                    "recommended_action": "Plot individual points and disclose small-n limitation in caption.",
                }
            )
    else:
        col_info["inferred_semantic_type"] = "text"
    return col_info


def _compute_dedup_sensitivity(df: pd.DataFrame, numeric_cols: List[str]) -> Dict[str, Any]:
    """Compute exact raw vs. deduplicated summary and correlation sensitivity deltas."""
    dup_extra = int(df.duplicated(keep="first").sum())
    if dup_extra == 0 or not numeric_cols:
        return {"evaluated": False, "exact_duplicate_extra_rows": dup_extra}

    df_dedup = df.drop_duplicates(keep="first")
    col_deltas: Dict[str, Any] = {}
    max_rel_mean_pct = 0.0
    for col in numeric_cols[:15]:
        raw_v = pd.to_numeric(df[col], errors="coerce").dropna().to_numpy(dtype=float)
        ded_v = pd.to_numeric(df_dedup[col], errors="coerce").dropna().to_numpy(dtype=float)
        if raw_v.size < 2 or ded_v.size < 2:
            continue
        rm, dm = float(np.mean(raw_v)), float(np.mean(ded_v))
        rmed, dmed = float(np.median(raw_v)), float(np.median(ded_v))
        rsd, dsd = float(np.std(raw_v, ddof=1)), float(np.std(ded_v, ddof=1))
        rel_pct = abs(dm - rm) / abs(rm) * 100.0 if abs(rm) > 1e-12 else 0.0
        max_rel_mean_pct = max(max_rel_mean_pct, rel_pct)
        col_deltas[col] = {
            "raw_mean": round(rm, 6),
            "dedup_mean": round(dm, 6),
            "rel_mean_shift_pct": round(rel_pct, 4),
            "raw_median": round(rmed, 6),
            "dedup_median": round(dmed, 6),
            "raw_sd": round(rsd, 6),
            "dedup_sd": round(dsd, 6),
        }

    max_corr_shift = 0.0
    corr_shifts: List[Dict[str, Any]] = []
    if len(numeric_cols) >= 2:
        raw_num = df[numeric_cols[:12]].apply(pd.to_numeric, errors="coerce")
        ded_num = df_dedup[numeric_cols[:12]].apply(pd.to_numeric, errors="coerce")
        c_raw = raw_num.corr(method="pearson")
        c_ded = ded_num.corr(method="pearson")
        for i in range(len(c_raw.columns)):
            for j in range(i + 1, len(c_raw.columns)):
                c1, c2 = c_raw.columns[i], c_raw.columns[j]
                vr, vd = float(c_raw.iloc[i, j]), float(c_ded.iloc[i, j])
                if not (math.isnan(vr) or math.isnan(vd)):
                    shift = abs(vd - vr)
                    max_corr_shift = max(max_corr_shift, shift)
                    corr_shifts.append(
                        {"pair": f"{c1} vs {c2}", "raw_r": round(vr, 4), "dedup_r": round(vd, 4), "abs_diff": round(shift, 5)}
                    )
        corr_shifts.sort(key=lambda d: d["abs_diff"], reverse=True)

    return {
        "evaluated": True,
        "raw_rows": int(len(df)),
        "deduplicated_rows": int(len(df_dedup)),
        "exact_duplicate_extra_rows": dup_extra,
        "max_relative_mean_shift_pct": round(max_rel_mean_pct, 4),
        "max_pearson_r_shift": round(max_corr_shift, 5),
        "conclusion_sensitive": bool(max_rel_mean_pct > 2.0 or max_corr_shift > 0.03),
        "per_column": col_deltas,
        "top_correlation_shifts": corr_shifts[:5],
    }


def profile_dataframe(df: pd.DataFrame, source_name: str, provenance: Dict[str, Any]) -> Dict[str, Any]:
    anomalies: List[Dict[str, Any]] = []
    n_rows, n_cols = int(df.shape[0]), int(df.shape[1])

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
                    f"{dup_extra_count} exact duplicate extra rows ({dup_total_involved} rows in duplicate groups) "
                    f"out of {n_rows} rows. Sample 0-based indices: {dup_indices[:10]}."
                ),
                "recommended_action": "Retain full raw table as primary unless task mandates deduplication; disclose raw-vs-deduplicated sensitivity.",
            }
        )

    non_ascii_cols = [str(c) for c in df.columns if any(ord(ch) > 127 for ch in str(c))]
    if non_ascii_cols:
        anomalies.append(
            {
                "severity": "info",
                "code": "NON_ASCII_COLUMN_NAMES",
                "column": ", ".join(non_ascii_cols[:10]),
                "detail": f"{len(non_ascii_cols)} column name(s) contain non-ASCII/Unicode characters.",
                "recommended_action": "Confirm CJK font availability before plotting Chinese text; never emit tofu glyph boxes.",
            }
        )

    columns_profile = [_infer_column_profile(df, col, anomalies) for col in df.columns]
    cont_cols = [
        c for c in columns_profile
        if c["inferred_semantic_type"] in ("continuous_numeric", "discrete_numeric")
        and (c.get("numeric_stats", {}).get("range") or 0) > 0
    ]
    num_col_names = [c["name"] for c in cont_cols[:25]]

    # Scale disparity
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
                    "detail": f"Feature ranges differ by {ratio:.1f}x ({max_col}: {ranges[max_col]:.4g} vs {min_col}: {ranges[min_col]:.4g}).",
                    "recommended_action": "Never share one raw y-axis across features; use horizontal z-score profile, PCA, or faceted independent-unit axes.",
                }
            )

    # Top pairwise correlations
    top_correlations: List[Dict[str, Any]] = []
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
                    sr = float(np.corrcoef(pd.Series(x).rank(), pd.Series(y).rank())[0, 1])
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

    # Group assumptions for ALL candidate grouping columns (up to 3)
    group_cols = [
        c["name"]
        for c in columns_profile
        if c["inferred_semantic_type"] in ("categorical", "discrete_categorical_candidate", "boolean")
        and 2 <= c["n_unique"] <= 10
    ]
    group_assumptions: Dict[str, Any] = {}
    if group_cols and num_col_names and scipy_stats is not None:
        for gcol in group_cols[:3]:
            feats: Dict[str, Any] = {}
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
                norm_flags = []
                for g in groups:
                    if 3 <= g.size <= 5000 and np.std(g) > 0:
                        _, sp_p = scipy_stats.shapiro(g)
                        norm_flags.append(bool(sp_p >= 0.05))
                feats[ncol] = {
                    "n_groups": len(groups),
                    "group_sizes": [int(g.size) for g in groups],
                    "all_groups_normal_shapiro": all(norm_flags) if norm_flags else None,
                    "levene_stat": _clean_float(lev_stat),
                    "levene_p": _clean_float(lev_p),
                    "equal_variance_at_0_05": bool(lev_p >= 0.05) if lev_p is not None else None,
                }
            group_assumptions[gcol] = feats

    dedup_sensitivity = _compute_dedup_sensitivity(df, num_col_names)
    sample_rows = json.loads(df.head(3).to_json(orient="records", date_format="iso"))

    return {
        "source_name": source_name,
        "provenance": provenance,
        "shape": {"n_rows": n_rows, "n_cols": n_cols},
        "columns_raw_order": [str(c) for c in df.columns],
        "table_layout_hint": "wide" if len(cont_cols) >= 4 else "long_or_compact",
        "duplicates": {
            "exact_duplicate_extra_rows": dup_extra_count,
            "rows_involved_in_duplicates": dup_total_involved,
            "unique_rows": n_rows - dup_extra_count,
            "duplicate_fraction": round(dup_extra_count / n_rows, 6) if n_rows > 0 else 0.0,
            "sample_duplicate_indices_0based": dup_indices,
        },
        "deduplication_sensitivity": dedup_sensitivity,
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
                loaded = json.loads(sql_log_path.read_text(encoding="utf-8-sig"))
                existing = loaded if isinstance(loaded, list) else [loaded]
            except Exception:
                existing = []
        existing.append(entry)
        sql_log_path.write_text(json.dumps(existing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return df, entry


def advise_for_table(table: Dict[str, Any], journal_preset: str = "nature_double") -> Dict[str, Any]:
    cols = table.get("columns", [])
    cont_cols = [c for c in cols if c["inferred_semantic_type"] in ("continuous_numeric", "discrete_numeric")]
    cat_cols = [c for c in cols if c["inferred_semantic_type"] in ("categorical", "discrete_categorical_candidate", "boolean")]
    dt_cols = [c for c in cols if c["inferred_semantic_type"] == "datetime"]

    good_cats = [c for c in cat_cols if 2 <= c["n_unique"] <= 8]
    chosen_group = good_cats[0] if good_cats else (cat_cols[0] if cat_cols else None)
    chosen_y = cont_cols[-1] if cont_cols else None
    chosen_x = dt_cols[0] if dt_cols else (cont_cols[0] if len(cont_cols) >= 2 else None)

    scale_disp = table.get("scale_disparity", {})
    high_scale = bool(scale_disp.get("needs_scaling_for_multifeature"))
    ratio_val = scale_disp.get("range_ratio")

    if dt_cols and cont_cols:
        intent = "trend"
    elif chosen_group and len(cont_cols) >= 4 and high_scale:
        intent = "multivariate"
    elif chosen_group and cont_cols:
        intent = "comparison"
    elif len(cont_cols) >= 2:
        intent = "correlation"
    elif cont_cols:
        intent = "distribution"
    else:
        intent = "composition"

    recommended: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []

    if intent == "multivariate":
        recommended = [
            {
                "rank": 1,
                "archetype": "multivariate_zscore_horizontal",
                "rationale": f"{len(cont_cols)} features with {ratio_val}x range disparity: horizontal standardized z-score forest profile (mean ± 95% CI) avoids rotated label overlap and prevents large-scale variables from flattening small-scale features.",
            },
            {
                "rank": 2,
                "archetype": "pca_biplot",
                "rationale": "Standardized SVD PCA biplot with collision-free loading vectors summarizes global class separation and primary drivers.",
            },
            {
                "rank": 3,
                "archetype": "correlation_heatmap",
                "rationale": "Square lower-triangle Pearson/Spearman heatmap + upper-triangle significance stars exposes collinearity.",
            },
        ]
        rejected = [
            {"chart_type": "unscaled_shared_axis_bar_or_box", "reason": f"Feature ranges span {ratio_val}x; raw shared axis collapses small-scale variables to near zero."},
            {"chart_type": "radar_spider_chart", "reason": "Polygon area varies arbitrarily with axis order and hinders accurate pairwise lookup."},
            {"chart_type": "rainbow_jet_heatmap", "reason": "Non-monotonic luminance introduces false edges and fails grayscale/CVD."},
        ]
    elif intent == "comparison" and chosen_group and chosen_y:
        k = chosen_group["n_unique"]
        min_n = chosen_group.get("min_group_n", 10)
        if k <= 8:
            recommended = [
                {
                    "rank": 1,
                    "archetype": "distribution_compare",
                    "rationale": (
                        f"Box + jittered raw points + mean±95% CI ({'box omitted for small n<5' if min_n < 5 else 'IQR box'}) "
                        f"shows exact distribution, outliers, per-group n, and assumption-gated p-values."
                    ),
                },
                {
                    "rank": 2,
                    "archetype": "scatter_regression",
                    "rationale": "Stratified grouped scatter with per-group regression checks for Simpson's paradox and bivariate separation.",
                },
            ]
        else:
            recommended = [
                {
                    "rank": 1,
                    "archetype": "bar_summary",
                    "rationale": f"{k} (>8) categories: sorted horizontal zero-baseline bar/dot plot with Top-K + Other avoids hue overload.",
                }
            ]
        rejected = [
            {"chart_type": "bar_sem_dynamite_plot", "reason": "Hides skewness, outliers, multimodality, and sample sizes while exaggerating precision via SEM."},
            {"chart_type": "pie_chart", "reason": "Poor angle/area accuracy; unsuitable for continuous distributions."},
            {"chart_type": "truncated_baseline_bar", "reason": "Truncating zero on bar length exaggerates relative differences."},
        ]
    elif intent == "trend":
        recommended = [
            {
                "rank": 1,
                "archetype": "timeseries_trend",
                "rationale": "Gap-aware ordered line chart with distinct color+linestyle+marker and explicit CI band preserves continuity while refusing to silently bridge missing dates.",
            }
        ]
        rejected = [
            {"chart_type": "grouped_bar_for_timeseries", "reason": "Breaks temporal continuity and distorts uneven intervals."},
            {"chart_type": "dual_y_axis_overlay", "reason": "Independent axis scaling can engineer illusory correlations; use vertically aligned panels."},
        ]
    elif intent == "correlation":
        recommended = [
            {
                "rank": 1,
                "archetype": "scatter_regression",
                "rationale": "Shows raw bivariate observations, linearity/outliers, OLS fit + 95% CI ribbon, and both Pearson r & Spearman rho.",
            },
            {
                "rank": 2,
                "archetype": "correlation_heatmap",
                "rationale": "Square diverging RdBu_r [-1, 1] matrix with exact correlations and significance stars.",
            },
        ]
        rejected = [
            {"chart_type": "binned_bar_for_continuous_xy", "reason": "Discards continuous variance and hides nonlinearity/leverage points."},
            {"chart_type": "rainbow_jet_colormap", "reason": "Non-monotonic luminance fails CVD and grayscale print."},
        ]
    else:
        recommended = [
            {
                "rank": 1,
                "archetype": "histogram_kde" if cont_cols else "bar_summary",
                "rationale": "Reveals distribution shape or aligned zero-baseline counts with explicit N.",
            }
        ]
        rejected = [{"chart_type": "pie_or_3d_chart", "reason": "Angle/area/perspective distortion degrades quantitative comparison."}]

    # Assumption-gated test recommendation
    stat_rec: Dict[str, Any] = {
        "error_bar_policy": "Always name interval explicitly (SD / 95% CI / IQR / SE) on figure and caption.",
        "correlation_policy": "Report both Pearson r and Spearman rho with exact p-values and N.",
        "group_test": None,
    }
    if chosen_group and chosen_y:
        g_assump = table.get("group_assumptions", {}).get(chosen_group["name"], {}).get(chosen_y["name"])
        k = chosen_group["n_unique"]
        if g_assump:
            all_norm = g_assump.get("all_groups_normal_shapiro")
            eq_var = g_assump.get("equal_variance_at_0_05")
            min_g = min(g_assump.get("group_sizes", [0]))
            if all_norm is True and eq_var is True and min_g >= 15:
                stat_rec["group_test"] = {
                    "omnibus": "Student t-test" if k == 2 else "One-way ANOVA",
                    "post_hoc": "None" if k == 2 else "Pairwise Welch t-test (Holm-Bonferroni)",
                }
            elif all_norm is True and eq_var is False and min_g >= 15:
                stat_rec["group_test"] = {
                    "omnibus": "Welch's t-test" if k == 2 else "Welch's one-way ANOVA",
                    "post_hoc": "None" if k == 2 else "Pairwise Welch t-test (Holm-Bonferroni)",
                }
            else:
                stat_rec["group_test"] = {
                    "omnibus": "Mann-Whitney U test" if k == 2 else "Kruskal-Wallis H test",
                    "post_hoc": "None" if k == 2 else "Pairwise Mann-Whitney U (Benjamini-Hochberg FDR)",
                }
        else:
            stat_rec["group_test"] = {
                "omnibus": "Mann-Whitney U test" if k == 2 else "Kruskal-Wallis H test",
                "post_hoc": "None" if k == 2 else "Pairwise Mann-Whitney U (Benjamini-Hochberg FDR)",
            }

    return {
        "source_table": table.get("source_name"),
        "detected_intent": intent,
        "selected_variables": {
            "x": chosen_x["name"] if chosen_x else None,
            "y": chosen_y["name"] if chosen_y else None,
            "group": chosen_group["name"] if chosen_group else None,
            "numeric_columns": [c["name"] for c in cont_cols],
            "categorical_columns": [c["name"] for c in cat_cols],
        },
        "recommended_charts": recommended,
        "rejected_antipatterns": rejected,
        "statistical_plan": stat_rec,
        "journal_preset": journal_preset,
    }


def extract_output_contract(case_obj: Dict[str, Any], task_md: str) -> Dict[str, Any]:
    required: List[str] = []
    raw_contract = None
    for key in ("output_contract", "expected_outputs", "output_schema", "result_schema", "deliverables"):
        if key in case_obj and case_obj[key] is not None:
            val = case_obj[key]
            if raw_contract is None:
                raw_contract = val
            if isinstance(val, dict):
                if isinstance(val.get("required"), list):
                    required.extend(str(x) for x in val["required"])
                if isinstance(val.get("fields"), dict):
                    required.extend(str(k) for k in val["fields"].keys())
                elif isinstance(val.get("fields"), list):
                    for item in val["fields"]:
                        if isinstance(item, str):
                            required.append(item)
                        elif isinstance(item, dict) and "name" in item:
                            required.append(str(item["name"]))
                if isinstance(val.get("properties"), dict):
                    required.extend(str(k) for k in val["properties"].keys())
                reserved = {"required", "fields", "properties", "type", "description", "notes", "format"}
                plain = [str(k) for k in val.keys() if k not in reserved]
                if plain and not any(k in val for k in ("properties", "fields")):
                    required.extend(plain)
            elif isinstance(val, list):
                for item in val:
                    if isinstance(item, str):
                        required.append(item)
                    elif isinstance(item, dict):
                        for cand in ("name", "field", "key", "path"):
                            if cand in item:
                                required.append(str(item[cand]))
                                break
    for core in ("case_id", "status", "sources", "uncertainty", "change_records"):
        if core not in required:
            required.append(core)
    seen = set()
    dedup = []
    for f in required:
        if f not in seen:
            seen.add(f)
            dedup.append(f)
    blob = task_md + "\n" + json.dumps(case_obj, ensure_ascii=False)
    mentioned_files = sorted(set(re.findall(r"[A-Za-z0-9_./-]+\.(?:json|csv|tsv|png|svg|pdf|py|md|sqlite|db|txt)", blob)))[:50]
    return {
        "raw_contract_object": raw_contract,
        "required_top_level_fields": dedup,
        "mentioned_filenames": mentioned_files,
    }


def _profile_single_file(
    path: Path,
    sql_log_path: Optional[Path] = None,
    custom_sql: Optional[str] = None,
    sql_csv_out: Optional[Path] = None,
) -> Tuple[List[Dict[str, Any]], List[Tuple[str, pd.DataFrame]], List[Dict[str, Any]]]:
    """Return (table_profiles, loaded_frames, metadata_tables_records)."""
    ext = path.suffix.lower()
    fhash = sha256_file(path)
    profiles: List[Dict[str, Any]] = []
    frames: List[Tuple[str, pd.DataFrame]] = []
    meta_records: List[Dict[str, Any]] = []

    if ext in (".db", ".sqlite", ".sqlite3"):
        uri = f"file:{path.resolve().as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        try:
            cur = conn.cursor()
            objs = cur.execute(
                "SELECT type, name, sql FROM sqlite_master WHERE type IN ('table','view') "
                "AND name NOT LIKE 'sqlite_%' ORDER BY type, name"
            ).fetchall()
            for obj_type, name, ddl in objs:
                quoted = '"' + name.replace('"', '""') + '"'
                q_sql = f"SELECT * FROM {quoted}"
                df, q_entry = run_logged_sql(path, q_sql, sql_log_path=sql_log_path)
                if df is None:
                    continue
                prov = {"path": str(path), "sha256": fhash, "format": "sqlite", "table": name, "object_type": obj_type}
                if len(df) <= 15 and any(k in name.lower() for k in ("meta", "info", "source", "provenance", "dict", "readme", "note")):
                    meta_records.append(
                        {
                            "source": f"{path.name}:{name}",
                            "rows": json.loads(df.to_json(orient="records", date_format="iso")),
                        }
                    )
                profiles.append(profile_dataframe(df, f"{path.name}:{name}", prov))
                frames.append((f"{path.name}:{name}", df))
        finally:
            conn.close()
        if custom_sql:
            q_df, _ = run_logged_sql(path, custom_sql, sql_log_path=sql_log_path, save_csv_path=sql_csv_out)
            if q_df is not None:
                prov = {"path": str(path), "sha256": fhash, "format": "sqlite_query", "sql": custom_sql}
                profiles.append(profile_dataframe(q_df, f"{path.name}:custom_sql", prov))
                frames.append((f"{path.name}:custom_sql", q_df))
        return profiles, frames, meta_records

    if ext in (".csv", ".tsv", ".txt"):
        enc, delim = detect_encoding_and_delimiter(path)
        df = pd.read_csv(path, encoding=enc, sep=delim)
        prov = {"path": str(path), "sha256": fhash, "format": "tsv" if delim == "\t" else "csv", "encoding": enc, "delimiter": delim}
        profiles.append(profile_dataframe(df, path.name, prov))
        frames.append((path.name, df))
        return profiles, frames, meta_records

    if ext == ".json":
        raw = json.loads(read_text_safe(path) or "{}")
        if isinstance(raw, list) and raw and isinstance(raw[0], dict):
            df = pd.DataFrame(raw)
        elif isinstance(raw, dict):
            list_keys = [k for k, v in raw.items() if isinstance(v, list) and v and isinstance(v[0], dict)]
            df = pd.DataFrame(raw[list_keys[0]]) if list_keys else pd.json_normalize(raw)
        else:
            return [], [], []
        prov = {"path": str(path), "sha256": fhash, "format": "json"}
        profiles.append(profile_dataframe(df, path.name, prov))
        frames.append((path.name, df))
        return profiles, frames, meta_records

    if ext == ".jsonl":
        recs = [json.loads(line) for line in (read_text_safe(path) or "").splitlines() if line.strip()]
        if recs:
            df = pd.DataFrame(recs)
            prov = {"path": str(path), "sha256": fhash, "format": "jsonl"}
            profiles.append(profile_dataframe(df, path.name, prov))
            frames.append((path.name, df))
        return profiles, frames, meta_records

    if ext in (".xlsx", ".xls"):
        sheets = pd.read_excel(path, sheet_name=None)
        for sname, df in sheets.items():
            prov = {"path": str(path), "sha256": fhash, "format": "excel", "sheet": sname}
            profiles.append(profile_dataframe(df, f"{path.name}:{sname}", prov))
            frames.append((f"{path.name}:{sname}", df))
        return profiles, frames, meta_records

    if ext == ".parquet":
        df = pd.read_parquet(path)
        prov = {"path": str(path), "sha256": fhash, "format": "parquet"}
        profiles.append(profile_dataframe(df, path.name, prov))
        frames.append((path.name, df))
        return profiles, frames, meta_records

    return [], [], []


def _check_cross_source_parity(frames: List[Tuple[str, pd.DataFrame]]) -> List[Dict[str, Any]]:
    """Compare CSV/tabular snapshots against SQLite tables when multiple sources exist."""
    checks: List[Dict[str, Any]] = []
    if len(frames) < 2:
        return checks
    for i in range(len(frames)):
        for j in range(i + 1, len(frames)):
            n1, d1 = frames[i]
            n2, d2 = frames[j]
            if len(d1) < 10 or len(d2) < 10:
                continue
            cols1 = [str(c).strip().lower() for c in d1.columns]
            cols2 = [str(c).strip().lower() for c in d2.columns]
            overlap = len(set(cols1) & set(cols2))
            if overlap >= max(2, min(len(cols1), len(cols2)) - 2):
                same_rows = len(d1) == len(d2)
                same_cols = cols1 == cols2
                checks.append(
                    {
                        "source_a": n1,
                        "source_b": n2,
                        "rows_a": int(len(d1)),
                        "rows_b": int(len(d2)),
                        "row_count_match": same_rows,
                        "exact_column_match": same_cols,
                        "shared_column_count": overlap,
                        "status": "MATCH" if (same_rows and overlap >= min(len(cols1), len(cols2)) - 1) else "DIFF",
                    }
                )
    return checks


def run_intake_and_profile(
    input_dir: Optional[Path] = None,
    single_input: Optional[Path] = None,
    work_dir: Path = Path("/app/work"),
    output_dir: Path = Path("/app/output"),
    custom_sql: Optional[str] = None,
    sql_csv_out: Optional[Path] = None,
    journal_preset: str = "nature_double",
    init_checkpoint: bool = False,
) -> Dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    sql_log_path = work_dir / "sql_query_log.json"

    case_obj: Dict[str, Any] = {}
    case_json_status = "missing"
    task_md_text = ""
    task_md_path: Optional[Path] = None
    doc_snippets: List[Dict[str, Any]] = []
    discovered_files: List[Dict[str, Any]] = []
    target_data_paths: List[Path] = []

    if single_input is not None:
        if not single_input.is_file():
            raise FileNotFoundError(f"Input file not found: {single_input}")
        ext = single_input.suffix.lower()
        discovered_files.append(
            {
                "path": str(single_input),
                "relative_path": single_input.name,
                "size_bytes": single_input.stat().st_size,
                "kind": DATA_EXTENSIONS.get(ext, "other"),
                "sha256": sha256_file(single_input),
            }
        )
        target_data_paths.append(single_input)
    elif input_dir is not None:
        case_json_path = input_dir / "case.json"
        if case_json_path.is_file():
            try:
                case_obj = json.loads(read_text_safe(case_json_path) or "{}")
                case_json_status = "loaded"
            except Exception as exc:
                case_json_status = f"parse_error: {exc}"

        for cand in (input_dir / "task.md", Path("task.md"), input_dir.parent / "task.md"):
            if cand.is_file():
                task_md_path = cand
                task_md_text = read_text_safe(cand) or ""
                break

        if input_dir.exists():
            for p in sorted(input_dir.rglob("*")):
                if not p.is_file():
                    continue
                ext = p.suffix.lower()
                kind = DATA_EXTENSIONS.get(ext, "other")
                rel = p.relative_to(input_dir).as_posix()
                discovered_files.append(
                    {
                        "path": str(p),
                        "relative_path": rel,
                        "size_bytes": p.stat().st_size,
                        "kind": kind,
                        "sha256": sha256_file(p),
                    }
                )
                if kind in TABULAR_KINDS and rel != "case.json":
                    target_data_paths.append(p)
                elif kind in DOC_KINDS and rel not in ("task.md",):
                    txt = read_text_safe(p) or ""
                    doc_snippets.append({"relative_path": rel, "preview": txt[:1200]})

    # Profile every discovered tabular/SQLite file
    all_tables: List[Dict[str, Any]] = []
    all_frames: List[Tuple[str, pd.DataFrame]] = []
    all_meta_tables: List[Dict[str, Any]] = []
    profile_errors: List[Dict[str, str]] = []

    for dp in target_data_paths:
        try:
            profs, frames, metas = _profile_single_file(
                dp,
                sql_log_path=sql_log_path if dp.suffix.lower() in (".db", ".sqlite", ".sqlite3") else None,
                custom_sql=custom_sql if dp.suffix.lower() in (".db", ".sqlite", ".sqlite3") else None,
                sql_csv_out=sql_csv_out,
            )
            all_tables.extend(profs)
            all_frames.extend(frames)
            all_meta_tables.extend(metas)
        except Exception as exc:
            profile_errors.append({"file": str(dp), "error": str(exc)})

    cross_parity = _check_cross_source_parity(all_frames)
    viz_plans = [advise_for_table(t, journal_preset=journal_preset) for t in all_tables if t["shape"]["n_rows"] >= 3]

    case_id = case_obj.get("case_id") or case_obj.get("id") or case_obj.get("caseId")
    output_contract = extract_output_contract(case_obj, task_md_text)
    python_stack = probe_python_stack()
    font_info = probe_fonts()

    # Check environment/resources.yaml
    res_path = None
    for cand in (Path("environment/resources.yaml"), Path("/app/environment/resources.yaml")):
        if cand.is_file():
            res_path = str(cand)
            break

    full_report: Dict[str, Any] = {
        "schema_version": "2.0",
        "inspected_at_utc": datetime.now(timezone.utc).isoformat(),
        "case_id": case_id,
        "case_json_status": case_json_status,
        "case_title": case_obj.get("title") or case_obj.get("name"),
        "case_description": case_obj.get("description") or case_obj.get("prompt") or case_obj.get("question"),
        "case_metadata_keys": sorted(case_obj.keys()),
        "paths": {
            "input_dir": str(input_dir) if input_dir else None,
            "work_dir": str(work_dir),
            "output_dir": str(output_dir),
            "task_md": str(task_md_path) if task_md_path else None,
            "resources_yaml": res_path,
            "sql_query_log": str(sql_log_path) if sql_log_path.is_file() else None,
        },
        "output_contract": output_contract,
        "discovered_files": discovered_files,
        "doc_snippets": doc_snippets,
        "sqlite_metadata_tables": all_meta_tables,
        "tables": all_tables,
        "cross_source_parity": cross_parity,
        "viz_plans": viz_plans,
        "profile_errors": profile_errors,
        "environment": {
            "python_stack": python_stack,
            "fonts": font_info,
        },
    }

    report_path = work_dir / "intake_and_profile.json"
    report_path.write_text(json.dumps(full_report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    plan_path = work_dir / "viz_plan.json"
    plan_path.write_text(json.dumps(viz_plans, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Early honest checkpoint
    checkpoint_path = output_dir / "result.json"
    if init_checkpoint and not checkpoint_path.exists():
        cp: Dict[str, Any] = {f: None for f in output_contract["required_top_level_fields"]}
        cp["case_id"] = case_id
        cp["status"] = "in_progress"
        cp["sources"] = [
            {"path": f["relative_path"], "sha256": f["sha256"], "format": f["kind"], "size_bytes": f["size_bytes"]}
            for f in discovered_files
        ]
        cp["anomalies"] = [a for t in all_tables for a in t.get("anomalies", [])]
        cp["uncertainty"] = ["Stage 1 intake & forensic profile completed; figures and final verification pending."]
        cp["change_records"] = [
            {
                "step": 1,
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "description": "Initialized honest checkpoint from case_intake_and_profile.py.",
            }
        ]
        checkpoint_path.write_text(json.dumps(cp, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return full_report


def compact_summary(report: Dict[str, Any]) -> Dict[str, Any]:
    """Build a concise stdout summary (<80 lines) to conserve agent context tokens."""
    tables_brief = []
    for t in report.get("tables", []):
        sens = t.get("deduplication_sensitivity", {})
        tables_brief.append(
            {
                "source_name": t["source_name"],
                "rows": t["shape"]["n_rows"],
                "cols": t["shape"]["n_cols"],
                "columns": t["columns_raw_order"],
                "exact_dup_extra_rows": t["duplicates"]["exact_duplicate_extra_rows"],
                "dedup_max_mean_shift_pct": sens.get("max_relative_mean_shift_pct") if sens.get("evaluated") else 0.0,
                "scale_ratio": t["scale_disparity"].get("range_ratio") if t["scale_disparity"].get("evaluated") else None,
                "anomaly_codes": sorted({a["code"] for a in t.get("anomalies", [])}),
                "top_3_corrs": [
                    f"{c['col_x']}~{c['col_y']}: r={c['pearson_r']}, rho={c['spearman_rho']}"
                    for c in t.get("top_correlations", [])[:3]
                ],
            }
        )
    plans_brief = [
        {
            "table": p["source_table"],
            "intent": p["detected_intent"],
            "recommended": [r["archetype"] for r in p["recommended_charts"]],
            "rejected": [r["chart_type"] for r in p["rejected_antipatterns"]],
            "group_test": p["statistical_plan"].get("group_test"),
        }
        for p in report.get("viz_plans", [])
    ]
    return {
        "case_id": report["case_id"],
        "case_title": report["case_title"],
        "required_output_contract_fields": report["output_contract"]["required_top_level_fields"],
        "cjk_font": report["environment"]["fonts"].get("recommended_cjk_font"),
        "latin_font": report["environment"]["fonts"].get("recommended_latin_font"),
        "sqlite_metadata_tables": report["sqlite_metadata_tables"],
        "tables": tables_brief,
        "cross_source_parity": report["cross_source_parity"],
        "viz_recommendations": plans_brief,
        "profile_errors": report["profile_errors"],
        "full_report_path": str(Path(report["paths"]["work_dir"]) / "intake_and_profile.json"),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Step 1: All-in-one case intake, forensic profiling, sensitivity, and viz advising.")
    parser.add_argument("--input-dir", default="/input", help="Directory containing case.json, task.md, and data files.")
    parser.add_argument("--input", default=None, help="Optional single CSV/TSV/JSON/Excel/SQLite file (overrides --input-dir).")
    parser.add_argument("--work-dir", default="/app/work", help="Working scratch directory.")
    parser.add_argument("--output-dir", default="/app/output", help="Final deliverables directory.")
    parser.add_argument("--sql", default=None, help="Optional read-only SQL query to execute and profile on SQLite input.")
    parser.add_argument("--sql-csv-out", default=None, help="Optional CSV path to save --sql output.")
    parser.add_argument("--journal", default="nature_double", help="Target journal preset key.")
    parser.add_argument("--init-checkpoint", action="store_true", help="Write initial honest in_progress result.json.")
    parser.add_argument("--full-stdout", action="store_true", help="Print full JSON instead of compact summary.")
    args = parser.parse_args()

    report = run_intake_and_profile(
        input_dir=None if args.input else Path(args.input_dir),
        single_input=Path(args.input) if args.input else None,
        work_dir=Path(args.work_dir),
        output_dir=Path(args.output_dir),
        custom_sql=args.sql,
        sql_csv_out=Path(args.sql_csv_out) if args.sql_csv_out else None,
        journal_preset=args.journal,
        init_checkpoint=args.init_checkpoint,
    )
    out_obj = report if args.full_stdout else compact_summary(report)
    print(json.dumps(out_obj, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
