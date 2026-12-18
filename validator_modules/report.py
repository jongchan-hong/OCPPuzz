"""Write the per-action workbooks and project summaries used by the paper."""

from datetime import datetime
from pathlib import Path

import pandas as pd


DETAIL_ORDER = ["project_name", "action", "name", "reverse_rule", "id"]
SUMMARY_ORDER = ["action", "name", "reverse_rule", "id", "project_name"]


def _safe_name(value: str) -> str:
    return value.replace(" ", "_").replace("/", "_")


def _write_workbook(path: Path, frame: pd.DataFrame, *, include_summary=True):
    with pd.ExcelWriter(path) as writer:
        for project, rows in frame.groupby("project_name"):
            rows.to_excel(writer, sheet_name=_safe_name(project)[:31], index=False)
        if include_summary:
            frame.sort_values(SUMMARY_ORDER).to_excel(writer, sheet_name="summary", index=False)


def write_reports(*, matches, mismatches, unique_matches, unique_mismatches, errors):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    directory = Path("results") / timestamp
    directory.mkdir(parents=True, exist_ok=True)

    for label, rows, unique in (
        ("match", matches, unique_matches),
        ("mismatch", mismatches, unique_mismatches),
    ):
        if rows:
            frame = pd.DataFrame(rows).sort_values(DETAIL_ORDER)
            for (project, action), group in frame.groupby(["project_name", "action"]):
                prefix = f"{timestamp}_{_safe_name(project)}_{_safe_name(action)}"
                group.to_excel(directory / f"{prefix}_validation_{label}.xlsx", index=False)

            # The original seed reports include every occurrence, even duplicates.
            seeds = frame[frame["reverse_rule"] == "None"]
            if not seeds.empty:
                _write_workbook(directory / f"{timestamp}_validation_true_{label}_summary.xlsx", seeds)

        if unique:
            summary = pd.DataFrame(unique).sort_values(DETAIL_ORDER)
            _write_workbook(directory / f"{timestamp}_validation_{label}_summary.xlsx", summary)

    if errors:
        _write_workbook(
            directory / f"{timestamp}_validation_error_trigger.xlsx",
            pd.DataFrame(errors).sort_values(DETAIL_ORDER),
            include_summary=False,
        )
