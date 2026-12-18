#!/usr/bin/env python3
"""Stage 0: Inspect Harbor/local case inputs, output_contract, environment, and fonts.

Reads actual files under --input-dir (/input by default), parses case.json and task.md,
checks environment/resources.yaml, probes installed scientific Python libraries and CJK
fonts, writes /app/work/case_intake.json, and optionally initializes an honest checkpoint
/app/output/result.json honoring all detected output_contract fields.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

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

LATIN_FONT_CANDIDATES = [
    "Arial",
    "Helvetica",
    "Liberation Sans",
    "DejaVu Sans",
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_python_stack() -> Dict[str, Any]:
    pkgs = [
        "numpy",
        "pandas",
        "scipy",
        "matplotlib",
        "seaborn",
        "PIL",
        "statsmodels",
        "sklearn",
        "openpyxl",
        "yaml",
    ]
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
    result: Dict[str, Any] = {
        "matplotlib_available": False,
        "cjk_fonts_found": [],
        "latin_fonts_found": [],
        "recommended_cjk_font": None,
        "recommended_latin_font": "DejaVu Sans",
        "total_ttf_fonts": 0,
    }
    if importlib.util.find_spec("matplotlib") is None:
        return result
    try:
        import matplotlib

        matplotlib.use("Agg")
        from matplotlib import font_manager

        names = sorted({f.name for f in font_manager.fontManager.ttflist})
        name_lower_map = {n.lower(): n for n in names}
        cjk_found: List[str] = []
        for cand in CJK_FONT_CANDIDATES:
            if cand.lower() in name_lower_map:
                cjk_found.append(name_lower_map[cand.lower()])
            else:
                for n in names:
                    if cand.lower() in n.lower() and n not in cjk_found:
                        cjk_found.append(n)
        latin_found: List[str] = []
        for cand in LATIN_FONT_CANDIDATES:
            if cand.lower() in name_lower_map:
                latin_found.append(name_lower_map[cand.lower()])

        result["matplotlib_available"] = True
        result["cjk_fonts_found"] = cjk_found
        result["latin_fonts_found"] = latin_found
        result["recommended_cjk_font"] = cjk_found[0] if cjk_found else None
        result["recommended_latin_font"] = latin_found[0] if latin_found else "DejaVu Sans"
        result["total_ttf_fonts"] = len(names)
    except Exception as exc:
        result["font_probe_error"] = str(exc)
    return result


def inspect_sqlite_quick(path: Path) -> Dict[str, Any]:
    info: Dict[str, Any] = {"tables": [], "views": [], "error": None}
    try:
        uri = f"file:{path.resolve().as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        cur = conn.cursor()
        rows = cur.execute(
            "SELECT type, name FROM sqlite_master WHERE type IN ('table', 'view') "
            "AND name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()
        for obj_type, name in rows:
            quoted = '"' + name.replace('"', '""') + '"'
            try:
                cnt = cur.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0]
                cols = [r[1] for r in cur.execute(f"PRAGMA table_info({quoted})").fetchall()]
            except Exception as exc:
                cnt, cols = None, [f"error: {exc}"]
            entry = {"name": name, "row_count": cnt, "columns": cols}
            if obj_type == "table":
                info["tables"].append(entry)
            else:
                info["views"].append(entry)
        conn.close()
    except Exception as exc:
        info["error"] = str(exc)
    return info


def extract_output_contract(case_obj: Dict[str, Any], task_md: str) -> Dict[str, Any]:
    contract: Dict[str, Any] = {
        "raw_contract_object": None,
        "required_top_level_fields": [],
        "mentioned_filenames": [],
        "notes": [],
    }
    required: List[str] = []

    for key in ("output_contract", "expected_outputs", "output_schema", "result_schema", "deliverables"):
        if key in case_obj and case_obj[key] is not None:
            val = case_obj[key]
            if contract["raw_contract_object"] is None:
                contract["raw_contract_object"] = val
            if isinstance(val, dict):
                explicit = val.get("required", val.get("required_fields"))
                if isinstance(explicit, list):
                    required.extend(str(x) for x in explicit)
                    continue
                if "fields" in val and isinstance(val["fields"], dict):
                    required.extend(str(k) for k in val["fields"].keys())
                elif "fields" in val and isinstance(val["fields"], list):
                    for item in val["fields"]:
                        if isinstance(item, str):
                            required.append(item)
                        elif isinstance(item, dict) and "name" in item:
                            required.append(str(item["name"]))
                if "properties" in val and isinstance(val["properties"], dict):
                    required.extend(str(k) for k in val["properties"].keys())
                # If plain mapping of field -> type/description
                reserved = {"required", "required_fields", "fields", "properties", "type", "description", "notes", "format"}
                plain_keys = [str(k) for k in val.keys() if k not in reserved]
                if plain_keys and not any(k in val for k in ("properties", "fields")):
                    required.extend(plain_keys)
            elif isinstance(val, list):
                for item in val:
                    if isinstance(item, str):
                        required.append(item)
                    elif isinstance(item, dict):
                        for candidate in ("name", "field", "key", "path"):
                            if candidate in item:
                                required.append(str(item[candidate]))
                                break

    # Always include core Harbor contract keys
    for core_field in ("case_id", "status", "sources", "anomalies", "uncertainty", "change_records"):
        if core_field not in required:
            required.append(core_field)

    # Deduplicate preserving order
    seen = set()
    dedup_req: List[str] = []
    for f in required:
        if f not in seen:
            seen.add(f)
            dedup_req.append(f)
    contract["required_top_level_fields"] = dedup_req

    # Extract explicit file paths mentioned in task.md or case.json text
    blob = task_md + "\n" + json.dumps(case_obj, ensure_ascii=False)
    file_matches = sorted(
        set(
            re.findall(
                r"[A-Za-z0-9_./-]+\.(?:json|csv|tsv|png|svg|pdf|py|md|sqlite|db|txt)",
                blob,
            )
        )
    )
    contract["mentioned_filenames"] = file_matches[:50]
    return contract


def read_text_safe(path: Path) -> Optional[str]:
    if not path.is_file():
        return None
    for enc in ("utf-8", "utf-8-sig", "gb18030", "latin-1"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    return None


def inspect_case(
    input_dir: Path,
    work_dir: Path,
    output_dir: Path,
    resources_path: Optional[Path] = None,
    init_checkpoint: bool = False,
) -> Dict[str, Any]:
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_json_path = input_dir / "case.json"
    case_obj: Dict[str, Any] = {}
    case_json_status = "missing"
    if case_json_path.is_file():
        try:
            case_obj = json.loads(read_text_safe(case_json_path) or "{}")
            case_json_status = "loaded"
        except Exception as exc:
            case_json_status = f"parse_error: {exc}"

    task_md_candidates = [
        input_dir / "task.md",
        Path("task.md"),
        input_dir.parent / "task.md",
    ]
    task_md_path: Optional[Path] = None
    task_md_text = ""
    for cand in task_md_candidates:
        if cand.is_file():
            task_md_path = cand
            task_md_text = read_text_safe(cand) or ""
            break

    # Locate environment/resources.yaml
    res_candidates: List[Path] = []
    if resources_path:
        res_candidates.append(resources_path)
    res_candidates.extend(
        [
            Path("environment/resources.yaml"),
            Path("/app/environment/resources.yaml"),
            input_dir / "environment/resources.yaml",
            input_dir / "resources.yaml",
        ]
    )
    resources_found: Optional[str] = None
    resources_content: Optional[str] = None
    for cand in res_candidates:
        if cand.is_file():
            resources_found = str(cand)
            resources_content = read_text_safe(cand)
            break

    # Inventory all files under input_dir
    discovered_files: List[Dict[str, Any]] = []
    if input_dir.exists():
        for p in sorted(input_dir.rglob("*")):
            if p.is_file():
                ext = p.suffix.lower()
                kind = DATA_EXTENSIONS.get(ext, "other")
                rec: Dict[str, Any] = {
                    "path": str(p),
                    "relative_path": p.relative_to(input_dir).as_posix(),
                    "size_bytes": p.stat().st_size,
                    "kind": kind,
                    "sha256": sha256_file(p),
                }
                if kind == "sqlite":
                    rec["sqlite_summary"] = inspect_sqlite_quick(p)
                discovered_files.append(rec)

    case_id = (
        case_obj.get("case_id")
        or case_obj.get("id")
        or case_obj.get("caseId")
        or None
    )

    output_contract = extract_output_contract(case_obj, task_md_text)
    python_stack = probe_python_stack()
    font_info = probe_fonts()

    intake: Dict[str, Any] = {
        "schema_version": "1.0",
        "inspected_at_utc": datetime.now(timezone.utc).isoformat(),
        "paths": {
            "input_dir": str(input_dir),
            "work_dir": str(work_dir),
            "output_dir": str(output_dir),
            "case_json": str(case_json_path) if case_json_path.is_file() else None,
            "task_md": str(task_md_path) if task_md_path else None,
            "resources_yaml": resources_found,
        },
        "case_id": case_id,
        "case_json_status": case_json_status,
        "case_metadata_keys": sorted(case_obj.keys()),
        "case_title": case_obj.get("title") or case_obj.get("name"),
        "case_description": case_obj.get("description") or case_obj.get("prompt") or case_obj.get("question"),
        "task_md_preview_lines": task_md_text.splitlines()[:40],
        "resources_yaml_preview": (resources_content or "").splitlines()[:40] if resources_content else [],
        "output_contract": output_contract,
        "discovered_files": discovered_files,
        "data_files": [
            f for f in discovered_files if f["kind"] in ("csv", "tsv", "json", "jsonl", "sqlite", "excel", "parquet")
            and f["relative_path"] != "case.json"
        ],
        "environment": {
            "python_stack": python_stack,
            "fonts": font_info,
        },
        "warnings": [],
    }

    if case_id is None:
        intake["warnings"].append("case_id not found in case.json; inspect task.md or directory metadata carefully.")
    if not intake["data_files"]:
        intake["warnings"].append("No tabular/SQLite data files detected under input_dir.")
    if not font_info.get("cjk_fonts_found"):
        intake["warnings"].append(
            "No CJK TrueType font detected in Matplotlib; use English plot labels + bilingual caption or install/specify CJK font if Chinese text is required."
        )

    intake_path = work_dir / "case_intake.json"
    intake_path.write_text(json.dumps(intake, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if init_checkpoint:
        result_path = output_dir / "result.json"
        if not result_path.exists():
            checkpoint: Dict[str, Any] = {}
            for field in output_contract["required_top_level_fields"]:
                checkpoint[field] = None
            checkpoint["case_id"] = case_id
            checkpoint["status"] = "in_progress"
            checkpoint["sources"] = [
                {
                    "path": f["relative_path"],
                    "sha256": f["sha256"],
                    "format": f["kind"],
                    "size_bytes": f["size_bytes"],
                }
                for f in discovered_files
            ]
            checkpoint["anomalies"] = []
            checkpoint["uncertainty"] = [
                "Initial Stage 0 intake checkpoint; analysis, visualization, and verification not yet finalized."
            ]
            checkpoint["change_records"] = [
                {
                    "step": 0,
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                    "description": "Initialized honest contract-aligned checkpoint from inspect_case.py.",
                }
            ]
            result_path.write_text(json.dumps(checkpoint, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            intake["checkpoint_initialized"] = str(result_path)

    return intake


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 0: Inspect case inputs, output_contract, and environment.")
    parser.add_argument("--input-dir", default="/input", help="Input directory containing case.json and data files.")
    parser.add_argument("--work-dir", default="/app/work", help="Working scratch directory.")
    parser.add_argument("--output-dir", default="/app/output", help="Final deliverables directory.")
    parser.add_argument("--resources", default=None, help="Optional explicit path to environment/resources.yaml.")
    parser.add_argument(
        "--init-checkpoint",
        action="store_true",
        help="Initialize an honest in_progress /app/output/result.json checkpoint if none exists.",
    )
    args = parser.parse_args()

    intake = inspect_case(
        input_dir=Path(args.input_dir),
        work_dir=Path(args.work_dir),
        output_dir=Path(args.output_dir),
        resources_path=Path(args.resources) if args.resources else None,
        init_checkpoint=args.init_checkpoint,
    )
    summary = {
        "case_id": intake["case_id"],
        "case_json_status": intake["case_json_status"],
        "required_top_level_fields": intake["output_contract"]["required_top_level_fields"],
        "data_files": [
            {
                "relative_path": f["relative_path"],
                "kind": f["kind"],
                "size_bytes": f["size_bytes"],
                "sqlite_tables": [t["name"] for t in f.get("sqlite_summary", {}).get("tables", [])]
                if f["kind"] == "sqlite"
                else None,
            }
            for f in intake["data_files"]
        ],
        "cjk_fonts_found": intake["environment"]["fonts"].get("cjk_fonts_found", []),
        "python_stack": intake["environment"]["python_stack"],
        "warnings": intake["warnings"],
        "intake_saved_to": str(Path(args.work_dir) / "case_intake.json"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
