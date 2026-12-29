import json

from dataset.paths import SCENARIOS
from ocppuzz.dto.scenario_collect_dto import ScenarioCollectDTO


class ScenarioResult:
    FILE_PATH = SCENARIOS

    def load(self):
        with open(self.FILE_PATH, "r", encoding="utf-8") as f:
            raw_data = json.load(f)
        return [ScenarioCollectDTO(**item) for item in raw_data]

    def get_scenario_set(self, parser, json_schemas):
        from ocppuzz.collection.scenarios.scenario_set import ScenarioSet

        self.scenarios = self.load()
        scenario_set = ScenarioSet(parser=parser, json_schemas=json_schemas)
        for scenario_collect_dto in self.scenarios:
            scenario_set.add(scenario_collect_dto)
        scenario_set.print_info()
        return scenario_set
