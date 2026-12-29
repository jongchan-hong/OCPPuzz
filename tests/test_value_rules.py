"""Rule interactions for normal values and combinations with one rule inverted."""

import base64
import json
from decimal import Decimal
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import random
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from cryptography import x509
from cryptography.x509 import ocsp

from ocppuzz.constants.version_config import version201
from dataset.scripts.descriptive_rule_result import DescriptiveRuleResult
from ocppuzz.dto.constraint_collect_dto import Condition, Constraint, Rule
from ocppuzz.exceptions.insufficient_data_exception import InsufficientDataException
from ocppuzz.exceptions.uncreatable_value_exception import UncreatableValueException
from ocppuzz.generation.fix_value_container import FixValueContainer
from ocppuzz.generation.payload_context import PayloadContext
from ocppuzz.generation.payload_generator import PayloadGenerator
from ocppuzz.generation.value_config.property import PropertyValueConfig
from ocppuzz.parsing.json_schema import JsonSchema


def rule(attribute, operator, *values):
    return Rule(causes=[], constraint=Constraint(attribute=attribute, operator=operator, values=list(values)))


class ValueTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dataset = DescriptiveRuleResult()

    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        random.seed(self.id())
        self.generator = PayloadGenerator.__new__(PayloadGenerator)
        self.generator.context = PayloadContext()
        self.generator.message_name = "ExampleRequest"
        self.generator.test_controller_manager = Mock()
        self.generator.fix_value_container = FixValueContainer()
        self.generator.determine_generate_rule_combination_value = None

    def value(self, rules, invert=None, *, kind="string", key="field", parent=None, item=None, properties=None):
        parent = {} if parent is None else parent
        prop = {"info": SimpleNamespace(type=kind), "rules": rules, "item": item}
        if kind == "object":
            prop["properties"] = properties or {}
        config = PropertyValueConfig(prop, property_key=key, result=parent, parent_value=parent,
                                     used_property_key_set=set(parent))
        self.generator.determine_hit = False
        self.generator.determine_generate_rule_combination_value = None
        if invert is not None:
            def identify(node):
                for entry in node["rules"]:
                    entry._generate_rule_entity = SimpleNamespace(id=id(entry))
                for sub in node.get("properties", {}).values():
                    identify(sub)
                if node.get("item"):
                    identify(node["item"])
            identify(prop)
            self.generator.determine_generate_rule_combination_value = SimpleNamespace(
                generate_rule_id=id(invert)
            )
        with redirect_stdout(StringIO()):
            value = self.generator.property_value_generate(config)
        if invert is not None:
            self.assertTrue(self.generator.determine_hit)
        return value


