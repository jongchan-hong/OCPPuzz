from dataset.paths import MESSAGE_DIRECTIONS

from constants.version_config import version201
from storage.entity.base_entity import Base, session
from storage.entity.message_direction_entity import MessageDirectionEntity
from storage.db_engine import engine
import json
from storage.loader.model_loader import ModelLoader


def main():
    ModelLoader("storage.entity").load_models()
    Base.metadata.create_all(engine)

    message_direction_entity = session.query(MessageDirectionEntity).filter_by(file_path=version201.document_path).first()
    if message_direction_entity is None:
        raise SystemExit("No message directions found for this specification")

    result = message_direction_entity.get_scenario_collect_instructions()

    with MESSAGE_DIRECTIONS.open("w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    print(f"Extracted message directions to {MESSAGE_DIRECTIONS}")


if __name__ == "__main__":
    main()
