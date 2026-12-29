"""Summarize recorded OCPPuzz test executions and export validation reports."""

from dataclasses import dataclass
import json

from ocppuzz.constants.category_map import CONSTRAINT_CATEGORY_MAP
from ocppuzz.constants.error_code import ErrorCode
from dataset.scripts.message_direction_result import MessageDirectionResult
from ocppuzz.collection.rules.constraint_definitions import ConstraintDefinitions
from ocppuzz.validation.report import write_reports
from ocppuzz.validation.statistics import AnalysisResult, ProjectStats


@dataclass
class ExpectResponseFormat:
    message_type_id: int
    error_code_list: list[ErrorCode] | None = None
    token_status: str | None = None

    def get_expect_response(self):
        return self.message_type_id, ",".join(code.value for code in self.error_code_list or [])

    def is_error_response(self, response):
        return bool(response) and response[0] == 4 and response[2] == "InternalError"

    def is_correct_response(self, response):
        if not response:
            return False
        if response[0] == 4 and response[2] in ("NotSupported", "NotImplemented"):
            return True
        return self.message_type_id == response[0]


CATEGORY_EXPECT_MAP = {
    "DataType": ExpectResponseFormat(4, [ErrorCode.TypeConstraintViolation, ErrorCode.FormatViolation]),
    "Presence": ExpectResponseFormat(4, [
        ErrorCode.FormatViolation, ErrorCode.PropertyConstraintViolation, ErrorCode.OccurrenceConstraintViolation,
    ]),
    "Content": ExpectResponseFormat(4, [
        ErrorCode.PropertyConstraintViolation, ErrorCode.OccurrenceConstraintViolation, ErrorCode.FormatViolation,
    ]),
    "Size": ExpectResponseFormat(4, [
        ErrorCode.OccurrenceConstraintViolation, ErrorCode.PropertyConstraintViolation, ErrorCode.FormatViolation,
    ]),
}


@dataclass
class MessageContext:
    expected: ExpectResponseFormat
    name: str | None = None
    rule: str = "None"
    constraint: str = "None"
    condition_key: str = "None"
    category: str | None = None
    descriptive: bool = False
    structural: bool = False

    @property
    def rule_key(self):
        return self.name + self.constraint if self.name else None

    def trigger_type(self, execution):
        if execution.error_name and "Timeout" in execution.error_name:
            return "timeout"
        if execution.error_name or self.expected.is_error_response(execution.response):
            return "error"
        return None

    @classmethod
    def from_combination(cls, combination):
        for failure in combination.generate_message_fail_list:
            print(f"[FAIL] {failure.exception} / {failure.cause}")

        # Historical reports use the last inactive rule in the combination.
        context = cls(expected=ExpectResponseFormat(3))
        for value in combination.generate_rule_combination_value_entity_list:
            if value.is_active is not False:
                continue
            entity = value.generate_rule_entity
            rule = entity.to_dto()
            constraint = entity.generate_constraint.to_dto()
            kind = ConstraintDefinitions.get_constraint_enum(constraint) if constraint else None
            category = CONSTRAINT_CATEGORY_MAP.get(kind)
            if category not in CATEGORY_EXPECT_MAP:
                raise ValueError(f"Unknown constraint: {constraint}")
            conditions = [
                tuple(sorted(condition.to_dto().__dict__.items()))
                for condition in entity.generate_condition_list
            ]
            context = cls(
                expected=CATEGORY_EXPECT_MAP[category],
                name=f"{entity.object_name}.{entity.field_name}",
                rule=str(rule),
                constraint=str(constraint),
                condition_key=str(sorted(conditions)),
                category=category,
                descriptive=any(cause.name.endswith("description") for cause in rule.causes),
                structural=any(not cause.name.endswith("description") for cause in rule.causes),
            )
        return context


