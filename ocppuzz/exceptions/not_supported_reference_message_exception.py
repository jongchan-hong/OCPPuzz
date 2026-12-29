from ocppuzz.exceptions.gpt_exception import GPTException


class NotSupportedReferenceMessageException(GPTException):
    def __init__(self, message: str):
        super().__init__(f"NotSupportedReferenceMessageException")
        self.message = message

    def get_instruction_message_for_gpt(self) -> str:
        return f"# {self.message} is Not supported"
