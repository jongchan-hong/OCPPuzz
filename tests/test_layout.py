"""Ensure that relocated modules and their local imports resolve offline."""

import ast
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from pkgutil import walk_packages
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]


class LayoutTests(unittest.TestCase):
    def test_application_modules_import_without_running_external_jobs(self):
        import ocppuzz

        expected = {
            "ocppuzz.collection.rules.rule_set", "ocppuzz.collection.scenarios.scenario_set",
            "ocppuzz.parsing.json_schema", "ocppuzz.generation.payload_generator",
            "ocppuzz.controllers.manager", "ocppuzz.controllers.projects.base",
            "ocppuzz.llm.clients.gpt", "ocppuzz.messaging.command_message",
            "ocppuzz.validation.report",
        }
        modules = {info.name for info in walk_packages(ocppuzz.__path__, "ocppuzz.")}
        self.assertFalse(expected - modules, expected - modules)
        for name in sorted(modules):
            with self.subTest(module=name):
                module = import_module(name)
                self.assertTrue(Path(module.__file__).resolve().is_relative_to(ROOT / "ocppuzz"))

    def test_local_imports_in_scripts_and_entry_points_resolve(self):
        files = list(ROOT.glob("*.py"))
        for directory in ("ocppuzz", "command", "dataset", "scripts", "util", "tests"):
            files.extend((ROOT / directory).rglob("*.py"))
        for path in files:
            tree = ast.parse(path.read_bytes(), filename=str(path))
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom) or not node.module:
                    continue
                package = node.module.partition(".")[0]
                where = f"{path.relative_to(ROOT)} line {node.lineno} imports {node.module}"
                self.assertFalse(package.endswith(("_modules", "_scripts")), where)
                self.assertNotIn(package, {"constants", "dto", "storage", "exception"}, where)
                if package in ("ocppuzz", "dataset", "util", "command", "scripts"):
                    self.assertIsNotNone(find_spec(node.module), where)

    def test_repository_guide_links_and_module_mappings(self):
        guide = ROOT / "docs" / "module-paths.md"
        for path in (ROOT / "README.md", ROOT / "INSTALL.md", ROOT / "scripts" / "README.md", guide):
            text = path.read_text(encoding="utf-8")
            for target in re.findall(r"\]\(([^)]+)\)", text):
                if target.startswith(("#", "https://", "http://", "open-source/")):
                    continue
                relative = target.split("#")[0]
                with self.subTest(document=path.name, target=relative):
                    self.assertTrue((path.parent / relative).exists())
        for path in (guide, ROOT / "scripts" / "README.md"):
            current = re.findall(r"^\| `[^\n`]+` \| `([\w.]+)` \|$", path.read_text(encoding="utf-8"), re.M)
            self.assertTrue(current)
            for name in current:
                with self.subTest(module=name):
                    self.assertIsNotNone(find_spec(name))

    def test_script_modules_are_available_without_running_jobs(self):
        jobs = {
            "analysis": ("constraints", "coverage_graph", "rules", "rule_increase_rate"),
            "collect": ("message_directions", "rules", "scenarios"),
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