class StringRuleTests(ValueTestCase):
    def test_checksum_bounds_and_alphabet_independently(self):
        for name in ("PublishFirmwareRequest", "UnpublishFirmwareRequest"):
            rules = self.dataset.get_rule_list(name, "checksum")
            rules = rules + self.dataset.get_rule_list("PrimitiveDatatypes", "identifierString")
            for ordered in (rules, rules[::-1]):
                by_name = {r.constraint.attribute: r for r in ordered}
                for attribute in (None, "minLength", "maxLength", "format"):
                    with self.subTest(name=name, inverted=attribute):
                        value = self.value(ordered, by_name.get(attribute))
                        self.assertEqual(len(value) >= 32, attribute != "minLength")
                        self.assertEqual(len(value) <= 32, attribute != "maxLength")
                        self.assertRegex(value, r"^[a-zA-Z0-9*_=:+|@.\-]*\Z")
                        if attribute == "format":
                            self.assertNotRegex(value, r"^[0-9a-fA-F]+$")
                        else:
                            self.assertRegex(value, r"^[0-9a-fA-F]*\Z")

    def test_overlapping_bounds_and_enums(self):
        lower, upper = Rule.create_min_length(2, []), Rule.create_max_length(4, [])
        enum = Rule.create_enum(["a", "bb", "ccc", "ddddd"], [])
        subset = Rule.create_enum(["a", "bb", "ddddd"], [])
        rules = [Rule.create_required([]), lower, upper, enum, subset]
        for ordered in (rules, rules[::-1]):
            self.assertEqual(self.value(ordered), "bb")
            self.assertEqual(self.value(ordered, subset), "ccc")
            self.assertEqual(self.value(ordered, upper), "ddddd")
            self.assertEqual(self.value(ordered, lower), "a")
            with self.assertRaises(UncreatableValueException):
                self.value(ordered + [Rule.create_min_length(5, [])])
            with self.assertRaises(UncreatableValueException):
                self.value(ordered + [Rule.create_max_length(3, [])], upper)

    def test_serial_number_still_obeys_the_other_prefix_rule(self):
        rules = self.dataset.get_rule_list("CertificateHashDataType", "serialNumber")
        rules = rules + [Rule.create_max_length(40, [])]
        leading = next(r for r in rules if r.constraint.attribute == "leadingZeros")
        self.assertRegex(self.value(rules), r"^[1-9a-fA-F][0-9a-fA-F]{0,39}$")
        self.assertRegex(self.value(rules, leading), r"^0[0-9a-fA-F]{0,39}$")
        prefix = next(r for r in rules if r.constraint.attribute == "prefix")
        with self.assertRaises(UncreatableValueException):
            self.value(rules, prefix)

    def test_base64_character_limits_and_round_trip(self):
        encoding = rule("encoding", "equal", "Base64")
        for n in (1, 4, 5, 8, 16):
            rules = [Rule.create_required([]), Rule.create_min_length(n, []),
                     Rule.create_max_length(n + 3, []), encoding]
            encoded = self.value(rules)
            self.assertIn(len(encoded), range(n, n + 4))
            self.assertEqual(base64.b64encode(base64.b64decode(encoded, validate=True)).decode(), encoded)
            invalid = self.value(rules, encoding)
            self.assertIn(len(invalid), range(n, n + 4))
            with self.assertRaises(ValueError):
                base64.b64decode(invalid, validate=True)
        with self.assertRaises(UncreatableValueException):
            self.value([Rule.create_required([]), Rule.create_min_length(5, []),
                        Rule.create_max_length(7, []), encoding])

    def test_ocsp_is_der_inside_base64(self):
        rules = self.dataset.get_rule_list("GetCertificateStatusResponse", "ocspResult")
        value = self.value(rules + [Rule.create_max_length(5500, [])], parent={"status": "Accepted"})
        data = base64.b64decode(value, validate=True)
        response = ocsp.load_der_ocsp_response(data)
        self.assertEqual(response.response_status, ocsp.OCSPResponseStatus.SUCCESSFUL)

    def test_pem_and_csr_in_either_order(self):
        for name, key, parse in [
            ("SignCertificateRequest", "csr", x509.load_pem_x509_csr),
            ("InstallCertificateRequest", "certificate", x509.load_pem_x509_certificate),
        ]:
            rules = self.dataset.get_rule_list(name, key) + [Rule.create_max_length(5500, [])]
            for ordered in (rules, rules[::-1]):
                pem = self.value(ordered)
                self.assertLessEqual(len(pem), 5500)
                parse(pem.encode("ascii"))

    def test_text_formats_follow_the_sibling_field(self):
        rules = self.dataset.get_rule_list("MessageContentType", "content") + [Rule.create_max_length(512, [])]
        for fmt, pattern in (("ASCII", r"^[ -~]*\Z"), ("URI", r"^(?:https?|ftp|file)://"),
                             ("HTML", r"^<!DOCTYPE html>.*</html>$")):
            with self.subTest(fmt=fmt):
                value = self.value(rules, parent={"format": fmt})
                self.assertRegex(value, pattern)
                self.assertLessEqual(len(value), 512)


def message(action, **payload):
    return SimpleNamespace(action=action, payload=json.dumps(payload), get_payload_dict=lambda: payload)


