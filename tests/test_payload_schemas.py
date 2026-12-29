"""Exercise the same OCPP 2.0.1 rule collection as the application, offline."""

import base64
from contextlib import chdir, redirect_stdout
from decimal import Decimal
from io import StringIO
import json
from pathlib import Path
import random
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from cryptography import x509
from cryptography.x509 import ocsp
from jsonschema import Draft6Validator, FormatChecker
from langcodes import Language

from ocppuzz.constants.version_config import version201
from dataset.scripts.descriptive_rule_result import DescriptiveRuleResult
from ocppuzz.generation.fix_value_container import FixValueContainer
from ocppuzz.generation.generator import Generator
from ocppuzz.generation.manual_rule import get_manual_rule_list
from ocppuzz.generation.payload_context import PayloadContext
from ocppuzz.generation.payload_generator import PayloadGenerator
from ocppuzz.generation.value_config.property import PropertyValueConfig
from ocppuzz.parsing.json_schema import JsonSchema
from ocppuzz.parsing.parser import Parser
from ocppuzz.collection.rules.rule_set import RuleSet

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / version201.json_schema_folder_path


def prior_request(action, request_id):
    key = "remoteStartId" if action == "RequestStartTransactionRequest" else "requestId"
    payload = {key: request_id}
    return SimpleNamespace(action=action, payload=json.dumps(payload), get_payload_dict=lambda: payload)


def context_with_requests():
    context = PayloadContext([
        prior_request(name, index) for index, name in enumerate([
            "GetDisplayMessagesRequest", "GetBaseReportRequest", "GetMonitoringReportRequest",
            "GetChargingProfilesRequest", "PublishFirmwareRequest", "RequestStartTransactionRequest",
            "CustomerInformationRequest",
        ])
    ])
    context.variable_map = {
        ("DeviceDataCtrlr", "ReportingValueSize"): "20",
        ("DeviceDataCtrlr", "ConfigurationValueSize"): "10",
        ("SmartChargingCtrlr", "PeriodsPerSchedule"): "3",
        ("SmartChargingCtrlr", "Entries"): "5",
        ("DisplayMessageCtrlr", "DisplayMessages"): "2",
        ("OCPPCommCtrlr", "FieldLength"): "100",
        ("SecurityCtrlr", "MaxCertificateChainSize"): "4096",
        ("ISO15118Ctrlr", "CentralContractValidationAllowed"): "false",
        ("OCPPCommCtrlr", "PublicKeyWithSignedMeterValue"): "Never",
    }
    return context


def order_rules(node, reverse):
    # Sets in the collector have no guaranteed iteration order.
    node["rules"] = sorted(node["rules"], reverse=reverse,
                           key=lambda rule: rule.model_dump_json(exclude={"causes"}))
    for child in node.get("properties", {}).values():
        order_rules(child, reverse)
    if "item" in node:
        order_rules(node["item"], reverse)


class PayloadSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with chdir(ROOT), redirect_stdout(StringIO()):
            cls.parser = Parser(version201)
        cls.dataset = DescriptiveRuleResult()
        cls.fields = {(obj.name, field.name): field.type.split("[")[0].split(",")[0]
                      for obj in cls.parser.messages + cls.parser.data_types for field in obj.fields}
        cls.appendices = {
            "Appendix.StandardizedComponents.Names": cls.parser.standardized_components_parser.get_name_list(),
            "Appendix.StandardizedVariables.Names": cls.parser.standardized_variables_parser.get_name_list(),
            "Appendix.StandardizedUnitsOfMeasure.Values": cls.parser.standardized_units_of_measure_parser.get_name_list(),
            "Appendix.SecurityEvents.Names": cls.parser.security_events_parser.get_name_list(),
        }

        cls.documents = {p.stem: json.loads(p.read_text(encoding="utf-8"))
                         for p in sorted(SCHEMAS.glob("*.json"))}

    def setUp(self):
        self.addCleanup(random.setstate, random.getstate())
        random.seed(self.id())

    def collect(self, name, document):
        # Skip Generator.__init__'s DB writes, not the production rule collector.
        collector = Generator.__new__(Generator)
        collector.message_name = name
        collector.json_schema = JsonSchema(**document)
        collector.rule_collection_flag = True
        collector.descriptive_rule_result = self.dataset
        collector.parser = self.parser
        collector.manual_rule_list = get_manual_rule_list(version201.version)
        return collector.collect_rules()

    def make_generator(self, name, rules):
        with patch.object(PayloadGenerator, "get_determine_generate_rule_combination_value", return_value=None), \
                redirect_stdout(StringIO()):
            return PayloadGenerator(name, rules, None, FixValueContainer(), self.parser, Mock(), None)

    def generate(self, name, rules, reverse):
        order_rules(rules, reverse)
        context = context_with_requests()
        generator = self.make_generator(name, rules)
        if reverse:
            # Include optional fields to check their contents too.
            choose = random.choice
            def include_optional(values):
                return False if values == [True, False] else choose(values)
            with patch("random.getrandbits", return_value=1), patch("random.choice", include_optional):
                result = generator.create(context)
        else:
            result = generator.create(context)
        return json.loads(result), context

    def test_all_messages(self):
        self.assertEqual(len(self.documents), 128)
        checker = FormatChecker(formats=["date-time"])
        for name, document in self.documents.items():
            validator = Draft6Validator(document, format_checker=checker)
            rules = self.collect(name, document)
            for reverse in (False, True):
                with self.subTest(message=name, reverse=reverse):
                    random.seed(f"{name}/{reverse}")
                    payload, context = self.generate(name, rules, reverse)
                    validator.validate(payload)
                    self.check_fields(name, payload, document, document["definitions"], context)

    def check_fields(self, owner, obj, schema, definitions, context):
        for name, field in schema["properties"].items():
            rules = self.dataset.get_rule_list(owner, name)
            primitive = self.fields.get((owner, name))
            if primitive:
                rules = rules + self.dataset.get_rule_list("PrimitiveDatatypes", primitive)
            path = f"{owner}.{name}"
            for rule in rules:
                if not self.matches(rule.conditions, obj, context):
                    continue
                constraint = rule.constraint
                if constraint.attribute == "required":
                    self.assertIn(name, obj, path)
                elif constraint.attribute == "removeField":
                    self.assertNotIn(name, obj, path)
                elif name in obj:
                    self.check_value(path, obj[name], constraint, context)
            if name not in obj:
                continue
            items = obj[name] if field.get("type") == "array" else [obj[name]]
            ref = field.get("items", field).get("$ref")
            if ref:
                target = ref.split("/")[-1]
                for item in items:
                    if isinstance(item, dict):
                        self.check_fields(target, item, definitions[target], definitions, context)

    @staticmethod
    def matches(conditions, obj, context):
        for condition in conditions or []:
            target = condition.target or ""
            if target.startswith("field."):
                key = target.split(".")[-1]
                value = obj.get(key)
                if condition.attribute == "provided":
                    value = str(key in obj).lower()
                elif value is not None:
                    value = str(value)
            elif target.startswith("variable."):
                value = context.variable_map.get(tuple(target.split(".")[1:]))
            elif target == "context.eventType":
                value = context.event_type
            elif target == "context.triggerReason":
                value = context.trigger_reason
            elif target == "context.triggeredBy" or condition.attribute == "triggeredBy":
                value = None
            else:
                # History-dependent cases use dedicated fixtures.
                return False
            if (value in condition.values) == (condition.operator == "notEqual"):
                return False
        return True

    def check_value(self, path, value, constraint, context):
        attr, op, args = constraint.attribute, constraint.operator, constraint.values
        bound = args[0]
        if str(bound).startswith("variable."):
            bound = context.variable_map.get(tuple(bound.split(".")[1:]))
        if attr in ("maxLength", "maximum", "maxItems") and bound is not None:
            self.assertLessEqual(len(value), int(bound), path)
        elif attr in ("minLength", "minItems"):
            self.assertGreaterEqual(len(value), int(bound), path)
        elif attr == "ChargingProfilePurpose":
            self.assertEqual(value["chargingProfilePurpose"], bound, path)
        elif attr == "wasProvidedIn":
            sources = ["GetMonitoringReportRequest" if name == "GetMonitoringRequest" else name for name in args]
            self.assertIn(value, [context.get_provided_in_id(name) for name in sources], path)
        else:
            for item in value if isinstance(value, list) else [value]:
                if attr == "bit":
                    self.assertLessEqual(-(2 ** (int(bound) - 1)), item, path)
                    self.assertLess(item, 2 ** (int(bound) - 1), path)
                elif attr == "decimalPlaces":
                    if isinstance(item, str):
                        self.assertRegex(item, r"T\d\d:\d\d:\d\d(?:\.\d{1,3})?(?:Z|[+-]\d\d:\d\d)$", path)
                    else:
                        self.assertGreaterEqual(Decimal(str(item)).as_tuple().exponent, -int(bound), path)
                elif attr == "characterSet":
                    self.assertRegex(item, r"^[a-zA-Z0-9*_=:+|@.\-]*\Z", path)
                elif attr == "prefix":
                    self.assertFalse(str(item).startswith(bound), path)
                elif attr == "leadingZeros":
                    self.assertFalse(str(item).startswith("0") and str(item) != "0", path)
                elif attr == "bytes":
                    self.assertIn(len(bytes.fromhex(item)), list(map(int, args)), path)
                elif attr == "format":
                    self.check_format(path, item, bound)
                elif attr == "encoding":
                    if bound.lower() == "base64":
                        decoded = base64.b64decode(item, validate=True)
                        self.assertEqual(base64.b64encode(decoded).decode("ascii"), item, path)
                    elif bound == "PEM":
                        parse = x509.load_pem_x509_csr if path.endswith(".csr") else x509.load_pem_x509_certificate
                        parse(item.encode("ascii"))
                    else:
                        self.fail(f"Unhandled encoding {bound} for {path}")
                elif attr in ("value", "values"):
                    if op in ("equal", "in"):
                        self.assertIn(item, args, path)
                    elif op == "between":
                        self.assertTrue(int(bound) <= item <= int(args[1]), path)
                    elif op == "ge":
                        self.assertGreaterEqual(item, int(bound), path)
                    elif op == "gt":
                        self.assertGreater(item, int(bound), path)
                    elif op == "from":
                        self.assertIn(item, self.appendices[bound], path)
                    else:
                        self.fail(f"Unhandled operator {op} for {path}")
                elif attr not in {"oncePerTransaction", "contentConfiguredBy"}:
                    self.fail(f"Unhandled attribute {attr} for {path}")

    def check_format(self, path, value, fmt):
        if fmt == "hexadecimal":
            self.assertRegex(value, r"^[a-fA-F0-9]+\Z", path)
        elif fmt == "RFC3339":
            self.assertTrue(FormatChecker().conforms(value, "date-time"), path)
        elif fmt == "RFC5646":
            self.assertTrue(Language.get(value).is_valid(), path)
        elif fmt == "RFC 2986":
            self.assertTrue(x509.load_pem_x509_csr(value.encode("ascii")).is_signature_valid, path)
        elif fmt == "DER":
            response = ocsp.load_der_ocsp_response(base64.b64decode(value, validate=True))
            self.assertEqual(response.response_status, ocsp.OCSPResponseStatus.SUCCESSFUL, path)
        elif fmt in ("URI", "url"):
            self.assertRegex(value, r"^(?:https?|ftp|file)://\S+$", path)
        elif fmt == "ASCII":
            self.assertRegex(value, r"^[ -~]*\Z", path)
        elif fmt == "HTML":
            self.assertRegex(value, r"^<!DOCTYPE html>.*</html>$", path)
        else:
            self.fail(f"Unhandled format {fmt} for {path}")

    def test_descriptive_rules_reach_their_fields(self):
        # Include optional branches even when a particular payload omitted them.
        collected = {}
        def visit(node):
            for field in node.get("properties", {}).values():
                key = f"{field['object_name']}.{field['field_name']}"
                child = field.get("item", field)
                collected[key] = set(field["rules"]) | set(child["rules"])
                visit(child)

        for name, document in self.documents.items():
            visit(self.collect(name, document))
        self.assertEqual(len(collected), 691)
        for path, entries in self.dataset.descriptive_rules.items():
            if not entries:
                continue
            if path.startswith("PrimitiveDatatypes."):
                primitive = path.split(".")[-1]
                keys = [f"{owner}.{field}" for (owner, field), kind in self.fields.items() if kind == primitive]
                if primitive == "passwordString":
                    # This primitive has no fields in the 2.0.1 schemas.
                    self.assertFalse(keys)
                    continue
            elif path not in collected and path.startswith("TransactionEventRequest."):
                # The dataset also lists transactionInfo rules under two alternate paths.
                keys = ["TransactionType." + path.split(".")[-1]]
            else:
                keys = [path]
            with self.subTest(path=path):
                self.assertTrue(keys)
                for key in keys:
                    for entry in entries:
                        normalized = RuleSet().get_equivalent_rule(entry.clone())
                        self.assertIn(normalized, collected[key], key)

    def test_invert_unconditional_presence_and_enumerations(self):
        checked = set()

        def visit(node, generator):
            siblings = node.get("properties", {})
            for name, field in siblings.items():
                owner = field["object_name"]
                item = field.get("item", field)
                for entry in self.dataset.get_rule_list(owner, name):
                    attribute = entry.constraint.attribute
                    if entry.conditions or not (attribute == "required" or
                                                (attribute == "value" and entry.constraint.operator == "in")):
                        continue
                    key = (owner, name, attribute)
                    if key in checked:
                        continue
                    checked.add(key)
                    selected = field if attribute == "required" else item
                    with self.subTest(field=key):
                        target, = [rule for rule in selected["rules"] if rule == entry]
                        config = PropertyValueConfig(selected, parent_key=owner, property_key=name, result={},
                                                     parent_value=siblings, used_property_key_set=set(siblings))
                        generator.determine_hit = False
                        with patch.object(generator, "is_determine_rule", new=lambda r: r is target), \
                                redirect_stdout(StringIO()):
                            value = generator.property_value_generate(config)
                        self.assertTrue(generator.determine_hit)
                        if attribute == "required":
                            self.assertEqual(value, PayloadGenerator.EMPTY_VALUE)
                        else:
                            self.assertIsInstance(value, str)
                            self.assertNotEqual(value, PayloadGenerator.EMPTY_VALUE)
                            self.assertNotIn(value, entry.constraint.values)
                visit(item, generator)

        for name, document in self.documents.items():
            rules = self.collect(name, document)
            generator = self.make_generator(name, rules)
            generator.context = context_with_requests()
            visit(rules, generator)
        self.assertEqual(sum(k[2] == "required" for k in checked), 282)
        self.assertEqual(sum(k[2] == "value" for k in checked), 29)
