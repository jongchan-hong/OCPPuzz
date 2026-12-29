"""Trace collected examples through OCPP 2.0.1 Edition 3 Part 2 to serialized JSON."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import random
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from jsonschema import Draft6Validator
import pymupdf

from ocppuzz.constants.version_config import version201
from dataset.scripts.descriptive_rule_result import DescriptiveRuleResult
from dataset.scripts.scenario_result import ScenarioResult
from ocppuzz.dto.scenario_collect_dto import FixValue
from ocppuzz.generation.generator import Generator
from ocppuzz.generation.manual_rule import get_manual_rule_list
from ocppuzz.generation.payload_context import PayloadContext
from ocppuzz.generation.payload_generator import PayloadGenerator
from ocppuzz.parsing.json_schema import get_json_schemas
from ocppuzz.collection.scenarios.scenario_set import ScenarioSet


def message(action, **fields):
    return SimpleNamespace(action=action, get_payload_dict=lambda: fields, payload=json.dumps(fields))


class CollectedScenarios(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(__file__).resolve().parents[1]
        cls.pdf = pymupdf.open(cls.root / version201.document_path)
        cls.addClassCleanup(cls.pdf.close)
        cls.schemas = get_json_schemas(cls.root / version201.json_schema_folder_path)
        cls.scenarios = ScenarioResult().load()
        cls.dataset = DescriptiveRuleResult()

    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        random.seed(self.id())
        self.context = PayloadContext()

    def source(self, page, *anchors):
        # PDF page numbers include the ten pages of front matter.
        text = " ".join(self.pdf[page - 1].get_text().split())
        for anchor in anchors:
            self.assertIn(anchor, text, f"Check Edition 3 PDF page {page}")

    def step(self, number, action, occurrence=0):
        # One-based positions in the collected file, before set conversion.
        steps = self.scenarios[number - 1].scenario_list
        return [s for s in steps if s.message == action][occurrence].model_copy(deep=True)

    def generate(self, step, *, optional=False):
        ScenarioSet(json_schemas=self.schemas).is_valid_fix_values(step)
        name = step.message
        collector = Generator.__new__(Generator)
        collector.message_name = name
        collector.json_schema = self.schemas[name]
        collector.parser = Mock(messages=[], data_types=[])
        collector.parser.standardized_units_of_measure_parser.get_name_list.return_value = ["Wh"]
        collector.parser.standardized_components_parser.get_name_list.return_value = ["Connector", "EVSE"]
        collector.parser.standardized_variables_parser.get_name_list.return_value = ["AvailabilityState", "Problem"]
        collector.rule_collection_flag = True
        collector.manual_rule_list = get_manual_rule_list(version201.version)
        collector.descriptive_rule_result = self.dataset
        rules = collector.collect_rules()
        with patch.object(PayloadGenerator, "get_determine_generate_rule_combination_value", return_value=None), \
                redirect_stdout(StringIO()), patch("random.getrandbits", return_value=int(optional)):
            generator = PayloadGenerator(name, rules, None, step.get_fix_value_container(), collector.parser, Mock(), None)
            result = json.loads(generator.create(self.context))
        schema = json.loads((self.root / version201.get_schema_path(name)).read_text(encoding="utf-8"))
        Draft6Validator(schema).validate(result)
        return result

    def test_remote_start_id_in_next_transaction_event(self):
        # TransactionType.remoteStartId wasProvidedIn RequestStartTransactionRequest.
        rule, = self.dataset.get_rule_list("TransactionType", "remoteStartId")
        self.assertEqual(rule.constraint.attribute, "wasProvidedIn")
        self.assertEqual(rule.constraint.values, ["RequestStartTransactionRequest"])
        self.source(134, "transactionInfo.remoteStartId", "next TransactionEventRequest")
        self.source(190, "F01.FR.25", "remoteStartId in the next TransactionEventRequest")
        self.source(194, "F02.FR.01", "remoteStartId in the first TransactionEventRequest")
        self.source(195, "F02.FR.21", "triggerReason: RemoteStart")
        for number, page, occurrence, event in (
            (75, 188, 1, "Updated"), (76, 192, 0, "Started"),
            (108, 274, 0, "Started"), (109, 274, 0, "Started"),
        ):
            self.source(page, "remoteStartId = 123", f"eventType = {event}")
            step = self.step(number, "TransactionEventRequest", occurrence)
            for value in (0, 123):
                with self.subTest(scenario=number, remoteStartId=value):
                    self.context = PayloadContext([
                        message("RequestStartTransactionRequest", remoteStartId=value),
                        message("RequestStartTransactionResponse", status="Accepted"),
                        message("StatusNotificationRequest", connectorStatus="Occupied"),
                    ])
                    result = self.generate(step.model_copy(deep=True))
                    self.assertEqual(result["eventType"], event)
                    self.assertEqual(result["transactionInfo"].get("remoteStartId"), value)
                    self.assertEqual(result["triggerReason"], "RemoteStart")

    def test_unrelated_start_cannot_reuse_remote_start_id(self):
        for boundary in (message("TransactionEventRequest", eventType="Started",
                                 transactionInfo={"remoteStartId": 123}),
                         message("TransactionEventRequest", eventType="Ended"),
                         message("RequestStartTransactionResponse", status="Rejected")):
            with self.subTest(boundary=boundary.action):
                self.context = PayloadContext([
                    message("RequestStartTransactionRequest", remoteStartId=123), boundary,
                ])
                result = self.generate(self.step(24, "TransactionEventRequest"), optional=True)
                self.assertNotIn("remoteStartId", result["transactionInfo"])

    def test_later_request_for_an_existing_transaction_takes_precedence(self):
        self.context = PayloadContext([
            message("RequestStartTransactionRequest", remoteStartId=81),
            message("TransactionEventRequest", eventType="Started"),
            message("RequestStartTransactionRequest", remoteStartId=0),
            message("RequestStartTransactionResponse", status="Accepted"),
        ])
        result = self.generate(self.step(75, "TransactionEventRequest", 1))
        self.assertEqual(result["transactionInfo"]["remoteStartId"], 0)
        self.assertEqual(result["triggerReason"], "RemoteStart")

    def test_transaction_sequence_counts_events_only_and_resets_on_new_start(self):
        self.source(132, "For every EVSE", "number of TransactionEventRequest messages generated about that EVSE")
        for page, action in ((373, "AuthorizeRequest"), (401, "StatusNotificationRequest")):
            self.source(page, action)
            self.assertNotIn("seqNo", self.schemas[action].properties)
        self.source(133, "1.3.2.1. Sequence number generation", "increase the seqNo by 1")
        self.source(140, "E01.FR.07", "Sequence Number Generation")
        self.source(101, "RequestStopTransactionRequest", "trigger = RemoteStop")
        # Collected C06 has status and authorization messages between transaction events.
        for cycle in range(2):
            numbers = []
            ids = set()
            for step in self.scenarios[27].scenario_list:
                if step.message == "TransactionEventRequest":
                    result = self.generate(step.model_copy(deep=True))
                    numbers.append(result["seqNo"])
                    ids.add(result["transactionInfo"]["transactionId"])
                    self.context.generate_message_entity_list.append(message(step.message, **result))
                else:
                    self.context.generate_message_entity_list.append(message(step.message))
            with self.subTest(cycle=cycle):
                self.assertEqual(numbers, [0, 1, 2, 3])
                self.assertEqual(len(ids), 1)

    def test_sequence_can_continue_an_existing_transaction(self):
        self.context = PayloadContext([
            message("TransactionEventRequest", eventType="Started", seqNo=36),
            message("AuthorizeRequest"),
        ])
        result = self.generate(self.step(28, "TransactionEventRequest", 1))
        self.assertEqual(result["seqNo"], 37)

    def test_first_part_is_zero_for_each_collected_report(self):
        cases = [
            (16, "NotifyReportRequest", "GetBaseReportRequest", 68, "B07.FR.10"),
            (17, "NotifyReportRequest", "GetReportRequest", 71, "B08.FR.14"),
            (130, "NotifyMonitoringReportRequest", "GetMonitoringReportRequest", 339, "N02.FR.09"),
            (137, "NotifyCustomerInformationRequest", "CustomerInformationRequest", 388, "1.34.1."),
            (138, "NotifyCustomerInformationRequest", "CustomerInformationRequest", 388, "1.34.1."),
        ]
        for number, action, request, page, section in cases:
            with self.subTest(scenario=number, action=action):
                first = "First message starts at 0" if page == 388 else "have a seqNo with value 0"
                self.source(page, section, action, first)
                self.assertTrue(any(c.sentence == "First message starts at 0."
                                    for r in self.dataset.get_rule_list(action, "seqNo") for c in r.causes))
                self.context = PayloadContext([message(self.step(number, request).message, requestId=0)])
                result = self.generate(self.step(number, action))
                self.assertEqual((result["requestId"], result["seqNo"]), (0, 0))

    def test_notification_sequence_resets_when_a_report_is_complete(self):
        self.source(347, "N07.FR.07", "first NotifyEventRequest sent for this event to 0")
        self.source(349, "N08.FR.04", "set seqNo to 0")
        self.source(390, "NotifyEventRequest", "First message starts at 0")
        for number in (81, 85, 89, 91, 133, 135, 136):
            for previous, expected in (({}, 0), ({"tbc": False}, 0), ({"tbc": True}, 8)):
                with self.subTest(scenario=number, previous=previous):
                    self.context = PayloadContext([
                        message("NotifyEventRequest", seqNo=7, **previous),
                        message("NotifyEventResponse"),
                    ])
                    result = self.generate(self.step(number, "NotifyEventRequest"))
                    self.assertEqual(result["seqNo"], expected)

    def test_multi_part_report_sequence_is_scoped_to_request(self):
        for number, request, action in (
            (17, "GetReportRequest", "NotifyReportRequest"),
            (130, "GetMonitoringReportRequest", "NotifyMonitoringReportRequest"),
            (137, "CustomerInformationRequest", "NotifyCustomerInformationRequest"),
        ):
            for new_request in (False, True):
                with self.subTest(scenario=number, new_request=new_request):
                    self.context = PayloadContext([
                        message(request, requestId=12),
                        message(action, seqNo=2, tbc=True, requestId=12),
                        message(action, seqNo=8, tbc=True, requestId=42),
                    ])
                    if new_request:
                        self.context.generate_message_entity_list.append(message(request, requestId=12))
                    result = self.generate(self.step(number, action))
                    self.assertEqual(result["seqNo"], 0 if new_request else 3)

    def test_reservation_status_shorthand_reaches_connector_status(self):
        self.source(401, "StatusNotificationRequest", "connectorStatus ConnectorStatusEnumType")
        self.source(222, "H01.FR.23", "connectorStatus = Reserved")
        self.source(223, "H02", "StatusNotificationRequest(status = Available)")
        self.source(224, "H03", "StatusNotificationRequest(status = Reserved")
        self.source(225, "StatusNotificationRequest(status = Reserved")
        self.source(227, "H04", "status Available")
        for number in (87, 88, 90, 92, 93, 94, 95):
            with self.subTest(scenario=number):
                expected = "Available" if number in (92, 95) else "Reserved"
                step = self.step(number, "StatusNotificationRequest")
                result = self.generate(step)
                self.assertEqual(step.get_fix_value_container().get_value(step.message, "connectorStatus"), expected)
                self.assertEqual(result["connectorStatus"], expected)
                self.assertNotIn("status", result)
                if number != 95:
                    response = self.scenarios[number - 1].scenario_list[1].model_copy(deep=True)
                    self.assertEqual(self.generate(response)["status"], "Accepted")

    def test_status_alias_does_not_bypass_schema_checks(self):
        step = self.step(88, "StatusNotificationRequest")
        step.fix_value_list[0].value = "Accepted"
        validator = ScenarioSet(json_schemas=self.schemas)
        validator.is_valid_fix_values(step)
        self.assertFalse(step.fix_value_list)
        self.assertEqual(validator.invalid_fix_value_enum_cnt, 1)

    def test_event_data_names_and_values_from_availability_and_reservation(self):
        self.source(207, 'component.name = "Connector"', 'variable = "AvailabilityState"')
        self.source(215, "G05.FR.02", "ConnectorPlugRetentionLock", "Problem, value = true")
        self.source(222, "H01.FR.23", "H01.FR.24", 'trigger = "Delta", actualValue = "Reserved"')
        self.source(413, "EventDataType", "actualValue string[0..2500]", "ComponentType", "VariableType")
        for number, component, variable, value in (
            (81, "Connector", "AvailabilityState", None),
            (85, "ConnectorPlugRetentionLock", "Problem", "true"),
            (89, "Connector", "AvailabilityState", "Reserved"),
            (91, "Connector", "AvailabilityState", "Reserved"),
        ):
            with self.subTest(scenario=number):
                step = self.step(number, "NotifyEventRequest")
                result = self.generate(step)
                event, = result["eventData"]
                fields = step.get_fix_value_container()
                self.assertEqual(fields.get_value("component", "name"), component)
                self.assertEqual(fields.get_value("variable", "name"), variable)
                self.assertEqual(event["component"]["name"], component)
                self.assertEqual(event["variable"]["name"], variable)
                if value is not None:
                    self.assertEqual(event["actualValue"], value)
                if variable == "AvailabilityState":
                    self.assertEqual(event["trigger"], "Delta")
                    self.assertEqual(fields.get_value("eventData", "trigger"), "Delta")

    def test_explicit_periodic_trigger_and_cleared_flag_are_preserved(self):
        self.source(349, "N08.FR.05", "set trigger to Periodic")
        self.source(413, "Cleared is set to true")
        for number, key, expected in [(135, "cleared", True), (136, "trigger", "Periodic")]:
            with self.subTest(scenario=number):
                event, = self.generate(self.step(number, "NotifyEventRequest"))["eventData"]
                self.assertEqual(event[key], expected)

    def test_explicit_event_fields_win_and_revalidation_is_stable(self):
        step = self.step(89, "NotifyEventRequest")
        step.fix_value_list.extend([
            FixValue(name="variable.name", value="Problem"),
            FixValue(name="eventData.trigger", value="Periodic"),
        ])
        for _ in range(2):
            event, = self.generate(step)["eventData"]
            self.assertEqual(event["variable"]["name"], "Problem")
            self.assertEqual(event["trigger"], "Periodic")
            self.assertEqual(len(step.fix_value_list), 4)

    def test_object_is_not_accepted_as_a_component_name(self):
        step = self.step(85, "NotifyEventRequest")
        step.fix_value_list = [FixValue(name="component", value={"name": "Connector"})]
        ScenarioSet(json_schemas=self.schemas).is_valid_fix_values(step)
        self.assertFalse(step.fix_value_list)

    def test_rfid_example_uses_the_uid_definition_instead_of_the_diagram_literal(self):
        self.source(87, "id = AA12345, type = ISO14443")
        self.source(439, "ISO14443", "4 or 7 bytes in hexadecimal representation")
        step = self.step(23, "AuthorizeRequest")
        self.assertEqual(step.fix_value_list[0].value, "AA12345")
        token = self.generate(step)["idToken"]
        self.assertEqual(token["type"], "ISO14443")
        self.assertRegex(token["idToken"], r"^(?:[a-fA-F0-9]{8}|[a-fA-F0-9]{14})\Z")

    def test_start_button_keeps_the_empty_token_and_accepted_response(self):
        self.source(92, "C02.FR.01", "idToken.type = NoAuthorization", "idToken left empty (empty string)",
                    "C02.FR.02", "IdTokenInfo.status set Accepted")
        self.source(439, "NoAuthorization", "IdToken field SHALL be left empty")
        choose = random.choice

        def omit_optional_objects(values):
            return True if values == [True, False] else choose(values)

        with patch("random.choice", omit_optional_objects):
            first = self.generate(self.step(24, "TransactionEventRequest"))
            self.context.generate_message_entity_list.append(message("TransactionEventRequest", **first))
            updated = self.generate(self.step(24, "TransactionEventRequest", 1))
            response = self.generate(self.step(24, "TransactionEventResponse", 1))
        self.assertEqual(updated["eventType"], "Updated")
        self.assertIn("idToken", updated)
        self.assertEqual(updated["idToken"]["type"], "NoAuthorization")
        self.assertEqual(updated["idToken"]["idToken"], "")
        self.assertEqual(response["idTokenInfo"]["status"], "Accepted")

    def test_collected_pin_type_is_keycode(self):
        self.source(96, "C04", "AuthorizeRequest", "IdTokenEnumType set to KeyCode")
        step = self.step(26, "AuthorizeRequest")
        result = self.generate(step)
        self.assertEqual(step.get_fix_value_container().get_value("idToken", "type"), "KeyCode")
        self.assertEqual(result["idToken"]["type"], "KeyCode")