class ContextTests(ValueTestCase):
    def test_request_ids_follow_latest_matching_source_including_zero(self):
        for request, source in [
            ("NotifyReportRequest", "GetBaseReportRequest"),
            ("NotifyReportRequest", "GetReportRequest"),
            ("NotifyMonitoringReportRequest", "GetMonitoringReportRequest"),
            ("NotifyDisplayMessagesRequest", "GetDisplayMessagesRequest"),
            ("PublishFirmwareStatusNotificationRequest", "PublishFirmwareRequest"),
            ("ReportChargingProfilesRequest", "GetChargingProfilesRequest"),
        ]:
            with self.subTest(request=request, source=source):
                rules = self.dataset.get_rule_list(request, "requestId")
                self.generator.context = PayloadContext()
                if request == "PublishFirmwareStatusNotificationRequest":
                    self.assertEqual(self.value(rules, kind="integer"), PayloadGenerator.EMPTY_VALUE)
                else:
                    with self.assertRaises(InsufficientDataException):
                        self.value(rules, kind="integer")
                self.generator.context = PayloadContext([
                    message(source, requestId=9), message(source, requestId=0),
                    message("OtherRequest", requestId=10),
                ])
                with patch("random.getrandbits", return_value=1):
                    self.assertEqual(self.value(rules, kind="integer"), 0)

    def test_authorization_is_consumed_once_per_event(self):
        ctx = self.generator.context
        self.assertFalse(ctx.is_first_transaction_event_after_authorization())
        for _ in range(2):
            ctx.generate_message_entity_list.append(message("AuthorizeRequest"))
            self.assertTrue(ctx.is_first_transaction_event_after_authorization())
            ctx.generate_message_entity_list.append(message("TransactionEventRequest", eventType="Updated"))
            self.assertFalse(ctx.is_first_transaction_event_after_authorization())

    def test_response_looks_up_request_event_type(self):
        self.generator.message_name = "TransactionEventResponse"
        rules = self.dataset.get_rule_list("TransactionEventResponse", "totalCost")
        for event in ("Started", "Updated", "Ended"):
            with self.subTest(event=event), patch("random.getrandbits", return_value=0):
                self.generator.context.generate_message_entity_list.append(
                    message("TransactionEventRequest", eventType=event)
                )
                value = self.value(rules, kind="number")
                self.assertEqual(value == PayloadGenerator.EMPTY_VALUE, event == "Started")

    def test_zero_and_empty_are_present_fields(self):
        required = Rule.create_required([])
        required.conditions = [Condition(target="field.sibling", attribute="provided", operator="equal", values=["false"])]
        with patch("random.getrandbits", return_value=0):
            for value in (0, False, "", []):
                self.assertEqual(self.value([required], parent={"sibling": value}), PayloadGenerator.EMPTY_VALUE)
            required.conditions[0] = Condition(target="field.sibling", attribute="values", operator="equal", values=["0"])
            self.assertNotEqual(self.value([required], parent={"sibling": 0}), PayloadGenerator.EMPTY_VALUE)

    def test_retry_does_not_regenerate_omitted_properties(self):
        def prop(*rules):
            return {"info": SimpleNamespace(type="string"), "rules": rules}
        conditional = rule("values", "equal", "matched")
        conditional.conditions = [Condition(target="field.last", attribute="values", operator="equal", values=["x"])]
        properties = {
            "optional": prop(),
            "first": prop(Rule.create_required([]), conditional),
            "last": prop(Rule.create_required([]), rule("value", "equal", "x")),
        }
        with patch("random.getrandbits", side_effect=[0, 1]):
            result = self.generator.make_seed("ExampleRequest", {"properties": properties})
        self.assertEqual(result, {"first": "matched", "last": "x"})

    def test_public_key_presence_uses_history_and_configuration(self):
        rules = self.dataset.get_rule_list("SignedMeterValueType", "publicKey")
        ctx = self.generator.context
        key = ("OCPPCommCtrlr", "PublicKeyWithSignedMeterValue")
        ctx.variable_map[key] = "Never"
        self.assertEqual(self.value(rules), "")
        ctx.variable_map[key] = "OncePerTransaction"
        ctx.generate_message_entity_list.append(message("TransactionEventRequest", meterValue=[
            {"sampledValue": [{"signedMeterValue": {"publicKey": "QQ=="}}]}
        ]))
        self.assertEqual(self.value(rules), "")
        ctx.variable_map[key] = "EveryMeterValue"
        self.assertTrue(base64.b64decode(self.value(rules), validate=True))


