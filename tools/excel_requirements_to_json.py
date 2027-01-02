"""Convert stakeholder Excel rows into ECLIPSE add-requirement workflow inputs.

The output is a reviewable batch JSON. Each item's `workflow_input` has the fields
expected by S24.sysml.requirements_writer and the add_requirement.yml workflow.
This script does not edit Excel, SysML, scenario JSON, or dispatch GitHub Actions.
"""
from __future__ import annotations
import argparse
import json
import math
import re
import sys
from collections import Counter
from datetime import date, datetime, time
from pathlib import Path
from typing import Any

try:
    from openpyxl import load_workbook
except ImportError:
    print("Missing dependency: openpyxl. Install with: python -m pip install openpyxl", file=sys.stderr)
    raise SystemExit(2)

# Aliases map Excel headings to fields in the ECLIPSE add_requirement workflow.
ALIASES = {
    "stakeholder_id": ["stakeholder id", "requirement id", "req id", "requirement number", "req no", "identifier", "id"],
    "name": ["name", "requirement name", "title", "requirement title", "short description"],
    "text": ["statement", "requirement statement", "requirement text", "shall statement", "requirement", "description", "text"],
    "parent": ["parent id", "parent requirement id", "parent requirement", "parent", "derived from", "traces to"],
    "source": ["source", "stakeholder", "originator", "source stakeholder", "requested by"],
    "rationale": ["rationale", "justification", "reason", "need"],
    "system": ["system", "system part", "top level system"],
    "module": ["module", "subsystem", "responsible module", "allocated module", "component"],
    "constraint_attribute": ["constraint attribute", "attribute", "measured attribute", "parameter"],
    "constraint_operator": ["constraint operator", "operator", "comparison", "comparator"],
    "constraint_value": ["constraint value", "threshold", "target value", "limit", "value"],
    "constraint_unit": ["constraint unit", "unit", "units", "unit of measure", "uom"],
    # These are preserved as source fields, but the current add_requirement workflow does not accept them.
    "verification_method": ["verification method", "method of verification", "verification", "verify by"],
    "acceptance_criteria": ["acceptance criteria", "acceptance criterion", "success measure", "pass criteria"],
    "status": ["status", "state", "maturity"],
    "priority": ["priority", "rank", "importance"],
    "category": ["category", "type", "discipline", "requirement type"],
}
ALLOWED_OPERATORS = {">=", "<=", "==", "!=", ">", "<"}
ALLOWED_PARENT_SENTINELS = {"@mission", "@subsystem"}


def norm_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").strip().lower())


def json_cell(value: Any) -> Any:
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def field_aliases(mapping_path: str | None) -> dict[str, list[str]]:
    aliases = {key: list(values) for key, values in ALIASES.items()}
    if not mapping_path:
        return aliases
    custom = json.loads(Path(mapping_path).read_text(encoding="utf-8-sig"))
    if not isinstance(custom, dict):
        raise ValueError("Column mapping must be a JSON object.")
    for key, names in custom.items():
        names = [names] if isinstance(names, str) else names
        if not isinstance(names, list) or not all(isinstance(x, str) for x in names):
            raise ValueError(f"Mapping for {key!r} must be a string or list of strings.")
        aliases.setdefault(key, [])
        aliases[key] = names + aliases[key]
    return aliases


def headers_for(ws: Any, row: int) -> list[str]:
    counts: Counter[str] = Counter()
    result = []
    for col in range(1, ws.max_column + 1):
        value = ws.cell(row, col).value
        base = str(value).strip() if not blank(value) else f"Column {col}"
        counts[base] += 1
        result.append(base if counts[base] == 1 else f"{base} #{counts[base]}")
    return result


def locate_columns(headers: list[str], aliases: dict[str, list[str]]) -> dict[str, int]:
    normalized = {}
    for index, header in enumerate(headers, start=1):
        normalized.setdefault(norm_header(header), index)
    found = {}
    for field, names in aliases.items():
        for name in names:
            if norm_header(name) in normalized:
                found[field] = normalized[norm_header(name)]
                break
    return found


def cell_value(fws: Any, vws: Any, row: int, col: int, issues: list[dict], sheet: str) -> Any:
    formula_cell, cached_cell = fws.cell(row, col), vws.cell(row, col)
    if formula_cell.data_type == "f":
        if cached_cell.value is not None:
            return json_cell(cached_cell.value)
        issues.append({"severity": "warning", "sheet": sheet, "row": row,
                       "message": f"Formula in {formula_cell.column_letter} has no cached value; formula text retained."})
        return str(formula_cell.value)
    return json_cell(cached_cell.value)


