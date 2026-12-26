import pandas as pd
import pytest

from gridcast.training.report import compare_backtests


def make_backtest(everything: float, holiday: float, model: str = "xgboost") -> pd.DataFrame:
    return pd.DataFrame(
        {
            "model": ["naive", "naive", model, model],
            "slice": ["all", "holiday", "all", "holiday"],
            "mae": [1_500, 1_800, everything, holiday],
        }
    )


@pytest.mark.parametrize(
    ("after", "verdict"),
    [(603, "no real change"), (570, "5.0% better"), (660, "10.0% worse")],
)
def test_verdict(after: float, verdict: str) -> None:
    before, now = make_backtest(600, 1_000), make_backtest(after, 1_000)

    text = compare_backtests(before, now, "xgboost", "xgboost")

    assert text.startswith(f"### Model check: {verdict}\n")


def test_table_shows_every_group_and_warns_when_naive_is_better() -> None:
    before, now = make_backtest(600, 1_000), make_backtest(600, 1_900)

    text = compare_backtests(before, now, "xgboost", "xgboost")

    assert "| holiday | 1,000 | 1,900 | +90.0% | 1,800 |" in text
    assert "Worse than last week's demand in: holiday." in text


def test_a_change_to_another_model_compares_the_chosen_ones() -> None:
    before, now = make_backtest(7.18, 8.11), make_backtest(6.72, 7.39, "two_step")

    text = compare_backtests(before, now, "xgboost", "two_step")

    assert "of `xgboost`, now `two_step`, on the 2025 validation period" in text
    assert "| all | 7.18 | 6.72 | -6.4% | 1,500 |" in text  # small numbers keep two decimals
