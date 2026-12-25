import pandas as pd
import pytest

from gridcast.training.report import compare_backtests


def make_backtest(everything: float, holiday: float) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "model": ["naive", "naive", "xgboost", "xgboost"],
            "slice": ["all", "holiday", "all", "holiday"],
            "mae": [1_500, 1_800, everything, holiday],
        }
    )


@pytest.mark.parametrize(
    ("after", "verdict"),
    [(603, "no real change"), (570, "5.0% better"), (660, "10.0% worse")],
)
def test_verdict(after: float, verdict: str) -> None:
    text = compare_backtests(make_backtest(600, 1_000), make_backtest(after, 1_000), "xgboost")

    assert text.startswith(f"### Model check: {verdict}\n")


def test_table_shows_every_group_and_warns_when_naive_is_better() -> None:
    text = compare_backtests(make_backtest(600, 1_000), make_backtest(600, 1_900), "xgboost")

    assert "| holiday | 1,000 | 1,900 | +90.0% | 1,800 |" in text
    assert "Worse than last week's demand in: holiday." in text
