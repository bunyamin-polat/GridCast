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
