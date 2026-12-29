from scenario_collector_modules.scenario_action_type import ScenarioActionType
from generator_modules.generator import Generator


class ScenarioActionDTO:
    def __init__(self, generator: Generator, scenario_action_type: ScenarioActionType):
        self.generator = generator
        self.scenario_action_type = scenario_action_type