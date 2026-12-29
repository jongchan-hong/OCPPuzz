"""Transaction conditions must see the same values that are serialized."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import random
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from constants.version_config import version201
from dataset.scripts.descriptive_rule_result import DescriptiveRuleResult
from exception.uncreatable_value_exception import UncreatableValueException
from generator_modules.fix_value_container import FixValueContainer
from generator_modules.generator import Generator
from generator_modules.payload_context import PayloadContext
from generator_modules.payload_generator import PayloadGenerator
from parser_modules.json.json_schema import JsonSchema


def record(action, **data):
    return SimpleNamespace(action=action, payload=json.dumps(data), get_payload_dict=lambda: data)


class TransactionFieldTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        random.seed(self.id())
        name = "TransactionEventRequest"
        root = Path(__file__).resolve().parents[1]
        collector = Generator.__new__(Generator)
        collector.message_name = name
        collector.json_schema = JsonSchema.model_validate_json(
            (root / version201.get_schema_path(name)).read_text(encoding="utf-8")
        )
        collector.parser = SimpleNamespace(
            messages=[], data_types=[], standardized_units_of_measure_parser=Mock()
        )
        collector.parser.standardized_units_of_measure_parser.get_name_list.return_value = ["Wh"]
        collector.rule_collection_flag = True
        collector.manual_rule_list = []
        collector.descriptive_rule_result = DescriptiveRuleResult()
        rules = collector.collect_rules()
        self.properties = rules["properties"]
        self.fixed = FixValueContainer()
        self.ctx = PayloadContext()
        with patch.object(PayloadGenerator, "get_determine_generate_rule_combination_value", return_value=None), \
                redirect_stdout(StringIO()):
            self.generator = PayloadGenerator(name, rules, None, self.fixed, collector.parser, Mock(), None)

    def generate(self, event, trigger, reverse=False):
        for field, value in (("eventType", event), ("triggerReason", trigger)):
            self.fixed.set_value("TransactionEventRequest", field, value)
        self.generator.rules["properties"] = dict(reversed(self.properties.items())) if reverse else self.properties
        # Optional strings would be omitted unless the corresponding condition matched.
        with patch("random.getrandbits", return_value=0):
            return json.loads(self.generator.create(self.ctx))

    def test_fixed_inputs_drive_nested_rules_in_either_order(self):
        for event, trigger in (("Started", "Authorized"), ("Updated", "ChargingStateChanged")):
            for reverse in (False, True):
                with self.subTest(event=event, reverse=reverse):
                    self.ctx.refresh()
                    result = self.generate(event, trigger, reverse)
                    self.assertEqual((self.ctx.event_type, self.ctx.trigger_reason), (event, trigger))
                    self.assertIn("chargingState", result["transactionInfo"])

    def test_stop_request_requires_remote_reason(self):
        self.ctx.generate_message_entity_list.append(record("RequestStopTransactionRequest"))
        result = self.generate("Ended", "RemoteStop")
        self.assertEqual(result["transactionInfo"].get("stoppedReason"), "Remote")

    def test_one_time_context_override_is_applied_before_sampling(self):
        self.ctx.set_force_event_type("Started")
        result = self.generate("Updated", "Authorized")
        self.assertEqual(result["eventType"], "Started")
        self.assertIn("chargingState", result["transactionInfo"])
        self.assertIsNone(self.ctx.force_event_type)
        following = self.generate("Updated", "Authorized")
        self.assertEqual(following["eventType"], "Updated")
        self.assertNotIn("chargingState", following["transactionInfo"])

    def test_rule_hit_cannot_carry_over_from_a_previous_generation(self):
        self.generator.determine_rule = object()
        self.generator.determine_hit = True
        self.generator.determine_generate_rule_combination_value = SimpleNamespace(generate_rule_id=42)
        with patch.object(self.generator, "is_determine_rule", return_value=False):
            with self.assertRaises(UncreatableValueException):
                self.generate("Started", "Authorized")
