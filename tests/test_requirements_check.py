"""The DES publishes its values under SysML names, and the requirements check only trusts those."""
import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path

from S24.DES_pipeline_version.scenario_runner import run_scenario
from S24.DES_pipeline_version.sysml_results import CATALOGUE_PATH, KINDS, catalogue, catalogue_text
from S24.sysml.main_api import sysml_to_json_transformer
from S24.sysml.requirements_check import check, check_constraint

ROOT = Path(__file__).resolve().parents[1]
# Inputs of a run with 2 plants, 4 rovers and a depot, frozen so that new DES runs do not change the tests.
INPUTS = ROOT / "tests/data/isru_two_plants_inputs.json"
SYSML_FILES = sorted((ROOT / "clean_database/sysml").glob("*.sysml"))
GEOMETRY = re.compile(r"^(cad[A-Z]|.*_volume_m3$)")


def run_des(**changes):
    """Runs the DES on the frozen inputs; returns the part of the workflow's document the check reads."""
    inputs = json.loads(INPUTS.read_text())
    inputs["scenario_config"]["power"].update(changes)
    inputs["scenario_config"] = json.dumps(inputs["scenario_config"])
    previous = os.getcwd()
    with tempfile.TemporaryDirectory() as folder:
        os.symlink(ROOT / "clean_database", Path(folder) / "clean_database")
        os.chdir(folder)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                run_scenario(inputs)
            results = json.loads(Path("lunar_spaceport_results.json").read_text())
        finally:
            os.chdir(previous)
    return {"results": results}


def model(path):
    with contextlib.redirect_stdout(io.StringIO()):
        return sysml_to_json_transformer(verbose=0, sysml_text=path.read_text(encoding="utf-8"), namespace="TEST")


def requirement(module, attribute, operator, value, unit, text, **extra):
    target = "LSP1" if module == "LSP1" else f"LSP1.{module}"
    return {"id": "T", "name": "Test", "text": text, "subject": {"target": target},
            "constraints": [{"target": target, "attribute": attribute, "operator": operator, "value": value,
                             "unit": unit, "expression": f"{attribute} {operator} {value}", **extra}]}


class PublishedValuesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.des = run_des()
        cls.values = cls.des["results"]["SysML_Values"]

    def test_values_match_the_results_the_page_shows(self):
        results, modules = self.des["results"], self.values["modules"]
        for i in (1, 2):
            rover = results["Regolith_Cargo_Rovers"][f"Regolith Cargo Rover {i}"]
            published = modules["RegolithRover"][f"RegolithRover_{i}"]
            self.assertAlmostEqual(published["batteryCharge"]["value"], rover["Battery_Charge_kWh"], 1)
            self.assertAlmostEqual(published["totalEnergyConsumed"]["value"], rover["Energy_Consumed_kWh"], 1)
            self.assertAlmostEqual(published["totalDistanceTraveled"]["value"], rover["Total_Distance_km"], 1)
            plant = results["ISRU_Plants"][f"ISRU_Plant_{i}"]
            published = modules["ISRUPlant"][f"ISRUPlant_{i}"]
            self.assertAlmostEqual(published["LOXStored"]["value"], plant["LOX_Stored_kg"], 1)
            self.assertAlmostEqual(published["totalLOXProduction"]["value"], plant["Total_LOX_Production_kg"], 1)
            self.assertAlmostEqual(published["regolithReceived"]["value"], plant["Regolith_Received_kg"], 1)
        depot = results["Propellant_Depots"]["PropellantDepot"]
        self.assertAlmostEqual(modules["PropellantDepot"]["PropellantDepot"]["loxStored"]["value"], depot["LOX_Stored_kg"], 1)
        solar = results["Solar_Power_System"]
        self.assertAlmostEqual(modules["SolarPowerSystem"]["SolarPowerSystem"]["batteryCharge"]["value"],
                               solar["Battery_Charge_kWh"], 1)

    def test_entries_are_complete(self):
        for module, instances in self.values["modules"].items():
            for instance, attributes in instances.items():
                for name, entry in attributes.items():
                    with self.subTest(value=f"{module}.{instance}.{name}"):
                        self.assertIn(entry["kind"], KINDS)
                        self.assertLessEqual(entry["min"], entry["value"])
                        self.assertGreaterEqual(entry["max"], entry["value"])

    def test_every_sysml_attribute_is_published_or_explained(self):
        known = catalogue()
        for path in SYSML_FILES:
            for part in model(path)["parts"]:
                published = known["modules"].get(part["name"], {})
                explained = known["not_simulated"].get(part["name"], {})
                for name in part.get("attributes") or {}:
                    if not GEOMETRY.match(name):
                        with self.subTest(file=path.name, attribute=f"{part['name']}.{name}"):
                            self.assertTrue(name in published or name in explained)

    def test_catalogue_read_by_the_form_is_up_to_date(self):
        self.assertEqual(CATALOGUE_PATH.read_text(encoding="utf-8"), catalogue_text(),
                         "run: python -m S24.DES_pipeline_version.sysml_results --write")


class CheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.des = run_des()
        cls.no_power = run_des(ignore_power=True)

    def verdict(self, req, des=None):
        return check([req], des or self.des)["requirements"][0]["constraints"][0]

    def test_every_requirement_gets_a_verdict_or_a_reason(self):
        for path in SYSML_FILES:
            for des in (self.des, self.no_power):
                for req in check(model(path)["requirements"], des)["requirements"]:
                    for c in req["constraints"]:
                        with self.subTest(file=path.name, requirement=req["id"]):
                            if c["status"] in ("pass", "fail"):
                                self.assertIsNotNone(c["value"])
                                self.assertIn(c["source"], ("des", "config"))
                            else:
                                self.assertTrue(c["note"])

    def test_the_simulated_value_wins_over_the_initial_value_of_the_model(self):
        c = self.verdict(requirement("RegolithRover", "batteryCharge", ">=", 80, "kW*h",
                                     "The regolith rover shall keep at least 80 kWh in its battery.", model_value=100))
        self.assertEqual(c["status"], "fail")
        self.assertAlmostEqual(c["value"], 30.5193, 3)      # worst of the two rovers

    def test_an_attribute_the_des_does_not_give_is_never_passed(self):
        c = self.verdict(requirement("ISRUPlant", "mass", "<=", 9000, "kg", "The plant shall weigh at most 9000 kg.",
                                     model_value=5000))
        self.assertEqual((c["status"], c["value"]), ("inconclusive", None))
        self.assertIn("ISRUPlant.mass", c["note"])

    def test_results_without_published_values_ask_for_a_new_run(self):
        old = json.loads(json.dumps(self.des))
        del old["results"]["SysML_Values"]
        c = self.verdict(requirement("ISRUPlant", "processingRate", ">=", 1, "kg/h", "It shall."), old)
        self.assertEqual(c["status"], "inconclusive")
        self.assertIn("run the DES again", c["note"])

    def test_energy_is_not_passed_when_power_was_ignored(self):
        c = self.verdict(requirement("HabitationModule", "totalEnergyConsumed", "<=", 50, "kW*h",
                                     "The habitat shall not consume more than 50 kWh."), self.no_power)
        self.assertEqual(c["status"], "inconclusive")
        self.assertIn("Power was not simulated", c["note"])

    def test_time_bases_of_a_total(self):
        def energy(limit, end):
            return self.verdict(requirement("RegolithRover", "totalEnergyConsumed", "<=", limit, "kW*h",
                                            f"The rover shall not consume more than {limit} kWh {end}."))
        trip, run = energy(5, "per delivery trip"), energy(5, "during a mission simulation")
        self.assertEqual((trip["status"], run["status"]), ("pass", "fail"))
        self.assertAlmostEqual(trip["value"], 3.0209, 3)
        self.assertAlmostEqual(run["value"], 69.4807, 3)
        self.assertEqual(energy(5, "per launch")["status"], "inconclusive")
        cycle = self.verdict(requirement("ISRUPlant", "totalEnergyConsumed", "<=", 300, "kW*h",
                                         "The plant shall not use more than 300 kWh during a single processing cycle."))
        expected = self.des["results"]["ISRU_Plants"]["ISRU_Plant_1"]["Equation_Outputs"]["EnergyConsumed"]
        self.assertEqual(cycle["status"], "pass")
        self.assertAlmostEqual(cycle["value"], expected, 5)

    def test_a_period_uses_its_worst_window(self):
        # 5 kW for 10 h, plus the 20 kWh spike at the start of the run
        text = "The habitat shall not consume more than 60 kWh during a 10 hour period."
        c = self.verdict(requirement("HabitationModule", "totalEnergyConsumed", "<=", 60, "kW*h", text))
        self.assertEqual((c["status"], c["value"]), ("fail", 70.0))
        short = self.verdict(requirement("HabitationModule", "totalEnergyConsumed", "<=", 60, "kW*h",
                                         text.replace("10 hour", "500 hour")))
        self.assertEqual(short["status"], "inconclusive")

    def test_a_level_needs_the_statement_to_say_when(self):
        def stored(text):
            return self.verdict(requirement("PropellantDepot", "loxStored", ">=", 10, "kg", text))["status"]
        self.assertEqual(stored("The depot shall store at least 10 kg of LOX."), "inconclusive")
        self.assertEqual(stored("The depot shall store at least 10 kg of LOX during a mission simulation."), "pass")
        self.assertEqual(stored("The depot shall maintain at least 10 kg of LOX."), "fail")

    def test_a_run_shorter_than_the_mission_does_not_fail_it(self):
        req = requirement("LSP1", "missionDuration", ">=", 10, "d", "It shall support a mission of 10 days.")
        self.assertEqual(self.verdict(req)["status"], "inconclusive")
        req["constraints"][0]["value"] = 2
        self.assertEqual(self.verdict(req)["status"], "pass")

    def test_units(self):
        def rate(value, unit):
            return self.verdict(requirement("ISRUPlant", "processingRate", ">=", value, unit, "It shall process."))
        self.assertEqual(rate(1.6, "t/h")["status"], "pass")
        self.assertEqual(rate(1.7, "t/h")["status"], "fail")
        self.assertEqual(rate(1, "kW")["status"], "inconclusive")

    def test_a_parent_is_not_met_when_a_requirement_below_is_not(self):
        parent = requirement("ISRUPlant", "processingRate", ">=", 1000, "kg/h", "It shall process.")
        child = requirement("ISRUPlant", "processingRate", ">=", 9000, "kg/h", "It shall process more.")
        parent.update(id="P", children=["C"])
        child.update(id="C", parent="P")
        report = check([parent, child], self.des)
        self.assertEqual([(r["status"], r["rollup"]) for r in report["requirements"]],
                         [("pass", "fail"), ("fail", "fail")])
        self.assertEqual(report["summary"]["pass"], 0)

    def test_an_inactive_module_is_not_applicable(self):
        c = check_constraint({"target": "LSP1.CommunicationModule", "attribute": "constantPowerRate", "operator": "<=",
                              "value": 2, "unit": "kW"}, {"text": "It shall."}, self.des["results"]["SysML_Values"],
                             ["ISRUPlant"])
        self.assertEqual(c["status"], "not_applicable")


if __name__ == "__main__":
    unittest.main()
