"""Ensure that relocated modules and their local imports resolve offline."""

import ast
from importlib.util import find_spec
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class LayoutTests(unittest.TestCase):
    def test_script_modules_are_available_without_running_jobs(self):
        jobs = {
            "analysis": ("constraints", "coverage_graph", "rules", "rule_increase_rate"),
            "export": ("descriptive_rules", "message_directions", "scenarios"),
            "knowledge": ("collect", "report", "report_v2"),
            "maintenance": ("ocpp_core_auth_maker",),
            "migrations": ("rule_instructions", "scenario_instructions"),
        }
        for group, names in jobs.items():
            for name in names:
                with self.subTest(group=group, job=name):
                    module = f"scripts.{group}.{name}"
                    spec = find_spec(module)
                    self.assertIsNotNone(spec)
                    path = ROOT / "scripts" / group / f"{name}.py"
                    self.assertEqual(Path(spec.origin).resolve(), path)
                    # Some jobs start DB queries at import time. Compile only.
                    compile(path.read_bytes(), str(path), "exec")

    def test_shared_types_and_dynamic_database_imports_resolve(self):
        from ocppuzz.constants.version_config import version201
        from ocppuzz.dto.constraint_collect_dto import Rule
        from ocppuzz.exceptions.uncreatable_value_exception import UncreatableValueException
        from ocppuzz.storage.entities.base_entity import Base
        from ocppuzz.storage.model_loader import ModelLoader
        from dataset.scripts.descriptive_rule_result import DescriptiveRuleResult

        self.assertEqual(version201.version.name, "version_201")
        self.assertTrue(issubclass(UncreatableValueException, Exception))
        rule = DescriptiveRuleResult().get_rule_list("PrimitiveDatatypes", "integer")[0]
        self.assertIsInstance(rule, Rule)
        ModelLoader("ocppuzz.storage.entities").load_models()
        self.assertIn("generate_message", Base.metadata.tables)
