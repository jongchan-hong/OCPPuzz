from ocppuzz.storage.entities.gpt_scenario_collect_log_entity import GPTScenarioCollectLogEntity
from ocppuzz.storage.entities.migrate_scenario_collect_instruction_message_entity import MigrateScenarioCollectInstructionMessageEntity
from ocppuzz.storage.entities.scenario_collect_entity import ScenarioCollectEntity
from ocppuzz.storage.db_engine import engine
from ocppuzz.storage.model_loader import ModelLoader
loader = ModelLoader("ocppuzz.storage.entities")
loader.load_models()
from ocppuzz.storage.entities.base_entity import session, Base

Base.metadata.create_all(engine)

gpt_scenario_collect_log_entity_list = (session.query(GPTScenarioCollectLogEntity).filter(
    ScenarioCollectEntity.id.in_(list(range(153, 156)))
).outerjoin(ScenarioCollectEntity, ScenarioCollectEntity.id == GPTScenarioCollectLogEntity.scenario_collect_id)
        .order_by(GPTScenarioCollectLogEntity.created_at.desc()).all())

for gpt_scenario_collect_log_entity in gpt_scenario_collect_log_entity_list:
    for scenario_collect_instruction_message in gpt_scenario_collect_log_entity.messages:
        session.add(MigrateScenarioCollectInstructionMessageEntity.from_entity(scenario_collect_instruction_message))
        session.flush()
session.commit()