"""Check the external message formats without a broker or live model calls."""

import json
import unittest
from unittest.mock import patch

from ocppuzz.constants.ocpp_version import OcppVersion
from ocppuzz.dto.instruction_message_dto import InstructionMessageDTO
from kafka_modules.command_message import KafkaCommandEnum, KafkaCommandMessage
from llm_modules.clients.gpt import GPTClient
from llm_modules.clients.ollama import OllamaClient
from llm_modules.instruction_configs.base import InstructionConfig


class CommandMessageTests(unittest.TestCase):
    def test_existing_kafka_message_round_trip(self):
        data = {"command": "rule based scenario", "ocpp_version": 2, "gen_cnt": 1}
        message = KafkaCommandMessage.from_json(json.dumps(data))
        self.assertEqual(message.command, KafkaCommandEnum.RULE_BASED_SCENARIO)
        self.assertEqual(message.ocpp_version, OcppVersion.version_201)
        self.assertEqual(json.loads(message.to_json()), data)


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.config = InstructionConfig()
        self.config.model = "test-model"
        self.config.temperature = 0.25
        self.config.timeout = 30
        self.messages = [{"role": "user", "content": "Hello"}]
        self.config.messages = [InstructionMessageDTO(**msg) for msg in self.messages]

    @patch("llm_modules.clients.gpt.OpenAI")
    def test_gpt_request(self, openai):
        create = openai.return_value.chat.completions.create
        create.return_value.choices[0].message.content = "OK"
        self.assertEqual(GPTClient("test-key").run(self.config), "OK")
        create.assert_called_once_with(
            model="test-model", messages=self.messages, timeout=30, temperature=0.25
        )

    @patch("llm_modules.clients.ollama.requests.post")
    def test_ollama_request(self, post):
        post.return_value.json.return_value = {"message": {"role": "assistant", "content": "OK"}}
        self.assertEqual(OllamaClient().run(self.config), "OK")
        post.assert_called_once_with(
            "http://localhost:11434/api/chat",
            json={
                "model": "test-model",
                "messages": self.messages,
                "options": {"temperature": 0.25},
                "stream": False,
            },
        )
