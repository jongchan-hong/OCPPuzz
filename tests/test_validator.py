"""Exercise report generation using stored-record shapes without a live database."""

from contextlib import chdir, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from openpyxl import load_workbook

from ocppuzz.dto.constraint_collect_dto import Cause, Constraint, Rule
from ocppuzz.validation.validator import AnalysisResult, Validator, main


def execution(project="Citrine", response=None, error=None):
    return SimpleNamespace(project_name=project, response=response, error_name=error)


def message(identifier, *executions, with_rule=False):
    values = []
    if with_rule:
        constraint = Constraint(attribute="type", operator="equal", values=["string"])
        rule = Rule(
            causes=[Cause(name=source, sentence="") for source in ("description", "schema")],
            constraint=constraint,
        )
        entity = SimpleNamespace(
            object_name="Example",
            field_name="field",
            to_dto=lambda: rule,
            generate_constraint=SimpleNamespace(to_dto=lambda: constraint),
            generate_condition_list=[],
        )
        values.append(SimpleNamespace(is_active=False, generate_rule_entity=entity))
    return SimpleNamespace(
        id=identifier,
        action="Sample",
        payload="{}",
        test_execution_list=list(executions),
        generate_rule_combination_entity=SimpleNamespace(
            generate_message_fail_list=[],
            generate_rule_combination_value_entity_list=values,
        ),
    )


def sample_messages():
    return [
        message(5, execution(response=[3, "id", {}])),
        message(4, execution(error="Timeout")),
        message(3, execution(response=[4, "id", "InternalError"]), with_rule=True),
        message(2, execution(response=[3, "id", {}]), with_rule=True),
        message(1, execution(response=[3, "id", {}]), with_rule=True),
    ]


def make_validator(messages):
    with patch.object(Validator, "get_generate_message_entity_list", return_value=messages):
        return Validator([1])


class ValidatorTests(unittest.TestCase):
    def test_project_totals_and_deduplication(self):
        validator = make_validator(sample_messages())
        result, = validator.analysis(False)
        self.assertEqual((result.true_validate_cnt, result.true_mismatch_cnt), (1, 1))
        self.assertEqual((result.error_trigger_cnt, result.valid_timeout_trigger_cnt), (1, 1))
        self.assertEqual((result.data_type_total_cnt, result.data_type_wrong_validate_cnt), (3, 2))
        self.assertEqual(result.wrong_validate_description_rule_base_cnt, 2)
        self.assertEqual(result.wrong_validate_structural_rule_base_cnt, 2)
        self.assertEqual(result.unique_wrong_validate_description_rule_base_cnt, 1)
        self.assertEqual(result.get_data_type_mismatch_rate(), 66.7)
        self.assertEqual(result.get_size_mismatch_rate(), 0)
        self.assertEqual([row["id"] for row in validator.mismatch_rows], [4, 2, 1])
        self.assertEqual([row["id"] for row in validator.mismatch_map.values()], [4, 2])
        self.assertEqual(result.get_total_mismatch_rate(), 60.0)

    def test_repeated_analysis_keeps_projects_and_counts_separate(self):
        validator = make_validator([
            message(1, execution(response=[3, "id", {}]), execution("ocpp-go", error="Timeout"))
        ])
        first = validator.analysis()
        self.assertEqual(first, validator.analysis())
        by_name = {row.project_name: row for row in first}
        self.assertEqual(by_name["Citrine"].get_total_mismatch_rate(), 0)
        self.assertEqual(by_name["ocpp-go"].get_total_mismatch_rate(), 100)
        self.assertEqual(len(validator.timeout_trigger_rows), 1)
        self.assertEqual(len(validator.match_rows), 1)

    def test_empty_report_and_missing_project_name(self):
        self.assertEqual(make_validator([]).analysis(), [])
        self.assertEqual(AnalysisResult("empty").get_total_mismatch_rate(), 0)
        validator = make_validator([message(1, execution(None, error="Timeout"))])
        with redirect_stdout(StringIO()):
            result, = validator.analysis(debug=True)
        self.assertEqual(result.project_name, "UNKNOWN")
        self.assertEqual(validator.mismatch_rows[0]["project_name"], "UNKNOWN")

    def test_cli_prints_total_before_saving(self):
        output = StringIO()
        with patch("builtins.input", return_value="1 2"), redirect_stdout(output), patch.object(
            Validator, "get_generate_message_entity_list", return_value=sample_messages()
        ), patch.object(Validator, "save_rows") as save:
            main()
        self.assertIn("CitrineOS", output.getvalue())
        self.assertIn(r"3/5 (60.0\%)", output.getvalue())
        save.assert_called_once()

    def test_excel_files_and_sheet_layout(self):
        validator = make_validator(sample_messages())
        validator.analysis(False)
        with TemporaryDirectory(dir=Path.cwd()) as tmp, chdir(tmp):
            validator.save_rows()
            folder, = Path("results").iterdir()
            files = {path.name.removeprefix(folder.name + "_"): path for path in folder.iterdir()}
            self.assertEqual(set(files), {
                "Citrine_Sample_validation_match.xlsx",
                "Citrine_Sample_validation_mismatch.xlsx",
                "validation_match_summary.xlsx",
                "validation_mismatch_summary.xlsx",
                "validation_true_match_summary.xlsx",
                "validation_true_mismatch_summary.xlsx",
                "validation_error_trigger.xlsx",
            })
            workbook = load_workbook(files["validation_mismatch_summary.xlsx"])
            self.assertEqual(workbook.sheetnames, ["Citrine", "summary"])
            headers, *rows = workbook["summary"].values
            self.assertIn("category", headers)
            self.assertNotIn("condition_key", headers)
            self.assertEqual([row[0] for row in rows], [2, 4])
            workbook.close()
            workbook = load_workbook(files["validation_error_trigger.xlsx"])
            self.assertEqual(workbook.sheetnames, ["Citrine"])
            workbook.close()
