"""Checks the requirements of a scenario against the results of its last DES run.

Inputs
  * clean_database/json/<slug>/<slug>.json  ->  "requirements" (written by the SysML parser)
  * outputs/scenarios/<slug>/des_results.json  (written by run_des.yml)
Output
  * outputs/scenarios/<slug>/requirements_check.json

For each constraint of a requirement (`attribute <op> value [unit]`), EVIDENCE says where its value
is found: the configuration the DES actually ran with ("config"), a simulation result ("des"), or,
when the DES has neither, the value written in the SysML model ("model"). Rules:
  * subject = a module: every simulated copy of the module must meet the constraint, the verdict is
    the worst copy; subject = LSP1 (the system): one value for the whole system;
  * a module that is not active in the scenario makes its requirements "not_applicable";
  * units are converted when needed (e.g. hours -> days);
  * time base: a "per trip" limit checked against a total over the run passes when the total itself
    is under the limit (each trip is then under it too), otherwise it is "inconclusive"; a limit
    "during an N hour period" is compared to the average energy per N hours.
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
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

SYSTEM = "LSP1"
PASS, FAIL, INCONCLUSIVE, NOT_APPLICABLE, NO_CRITERION = "pass", "fail", "inconclusive", "not_applicable", "no_criterion"

Instances = List[Tuple[str, Any]]


# ---------------------------------------------------------------------------------------
# Reading the DES results

def _dig(data: Any, path: str) -> Any:
    for key in path.split("."):
        if not isinstance(data, dict) or key not in data:
            return None
        data = data[key]
    return data


def _copies(results: Dict[str, Any], section: str, path: str) -> Instances:
    """One value per simulated copy of a module (fleet totals left out)."""
    block = results.get(section) or {}
    return [(name, _dig(entry, path)) for name, entry in block.items()
            if name != "Fleet_Totals" and isinstance(entry, dict)]


def _one(results: Dict[str, Any], path: str, name: str = "") -> Instances:
    return [(name or path.split(".")[0], _dig(results, path))]


def _delivery_rate(results: Dict[str, Any]) -> Instances:
    delivered = _dig(results, "MoEs.Total_LOX_Delivered_kg")
    hours = _dig(results, "Sim_Metrics.Simulation_Duration_hr")
    value = delivered / hours if isinstance(delivered, (int, float)) and hours else None
    return [("LSP1", value)]


class Evidence:
    def __init__(self, source: str, label: str, path: str, unit: Optional[str],
                 read: Optional[Callable[[Dict[str, Any]], Instances]], basis: str = "run", note: str = ""):
        self.source, self.label, self.path, self.unit = source, label, path, unit
        self.read, self.basis, self.note = read, basis, note


CFG = "Scenario_Config."

# Module.attribute -> where its value comes from. "basis": what the value covers
# (run = the whole simulated run, cycle = one processing cycle, design = a fixed value).
EVIDENCE: Dict[str, Evidence] = {
    # System (LSP1)
    "LSP1.missionDuration": Evidence("des", "Simulated duration", "Sim_Metrics.Simulation_Duration_hr", "h",
                                     lambda r: _one(r, "Sim_Metrics.Simulation_Duration_hr", "LSP1"), "design"),
    "LSP1.loxDeliveryRate": Evidence("des", "LOX delivered / simulated hours",
                                     "MoEs.Total_LOX_Delivered_kg / Sim_Metrics.Simulation_Duration_hr",
                                     "kg/h", _delivery_rate, "design"),
    "LSP1.landingLatitude": Evidence("none", "Landing site latitude", "", None, None,
                                     note="The landing site is chosen in Urban Planning: it is not in the DES results."),
    "LSP1.landingLongitude": Evidence("none", "Landing site longitude", "", None, None,
                                      note="The landing site is chosen in Urban Planning: it is not in the DES results."),
    # ISRU plant (one entry per plant in ISRU_Plants)
    "ISRUPlant.processingRate": Evidence("config", "Processing rate the DES ran with", CFG + "isru.processing_rate_kg_hr",
                                         "kg/h", lambda r: _one(r, CFG + "isru.processing_rate_kg_hr", "ISRUPlant"), "design"),
    "ISRUPlant.regolithReceived": Evidence("des", "Regolith received", "ISRU_Plants.<plant>.Regolith_Received_kg", "kg",
                                           lambda r: _copies(r, "ISRU_Plants", "Regolith_Received_kg")),
    "ISRUPlant.LOXStored": Evidence("des", "LOX produced", "ISRU_Plants.<plant>.Total_LOX_Production_kg", "kg",
                                    lambda r: _copies(r, "ISRU_Plants", "Total_LOX_Production_kg")),
    "ISRUPlant.totalEnergyConsumed": Evidence("des", "Energy per processing cycle",
                                              "ISRU_Plants.<plant>.Equation_Outputs.EnergyConsumed", "kW*h",
                                              lambda r: _copies(r, "ISRU_Plants", "Equation_Outputs.EnergyConsumed"), "cycle"),
    "ISRUPlant.processingUptime": Evidence("des", "Operational hours", "ISRU_Plants.<plant>.Total_Operational_Hours", "h",
                                           lambda r: _copies(r, "ISRU_Plants", "Total_Operational_Hours")),
    # Regolith rover (one entry per rover in Regolith_Cargo_Rovers)
    "RegolithRover.maxCapacity": Evidence("config", "Cargo capacity the DES ran with", CFG + "rovers.regolith.max_capacity_kg",
                                          "kg", lambda r: _one(r, CFG + "rovers.regolith.max_capacity_kg", "RegolithRover"), "design"),
    "RegolithRover.loadPerDelivery": Evidence("config", "Load per trip the DES ran with", CFG + "regolith.rover_load_kg",
                                              "kg", lambda r: _one(r, CFG + "regolith.rover_load_kg", "RegolithRover"), "design"),
    "RegolithRover.totalEnergyConsumed": Evidence("des", "Energy consumed over the run",
                                                  "Regolith_Cargo_Rovers.<rover>.Energy_Consumed_kWh", "kW*h",
                                                  lambda r: _copies(r, "Regolith_Cargo_Rovers", "Energy_Consumed_kWh")),
    "RegolithRover.batteryCapacity": Evidence("des", "Battery capacity", "Regolith_Cargo_Rovers.<rover>.Battery_Capacity_kWh",
                                              "kW*h", lambda r: _copies(r, "Regolith_Cargo_Rovers", "Battery_Capacity_kWh"), "design"),
    "RegolithRover.totalDistanceTraveled": Evidence("des", "Distance travelled", "Regolith_Cargo_Rovers.<rover>.Total_Distance_km",
                                                    "km", lambda r: _copies(r, "Regolith_Cargo_Rovers", "Total_Distance_km")),
    # LOX rover (one entry per rover in LOX_Cargo_Rovers)
    "LOXRover.maxCapacity": Evidence("config", "Cargo capacity the DES ran with", CFG + "rovers.lox.max_capacity_kg",
                                     "kg", lambda r: _one(r, CFG + "rovers.lox.max_capacity_kg", "LOXRover"), "design"),
    "LOXRover.batteryCapacity": Evidence("des", "Battery capacity", "LOX_Cargo_Rovers.<rover>.Battery_Capacity_kWh",
                                         "kW*h", lambda r: _copies(r, "LOX_Cargo_Rovers", "Battery_Capacity_kWh"), "design"),
    "LOXRover.totalEnergyConsumed": Evidence("des", "Energy consumed over the run", "LOX_Cargo_Rovers.<rover>.Energy_Consumed_kWh",
                                             "kW*h", lambda r: _copies(r, "LOX_Cargo_Rovers", "Energy_Consumed_kWh")),
    "LOXRover.hoursPerKm": Evidence("config", "Travel time per km the DES ran with", CFG + "rovers.travel_time_hr_per_km",
                                    "h/km", lambda r: _one(r, CFG + "rovers.travel_time_hr_per_km", "LOXRover"), "design"),
    # Propellant depot
    "PropellantDepot.loxStored": Evidence("des", "LOX stored in the depot", "Propellant_Depots.<depot>.LOX_Stored_kg", "kg",
                                          lambda r: _copies(r, "Propellant_Depots", "LOX_Stored_kg")),
    "PropellantDepot.loxStorageCapacity": Evidence("none", "LOX storage capacity", "", None, None,
                                                   note="Design value not modelled in the DES: needs a review."),
    # ISRU excavation
    "ISRUExcavation.regolithDelivered": Evidence("des", "Regolith delivered to the plants", "MoEs.Total_Regolith_Received_kg",
                                                 "kg", lambda r: _one(r, "MoEs.Total_Regolith_Received_kg", "ISRUExcavation")),
    # Solar power system
    "SolarPowerSystem.powerOutput": Evidence("config", "Power output the DES ran with", CFG + "power.supply.power_output_kw",
                                             "kW", lambda r: _one(r, CFG + "power.supply.power_output_kw", "SolarPowerSystem"), "design"),
    "SolarPowerSystem.batteryCapacity": Evidence("des", "Battery capacity", "Solar_Power_System.Battery_Capacity_kWh", "kW*h",
                                                 lambda r: _one(r, "Solar_Power_System.Battery_Capacity_kWh", "SolarPowerSystem"), "design"),
    "SolarPowerSystem.totalEnergyGenerated": Evidence("des", "Energy generated", "Solar_Power_System.Total_Generated_kWh", "kW*h",
                                                      lambda r: _one(r, "Solar_Power_System.Total_Generated_kWh", "SolarPowerSystem")),
    # Launch and landing site, habitat
    "LaunchLandingZone.utilitiesPowerRate": Evidence("config", "Utility power the DES ran with",
                                                     CFG + "power.module_models.LaunchLandingZone.average_kw", "kW",
                                                     lambda r: _one(r, CFG + "power.module_models.LaunchLandingZone.average_kw",
                                                                    "LaunchLandingZone"), "design"),
    "HabitationModule.constantPowerRate": Evidence("config", "Continuous power the DES ran with",
                                                   CFG + "power.module_models.HabitationModule.average_kw", "kW",
                                                   lambda r: _one(r, CFG + "power.module_models.HabitationModule.average_kw",
                                                                  "HabitationModule"), "design"),
    "HabitationModule.totalEnergyConsumed": Evidence("des", "Energy consumed over the run", "Habitat.Energy_Consumed_kWh",
                                                     "kW*h", lambda r: _one(r, "Habitat.Energy_Consumed_kWh", "HabitationModule")),
}

# Unit conversions: (from, to) -> factor. kWh and kW*h are the same unit.
_UNIT_ALIASES = {"kWh": "kW*h", "hr": "h", "day": "d", "days": "d", "°": "°", "deg": "°"}
_CONVERSIONS = {("h", "d"): 1 / 24, ("d", "h"): 24.0, ("min", "h"): 1 / 60, ("h", "min"): 60.0,
                ("W*h", "kW*h"): 1e-3, ("kW*h", "W*h"): 1e3, ("t", "kg"): 1e3, ("kg", "t"): 1e-3}

_PER_TRIP = re.compile(r"\bper\s+(?:transport\s+mission|delivery(?:\s+mission|\s+trip)?|trip)\b", re.I)
_PER_CYCLE = re.compile(r"\b(?:per|during a single)\b[^.]*\b(?:cycle|batch)\b", re.I)
_PERIOD = re.compile(r"\bduring an?\s+(\d+(?:\.\d+)?)\s*-?\s*hours?\b", re.I)


def _unit(unit: Optional[str]) -> Optional[str]:
    if not unit:
        return None
    unit = unit.strip().strip("'")
    return _UNIT_ALIASES.get(unit, unit)


def _convert(value: float, src: Optional[str], dst: Optional[str]) -> Optional[float]:
    src, dst = _unit(src), _unit(dst)
    if not src or not dst or src == dst:
        return value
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


def check_constraint(constraint: Dict[str, Any], req: Dict[str, Any], results: Dict[str, Any],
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
    if not isinstance(target, (int, float)) or operator not in (">=", ">", "<=", "<", "==", "!="):
        out["note"] = "The target is not a number: nothing to compare."
        return out

    evidence = EVIDENCE.get(f"{module}.{attribute}")
    values: Instances = []
    if evidence is not None and evidence.read is not None:
        values = [(name, v) for name, v in evidence.read(results) if isinstance(v, (int, float))]
        out.update(source=evidence.source, evidence=evidence.label, evidence_path=evidence.path, basis=evidence.basis)
        src_unit = evidence.unit
    if not values:
        # No value in the DES: fall back on the value written in the SysML model, if any.
        model_value = constraint.get("model_value")
        if isinstance(model_value, (int, float)) and not (evidence is not None and evidence.basis == "run"):
            values = [(module, model_value)]
            out.update(source="model", evidence="Value in the SysML model", evidence_path=f"{module}.{attribute}",
                       basis="design")
            src_unit = unit
        else:
            ignored = _dig(results, "Scenario_Config.power.ignore_power")
            if ignored and module == "SolarPowerSystem":
                out["note"] = "Power was not simulated in this run (Ignore power constraints was on)."
            else:
                out["note"] = (evidence.note if evidence is not None and evidence.note
                               else f"No value for {module}.{attribute} in the DES results.")
            return out

    text = req.get("text") or ""
    per_trip = bool(_PER_TRIP.search(text))
    per_cycle = bool(_PER_CYCLE.search(text))
    period = _PERIOD.search(text)
    hours = _dig(results, "Sim_Metrics.Simulation_Duration_hr")
    notes = []

    checked = []
    for name, raw in values:
        value = _convert(float(raw), src_unit, unit)
        if value is None:
            out["note"] = f"Cannot convert {src_unit} to {unit}."
            return out
        if period and out["basis"] == "run" and isinstance(hours, (int, float)) and hours > 0:
            window = float(period.group(1))
            value = value * window / hours
            if not notes:
                notes.append(f"Average per {period.group(1)} h over the {hours:g} h run.")
        ok = _compare(value, operator, float(target))
        status = PASS if ok else FAIL
        if per_trip and out["basis"] == "run":
            # A total under a per-trip limit means every trip is under it; above it, the run cannot tell.
            if not ok or operator not in ("<=", "<"):
                status = INCONCLUSIVE
            if not notes:
                notes.append("The requirement is per trip; the DES gives a total over the run.")
        if per_cycle and out["basis"] not in ("cycle", "design") and not ok:
            status = INCONCLUSIVE
        checked.append({"name": name, "value": round(value, 6), "status": status,
                        "margin": round(_margin(value, operator, float(target)) or 0.0, 6)})

    out["instances"] = checked
    statuses = [c["status"] for c in checked]
    worst = min(checked, key=lambda c: (c["status"] != FAIL, c["status"] != INCONCLUSIVE, c["margin"]))
    out["value"], out["margin"] = worst["value"], worst["margin"]
    if target:
        out["margin_pct"] = round(100 * worst["margin"] / abs(float(target)), 2)
    out["status"] = FAIL if FAIL in statuses else INCONCLUSIVE if INCONCLUSIVE in statuses else PASS
    out["note"] = " ".join(notes)
    return out


def _combine(statuses: List[str]) -> str:
    if FAIL in statuses:
        return FAIL
    if INCONCLUSIVE in statuses:
        return INCONCLUSIVE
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


def check(requirements: List[Dict[str, Any]], des: Dict[str, Any]) -> Dict[str, Any]:
    results = des.get("results") or {}
    active = _active_modules(des)
    entries: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    for req in requirements:
        key = req.get("id") or req.get("name")
        constraints = [check_constraint(c, req, results, active) for c in req.get("constraints") or []]
        status = _combine([c["status"] for c in constraints]) if constraints else NO_CRITERION
        entries[key] = {"id": req.get("id"), "name": req.get("name"), "level": _level(req),
                        "text": req.get("text") or "",
                        "parent": req.get("parent"), "children": list(req.get("children") or []),
                        "derived_from": list(req.get("derived_from") or []), "derives": list(req.get("derives") or []),
                        "status": status, "rollup": None, "constraints": constraints,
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

    summary = {s: 0 for s in (PASS, FAIL, INCONCLUSIVE, NOT_APPLICABLE, NO_CRITERION)}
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


def run(slug: str, root: Path = Path("."), des_path: Optional[Path] = None,
        out_path: Optional[Path] = None) -> Dict[str, Any]:
    out_dir = root / "outputs" / "scenarios" / slug
    des_path = des_path or out_dir / "des_results.json"
    out_path = out_path or out_dir / "requirements_check.json"
    des = json.loads(des_path.read_text(encoding="utf-8"))
    report = {
        "schema_version": 1,
        "scenario": slug,
        "checked_at": _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds"),
        "des_results": str(des_path.relative_to(root)) if des_path.is_relative_to(root) else str(des_path),
        "des_written_at": des.get("written_at"),
        "des_status": des.get("status"),
    }
    report.update(check(load_requirements(slug, root), des))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def _markdown(report: Dict[str, Any]) -> str:
    s = report["summary"]
    icon = {PASS: "✅", FAIL: "❌", INCONCLUSIVE: "⚪", NOT_APPLICABLE: "–", NO_CRITERION: "·"}
    lines = [f"### Requirements check — {report['scenario']}",
             f"{s[PASS]} pass · {s[FAIL]} fail · {s[INCONCLUSIVE]} inconclusive · {s[NOT_APPLICABLE]} not applicable", "",
             "| Requirement | Verdict | Value | Criterion |", "|---|---|---|---|"]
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
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    report = run(args.scenario, root, Path(args.des).resolve() if args.des else None,
                 Path(args.out).resolve() if args.out else None)
    s = report["summary"]
    print(f"[requirements_check] {args.scenario}: {s[PASS]} pass, {s[FAIL]} fail, "
          f"{s[INCONCLUSIVE]} inconclusive, {s[NOT_APPLICABLE]} not applicable")
    summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_file:
        with open(summary_file, "a", encoding="utf-8") as fh:
            fh.write(_markdown(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
