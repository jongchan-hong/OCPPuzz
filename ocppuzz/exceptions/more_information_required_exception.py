from ocppuzz.exceptions.gpt_exception import GPTException


class MoreInformationRequiredException(GPTException):
    def __init__(self, message: str, description:str):
        super().__init__(f"MoreInformationRequiredException")
        self.message = message
        self.description = description

    def get_instruction_message_for_gpt(self) -> str:
        return f"# {self.message} description: {self.description}"
