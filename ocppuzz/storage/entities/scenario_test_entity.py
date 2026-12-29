from sqlalchemy.orm import relationship
from ocppuzz.storage.entities.base_entity import BaseEntity

from ocppuzz.storage.entities.scenario_test_detail_entity import ScenarioTestDetailEntity


class ScenarioTestEntity(BaseEntity):
    __tablename__ = 'scenario_test'

    scenario_test_detail_list = relationship(
        argument=ScenarioTestDetailEntity,
        back_populates="scenario_test_entity",
        cascade="all, delete-orphan"
    )