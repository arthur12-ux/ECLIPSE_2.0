"""Publishes the values of a DES run under the names of the SysML model.

Each DES class declares, next to its own variables, the SysML attributes it gives a value to:

    SYSML_ATTRIBUTES = {"batteryCharge": ("batteryCharge", "kW*h", "state"), ...}
    #                    SysML name       DES variable     unit    kind

The run then writes a "SysML_Values" block in its results, read by S24/sysml/requirements_check.py:

    SysML_Values.modules.<Module>.<instance>.<attribute> =
        {"unit", "kind", "value" (end of run), "min", "max", "hourly"?, "per_trip"?, "per_cycle"?}
    SysML_Values.not_simulated.<Module>.<attribute> = why the run gives no value

Kinds:
    design  a parameter, with the value the DES ran with (not always the one written in the SysML)
    state   a level that goes up and down: value at the end, lowest and highest value of the run
    total   a quantity accumulated since the start of the run
    trip    one value per completed round trip of a rover
    rate    an average over the whole run
    run     the simulated duration itself

Publishing only reads the simulation: it never changes it. To make a new quantity checkable, declare
it in its class, then refresh the catalogue read by the "Add a requirement" form:

    python -m S24.DES_pipeline_version.sysml_results --write
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from simpy.events import URGENT

SCHEMA_VERSION = 1
SYSTEM = "LSP1"
CATALOGUE_PATH = Path(__file__).with_name("sysml_attributes.json")
KINDS = ("design", "state", "total", "trip", "rate", "run")

SYSTEM_ATTRIBUTES = {
    "missionDuration": ("h", "run"),
    "loxDeliveryRate": ("kg/h", "rate"),
}

# Attributes used by the model or by a requirement that no DES variable represents.
NOT_SIMULATED = {
    SYSTEM: {
        "landingLatitude": "The landing site is chosen in Urban Planning, not simulated by the DES.",
        "landingLongitude": "The landing site is chosen in Urban Planning, not simulated by the DES.",
    },
    "PropellantDepot": {
        "loxStorageCapacity": "The DES gives the propellant depot no storage limit.",
    },
}


def _number(value):
    """Plain float with 10 significant digits (6.5e-06 must not be rounded to 0.000007)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return float(f"{value:.10g}")


def _stats(values):
    return {"count": len(values), "min": _number(min(values)), "max": _number(max(values)),
            "mean": _number(sum(values) / len(values))}


class _Watched:
    """One attribute of one instance, followed during the run."""

    def __init__(self, read, unit, kind):
        self.read, self.unit, self.kind = read, unit, kind
        self.min = self.max = self.value = None
        self.hourly = []

    def sample(self):
        value = self.read()
        self.value = value
        if self.min is None or value < self.min:
            self.min = value
        if self.max is None or value > self.max:
            self.max = value


