from abc import ABC, abstractmethod

from ocppuzz.llm.instructions.base import InstructionConfig


class LLMClient(ABC):

    @abstractmethod
    def run(self, instruction_config: InstructionConfig) -> str:
        """Return the model response for the configured messages."""
