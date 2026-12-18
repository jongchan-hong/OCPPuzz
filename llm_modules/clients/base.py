from abc import ABC, abstractmethod

from llm_modules.instruction_configs.base import InstructionConfig


class LLMClient(ABC):

    @abstractmethod
    def run(self, instruction_config: InstructionConfig) -> str:
        """Return the model response for the configured messages."""
