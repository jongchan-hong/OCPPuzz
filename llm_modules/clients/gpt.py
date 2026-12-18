from openai import OpenAI

from llm_modules.clients.base import LLMClient
from llm_modules.instruction_configs.base import InstructionConfig


class GPTClient(LLMClient):
    def __init__(self, token: str):
        self.client = OpenAI(api_key=token)

    def run(self, instruction_config: InstructionConfig) -> str:
        response = self.client.chat.completions.create(
            model=instruction_config.model,
            messages= instruction_config.get_messages(),
            timeout=instruction_config.timeout,
            temperature=instruction_config.temperature,
        )
        return response.choices[0].message.content
