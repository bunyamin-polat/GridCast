"""The shape every table must have."""

import pandas as pd
import pandera.pandas as pa

UTC_TIME = pd.DatetimeTZDtype(unit="us", tz="UTC")

# One row per hour. `time` is the start of the hour. Demand is empty when the source has no value.
DEMAND = pa.DataFrameSchema(
    {
        "time": pa.Column(UTC_TIME, unique=True),
        "demand_mwh": pa.Column(float, pa.Check.gt(0), nullable=True),
    },
    strict=True,
)

# One row per hour. Each value was forecast 48 hours before `time`.
WEATHER = pa.DataFrameSchema(
    {
        "time": pa.Column(UTC_TIME, unique=True),
        "temperature_c": pa.Column(float, pa.Check.in_range(-40, 50), nullable=True),
        "dew_point_c": pa.Column(float, pa.Check.in_range(-50, 35), nullable=True),
        "wind_speed_kmh": pa.Column(float, pa.Check.in_range(0, 250), nullable=True),
        "cloud_cover_pct": pa.Column(float, pa.Check.in_range(0, 100), nullable=True),
    },
    strict=True,
)
