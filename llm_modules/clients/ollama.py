import requests

from ocppuzz.dto.gpt_run_result_dto import MessageDTO
from llm_modules.clients.base import LLMClient
from llm_modules.instruction_configs.base import InstructionConfig


class OllamaClient(LLMClient):
    url = "http://localhost:11434/api/chat"

    def run(self, instruction_config: InstructionConfig) -> str:
        payload = {
            "model": instruction_config.model,
            "messages": instruction_config.get_messages(),
            "options": {"temperature": instruction_config.temperature},
            "stream": False,
        }
        response = requests.post(self.url, json=payload)
        message = MessageDTO(**response.json().get("message"))
        return message.content