class NumericRuleTests(ValueTestCase):
    def test_report_sequence_default_preserves_the_selected_inversion(self):
        for name in PayloadContext.REPORT_REQUESTS:
            self.generator.message_name = name
            collected = self.dataset.get_rule_list(name, "seqNo")
            rules = collected + self.dataset.get_rule_list("PrimitiveDatatypes", "integer")
            for ordered in (rules, rules[::-1]):
                with self.subTest(action=name):
                    lower, = [r for r in collected if r.constraint.operator == "ge"]
                    required, = [r for r in collected if r.constraint.attribute == "required"]
                    self.assertEqual(self.value(ordered, key="seqNo", kind="integer"), 0)
                    reversed_bound = self.value(ordered, lower, key="seqNo", kind="integer")
                    self.assertTrue(-(2**31) <= reversed_bound < 0)
                    self.assertEqual(self.value(ordered, required, key="seqNo", kind="integer"),
                                     PayloadGenerator.EMPTY_VALUE)

    def test_all_dataset_integer_ranges_and_their_complements(self):
        primitive = self.dataset.get_rule_list("PrimitiveDatatypes", "integer")
        for key, rules in self.dataset.descriptive_rules.items():
            for entry in rules:
                constraint = entry.constraint
                if constraint.attribute != "values" or constraint.operator not in ("ge", "gt", "between"):
                    continue
                low = int(constraint.values[0]) + (constraint.operator == "gt")
                high = int(constraint.values[1]) if constraint.operator == "between" else 2**31 - 1
                combined = [Rule.create_required([]), entry, *primitive]
                for ordered in (combined, combined[::-1]):
                    for invert in (None, entry):
                        with self.subTest(key=key, inverted=bool(invert)):
                            value = self.value(ordered, invert, kind="integer")
                            self.assertIs(type(value), int)
                            self.assertTrue(-2**31 <= value < 2**31)
                            self.assertEqual(low <= value <= high, invert is None)

    def test_inverting_an_integer_limit_keeps_the_other_bounds(self):
        lower = rule("values", "ge", "0")
        upper = Rule.create_maximum(4, [])
        allowed = rule("values", "between", "-1", "5")
        required = Rule.create_required([])
        for rules in ([lower, upper, allowed, required], [required, allowed, upper, lower]):
            self.assertEqual(self.value(rules, lower, kind="integer"), -1)
            self.assertEqual(self.value(rules, upper, kind="integer"), 5)
            with self.assertRaises(UncreatableValueException):
                self.value(rules, allowed, kind="integer")

    def test_bit_limit_and_infeasible_exclusions(self):
        integer = self.dataset.get_rule_list("PrimitiveDatatypes", "integer")
        bits = next(r for r in integer if r.constraint.attribute == "bit")
        rules = integer + [rule("values", "ge", "0"), Rule.create_required([])]
        self.assertGreaterEqual(self.value(rules, bits, kind="integer"), 2**31)
        rules.extend([rule("values", "notEqual", "0"), Rule.create_maximum(0, [])])
        with self.assertRaises(UncreatableValueException):
            self.value(rules, kind="integer")

    def test_decimal_precision_after_json_round_trip(self):
        primitive, = self.dataset.get_rule_list("PrimitiveDatatypes", "decimal")
        limit = next(r for r in self.dataset.get_rule_list("ChargingSchedulePeriodType", "limit")
                     if r.constraint.attribute == "decimalPlaces")
        rules = [Rule.create_required([]), primitive, limit]
        for ordered in (rules, rules[::-1]):
            for inverted, expected in [(None, 1), (limit, 2)]:
                for _ in range(10):
                    value = self.value(ordered, inverted, kind="number")
                    decimal = json.loads(json.dumps(value), parse_float=Decimal)
                    self.assertEqual(-decimal.as_tuple().exponent, expected)
            with self.assertRaises(UncreatableValueException):
                self.value(ordered, primitive, kind="number")

    def test_boolean_inversion_preserves_type_and_requiredness(self):
        required = Rule.create_required([])
        for expected in (False, True):
            fixed = rule("value", "equal", str(expected).lower())
            for rules in ([fixed, required], [required, fixed]):
                self.assertIs(self.value(rules, kind="boolean"), expected)
                self.assertIs(self.value(rules, fixed, kind="boolean"), not expected)
                self.assertEqual(self.value(rules, required, kind="boolean"), PayloadGenerator.EMPTY_VALUE)


