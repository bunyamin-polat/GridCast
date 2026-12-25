import pandas as pd
import pytest

from gridcast.core.gate import check_against_naive, check_behaviour


def make_scores(model_all: float, model_holiday: float) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "model": ["naive", "naive", "xgboost", "xgboost"],
            "slice": ["all", "holiday", "all", "holiday"],
            "mae": [1000, 2000, model_all, model_holiday],
        }
    )


@pytest.mark.parametrize(
    ("model_all", "model_holiday", "expected"),
    [
        (900, 2000, [True, True]),
        (901, 1000, [False, True]),  # 9.9% better is not enough
        (500, 2001, [True, False]),  # good on average, worse on holidays
    ],
)
def test_gate_against_naive(model_all: float, model_holiday: float, expected: list[bool]) -> None:
    checks = check_against_naive(make_scores(model_all, model_holiday), "xgboost", 0.10)

    assert [check.passed for check in checks] == expected


def test_forecast_that_falls_in_a_heat_wave_does_not_pass() -> None:
    before = pd.Series([20_000.0, 22_000.0])

    assert check_behaviour("hotter", before, before + 500).passed
    assert not check_behaviour("hotter", before, before - 500).passed