class SysmlPublisher:
    def __init__(self):
        self._watched = {}        # (module, instance, attribute) -> _Watched
        self._records = []        # (module, instance, object)
        self._fixed = {}          # (module, instance, attribute) -> entry
        self._not_simulated = {module: dict(reasons) for module, reasons in NOT_SIMULATED.items()}

    def register(self, module, instance, obj, readers=None, not_simulated=None):
        """Follow every attribute `obj` declares in SYSML_ATTRIBUTES.

        readers: {attribute: function} for a value that is not a plain variable of the object;
        not_simulated: {attribute: reason} for attributes this run gives no meaningful value to.
        """
        readers, reasons = readers or {}, not_simulated or {}
        self._records.append((module, instance, obj))
        for name, (variable, unit, kind) in obj.SYSML_ATTRIBUTES.items():
            if name in reasons:
                self.not_simulated(module, name, reasons[name])
            elif kind != "trip":
                read = readers.get(name) or (lambda o=obj, v=variable: getattr(o, v))
                self._watched[(module, instance, name)] = _Watched(read, unit, kind)

    def not_simulated(self, module, attribute, reason):
        """attribute "*" = every attribute of the module."""
        self._not_simulated.setdefault(module, {})[attribute] = reason

    def publish(self, module, instance, attribute, value, unit, kind):
        value = _number(value)
        if value is not None:
            self._fixed[(module, instance, attribute)] = {
                "unit": unit, "kind": kind, "value": value, "min": value, "max": value}

    def _sample(self):
        for watched in self._watched.values():
            watched.sample()

    def _record_hour(self):
        for watched in self._watched.values():
            if watched.kind == "total":
                watched.hourly.append(_number(watched.value))

    def run(self, env, until):
        """env.run(until=until), reading the followed values after every event.

        hourly[h] is the total once every event up to hour h is done. Only hours before the end of
        the run are kept: SimPy does not process the events planned at the very last instant.
        """
        # Same end of run as env.run(until=until): an urgent event at the last instant.
        stop = env.event()
        stop._ok, stop._value = True, None
        env.schedule(stop, URGENT, until - env.now)

        self._sample()
        hour = 0
        while not stop.processed:
            upcoming = env.peek()
            while hour < upcoming:
                self._record_hour()
                hour += 1
            env.step()
            self._sample()

    def results(self):
        modules = {}
        for (module, instance, name), watched in self._watched.items():
            value = _number(watched.value)
            if value is None:
                continue
            entry = {"unit": watched.unit, "kind": watched.kind, "value": value,
                     "min": _number(watched.min), "max": _number(watched.max)}
            if watched.kind == "total":
                entry["hourly"] = watched.hourly
            modules.setdefault(module, {}).setdefault(instance, {})[name] = entry
        for (module, instance, name), entry in self._fixed.items():
            modules.setdefault(module, {}).setdefault(instance, {})[name] = entry
        for module, instance, obj in self._records:
            entries = modules.setdefault(module, {}).setdefault(instance, {})
            for basis, records in (("per_trip", getattr(obj, "tripRecords", None)),
                                   ("per_cycle", getattr(obj, "cycleRecords", None))):
                for name in (records[0] if records else ()):
                    stats = _stats([record[name] for record in records])
                    variable, unit, kind = obj.SYSML_ATTRIBUTES[name]
                    if kind == "trip":
                        entries[name] = {"unit": unit, "kind": kind, "value": _number(records[-1][name]),
                                         "min": stats["min"], "max": stats["max"], basis: stats}
                    elif name in entries:
                        entries[name][basis] = stats
        return {"schema_version": SCHEMA_VERSION, "modules": modules, "not_simulated": self._not_simulated}


# ---------------------------------------------------------------------------------------
# Catalogue of what the ISRU engine can publish, for the "Add a requirement" form

def catalogue():
    from S24.DES_pipeline_version.CommunicationModule import CommunicationModule
    from S24.DES_pipeline_version.HabitationModule import HabitationModule
    from S24.DES_pipeline_version.ISRU_DES_Model_V5_2_PV import PropellantDepotRuntime, RegolithSourceRuntime
    from S24.DES_pipeline_version.ISRUPlant import ISRUPlant
    from S24.DES_pipeline_version.LandingLaunchZone import LandingLaunchZone
    from S24.DES_pipeline_version.LunarRover import LunarRover
    from S24.DES_pipeline_version.SolarPowerSystem import SolarPowerSystem

    classes = {
        "HabitationModule": HabitationModule, "ISRUPlant": ISRUPlant, "LaunchLandingZone": LandingLaunchZone,
        "PropellantDepot": PropellantDepotRuntime, "LOXRover": LunarRover, "RegolithRover": LunarRover,
        "SolarPowerSystem": SolarPowerSystem, "ISRUExcavation": RegolithSourceRuntime,
        "CommunicationModule": CommunicationModule,
    }
    modules = {SYSTEM: {name: {"unit": unit, "kind": kind} for name, (unit, kind) in SYSTEM_ATTRIBUTES.items()}}
    for module, cls in classes.items():
        modules[module] = {name: {"unit": unit, "kind": kind}
                           for name, (_variable, unit, kind) in cls.SYSML_ATTRIBUTES.items()}
    return {"schema_version": SCHEMA_VERSION, "modules": modules, "not_simulated": NOT_SIMULATED}


def catalogue_text():
    return json.dumps(catalogue(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    if "--write" in sys.argv[1:]:
        CATALOGUE_PATH.write_text(catalogue_text(), encoding="utf-8")
        print(f"[sysml_results] {CATALOGUE_PATH.name} written")
    else:
        print(catalogue_text(), end="")
