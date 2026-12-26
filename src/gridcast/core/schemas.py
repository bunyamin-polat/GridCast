"""The shape every table must have."""

from collections.abc import Iterable

import pandas as pd
import pandera.pandas as pa

UTC_TIME = pd.DatetimeTZDtype(unit="us", tz="UTC")

# One row per hour. `time` is the start of the hour. Demand is empty when the source has no value.
# A region with several zones also has a column for each of them, such as demand_mwh_buffalo.
DEMAND = pa.DataFrameSchema(
    {
        "time": pa.Column(UTC_TIME, unique=True),
        "demand_mwh": pa.Column(float, pa.Check.gt(0), nullable=True),
        r"^demand_mwh_[a-z_]+$": pa.Column(
            float, pa.Check.gt(0), nullable=True, regex=True, required=False
        ),
    },
    strict=True,
)

# What is possible for each kind of weather value.
WEATHER_LIMITS = {
    "temperature_c": (-50, 50),
    "dew_point_c": (-60, 35),
    "wind_speed_kmh": (0, 250),
    "cloud_cover_pct": (0, 100),
    # Sunlight on the ground. Above the atmosphere it is about 1,400.
    "radiation_wm2": (0, 1400),
}


def weather_schema(other_points: Iterable[str]) -> pa.DataFrameSchema:
    """One row per hour. Each value was forecast one or two days before `time`.

    The main point has all columns. Another point, such as buffalo, has temperature_c_buffalo,
    dew_point_c_buffalo and radiation_wm2_buffalo.
    """
    limits = dict(WEATHER_LIMITS)
    for point in other_points:
        for kind in ("temperature_c", "dew_point_c", "radiation_wm2"):
            limits[f"{kind}_{point}"] = WEATHER_LIMITS[kind]
    columns = {
        name: pa.Column(float, pa.Check.in_range(*allowed), nullable=True)
        for name, allowed in limits.items()
    }
    return pa.DataFrameSchema({"time": pa.Column(UTC_TIME, unique=True), **columns}, strict=True)
