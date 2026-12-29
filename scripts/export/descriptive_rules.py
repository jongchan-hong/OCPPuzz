import json

from dataset.paths import DESCRIPTIVE_RULES
from sqlalchemy import and_
from ocppuzz.generation.generator import rule_serializer
from ocppuzz.collection.rules.rule_set import RuleSet
from ocppuzz.storage.entities.base_entity import Base, session
from ocppuzz.storage.entities.rule_collect_detail_entity import RuleCollectDetailEntity
from ocppuzz.storage.db_engine import engine
from ocppuzz.storage.model_loader import ModelLoader


class ExtractDescriptiveRule:
    def __init__(self, rule_collect_id_list: list[int]):
        self.rule_collect_id_list = rule_collect_id_list

    def run(self):
        result = {}
        rule_collect_detail_list = session.query(RuleCollectDetailEntity).filter(
            and_(
                RuleCollectDetailEntity.rule_collect_id.in_(self.rule_collect_id_list),
            )
        ).all()

        for rule_collect_detail in rule_collect_detail_list:
            if rule_collect_detail.name not in result.keys():
                result[rule_collect_detail.name] = RuleSet()
            for rule_entity in rule_collect_detail.rule_list:
                rule = rule_entity.to_dto()
                rule = result[rule_collect_detail.name].get_equivalent_rule(rule)
                if rule_entity.is_active == True and rule_entity.is_valid:
                    result[rule_collect_detail.name].add(rule)

        with DESCRIPTIVE_RULES.open("w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2, default=rule_serializer)


if __name__ == "__main__":
    ModelLoader("ocppuzz.storage.entities").load_models()
    Base.metadata.create_all(engine)
    ExtractDescriptiveRule(rule_collect_id_list=list(range(164, 174))).run()
