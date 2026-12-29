"""Statistics for previously recorded validation results."""

from collections import Counter
from dataclasses import dataclass, field


@dataclass
class AnalysisResult:
    project_name: str
    total_cnt: int = 0
    error_trigger_cnt: int = 0
    timeout_trigger_cnt: int = 0
    valid_timeout_trigger_cnt: int = 0
    invalid_timeout_trigger_cnt: int = 0
    timeout_trigger_description_rule_base_cnt: int = 0
    timeout_trigger_structural_rule_base_cnt: int = 0
    valid_seed_cnt: int = 0
    true_mismatch_cnt: int = 0
    true_validate_cnt: int = 0
    error_trigger_description_rule_base_cnt: int = 0
    error_trigger_structural_rule_base_cnt: int = 0
    unique_invalid_true_cnt: int = 0
    wrong_validate_cnt: int = 0
    wrong_validate_description_rule_base_cnt: int = 0
    wrong_validate_structural_rule_base_cnt: int = 0
    unique_wrong_validate_description_rule_base_cnt: int = 0
    unique_wrong_validate_structural_rule_base_cnt: int = 0
    unique_error_trigger_cnt: int = 0
    unique_timeout_trigger_cnt: int = 0
    unique_wrong_validate_cnt: int = 0
    unique_error_trigger_description_rule_base_cnt: int = 0
    unique_error_trigger_structural_rule_base_cnt: int = 0
    time_out_cnt: int = 0
    data_type_total_cnt: int = 0
    presence_total_cnt: int = 0
    content_total_cnt: int = 0
    size_total_cnt: int = 0
    data_type_wrong_validate_cnt: int = 0
    presence_wrong_validate_cnt: int = 0
    content_wrong_validate_cnt: int = 0
    size_wrong_validate_cnt: int = 0

    @staticmethod
    def get_percent_rate(count: int, total: int) -> float:
        return round(count / total * 100, 1) if total > 0 else 0

    def get_data_type_mismatch_rate(self):
        return self.get_percent_rate(self.data_type_wrong_validate_cnt, self.data_type_total_cnt)

    def get_presence_mismatch_rate(self):
        return self.get_percent_rate(self.presence_wrong_validate_cnt, self.presence_total_cnt)

    def get_content_mismatch_rate(self):
        return self.get_percent_rate(self.content_wrong_validate_cnt, self.content_total_cnt)

    def get_size_mismatch_rate(self):
        return self.get_percent_rate(self.size_wrong_validate_cnt, self.size_total_cnt)

    def get_true_mismatch_rate(self):
        return self.get_percent_rate(self.true_mismatch_cnt, self.true_validate_cnt + self.true_mismatch_cnt)

    def get_total_mismatch_rate(self):
        return self.get_percent_rate(self.wrong_validate_cnt, self.total_cnt)


@dataclass
class RuleCounts:
    """A rule can have both descriptive and structural sources."""

    total: int = 0
    descriptive: int = 0
    structural: int = 0
    keys: set[str | None] = field(default_factory=set)
    descriptive_keys: set[str] = field(default_factory=set)
    structural_keys: set[str] = field(default_factory=set)

    def record(self, key, descriptive, structural):
        self.total += 1
        self.keys.add(key)
        if descriptive:
            self.descriptive += 1
            self.descriptive_keys.add(key)
        if structural:
            self.structural += 1
            self.structural_keys.add(key)


@dataclass
class ProjectStats:
    total: int
    valid_seeds: int = 0
    valid_matches: int = 0
    valid_mismatches: int = 0
    valid_mismatch_keys: set[str | None] = field(default_factory=set)
    missing_responses: int = 0
    valid_timeouts: int = 0
    category_totals: Counter = field(default_factory=Counter)
    category_mismatches: Counter = field(default_factory=Counter)
    mismatches: RuleCounts = field(default_factory=RuleCounts)
    errors: RuleCounts = field(default_factory=RuleCounts)
    timeouts: RuleCounts = field(default_factory=RuleCounts)

    def record(self, context, *, has_response: bool, correct: bool, trigger: str | None):
        if not has_response:
            self.missing_responses += 1
        if context.category is None:
            self.valid_seeds += 1
        else:
            self.category_totals[context.category] += 1

        # Error and timeout counts overlap with the response match statistics.
        rule = (context.rule_key, context.descriptive, context.structural)
        if trigger == "timeout":
            self.timeouts.record(*rule)
            if context.category is None:
                self.valid_timeouts += 1
        elif trigger == "error":
            self.errors.record(*rule)

        if not correct:
            self.mismatches.record(*rule)
            if context.category is not None:
                self.category_mismatches[context.category] += 1
        if not context.descriptive and not context.structural:
            if correct:
                self.valid_matches += 1
            else:
                self.valid_mismatches += 1
                self.valid_mismatch_keys.add(context.rule_key)

    def result(self, project_name: str) -> AnalysisResult:
        return AnalysisResult(
            project_name=project_name,
            total_cnt=self.total,
            time_out_cnt=self.missing_responses,
            valid_seed_cnt=self.valid_seeds,
            true_validate_cnt=self.valid_matches,
            true_mismatch_cnt=self.valid_mismatches,
            unique_invalid_true_cnt=len(self.valid_mismatch_keys),
            wrong_validate_cnt=self.mismatches.total,
            wrong_validate_description_rule_base_cnt=self.mismatches.descriptive,
            wrong_validate_structural_rule_base_cnt=self.mismatches.structural,
            unique_wrong_validate_cnt=len(self.mismatches.keys),
            unique_wrong_validate_description_rule_base_cnt=len(self.mismatches.descriptive_keys),
            unique_wrong_validate_structural_rule_base_cnt=len(self.mismatches.structural_keys),
            error_trigger_cnt=self.errors.total,
            error_trigger_description_rule_base_cnt=self.errors.descriptive,
            error_trigger_structural_rule_base_cnt=self.errors.structural,
            unique_error_trigger_cnt=len(self.errors.keys),
            unique_error_trigger_description_rule_base_cnt=len(self.errors.descriptive_keys),
            unique_error_trigger_structural_rule_base_cnt=len(self.errors.structural_keys),
            timeout_trigger_cnt=self.timeouts.total,
            valid_timeout_trigger_cnt=self.valid_timeouts,
            invalid_timeout_trigger_cnt=self.timeouts.total - self.valid_timeouts,
            timeout_trigger_description_rule_base_cnt=self.timeouts.descriptive,
            timeout_trigger_structural_rule_base_cnt=self.timeouts.structural,
            unique_timeout_trigger_cnt=len(self.timeouts.keys),
            data_type_total_cnt=self.category_totals["DataType"],
            presence_total_cnt=self.category_totals["Presence"],
            content_total_cnt=self.category_totals["Content"],
            size_total_cnt=self.category_totals["Size"],
            data_type_wrong_validate_cnt=self.category_mismatches["DataType"],
            presence_wrong_validate_cnt=self.category_mismatches["Presence"],
            content_wrong_validate_cnt=self.category_mismatches["Content"],
            size_wrong_validate_cnt=self.category_mismatches["Size"],
        )
