import json
from typing import Dict, List

from dataset.paths import DESCRIPTIVE_RULES
from ocppuzz.dto.constraint_collect_dto import Rule


class DescriptiveRuleResult:
    FILE_PATH = DESCRIPTIVE_RULES

    def __init__(self):
        self.descriptive_rules: Dict[str, List[Rule]] = self.load()

    def load(self):
        with open(self.FILE_PATH, "r", encoding="utf-8") as f:
            raw_data = json.load(f)
        parsed_data: Dict[str, List[Rule]] = {}
        for key, rule_list in raw_data.items():
            parsed_data[key] = [Rule(**rule_dict) for rule_dict in rule_list]
        return parsed_data

    def get_rule_list(self, object_name, field_name):
        full_name = f"{object_name}.{field_name}"
        return self.descriptive_rules.get(full_name, [])

