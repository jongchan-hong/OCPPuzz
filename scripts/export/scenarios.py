from parser_modules.json.json_schema import get_json_schemas
from ocppuzz.constants.version_config import version201
from parser_modules.parser import Parser
from ocppuzz.storage.entities.scenario_collect_detail_entity import ScenarioCollectDetailEntity
from ocppuzz.storage.model_loader import ModelLoader
from dataset.paths import SCENARIOS
from ocppuzz.storage.entities.base_entity import session
from scenario_collector_modules.scenario_set import ScenarioSet


def main():
    ModelLoader("ocppuzz.storage.entities").load_models()
    scenario_collect_id_list = list(range(153, 156))
    config = version201
    json_schemas = get_json_schemas(config.json_schema_folder_path)
    parser = Parser(config)

    scenario_collect_detail_list: list[ScenarioCollectDetailEntity] = session.query(
        ScenarioCollectDetailEntity
    ).filter(
        ScenarioCollectDetailEntity.scenario_collect_id.in_(scenario_collect_id_list),
        ScenarioCollectDetailEntity.reference_value.is_(None),
    ).all()

    scenario_set = ScenarioSet(parser=parser, json_schemas=json_schemas)
    for scenario_collect_detail in scenario_collect_detail_list:
        scenario_set.add(scenario_collect_detail.to_dto())

    with SCENARIOS.open("w", encoding="utf-8") as f:
        f.write("[\n" + ",\n".join(item.to_json() for item in scenario_set) + "\n]")


if __name__ == "__main__":
    main()