class ArrayRuleTests(ValueTestCase):
    def test_required_scalar_items_do_not_depend_on_optional_field_sampling(self):
        choose = random.choice

        def omit(values):
            return True if values == [True, False] else choose(values)

        for kind, expected in (("integer", int), ("string", str), ("number", float), ("boolean", bool)):
            item = {"info": SimpleNamespace(type=kind), "rules": []}
            with self.subTest(kind=kind), patch("random.choice", omit), patch("random.getrandbits", return_value=0):
                result = self.value([Rule.create_min_items(2, [])], kind="array", item=item)
                self.assertEqual(len(result), 2)
                self.assertTrue(all(isinstance(value, expected) for value in result))

    def test_required_object_item_is_not_suppressed_by_optional_field_sampling(self):
        item = {"info": SimpleNamespace(type="object"), "rules": [], "properties": {}}
        with patch("random.choice", return_value=True):
            result = self.value([Rule.create_min_items(1, [])], kind="array", key="eventData", item=item)
        self.assertEqual(result, [{}])

    def test_bound_inversion_preserves_other_limits_and_items(self):
        minimum, maximum = Rule.create_min_items(2, []), Rule.create_max_items(3, [])
        item = {"info": SimpleNamespace(type="string"), "rules": [Rule.create_enum(["a", "b"], [])]}
        rules = [minimum, maximum, Rule.create_min_items(1, []), Rule.create_max_items(4, [])]
        for ordered in (rules, rules[::-1]):
            for inverted, valid_sizes in ((None, (2, 3)), (minimum, (1,)), (maximum, (4,))):
                values = self.value(ordered, inverted, kind="array", item=item)
                self.assertIn(len(values), valid_sizes)
                self.assertLessEqual(set(values), {"a", "b"})

    def test_impossible_dynamic_bound_and_missing_item(self):
        item = {"info": SimpleNamespace(type="integer"), "rules": [Rule.create_required([])]}
        self.generator.context.variable_map["SmartChargingCtrlr", "Entries"] = "1"
        rules = self.dataset.get_rule_list("ChargingProfileCriterionType", "chargingProfileId")
        with self.assertRaises(UncreatableValueException):
            self.value(rules + [Rule.create_min_items(2, [])], kind="array", item=item)
        with self.assertRaises(UncreatableValueException):
            self.value(rules, kind="array")
        with patch.object(self.generator, "property_value_generate", return_value=PayloadGenerator.EMPTY_VALUE):
            prop = PropertyValueConfig({"rules": [Rule.create_min_items(1, [])], "item": item})
            with self.assertRaises(UncreatableValueException):
                self.generator.generate_array_value(prop)

    def test_meter_values_use_all_configured_samples(self):
        path = Path(__file__).resolve().parents[1] / version201.get_schema_path("TransactionEventRequest")
        schema = JsonSchema.model_validate_json(path.read_text(encoding="utf-8"))
        prop = schema.collect_rules()["properties"]["meterValue"]
        configured = self.dataset.get_rule_list("TransactionEventRequest", "meterValue")
        rules = list(prop["rules"]) + configured
        ctx = self.generator.context
        ctx.variable_map["SampledDataCtrlr", "TxUpdatedMeasurands"] = "Voltage, Current.Import"
        ctx.variable_map["SampledDataCtrlr", "TxEndedMeasurands"] = "Voltage"
        ctx.variable_map["AlignedDataCtrlr", "TxEndedMeasurands"] = "Power.Active.Import"
        for event, expected in [
            ("Started", {"Energy.Active.Import.Register"}),
            ("Updated", {"Voltage", "Current.Import"}),
            ("Ended", {"Voltage", "Power.Active.Import"}),
        ]:
            target = next(r for r in configured if event in r.conditions[0].values)
            for inverted in (None, target):
                with self.subTest(event=event, inverted=bool(inverted)):
                    values = self.value(rules, inverted, kind="array", key="meterValue",
                                        parent={"eventType": event}, item=prop["item"])
                    actual = {sample["measurand"] for meter in values for sample in meter["sampledValue"]}
                    self.assertTrue(actual)
                    if inverted:
                        self.assertTrue(actual.isdisjoint(expected))
                    else:
                        self.assertEqual(actual, expected)


