import pandas as pd

from gridcast.core.drift import find_unseen_values

TRAINING = pd.DataFrame(
    {"hour": [0, 1], "temperature_c": [-5.0, 36.0], "demand_lag_48h": [12_000.0, 31_000.0]}
)


def test_values_outside_the_training_data_are_found() -> None:
    current = pd.DataFrame(
        {
            "hour": [22, 23],  # a label, so it is not checked
            "temperature_c": [37.0, 39.5],
            "demand_lag_48h": [11_000.0, None],
        }
    )

    unseen = find_unseen_values(TRAINING, current).set_index("feature")

    assert unseen.loc["temperature_c"].tolist() == [2, 39.5, 36.0]
    assert unseen.loc["demand_lag_48h"].tolist() == [1, 11_000.0, 12_000.0]
    assert "hour" not in unseen.index


def test_normal_and_new_inputs_are_not_reported() -> None:
    assert find_unseen_values(TRAINING, TRAINING.assign(brand_new=1e9)).empty