class Validator:
    def __init__(self, test_id_list):
        self.test_id_list = test_id_list
        self.generate_message_entity_list = self.get_generate_message_entity_list(test_id_list)
        self._reset_report()

    def _reset_report(self):
        self.project_map: dict[str, ProjectStats] = {}
        self.mismatch_rows = []
        self.mismatch_map = {}
        self.match_rows = []
        self.match_map = {}
        self.error_trigger_rows = []
        self.timeout_trigger_rows = []

    def get_generate_message_entity_list(self, test_id_list):
        from sqlalchemy.orm import selectinload

        from ocppuzz.storage.entities.base_entity import session
        from ocppuzz.storage.entities.generate_message_entity import GenerateMessageEntity
        from ocppuzz.storage.model_loader import ModelLoader

        ModelLoader("ocppuzz.storage.entities").load_models()
        actions = MessageDirectionResult().get_random_test_message_list()
        return (
            session.query(GenerateMessageEntity)
            .options(selectinload(GenerateMessageEntity.test_execution_list))
            .filter(
                GenerateMessageEntity.test_id.in_(test_id_list),
                GenerateMessageEntity.action.in_(actions),
            )
            .order_by(GenerateMessageEntity.created_at.desc())
            .all()
        )

    def save_rows(self):
        write_reports(
            matches=self.match_rows,
            mismatches=self.mismatch_rows,
            unique_matches=self.match_map.values(),
            unique_mismatches=self.mismatch_map.values(),
            errors=self.error_trigger_rows,
        )

    def analysis(self, debug: bool = False) -> list[AnalysisResult]:
        self._reset_report()
        for message in self.generate_message_entity_list:
            context = MessageContext.from_combination(message.generate_rule_combination_entity)
            if debug:
                print(f"name: {context.name}\nreverse_rule: {context.rule}")
                print(f"constraint: {context.constraint}\npayload: {message.payload}")
            for execution in message.test_execution_list:
                project = execution.project_name or "UNKNOWN"
                if project not in self.project_map:
                    # Keep the original denominator across all projects in the selected tests.
                    self.project_map[project] = ProjectStats(total=len(self.generate_message_entity_list))
                correct = context.expected.is_correct_response(execution.response)
                if debug:
                    print(f"response: {execution.response}\ncorrect: {correct}")
                stats = self.project_map[project]
                trigger = context.trigger_type(execution)
                stats.record(context, has_response=bool(execution.response), correct=correct, trigger=trigger)
                self._record_rows(project, message, context, execution, correct, trigger)
        return [stats.result(name) for name, stats in self.project_map.items()]

    def _record_rows(self, project, message, context: MessageContext, execution, correct: bool, trigger: str | None):
        base = {
            "id": message.id,
            "action": message.action,
            "name": context.name,
            "reverse_rule": context.rule,
            "reverse_constraint": context.constraint,
        }
        detail = {**base, "condition_key": context.condition_key, "payload": message.payload}
        response = json.dumps(execution.response, ensure_ascii=False)
        if trigger:
            triggers = self.timeout_trigger_rows if trigger == "timeout" else self.error_trigger_rows
            triggers.append({
                **detail, "response": response, "error_name": execution.error_name, "project_name": project,
            })

        expected_type, error_codes = context.expected.get_expect_response()
        outcome = {
            "expect_message_type_id": expected_type,
            "expect_error_code_list": error_codes,
            "response": response,
        }
        rows, summary = (self.match_rows, self.match_map) if correct else (self.mismatch_rows, self.mismatch_map)
        rows.append({**detail, **outcome, "project_name": project})

        # Messages arrive newest first. Only the first instance enters each summary.
        key = (message.action, context.name, context.condition_key, context.constraint, project)
        if key not in summary:
            summary[key] = {
                **base, "payload": message.payload, **outcome, "category": context.category, "project_name": project,
            }


def get_origin_name(name):
    return {
        "Citrine": "CitrineOS",
        "maeve-csms": "MaEVe",
        "ocpp-go": "ocpp-go",
        "OCPPCore": "OCPP.Core",
    }.get(name, name)


def _ratio(count, total, rate):
    return f"{count}/{total} ({rate}\\%)"


def print_results(results):
    results = sorted(results, key=lambda item: item.project_name.lower())
    print("Valid seed mismatches start ===")
    for result in results:
        total = result.true_validate_cnt + result.true_mismatch_cnt
        print(
            f"{get_origin_name(result.project_name)} & {total}& "
            f"{result.true_validate_cnt} & {result.true_mismatch_cnt} \\\\ \\hline"
        )
    print("Valid seed mismatches end ===")
    print("=" * 63)
    print("=" * 63)
    print("Total mismatches start ===")
    for i, result in enumerate(results):
        if i:
            print("\\hline")
        columns = [
            get_origin_name(result.project_name),
            _ratio(result.true_mismatch_cnt, result.valid_seed_cnt, result.get_true_mismatch_rate()),
            str(result.valid_timeout_trigger_cnt),
            _ratio(result.data_type_wrong_validate_cnt, result.data_type_total_cnt, result.get_data_type_mismatch_rate()),
            _ratio(result.presence_wrong_validate_cnt, result.presence_total_cnt, result.get_presence_mismatch_rate()),
            _ratio(result.content_wrong_validate_cnt, result.content_total_cnt, result.get_content_mismatch_rate()),
            _ratio(result.size_wrong_validate_cnt, result.size_total_cnt, result.get_size_mismatch_rate()),
            str(result.invalid_timeout_trigger_cnt),
            _ratio(result.wrong_validate_cnt, result.total_cnt, result.get_total_mismatch_rate()),
        ]
        print(" & ".join(columns) + r" \\")
    print("Total mismatches end ===")


def main():
    values = input("Enter test IDs separated by spaces (e.g. 1 2 3): ").split()
    if not values or not all(value.isdecimal() for value in values):
        raise SystemExit("Provide one or more numeric test IDs")
    validator = Validator([int(value) for value in values])
    print_results(validator.analysis(False))
    validator.save_rows()


if __name__ == "__main__":
    main()
