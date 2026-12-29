"""Exercise the repository's existing entry points without external services."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import AsyncMock, patch

from sqlalchemy.orm import configure_mappers

from ocppuzz.constants.version_config import version160, version201, version210
from ocppuzz.storage.entities.base_entity import Base
from ocppuzz.storage.entities.generate_message_entity import GenerateMessageEntity
from ocppuzz.storage.model_loader import ModelLoader
import test_controller
import validator


ROOT = Path(__file__).resolve().parents[1]


class EntryPointTests(unittest.TestCase):
    def test_command_modules_preserve_topic_and_serialized_message(self):
        commands = {
            "command.random_generation_cmd": ("random", 1000),
            "command.rule_random_generation_cmd": ("rule based random", 1000),
            "command.scenario_generation_cmd": ("rule based scenario", 1),
        }
        for module, (name, count) in commands.items():
            with self.subTest(module=module), patch("kafka.KafkaProducer") as producer, redirect_stdout(StringIO()):
                runpy.run_module(module, run_name="__main__")
                client = producer.return_value
                client.send.assert_called_once()
                topic, message = client.send.call_args.args
                self.assertEqual(topic, "charger-commands")
                self.assertEqual(json.loads(message), {"command": name, "ocpp_version": 2, "gen_cnt": count})
                client.flush.assert_called_once_with()

    def test_dynamic_models_share_one_registry(self):
        loader = ModelLoader("ocppuzz.storage.entities")
        loader.load_models()
        loader.load_models()
        configure_mappers()
        self.assertEqual(len(Base.metadata.tables), 61)
        self.assertIs(GenerateMessageEntity.__table__, Base.metadata.tables["generate_message"])
        self.assertIn("scenario_test_detail_set", Base.metadata.tables)
        self.assertIn("rule_collect_detail", Base.metadata.tables)

    def test_specifications_and_schema_paths(self):
        for version, count in ((version160, 56), (version201, 128), (version210, 181)):
            with self.subTest(version=version.version):
                self.assertTrue((ROOT / version.document_path).is_file())
                self.assertTrue((ROOT / version.config_path).is_file())
                self.assertEqual(len(list((ROOT / version.json_schema_folder_path).glob("*.json"))), count)
                heartbeat = "Heartbeat" if version is version160 else "HeartbeatRequest"
                self.assertTrue((ROOT / version.get_schema_path(heartbeat)).is_file())
        self.assertTrue((ROOT / version201.appendices_document_path).is_file())

    def test_validator_entry_point(self):
        from ocppuzz.validation import validator as implementation

        self.assertIs(validator.Validator, implementation.Validator)
        self.assertIs(validator.AnalysisResult, implementation.AnalysisResult)
        self.assertIs(validator.main, implementation.main)
        with patch.object(implementation, "main") as main:
            runpy.run_path(str(ROOT / "validator.py"), run_name="__main__")
            main.assert_called_once_with()

    def test_collector_entry_points_dispatch_only_when_run(self):
        jobs = {
            "rule_collector.py": "scripts.collect.rules",
            "scenario_collector.py": "scripts.collect.scenarios",
            "message_direction_collector.py": "scripts.collect.message_directions",
        }
        for filename, module in jobs.items():
            with self.subTest(filename=filename), patch("runpy.run_module") as dispatch:
                path = ROOT.joinpath(*module.split(".")).with_suffix(".py")
                self.assertTrue(path.is_file(), path)
                runpy.run_path(str(ROOT / filename))
                dispatch.assert_not_called()
                runpy.run_path(str(ROOT / filename), run_name="__main__")
                dispatch.assert_called_once_with(module, run_name="__main__")


class ControllerTests(unittest.IsolatedAsyncioTestCase):
    async def test_controller_starts_the_listener_with_the_selected_version(self):
        with patch.object(test_controller, "ModelLoader"), patch.object(test_controller, "Parser") as parser, \
                patch.object(test_controller, "get_json_schemas") as schemas, \
                patch.object(test_controller, "TestControllerManager") as manager, \
                patch.object(test_controller, "KafkaCommandListener") as listener, redirect_stdout(StringIO()):
            listener.return_value.listen = AsyncMock()
            await test_controller.main()
            parser.assert_called_once_with(version201)
            schemas.assert_called_once_with(version201.json_schema_folder_path)
            listener.assert_called_once_with("charger-commands", manager.return_value)
            listener.return_value.listen.assert_awaited_once_with()
