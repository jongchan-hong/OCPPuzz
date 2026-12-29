from ocppuzz.exceptions.gpt_exception import GPTException


class GPTImpossibleException(GPTException):
    def get_instruction_message_for_gpt(self) -> str:
        return "# try again"
