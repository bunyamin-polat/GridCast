"""Puts the results of one or more models into one table."""

from dataclasses import asdict
from zoneinfo import ZoneInfo

import pandas as pd

from gridcast.core.metrics import find_slices, score
from gridcast.training.backtest import TARGET


def score_forecasts(
    dataset: pd.DataFrame,
    forecasts: dict[str, pd.Series],
    timezone: ZoneInfo,
    peak_hours: tuple[int, ...],
    extreme_share: float,
) -> pd.DataFrame:
    """Return one row per model and slice. All forecasts must cover the same hours."""
    hours = next(iter(forecasts.values())).index
    data = dataset.loc[hours]
    day = data["time"].dt.tz_convert(timezone).dt.date
    slices = find_slices(data, day, peak_hours, extreme_share)

    rows = []
    for model, forecast in forecasts.items():
        if not forecast.index.equals(hours):
            raise ValueError(f"{model} does not forecast the same hours as the other models")
        for name, mask in slices.items():
            if data.loc[mask, TARGET].notna().sum() == 0:
                continue  # a short period may have no holiday, for example
            result = score(data.loc[mask, TARGET], forecast[mask], day[mask])
            rows.append({"model": model, "slice": name, **asdict(result)})
    return pd.DataFrame(rows)
