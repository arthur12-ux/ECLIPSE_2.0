"""Checks the requirements of a scenario against the results of its last DES run.

Inputs
  * clean_database/json/<slug>/<slug>.json  ->  "requirements" (written by the SysML parser)
  * outputs/scenarios/<slug>/des_results.json  ->  results.SysML_Values: the values of the run under
    their SysML names, published by the DES (S24/DES_pipeline_version/sysml_results.py)
Output
  * outputs/scenarios/<slug>/requirements_check.json

A constraint `module.attribute <op> value [unit]` is compared with the value the DES published for that
same attribute. There is no other source: when the DES gives no value, the verdict is "inconclusive" with
the reason. The value written in the SysML model is never used as a result (it is often an initial value).
Rules:
  * subject = a module: every simulated copy must meet the constraint, the verdict is the worst copy;
    subject = LSP1 (the system): one value for the whole system;
  * a module that is not active in the scenario makes its requirements "not_applicable";
  * units are converted when needed (e.g. hours -> days), and an unknown conversion is "inconclusive";
  * time base, from the statement (docs/REQUIREMENTS_CONVENTION.md):
      "per trip / per delivery mission"  worst completed round trip,
      "per cycle / per batch"            worst processing cycle,
      "during an N hour period"          worst window of N hours,
      otherwise                          the total over the run;
  * a level that goes up and down (battery charge, stored LOX): "maintain / keep / at all times" looks at
    its worst value, "during a mission simulation" at its value at the end of the run. When the statement
    says neither and the verdict depends on it, it is "inconclusive";
  * a run shorter than the required mission duration proves nothing: "inconclusive", not "fail".
Verdicts: pass / fail / inconclusive / not_applicable (no_criterion for a requirement without a
constraint). "status" is the verdict of the requirement's own criterion; "rollup" adds the
verdicts of its detailed requirements (nesting) and of the requirements derived from it
(#derivation). The rollup is the requirement's verdict: a requirement is met only when its own
criterion and every requirement below it are met (fail > inconclusive > pass; a not-applicable
requirement below it is left out).

Usage:  python -m S24.sysml.requirements_check --scenario ISRU_MissionV3 [--root .]
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SYSTEM = "LSP1"
PASS, FAIL, INCONCLUSIVE, NOT_APPLICABLE, NO_CRITERION, NOT_READY = (
    "pass", "fail", "inconclusive", "not_applicable", "no_criterion", "not_ready")

RERUN = "These DES results were written before the DES published its values under SysML names: run the DES again."


def _dig(data: Any, path: str) -> Any:
    for key in path.split("."):
        if not isinstance(data, dict) or key not in data:
            return None
        data = data[key]
    return data


# Unit conversions: (from, to) -> factor. kWh and kW*h are the same unit.
_UNIT_ALIASES = {"kWh": "kW*h", "hr": "h", "day": "d", "days": "d", "°": "°", "deg": "°"}
_CONVERSIONS = {("h", "d"): 1 / 24, ("d", "h"): 24.0, ("min", "h"): 1 / 60, ("h", "min"): 60.0,
                ("W*h", "kW*h"): 1e-3, ("kW*h", "W*h"): 1e3, ("t", "kg"): 1e3, ("kg", "t"): 1e-3,
                ("W", "kW"): 1e-3, ("kW", "W"): 1e3, ("m", "km"): 1e-3, ("km", "m"): 1e3,
                ("kW*h", "MW*h"): 1e-3, ("kW", "MW"): 1e-3, ("kg/h", "t/h"): 1e-3, ("kg/h", "kg/d"): 24.0}

_PER_TRIP = re.compile(r"\bper\s+(?:transport\s+mission|delivery(?:\s+mission|\s+trip)?|trip)\b", re.I)
_PER_CYCLE = re.compile(r"\b(?:per|during a single)\b[^.]*\b(?:cycle|batch)\b", re.I)
_PERIOD = re.compile(r"\b(?:during|per|(?:in|over|within)\s+any)\s+(?:an?\s+|any\s+)?(\d+(?:\.\d+)?)\s*-?\s*h(?:ours?|r)?\b", re.I)
_PER_TIME = re.compile(r"\b(?:per|each|every)\s+(day|hour)\b", re.I)
_PER_OTHER = re.compile(r"\bper\s+(?!cent\b)([a-z]+)", re.I)
_ALWAYS = re.compile(r"\b(?:maintain|keep|remain|stay|at all times|always|never|continuous(?:ly)?|throughout)\b", re.I)
_OVER_RUN = re.compile(r"\b(?:during|over|by the end of|at the end of)\s+(?:a|an|the)\s+(?:\w+\s+)?(?:mission|simulation|run)\b", re.I)


def _unit(unit: Optional[str]) -> Optional[str]:
    if not unit:
        return None
    unit = unit.strip().strip("'")
    return _UNIT_ALIASES.get(unit, unit)


def _convert(value: float, src: Optional[str], dst: Optional[str]) -> Optional[float]:
    src, dst = _unit(src), _unit(dst)
    if src == dst or not dst:
        return value
    if not src:
        return None
    factor = _CONVERSIONS.get((src, dst))
    return value * factor if factor is not None else None


def _compare(value: float, operator: str, target: float) -> bool:
    tol = 1e-9 * max(1.0, abs(target))
    return {">=": value >= target - tol, ">": value > target, "<=": value <= target + tol, "<": value < target,
            "==": abs(value - target) <= max(tol, 1e-6 * abs(target)), "!=": abs(value - target) > tol}.get(operator, False)


def _margin(value: float, operator: str, target: float) -> Optional[float]:
    if operator in (">=", ">"):
        return value - target
    if operator in ("<=", "<"):
        return target - value
    if operator == "==":
        return -abs(value - target)
    return None


# ---------------------------------------------------------------------------------------
# Checking

def _module_of(constraint: Dict[str, Any], req: Dict[str, Any]) -> str:
    target = constraint.get("target") or ((req.get("subject") or {}).get("target")) or SYSTEM
    parts = str(target).split(".")
    return parts[1] if len(parts) > 1 else SYSTEM


def _worst(low: float, high: float, operator: str, target: float) -> float:
    """The value between low and high that is the hardest on the constraint."""
    if operator in (">=", ">"):
        return low
    if operator in ("<=", "<"):
        return high
    return max((low, high), key=lambda v: abs(v - target))


def _window_extremes(hourly: List[float], hours: float) -> Optional[Tuple[float, float]]:
    """Lowest and highest amount accumulated in any window of `hours` hours."""
    n = int(hours)
    if n != hours or n < 1 or len(hourly) <= n:
        return None
    amounts = [b - a for a, b in zip(hourly, hourly[n:])]
    return min(amounts), max(amounts)


def _measure(entry: Dict[str, Any], text: str, operator: str, target: float,
             scale: float) -> Tuple[Optional[float], str, str]:
    """(value the statement is about, what it is, note). `scale` converts to the unit of the target.
    The value is None when the run or the statement does not say which value counts."""
    kind = entry.get("kind")

    def worst(low: float, high: float) -> float:
        return _worst(low * scale, high * scale, operator, target)

    if kind in ("total", "trip"):
        for pattern, basis, what in ((_PER_TRIP, "per_trip", "trip"), (_PER_CYCLE, "per_cycle", "processing cycle")):
            if kind == "trip" and basis == "per_trip" or pattern.search(text):
                stats = entry.get(basis)
                if not stats:
                    return None, f"per {what}", f"The DES has no completed {what} to check for this quantity."
                return worst(stats["min"], stats["max"]), f"Worst {what}", f"{stats['count']} completed {what}s checked."
        period, per_time = _PERIOD.search(text), _PER_TIME.search(text)
        if period or per_time:
            hours = float(period.group(1)) if period else 24.0 if per_time.group(1).lower() == "day" else 1.0
            extremes = _window_extremes(entry.get("hourly") or [], hours)
            if extremes is None:
                return None, f"per {hours:g} h", f"The run is too short to hold a full period of {hours:g} h."
            return worst(*extremes), f"Worst {hours:g} h period", ""
        other = _PER_OTHER.search(text)
        if other:
            return None, "Total over the run", (f"The DES gives a total over the run, the statement asks for a value "
                                                f"per {other.group(1)}: not a time base the check knows.")
        return entry["value"] * scale, "Total over the run", ""
    if kind == "rate":
        return entry["value"] * scale, "Average over the run", ""
    if kind == "run":
        value = entry["value"] * scale
        if operator in (">=", ">") and not _compare(value, operator, target):
            return None, "Simulated duration", (f"The run only covers {entry['value']:g} {entry['unit']}: it cannot "
                                                "show the required duration. Simulate at least that long to conclude.")
        return value, "Simulated duration", ""

    # design or state: the value may have changed during the run
    low, high, end = entry["min"], entry["max"], entry["value"]
    if low == high:
        return end * scale, "Value the DES ran with" if kind == "design" else "Value during the run", ""
    if _ALWAYS.search(text):
        return worst(low, high), "Worst value of the run", ""
    if _OVER_RUN.search(text):
        return end * scale, "Value at the end of the run", ""
    if len({_compare(v * scale, operator, target) for v in (low, high, end)}) == 1:
        return worst(low, high), "Worst value of the run", ""
    return None, "Value during the run", (
        f"The value goes from {low * scale:g} to {high * scale:g} during the run and ends at {end * scale:g}: the "
        "statement must say which one counts (“maintain” = at all times, “during a mission simulation” = at the end).")


def check_constraint(constraint: Dict[str, Any], req: Dict[str, Any], published: Optional[Dict[str, Any]],
                     active: List[str]) -> Dict[str, Any]:
    module = _module_of(constraint, req)
    attribute = constraint.get("attribute") or constraint.get("variable")
    operator = constraint.get("operator")
    target = constraint.get("value")
    unit = _unit(constraint.get("unit"))
    out: Dict[str, Any] = {
        "expression": constraint.get("expression"), "module": module, "attribute": attribute,
        "operator": operator, "target": target, "unit": unit,
        "source": None, "evidence": None, "evidence_path": None, "basis": None,
        "instances": [], "value": None, "margin": None, "margin_pct": None, "status": INCONCLUSIVE, "note": "",
    }
    if not constraint.get("target") and not req.get("subject"):
        out.update(status=NOT_APPLICABLE, note="No module carries this requirement in the model (no subject).")
        return out
    if module != SYSTEM and active and module not in active:
        out.update(status=NOT_APPLICABLE, note=f"{module} is not active in this scenario.")
        return out
    if isinstance(target, bool) or not isinstance(target, (int, float)) or operator not in (">=", ">", "<=", "<", "==", "!="):
        out["note"] = "The target is not a number: nothing to compare."
        return out
    if not published:
        out["note"] = RERUN
        return out

    copies = {name: values[attribute] for name, values in (_dig(published, f"modules.{module}") or {}).items()
              if attribute in values}
    if not copies:
        reasons = _dig(published, f"not_simulated.{module}") or {}
        out["note"] = reasons.get(attribute) or reasons.get("*") or (
            f"The DES gives no value for {module}.{attribute}: verify this requirement another way "
            "(analysis, inspection or test), or add the quantity to the DES.")
        return out

    text = req.get("text") or ""
    notes: List[str] = []
    checked = []
    for name, entry in copies.items():
        out.update(source="config" if entry["kind"] == "design" else "des", basis=entry["kind"],
                   evidence_path=f"SysML_Values.modules.{module}.<copy>.{attribute}")
        scale = _convert(1.0, entry.get("unit"), unit)
        if scale is None:
            out["note"] = f"Cannot compare {entry.get('unit') or 'a number without unit'} (DES) with {unit} (requirement)."
            return out
        if not unit and entry.get("unit"):
            notes.append(f"The requirement gives no unit: compared in {entry['unit']}, the unit of the DES.")
        value, what, note = _measure(entry, text, operator, float(target), scale)
        out["evidence"] = what
        if note:
            notes.append(f"{name}: {note}" if len(copies) > 1 else note)
        if value is None:
            checked.append({"name": name, "value": None, "status": INCONCLUSIVE, "margin": None})
            continue
        checked.append({"name": name, "value": float(f"{value:.10g}"),
                        "status": PASS if _compare(value, operator, float(target)) else FAIL,
                        "margin": float(f"{_margin(value, operator, float(target)) or 0.0:.10g}")})

    # A parameter the DES ran with that is not the one of the SysML model
    model_value = constraint.get("model_value")
    if out["source"] == "config" and isinstance(model_value, (int, float)) and checked[0]["value"] is not None \
            and abs(model_value - checked[0]["value"]) > 1e-9 * max(1.0, abs(model_value)):
        notes.append(f"The SysML model says {model_value:g}; the DES ran with {checked[0]['value']:g}.")

    out["instances"] = checked
    worst = min(checked, key=lambda c: (c["status"] != FAIL, c["status"] != INCONCLUSIVE, c["margin"] or 0.0))
    out["value"], out["margin"] = worst["value"], worst["margin"]
    if target and worst["margin"] is not None:
        out["margin_pct"] = round(100 * worst["margin"] / abs(float(target)), 2)
    out["status"] = worst["status"]
    out["note"] = " ".join(dict.fromkeys(notes))
    return out


def _combine(statuses: List[str]) -> str:
    if FAIL in statuses:
        return FAIL
    if INCONCLUSIVE in statuses:
        return INCONCLUSIVE
    if NOT_READY in statuses:
        return NOT_READY
    if PASS in statuses:
        return PASS
    if NOT_APPLICABLE in statuses:
        return NOT_APPLICABLE
    return NO_CRITERION


def _level(req: Dict[str, Any]) -> int:
    base = 2 if re.search("subsystem", str(req.get("package")), re.I) else 1
    return min(base + int(req.get("level") or 0), 3)


def _active_modules(des: Dict[str, Any]) -> List[str]:
    """Modules the DES run simulated.

    Sim_Metrics.Active_Nodes only lists the modules the DES toggles itself (ISRU plant, rovers,
    power, habitat, landing zone). Modules such as the propellant depot are built from the
    placed instances of the scenario builder, so those are added too.
    """
    results = des.get("results") or {}
    active = set(_dig(results, "Sim_Metrics.Active_Nodes") or des.get("des_active_nodes") or [])
    instances = _dig(results, "Scenario_Config.scenario_builder.instances") or []
    active.update(i.get("type") for i in instances
                  if isinstance(i, dict) and i.get("type") and i.get("placed", True))
    return sorted(active)


def _manual_review(requirement: Dict[str, Any], reviews: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    review = reviews.get(requirement.get("id"))
    if review is None:
        return None
    if not isinstance(review, dict):
        return {"status": NOT_READY, "message": "Manual review must be an object."}
    outcome, reviewer = review.get("outcome"), review.get("reviewer")
    evidence, note = review.get("evidence"), review.get("note")
    if outcome not in (PASS, FAIL):
        return {"status": NOT_READY, "message": "Manual review outcome must be pass or fail."}
    if not isinstance(reviewer, str) or not reviewer.strip():
        return {"status": NOT_READY, "message": "Manual review must identify the reviewer."}
    if (not isinstance(evidence, list) or not evidence
            or not all(isinstance(item, str) and item.strip() for item in evidence)):
        return {"status": NOT_READY, "message": "Manual review must include at least one evidence reference."}
    if not isinstance(note, str) or not note.strip():
        return {"status": NOT_READY, "message": "Manual review must include a rationale."}
    return {"status": outcome, "reviewer": reviewer.strip(), "evidence": evidence, "note": note.strip()}


def check(requirements: List[Dict[str, Any]], des: Dict[str, Any],
          reviews: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    reviews = reviews or {}
    published = _dig(des, "results.SysML_Values")
    active = _active_modules(des)
    entries: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for req in requirements:
        key = req.get("id") or req.get("name")
        constraints = [check_constraint(c, req, published, active) for c in req.get("constraints") or []]
        review = _manual_review(req, reviews)
        declared_method = req.get("verified_by") or []
        if constraints:
            status = _combine([c["status"] for c in constraints])
        elif review and review.get("status") in (PASS, FAIL):
            status = review["status"]
        elif review:
            status = NOT_READY
        elif declared_method:
            status = NOT_READY
            review = {"status": NOT_READY,
                      "message": "A verification method is declared, but no manual evidence review is recorded."}
        else:
            status = NO_CRITERION
        entries[key] = {"id": req.get("id"), "name": req.get("name"), "level": _level(req),
                        "text": req.get("text") or "",
                        "parent": req.get("parent"), "children": list(req.get("children") or []),
                        "derived_from": list(req.get("derived_from") or []), "derives": list(req.get("derives") or []),
                        "status": status, "rollup": None, "constraints": constraints,
                        "verified_by": declared_method, "manual_review": review,
                        "_kids": list(req.get("children") or []) + list(req.get("derives") or [])}
        order.append(key)

    def rollup(key: str, seen: Tuple[str, ...] = ()) -> str:
        entry = entries[key]
        if entry["rollup"] is None:
            statuses = [entry["status"]] + [rollup(k, seen + (key,)) for k in entry["_kids"]
                                            if k in entries and k not in seen]
            entry["rollup"] = _combine(statuses)
        return entry["rollup"]

    for key in order:
        rollup(key)
    reqs = []
    for key in order:
        entry = entries[key]
        entry.pop("_kids")
        reqs.append(entry)

    summary = {s: 0 for s in (PASS, FAIL, INCONCLUSIVE, NOT_READY, NOT_APPLICABLE, NO_CRITERION)}
    for entry in reqs:
        # Requirements with a criterion of their own, counted with the verdict of their branch.
        summary[entry["rollup"] if entry["status"] != NO_CRITERION else NO_CRITERION] += 1
    summary["checked"] = summary[PASS] + summary[FAIL]
    return {"active_modules": active, "summary": summary, "requirements": reqs}


# ---------------------------------------------------------------------------------------
# Files

def load_requirements(slug: str, root: Path) -> List[Dict[str, Any]]:
    json_path = root / "clean_database" / "json" / slug / f"{slug}.json"
    if json_path.exists():
        data = json.loads(json_path.read_text(encoding="utf-8"))
        if data.get("requirements"):
            return data["requirements"]
    sysml_path = root / "clean_database" / "sysml" / f"{slug}.sysml"
    from S24.sysml.main_api import sysml_to_json_transformer
    return sysml_to_json_transformer(verbose=0, sysml_text=sysml_path.read_text(encoding="utf-8"),
                                     namespace="S24_PIPELINE").get("requirements") or []


def _stable_hash(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _write_history(path: Path, report: Dict[str, Any]) -> None:
    history = []
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(existing, list):
            raise ValueError(f"Verification history is not a JSON list: {path}")
        history = existing
    run_id = report["run_id"]
    history = [item for item in history if item.get("run_id") != run_id]
    history.append(report)
    path.write_text(json.dumps(history, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def run(slug: str, root: Path = Path("."), des_path: Optional[Path] = None,
        out_path: Optional[Path] = None, reviews_path: Optional[Path] = None) -> Dict[str, Any]:
    out_dir = root / "outputs" / "scenarios" / slug
    des_path = des_path or out_dir / "des_results.json"
    out_path = out_path or out_dir / "requirements_check.json"
    des = json.loads(des_path.read_text(encoding="utf-8"))
    requirements = load_requirements(slug, root)
    reviews = json.loads(reviews_path.read_text(encoding="utf-8")) if reviews_path else {}
    if not isinstance(reviews, dict):
        raise ValueError("Manual reviews must be a JSON object keyed by requirement ID.")
    known_ids = {req.get("id") for req in requirements}
    unknown_reviews = set(reviews) - known_ids
    if unknown_reviews:
        raise ValueError("Manual reviews contain unknown requirement IDs: " + ", ".join(sorted(unknown_reviews)))
    configuration = des.get("inputs") or _dig(des, "results.Scenario_Config") or {}
    request_id = des.get("request_id")
    run_id = des.get("written_at") or (request_id if str(request_id).lower() != "manual" else None) or _stable_hash(des)[:16]
    report = {
        "schema_version": 3,
        "scenario": slug,
        "run_id": str(run_id),
        "request_id": request_id,
        "checked_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "des_results": str(des_path.relative_to(root)) if des_path.is_relative_to(root) else str(des_path),
        "des_written_at": des.get("written_at"),
        "des_status": des.get("status"),
        "configuration_hash": _stable_hash(configuration),
        "requirements_hash": _stable_hash(requirements),
        "reviews_file": reviews_path.name if reviews_path else None,
    }
    report.update(check(requirements, des, reviews))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _write_history(out_dir / "requirements_check_history.json", report)
    return report


def _markdown(report: Dict[str, Any]) -> str:
    s = report["summary"]
    icon = {PASS: "✅", FAIL: "❌", INCONCLUSIVE: "⚪", NOT_APPLICABLE: "–", NO_CRITERION: "·"}
    lines = [f"### Requirements check — {report['scenario']}",
             f"{s[PASS]} pass · {s[FAIL]} fail · {s[INCONCLUSIVE]} inconclusive · {s[NOT_APPLICABLE]} not applicable", "",
             "| Requirement | Verdict | Value | Criterion |", "|---|---|---|---|"]
    lines.insert(1, f"{s[NOT_READY]} not ready")
    for r in report["requirements"]:
        for c in r["constraints"]:
            value = "—" if c["value"] is None else f"{c['value']:g} {c['unit'] or ''}".strip()
            lines.append(f"| {r['id']} {r['name']} | {icon[c['status']]} {c['status']} | {value} | `{c['expression']}` |")
    return "\n".join(lines) + "\n"


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--scenario", required=True, help="scenario slug, e.g. ISRU_MissionV3")
    parser.add_argument("--root", default=".", help="repository root")
    parser.add_argument("--des", help="DES results file (default: outputs/scenarios/<slug>/des_results.json)")
    parser.add_argument("--out", help="report file (default: outputs/scenarios/<slug>/requirements_check.json)")
    parser.add_argument("--reviews", help="Optional JSON file of manual reviews keyed by requirement ID")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    report = run(args.scenario, root, Path(args.des).resolve() if args.des else None,
                 Path(args.out).resolve() if args.out else None,
                 Path(args.reviews).resolve() if args.reviews else None)
    s = report["summary"]
    print(f"[requirements_check] {args.scenario}: {s[PASS]} pass, {s[FAIL]} fail, "
          f"{s[INCONCLUSIVE]} inconclusive, {s[NOT_READY]} not ready, {s[NOT_APPLICABLE]} not applicable")
    summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_file:
        with open(summary_file, "a", encoding="utf-8") as fh:
            fh.write(_markdown(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
