from typing import Dict
from parser_modules.parser import Parser
from ocppuzz.constants.version_config import version201
from kafka_modules.command_listener import KafkaCommandListener
from parser_modules.json.json_schema import get_json_schemas, JsonSchema
import asyncio
from test_controller_modules.test_controller_manager import TestControllerManager
from ocppuzz.storage.model_loader import ModelLoader


async def main():
    ModelLoader("ocppuzz.storage.entities").load_models()
    print("[Test Controller] Main init")
    print("[Test Controller] Parse Start")
    config = version201
    parser = Parser(config)
    json_schemas: Dict[str, JsonSchema] = get_json_schemas(config.json_schema_folder_path)
    print("[Test Controller] Parse End")
    loop = asyncio.get_running_loop()
    controller_manager = TestControllerManager(
        config=config,
        parser=parser,
        json_schemas=json_schemas,
        loop=loop,
    )
    charger_commands_kafka_listener = KafkaCommandListener("charger-commands", controller_manager)
    await charger_commands_kafka_listener.listen()

if __name__ == "__main__":
    try:
        print("[Test Controller] Start")
        asyncio.run(
            main()
        )
    except KeyboardInterrupt:
        print("[Test Controller] End")