class ConditionalRuleTests(ValueTestCase):
    def test_profile_purpose_follows_schema_without_leaking_to_later_messages(self):
        name = "RequestStartTransactionRequest"
        path = Path(__file__).resolve().parents[1] / version201.get_schema_path(name)
        schema = JsonSchema.model_validate_json(path.read_text(encoding="utf-8"))
        fields = schema.collect_rules()["properties"]["chargingProfile"]["properties"]
        purpose = fields["chargingProfilePurpose"]
        tx_id = fields["transactionId"]
        tx_id["rules"].update(self.dataset.get_rule_list("ChargingProfileType", "transactionId"))
        target, = self.dataset.get_rule_list(name, "chargingProfile")
        for inverted in (None, target):
            with patch("random.getrandbits", return_value=1):
                value = self.value([target, Rule.create_required([])], inverted, kind="object", key="chargingProfile",
                                   properties={"chargingProfilePurpose": purpose, "transactionId": tx_id})
            self.assertIn(value["chargingProfilePurpose"], purpose["info"].enum)
            self.assertEqual(value["chargingProfilePurpose"] == "TxProfile", inverted is None)
            self.assertEqual("transactionId" in value, inverted is None)
            self.assertEqual(self.generator.fix_value_container.to_dict(), {})

    def test_token_presence_resets_on_new_authorization(self):
        self.generator.message_name = "TransactionEventRequest"
        rules = self.dataset.get_rule_list(self.generator.message_name, "idToken")
        ctx = self.generator.context
        ctx.event_type = "Updated"
        parent = {"eventType": "Updated", "triggerReason": "Authorized"}
        ctx.generate_message_entity_list.append(message("TransactionEventRequest", eventType="Started", idToken={}))
        with patch("random.choice", return_value=False):
            self.assertEqual(self.value(rules, kind="object", key="idToken", parent=parent), PayloadGenerator.EMPTY_VALUE)
        ctx.generate_message_entity_list.append(message("AuthorizeRequest"))
        with patch("random.choice", return_value=True):
            self.assertEqual(self.value(rules, kind="object", key="idToken", parent=parent), {})

    def test_required_and_removed_schedule_have_opposite_inversions(self):
        rules = self.dataset.get_rule_list("GetCompositeScheduleResponse", "schedule")
        for status, target in [("Accepted", "required"), ("Rejected", "removeField")]:
            inverted = next(r for r in rules if r.constraint.attribute == target)
            for order in (rules, rules[::-1]):
                for selected in (None, inverted):
                    with self.subTest(status=status, inverted=bool(selected)):
                        value = self.value(order, selected, kind="object", parent={"status": status})
                        self.assertEqual(value == PayloadGenerator.EMPTY_VALUE,
                                         (status == "Rejected") != (selected is not None))

    def test_id_token_alphabet_inversion_preserves_uid_width(self):
        rules = self.dataset.get_rule_list("IdTokenType", "idToken")
        rules = rules + self.dataset.get_rule_list("PrimitiveDatatypes", "identifierString")
        for token_type, lengths in (("ISO14443", {8, 14}), ("ISO15693", {16})):
            target = next(r for r in rules if r.constraint.attribute == "format"
                          and token_type in r.conditions[0].values)
            for ordered in (rules, rules[::-1]):
                uid = self.value(ordered, target, parent={"type": token_type})
                self.assertIn(len(uid), lengths)
                self.assertRegex(uid, r"^[a-zA-Z0-9*_=:+|@.\-]*\Z")
                self.assertNotRegex(uid, r"^[0-9a-fA-F]*\Z")
        no_auth = {"type": "NoAuthorization"}
        empty = next(r for r in rules if r.constraint.attribute == "values")
        self.assertEqual(self.value(rules, parent=no_auth), "")
        self.assertNotEqual(self.value(rules, empty, parent=no_auth), "")

    def test_all_character_set_primitives(self):
        for primitive in ("identifierString", "passwordString"):
            characters, = self.dataset.get_rule_list("PrimitiveDatatypes", primitive)
            rules = [characters, Rule.create_required([]), Rule.create_min_length(8, []), Rule.create_max_length(8, [])]
            self.assertRegex(self.value(rules), r"^[a-zA-Z0-9*_=:+|@.\-]{8}\Z")
            self.assertNotRegex(self.value(rules, characters), r"^[a-zA-Z0-9*_=:+|@.\-]{8}\Z")


