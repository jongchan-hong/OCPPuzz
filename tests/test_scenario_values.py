"""Check scenario inputs before any message reaches an external controller."""

import json
from pathlib import Path
import unittest

from ocppuzz.constants.version_config import version201
from dataset.scripts.scenario_result import ScenarioResult
from ocppuzz.dto.scenario_collect_dto import FixValue, ScenarioDTO
from generator_modules.fix_value_container import FixValueContainer
from parser_modules.json.json_schema import get_json_schemas
from scenario_collector_modules.scenario_set import ScenarioSet


class ScenarioValueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.schemas = get_json_schemas(root / version201.json_schema_folder_path)

    def test_validated_paths_are_readable_by_the_payload_generator(self):
        validator = ScenarioSet(json_schemas=self.schemas)
        paths = []
        for scenario in ScenarioResult().load():
            for step in scenario.scenario_list:
                if step.message not in self.schemas:
                    continue
                validator.is_valid_fix_values(step)
                container = step.get_fix_value_container()
                for fixed in step.fix_value_list:
                    if "." not in fixed.name:
                        continue
                    paths.append(fixed.name)
                    with self.subTest(message=step.message, path=fixed.name):
                        parent, field = fixed.name.split(".")[-2:]
                        self.assertEqual(container.get_value(parent, field), fixed.value)
        # Includes five component/variable names and two token type labels.
        self.assertEqual(len(paths), 20)

    def test_missing_and_unqualified_fixed_values(self):
        step = ScenarioDTO(message="TransactionEventRequest", caller="Charging Station", callee="CSMS")
        self.assertEqual(step.get_fix_value_container().to_dict(), {})
        step.fix_value_list = [FixValue(name="offline", value=False),
                               FixValue(name="transactionInfo.chargingState", value="Charging")]
        self.assertEqual(step.get_fix_value_container().to_dict(), {
            "TransactionEventRequest": {"offline": False},
            "transactionInfo": {"chargingState": "Charging"},
        })

    def test_container_round_trip_and_legacy_keys(self):
        values = {"eventData": {"cleared": False, "eventId": 0}, "idToken": {"type": "ISO14443"}}
        original = FixValueContainer.from_dict({"eventData::cleared": False, "eventData::eventId": 0,
                                               "idToken::type": "ISO14443"})
        self.assertEqual(original.to_dict(), values)
        restored = FixValueContainer.from_dict(json.loads(original.to_json()))
        self.assertEqual(restored.to_dict(), values)
