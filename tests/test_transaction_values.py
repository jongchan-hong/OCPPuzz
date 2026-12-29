"""Transaction conditions must see the same values that are serialized."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import random
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from ocppuzz.constants.version_config import version201
from dataset.scripts.descriptive_rule_result import DescriptiveRuleResult
from ocppuzz.exceptions.uncreatable_value_exception import UncreatableValueException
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

    def test_interleaved_events_follow_the_selected_transaction_or_evse(self):
        def event(kind, transaction, number, **fields):
            return record("TransactionEventRequest", eventType=kind, seqNo=number,
                          transactionInfo={"transactionId": transaction}, **fields)

        self.ctx.generate_message_entity_list.extend([
            event("Started", "a", 0, evse={"id": 1}),
            event("Started", "b", 0, evse={"id": 2}),
            event("Updated", "a", 1),
            record("AuthorizeRequest"),
            event("Ended", "b", 1),
            record("StatusNotificationRequest", evseId=2),
        ])
        for parent, field, value in [("transactionInfo", "transactionId", "a"), ("evse", "id", 1)]:
            with self.subTest(parent=parent):
                self.fixed.set_value(parent, field, value)
                result = self.generate("Updated", "ChargingStateChanged")
                self.assertEqual(result["seqNo"], 2)
                self.assertEqual(result["transactionInfo"]["transactionId"], "a")
                self.fixed.del_value(parent, field)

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


class HistoryTests(unittest.TestCase):
    @staticmethod
    def event(event_type, transaction_id, **fields):
        return record("TransactionEventRequest", eventType=event_type,
                      transactionInfo={"transactionId": transaction_id}, **fields)

    @staticmethod
    def meter_value(key):
        return [{"sampledValue": [{"signedMeterValue": {"publicKey": key}}]}]

    def test_ended_transaction_does_not_supply_fields_to_the_next_one(self):
        ctx = PayloadContext([
            self.event("Started", "previous", idToken={"idToken": "old"}, reservationId=15,
                       meterValue=self.meter_value("QQ=="), evse={"id": 1}),
            record("RequestStopTransactionRequest"),
            self.event("Ended", "previous"),
        ])
        self.assertEqual(ctx.last_transaction_event_type(), "Ended")
        self.assertIsNone(ctx.get_saved_transaction_id())
        self.assertTrue(ctx.is_first_transaction())
        self.assertFalse(ctx.get_started_id_token())
        self.assertTrue(ctx.is_first_transaction_event_with_reservation_id())
        self.assertFalse(ctx.sent_public_key())
        self.assertEqual(ctx.has_sent_public_key_before(), "false")
        self.assertIsNone(ctx.get_stopped_by_message())
        self.assertTrue(ctx.is_first_transaction_event_after_ev_connection_equal_true(None))

    def test_latest_start_isolates_incomplete_prior_history(self):
        ctx = PayloadContext([
            self.event("Started", "old", idToken={"idToken": "old"}, reservationId=91),
            record("ResetRequest"),
            self.event("Started", "current", idToken={"idToken": "current"}),
            self.event("Updated", "current"),
        ])
        self.assertEqual(ctx.get_saved_transaction_id(), "current")
        self.assertEqual(ctx.get_started_id_token(), {"idToken": "current"})
        self.assertIsNone(ctx.get_stopped_by_message())
        self.assertTrue(ctx.is_first_transaction_event_with_reservation_id())

    def test_empty_key_is_not_a_previous_key_transmission(self):
        ctx = PayloadContext([self.event("Started", "txn", meterValue=self.meter_value(""))])
        self.assertFalse(ctx.sent_public_key())
        self.assertEqual(ctx.has_sent_public_key_before(), "false")
        ctx.generate_message_entity_list.append(self.event("Updated", "txn", meterValue=self.meter_value("QQ==")))
        self.assertTrue(ctx.sent_public_key())
        self.assertEqual(ctx.has_sent_public_key_before(), "true")

    def test_latest_stop_and_reservation_win_including_zero(self):
        ctx = PayloadContext([
            record("ReserveNowRequest", id=13), record("ReserveNowRequest", id=0),
            self.event("Started", "txn"), record("RequestStopTransactionRequest"), record("ResetRequest"),
        ])
        self.assertEqual(ctx.get_reservation_id(), 0)
        self.assertEqual(ctx.get_stopped_by_message(), "ResetRequest")
        self.assertFalse(ctx.is_stopped_by_request_stop_transaction_request())

    def test_firmware_history_uses_the_latest_notification(self):
        ctx = PayloadContext()
        for status, expected in [("Downloading", True), ("Installed", False), ("Downloading", True),
                                 ("DownloadFailed", False), ("Installing", True), ("Idle", False)]:
            with self.subTest(status=status):
                ctx.generate_message_entity_list.append(record("FirmwareStatusNotificationRequest", status=status))
                self.assertIs(ctx.firmware_update_ongoing(), expected)

    def test_latest_request_and_current_trigger_take_precedence(self):
        ctx = PayloadContext([
            record("SignCertificateRequest", certificateType="ChargingStationCertificate"),
            record("SignCertificateRequest"),
        ])
        ctx.set_trigger_reason("CablePluggedIn")
        self.assertEqual(ctx.get_trigger_reason(["CablePluggedIn"]), "CablePluggedIn")
        self.assertFalse(ctx.certificate_type_provided_in_sign_request())