class EncodingInteractionTests(ValueTestCase):
    def test_fixed_values_cannot_override_each_other_or_base64(self):
        required = Rule.create_required([])
        fixed = rule("values", "equal", "QQ==")
        encoding = rule("encoding", "equal", "base64")
        for other in ("", "other"):
            conflict = rule("values", "equal", other)
            for rules in ([fixed, conflict], [conflict, fixed]):
                with self.assertRaises(UncreatableValueException):
                    self.value([required, *rules])
        self.assertEqual(self.value([required, fixed, encoding]), "QQ==")
        with self.assertRaises(UncreatableValueException):
            self.value([required, rule("value", "equal", "!"), encoding])
        never = self.dataset.get_rule_list("SignedMeterValueType", "publicKey")
        self.generator.context.variable_map["OCPPCommCtrlr", "PublicKeyWithSignedMeterValue"] = "Never"
        with self.assertRaises(UncreatableValueException):
            self.value(never, next(r for r in never if r.constraint.attribute == "encoding"))

    def test_format_inversion_keeps_the_declared_encoding(self):
        for owner, key in (("GetCertificateStatusResponse", "ocspResult"), ("SignCertificateRequest", "csr")):
            rules = self.dataset.get_rule_list(owner, key) + [Rule.create_max_length(5500, [])]
            fmt = next(r for r in rules if r.constraint.attribute == "format")
            encoding = next(r for r in rules if r.constraint.attribute == "encoding")
            for order in (rules, rules[::-1]):
                with self.subTest(owner=owner):
                    value = self.value(order, fmt, parent={"status": "Accepted"})
                    if key == "csr":
                        x509.load_pem_x509_certificate(value.encode("ascii"))
                        with self.assertRaises(ValueError):
                            x509.load_pem_x509_csr(value.encode("ascii"))
                    else:
                        raw = base64.b64decode(value, validate=True)
                        with self.assertRaises(ValueError):
                            ocsp.load_der_ocsp_response(raw)
                    with self.assertRaises(UncreatableValueException):
                        self.value(order, encoding, parent={"status": "Accepted"})

    def test_inverted_length_does_not_override_a_larger_fixed_size(self):
        maximum = Rule.create_max_length(10, [])
        rules = [Rule.create_required([]), maximum, rule("bytes", "equal", "128"),
                 Rule.create_format("hexadecimal", [])]
        value = self.value(rules, maximum)
        self.assertEqual(len(bytes.fromhex(value)), 128)
