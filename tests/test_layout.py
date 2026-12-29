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
