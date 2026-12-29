"""Check string generation with the bundled token rules and no database."""

import unittest
from unittest.mock import Mock, patch

from dataset.scripts.descriptive_rule_result import DescriptiveRuleResult
from ocppuzz.dto.constraint_collect_dto import Constraint, Rule
from ocppuzz.exceptions.uncreatable_value_exception import UncreatableValueException
from ocppuzz.generation.payload_generator import PayloadGenerator
from ocppuzz.generation.value_config.property import PropertyValueConfig


class TokenLengthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = DescriptiveRuleResult().get_rule_list("IdTokenType", "idToken")

    def setUp(self):
        self.generator = PayloadGenerator.__new__(PayloadGenerator)
        self.generator.determine_generate_rule_combination_value = None
        self.generator.test_controller_manager = Mock()
        self.generator.context = None

    def generate(self, token_type, rules):
        parent = {"type": token_type}
        return self.generator.generate_string_value(PropertyValueConfig(
            property_key="idToken",
            property_value={"rules": rules},
            parent_value=parent,
            result=parent,
            used_property_key_set={"type"},
        ))

    def test_hex_uids_in_both_rule_orders(self):
        for token_type, choose, byte_count in [
            ("ISO14443", min, 4),
            ("ISO14443", max, 7),
            ("ISO15693", min, 8),
        ]:
            for reverse in (False, True):
                rules = self.rules[::-1] if reverse else self.rules
                with self.subTest(token_type=token_type, size=byte_count, reverse=reverse):
                    with patch("random.choice", side_effect=choose):
                        value = self.generate(token_type, rules)
                    self.assertEqual(len(value), 2 * byte_count)
                    self.assertEqual(len(bytes.fromhex(value)), byte_count)

    def test_max_length_stays_in_characters(self):
        rules = self.rules + [Rule.create_max_length(9, [])]
        with patch("random.choice", side_effect=max):
            value = self.generate("ISO14443", rules)
        self.assertEqual(len(value), 8)

    def test_no_uid_fits_character_limit(self):
        with self.assertRaises(UncreatableValueException):
            self.generate("ISO14443", self.rules + [Rule.create_max_length(7, [])])

    def test_byte_length_without_matching_hex_format(self):
        rule = Rule(causes=[], constraint=Constraint(attribute="bytes", operator="equal", values=[4]))
        self.assertEqual(len(self.generate("Central", self.rules + [rule])), 4)

    def test_inverted_byte_rule_excludes_valid_hex_lengths(self):
        def invert_bytes(rule):
            return rule.constraint.attribute == "bytes" and "ISO14443" in rule.conditions[0].values

        for limit, expected in [(8, 6), (14, 12)]:
            rules = self.rules + [Rule.create_max_length(limit, [])]
            with self.subTest(limit=limit), patch.object(
                self.generator, "is_determine_rule", side_effect=invert_bytes
            ), patch("random.choice", side_effect=max):
                value = self.generate("ISO14443", rules)
                self.assertEqual(len(value), expected)
                self.assertEqual(len(bytes.fromhex(value)), expected // 2)
