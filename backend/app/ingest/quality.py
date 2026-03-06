from __future__ import annotations

from typing import Any, Dict, List

import pandas as pd


class BatchQualityValidator:
    """
    Lightweight Great Expectations-style checks for ingestion batches.
    """

    def __init__(self) -> None:
        self.results: List[Dict[str, Any]] = []
        self.passed = True

    def _record(self, *, expectation: str, success: bool, **kwargs: Any) -> None:
        item = {"expectation": expectation, "success": success, **kwargs}
        self.results.append(item)
        if not success:
            self.passed = False

    def expect_parsed_rows_between(self, parsed_rows: int, min_rows: int, max_rows: int) -> "BatchQualityValidator":
        ok = min_rows <= parsed_rows <= max_rows
        self._record(
            expectation="expect_parsed_rows_between",
            success=ok,
            parsed_rows=parsed_rows,
            min_rows=min_rows,
            max_rows=max_rows,
        )
        return self

    def expect_not_empty(self, df: pd.DataFrame, name: str) -> "BatchQualityValidator":
        ok = len(df) > 0
        self._record(expectation="expect_not_empty", success=ok, dataframe=name, row_count=len(df))
        return self

    def expect_no_negative_mentions(self, df: pd.DataFrame, name: str) -> "BatchQualityValidator":
        if len(df) == 0 or "mentions" not in df.columns:
            self._record(expectation="expect_no_negative_mentions", success=True, dataframe=name, reason="no_rows")
            return self
        neg = int((df["mentions"] < 0).sum())
        self._record(expectation="expect_no_negative_mentions", success=neg == 0, dataframe=name, negatives=neg)
        return self

    def expect_avg_tone_between(
        self, df: pd.DataFrame, name: str, min_tone: float = -100.0, max_tone: float = 100.0
    ) -> "BatchQualityValidator":
        if len(df) == 0 or "tone_sum" not in df.columns or "mentions" not in df.columns:
            self._record(expectation="expect_avg_tone_between", success=True, dataframe=name, reason="no_rows")
            return self

        base = df[df["mentions"] > 0]
        if len(base) == 0:
            self._record(expectation="expect_avg_tone_between", success=True, dataframe=name, reason="no_positive_mentions")
            return self

        avg = base["tone_sum"] / base["mentions"]
        in_range_ratio = float(((avg >= min_tone) & (avg <= max_tone)).mean())
        ok = in_range_ratio >= 0.99
        self._record(
            expectation="expect_avg_tone_between",
            success=ok,
            dataframe=name,
            min_tone=min_tone,
            max_tone=max_tone,
            in_range_ratio=round(in_range_ratio, 4),
        )
        return self

    def validate(self) -> Dict[str, Any]:
        failed = sum(1 for r in self.results if not r["success"])
        return {
            "success": self.passed,
            "statistics": {
                "evaluated_expectations": len(self.results),
                "unsuccessful_expectations": failed,
            },
            "results": self.results,
        }


def validate_batch(
    *,
    parsed_rows: int,
    country_df: pd.DataFrame,
    theme_df: pd.DataFrame,
    entity_df: pd.DataFrame,
    min_rows: int,
    max_rows: int,
) -> Dict[str, Any]:
    v = BatchQualityValidator()
    v.expect_parsed_rows_between(parsed_rows, min_rows, max_rows)
    v.expect_not_empty(country_df, "country_df")
    v.expect_no_negative_mentions(country_df, "country_df")
    v.expect_no_negative_mentions(theme_df, "theme_df")
    v.expect_no_negative_mentions(entity_df, "entity_df")
    v.expect_avg_tone_between(country_df, "country_df")
    v.expect_avg_tone_between(theme_df, "theme_df")
    v.expect_avg_tone_between(entity_df, "entity_df")
    return v.validate()
