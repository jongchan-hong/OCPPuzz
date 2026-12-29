"""The same constraint must have one identity across schema, PDF and extracted rules."""

from pathlib import Path
from types import SimpleNamespace
import unittest

from ocppuzz.constants.version_config import version201
from dataset.scripts.descriptive_rule_result import DescriptiveRuleResult
from ocppuzz.dto.constraint_collect_dto import Rule
from ocppuzz.generation.generator import Generator
from ocppuzz.parsing.json_schema import JsonSchema
from ocppuzz.parsing.specification.field import Field
from ocppuzz.collection.rules.rule_set import RuleSet


class RuleCollectionTests(unittest.TestCase):
    def setUp(self):
        self.data = DescriptiveRuleResult()

    def collect(self, name):
        path = Path(__file__).resolve().parents[1] / version201.get_schema_path(name)
        collector = Generator.__new__(Generator)
        collector.message_name = name
        collector.json_schema = JsonSchema.model_validate_json(path.read_text(encoding="utf-8"))
        collector.descriptive_rule_result = self.data
        collector.parser = SimpleNamespace(messages=[], data_types=[])
        collector.manual_rule_list = []
        collector.rule_collection_flag = True
        return collector.collect_rules()["properties"]

    def test_checksum_limit_is_one_rule_with_both_sources(self):
        source = self.data.get_rule_list("PublishFirmwareRequest", "checksum")
        original = [r.model_dump() for r in source]
        for _ in range(2):
            rules = self.collect("PublishFirmwareRequest")["checksum"]["rules"]
            limit, = [r for r in rules if r.constraint.attribute == "maxLength"]
            self.assertEqual(limit.constraint.values, [32])
            self.assertTrue(any(c.name.startswith("jsonSchema") for c in limit.causes))
            self.assertTrue(any(c.name.startswith("PublishFirmwareRequest") for c in limit.causes))
            self.assertEqual([r.model_dump() for r in source], original)

    def test_nested_array_rules_go_to_the_correct_level(self):
        # Put a new scalar restriction on the elements of an existing nested array.
        self.data.get_rule_list("IdTokenInfoType", "evseId").append(Rule.create_maximum(17, []))
        node = self.collect("AuthorizeResponse")["idTokenInfo"]["properties"]["evseId"]
        self.assertIn("minItems", {r.constraint.attribute for r in node["rules"]})
        self.assertNotIn("maximum", {r.constraint.attribute for r in node["rules"]})
        self.assertIn("maximum", {r.constraint.attribute for r in node["item"]["rules"]})

    def test_definition_name_does_not_require_type_suffix(self):
        node = self.collect("SendLocalListRequest")["localAuthorizationList"]["item"]["properties"]["idToken"]
        self.assertTrue(any(c.name.startswith("AuthorizationData.idToken.")
                            for r in node["rules"] for c in r.causes))

    def test_equivalent_datetime_formats_are_one_rule(self):
        rules = RuleSet()
        for fmt in ("RFC3339", "date-time"):
            rules.add(Rule.create_format(fmt, []))
        self.assertEqual(len(rules), 1)

    def test_pdf_zero_and_spaced_bounds_are_not_lost(self):
        field = Field(["stateOfCharge", "integer, 0 < = val < = 100", "0..1", ""])
        rules = {r.constraint.attribute: r.constraint.values for r in field.get_rule_list()}
        self.assertEqual(rules, {"minimum": [0], "maximum": [100]})
