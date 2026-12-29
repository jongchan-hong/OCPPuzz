"""Run validation and retain the original imports for report consumers."""

from ocppuzz.validation.validator import (
    CATEGORY_EXPECT_MAP,
    AnalysisResult,
    ExpectResponseFormat,
    MessageContext,
    ProjectStats,
    Validator,
    get_origin_name,
    main,
    print_results,
)


if __name__ == "__main__":
    main()