def clean_string(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def to_finite_number(value: Any) -> int | float | None:
    if isinstance(value, bool) or blank(value):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return int(number) if number.is_integer() else number


def build_workflow_input(row: dict[str, Any], default_system: str,
                         source: dict, issues: list[dict]) -> tuple[dict, list[str]]:
    row_issues: list[str] = []
    name = clean_string(row.get("name"))
    text = clean_string(row.get("text"))
    parent = clean_string(row.get("parent"))
    source_name = clean_string(row.get("source"))
    rationale = clean_string(row.get("rationale"))
    system = clean_string(row.get("system")) or default_system
    module = clean_string(row.get("module")) or None

    if not parent:
        row_issues.append("Missing parent; use @mission, @subsystem, or an existing parent requirement ID.")
    elif len(parent) > 80:
        row_issues.append("Parent exceeds the workflow's 80-character limit.")
    elif parent not in ALLOWED_PARENT_SENTINELS and not re.fullmatch(r"[\w.-]+", parent):
        row_issues.append(f"Parent value {parent!r} is not an ECLIPSE parent token or valid requirement ID.")
    elif parent not in ALLOWED_PARENT_SENTINELS:
        row_issues.append(f"Confirm parent ID {parent!r} exists in the target SysML model.")

    if not name:
        row_issues.append("Missing requirement name.")
    elif len(name) > 120:
        row_issues.append("Name exceeds the workflow's 120-character limit.")
    if not text:
        row_issues.append("Missing requirement statement.")
    elif len(text) > 1200:
        row_issues.append("Statement exceeds the workflow's 1200-character limit.")
    elif not re.search(r"\bshall\b", text, re.I):
        row_issues.append("Statement does not contain 'shall'; the workflow will reject it.")
    if not source_name:
        row_issues.append("Missing source/stakeholder; the workflow requires this field.")
    elif len(source_name) > 60:
        row_issues.append("Source exceeds the workflow's 60-character limit.")
    if len(rationale) > 400:
        row_issues.append("Rationale exceeds the workflow's 400-character limit.")
    if len(system) > 60:
        row_issues.append("System exceeds the workflow's 60-character limit.")
    if not re.fullmatch(r"[A-Za-z_]\w*", system):
        row_issues.append(f"System value {system!r} is not a valid SysML part name.")
    if module and len(module) > 60:
        row_issues.append("Module exceeds the workflow's 60-character limit.")
    if module and not re.fullmatch(r"[A-Za-z_]\w*", module):
        row_issues.append(f"Module value {module!r} is not a valid SysML part name.")

    ca = clean_string(row.get("constraint_attribute"))
    cop = clean_string(row.get("constraint_operator"))
    cvalue_raw = row.get("constraint_value")
    cunit = clean_string(row.get("constraint_unit")) or None
    any_constraint_data = any(not blank(v) for v in (ca, cop, cvalue_raw, cunit))
    constraint = None
    if any_constraint_data:
        cvalue = to_finite_number(cvalue_raw)
        if not ca:
            row_issues.append("Constraint data supplied without an attribute name.")
        elif not re.fullmatch(r"[A-Za-z_]\w*", ca):
            row_issues.append(f"Constraint attribute {ca!r} is not a valid SysML attribute name.")
        if cop not in ALLOWED_OPERATORS:
            row_issues.append(f"Constraint operator must be one of {sorted(ALLOWED_OPERATORS)}.")
        if cvalue is None:
            row_issues.append("Constraint value must be a finite number.")
        if not module:
            row_issues.append("A numeric constraint needs a responsible module for the current workflow.")
        if cunit and len(cunit) > 20:
            row_issues.append("Constraint unit exceeds the workflow's 20-character limit.")
        if cunit and not re.fullmatch(r"[A-Za-z0-9/*^%°·.\-]+", cunit):
            row_issues.append(f"Constraint unit {cunit!r} contains unsupported characters.")
        if ca and re.fullmatch(r"[A-Za-z_]\w*", ca) and cop in ALLOWED_OPERATORS and cvalue is not None and module:
            constraint = {"attribute": ca, "operator": cop, "value": cvalue, "unit": cunit}

    payload = {
        "parent": parent,
        "name": name,
        "text": text,
        "source": source_name,
        "rationale": rationale,
        "system": system,
        "module": module,
        "constraint": constraint,
    }
    return payload, row_issues


def convert_workbook(path: Path, header_row: int, aliases: dict[str, list[str]],
                     sheets: list[str] | None, include_hidden: bool,
                     default_system: str) -> dict:
    if path.suffix.lower() not in {".xlsx", ".xlsm"}:
        raise ValueError("Use .xlsx or .xlsm. Open .xls files in Excel and save a copy as .xlsx first.")
    if not path.is_file():
        raise FileNotFoundError(f"Workbook not found: {path}")
    keep_vba = path.suffix.lower() == ".xlsm"
    formulas = load_workbook(path, read_only=True, data_only=False, keep_vba=keep_vba)
    values = load_workbook(path, read_only=True, data_only=True, keep_vba=keep_vba)
    issues: list[dict] = []
    entries: list[dict] = []
    sheet_counts = []
    try:
        if sheets:
            missing = [s for s in sheets if s not in formulas.sheetnames]
            if missing:
                raise ValueError("Worksheet(s) not found: " + ", ".join(missing))
            names = sheets
        else:
            names = [ws.title for ws in formulas.worksheets if include_hidden or ws.sheet_state == "visible"]
        for sheet in names:
            fws, vws = formulas[sheet], values[sheet]
            if header_row < 1 or header_row > fws.max_row:
                issues.append({"severity": "error", "sheet": sheet, "row": header_row,
                               "message": "Header row is outside the used range; sheet skipped."})
                continue
            headers = headers_for(fws, header_row)
            columns = locate_columns(headers, aliases)
            if "text" not in columns:
                issues.append({"severity": "error", "sheet": sheet, "row": header_row,
                               "message": "No statement column recognized; sheet skipped. Add its heading to the mapping file."})
                continue
            initial_count = len(entries)
            for row_num in range(header_row + 1, fws.max_row + 1):
                values_row = [cell_value(fws, vws, row_num, col, issues, sheet)
                              for col in range(1, fws.max_column + 1)]
                source_fields = {headers[i]: val for i, val in enumerate(values_row) if not blank(val)}
                mapped = {field: values_row[col - 1] for field, col in columns.items()}
                if all(blank(mapped.get(f)) for f in ("stakeholder_id", "name", "text")):
                    continue
                source = {"file": path.name, "sheet": sheet, "row": row_num}
                if not blank(mapped.get("stakeholder_id")):
                    source["stakeholder_id"] = str(mapped["stakeholder_id"]).strip()
                payload, row_issues = build_workflow_input(mapped, default_system, source, issues)
                for issue in row_issues:
                    issues.append({"severity": "review", "sheet": sheet, "row": row_num,
                                   "stakeholder_id": source.get("stakeholder_id"), "message": issue})
                unsupported = [key for key in ("verification_method", "acceptance_criteria", "status", "priority", "category")
                               if not blank(mapped.get(key))]
                if unsupported:
                    message = "These source fields are preserved but are not accepted by the current add-requirement workflow; review before submission: " + ", ".join(unsupported)
                    row_issues.append(message)
                    issues.append({"severity": "review", "sheet": sheet, "row": row_num,
                                   "stakeholder_id": source.get("stakeholder_id"), "message": message})
                entries.append({
                    "source_record": source,
                    "workflow_input": payload,
                    "ready_for_workflow": not row_issues,
                    "review_issues": row_issues,
                    "source_fields": source_fields,
                })
            sheet_counts.append({"sheet": sheet, "requirement_rows": len(entries) - initial_count})
    finally:
        formulas.close()
        values.close()

    stakeholder_ids = [entry["source_record"].get("stakeholder_id") for entry in entries
                       if entry["source_record"].get("stakeholder_id")]
    id_counts = Counter(stakeholder_ids)
    for entry in entries:
        sid = entry["source_record"].get("stakeholder_id")
        if sid and id_counts[sid] > 1:
            message = f"Duplicate stakeholder ID {sid!r}; ECLIPSE will assign its own requirement ID based on parent hierarchy."
            entry["review_issues"].append(message)
            entry["ready_for_workflow"] = False
            issues.append({"severity": "review", **entry["source_record"], "message": message})

    return {
        "schema": "eclipse.add_requirement.batch.v1",
        "target_workflow": "add_requirement.yml",
        "system_default": default_system,
        "source_file": path.name,
        "sheet_summary": sheet_counts,
        "requirement_count": len(entries),
        "ready_count": sum(bool(x["ready_for_workflow"]) for x in entries),
        "review_count": sum(not x["ready_for_workflow"] for x in entries),
        "requirements": entries,
        "issues": issues,
        "note": "Each workflow_input object matches the single-requirement payload accepted by the current ECLIPSE add_requirement workflow. This batch file is not itself a GitHub workflow dispatch request.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", help="Input .xlsx or .xlsm stakeholder workbook")
    parser.add_argument("--output", required=True, help="Output batch JSON path")
    parser.add_argument("--mapping", help="Optional custom Excel column mapping JSON")
    parser.add_argument("--header-row", type=int, default=1, help="Header row number on each worksheet")
    parser.add_argument("--sheet", action="append", dest="sheets", help="Select a worksheet; may be repeated")
    parser.add_argument("--include-hidden", action="store_true", help="Include hidden worksheets")
    parser.add_argument("--system", default="LSP1", help="Default ECLIPSE top-level SysML part name")
    args = parser.parse_args()
    try:
        aliases = field_aliases(args.mapping)
        result = convert_workbook(Path(args.workbook), args.header_row, aliases,
                                  args.sheets, args.include_hidden, args.system)
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Wrote {result['requirement_count']} row(s): {result['ready_count']} ready for review, {result['review_count']} need attention.")
        print(f"Batch JSON: {output}")
        for issue in result["issues"]:
            print(f"[{issue['severity']}] {issue['sheet']} row {issue['row']}: {issue['message']}")
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"Could not convert workbook: {error}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())