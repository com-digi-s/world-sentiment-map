import pandas as pd

from backend.app.ingest.quality import validate_batch


def _df(rows):
    return pd.DataFrame(rows, columns=["hour_ts", "iso2", "mentions", "tone_sum"])


def test_validate_batch_success():
    country_df = _df([("2026-02-10 00:00:00", "US", 10, 5.0)])
    theme_df = pd.DataFrame(
        [("2026-02-10 00:00:00", "US", "ECON_GROWTH", 5, 2.5)],
        columns=["hour_ts", "iso2", "theme", "mentions", "tone_sum"],
    )
    entity_df = pd.DataFrame(
        [("2026-02-10 00:00:00", "US", "person", "John Doe", 3, 1.2)],
        columns=["hour_ts", "iso2", "entity_type", "entity", "mentions", "tone_sum"],
    )

    report = validate_batch(
        parsed_rows=1000,
        country_df=country_df,
        theme_df=theme_df,
        entity_df=entity_df,
        min_rows=100,
        max_rows=500000,
    )

    assert report["success"] is True
    assert report["statistics"]["unsuccessful_expectations"] == 0


def test_validate_batch_failure_for_out_of_range_rows():
    country_df = _df([("2026-02-10 00:00:00", "US", 10, 5.0)])
    empty_theme_df = pd.DataFrame(columns=["hour_ts", "iso2", "theme", "mentions", "tone_sum"])
    empty_entity_df = pd.DataFrame(columns=["hour_ts", "iso2", "entity_type", "entity", "mentions", "tone_sum"])

    report = validate_batch(
        parsed_rows=1,
        country_df=country_df,
        theme_df=empty_theme_df,
        entity_df=empty_entity_df,
        min_rows=100,
        max_rows=500000,
    )

    assert report["success"] is False
    assert report["statistics"]["unsuccessful_expectations"] >= 1
