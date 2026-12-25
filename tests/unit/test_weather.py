from datetime import date
from pathlib import Path

import httpx
import pandas as pd
import pytest

from gridcast.adapters.weather import download_weather, read_weather

CSV = """latitude,longitude,elevation,utc_offset_seconds,timezone,timezone_abbreviation
40.7,-74.0,27.0,0,GMT,GMT

time,temperature_2m_previous_day2 (°C),dew_point_2m_previous_day2 (°C),\
wind_speed_10m_previous_day2 (km/h),cloud_cover_previous_day2 (%),\
shortwave_radiation_previous_day2 (W/m²)
2024-02-01T00:00,3.8,-1.0,10.5,100,0.0
2024-02-01T01:00,,-1.2,11.0,90,25.0
"""


def test_reads_hours_in_utc_and_keeps_missing_values(tmp_path: Path) -> None:
    path = tmp_path / "weather.csv"
    path.write_text(CSV, encoding="utf-8")

    weather = read_weather(path)

    assert weather["time"].tolist() == [
        pd.Timestamp("2024-02-01 00:00", tz="UTC"),
        pd.Timestamp("2024-02-01 01:00", tz="UTC"),
    ]
    assert weather["temperature_c"].isna().tolist() == [False, True]
    assert weather["cloud_cover_pct"].tolist() == [100.0, 90.0]


def test_radiation_belongs_to_the_hour_before_its_time_stamp(tmp_path: Path) -> None:
    path = tmp_path / "weather.csv"
    path.write_text(CSV, encoding="utf-8")

    radiation = read_weather(path)["radiation_wm2"]

    # The value stamped 01:00 is the average from 00:00 to 01:00, our hour 00:00.
    assert radiation[0] == 25
    assert pd.isna(radiation[1])


def test_a_change_of_unit_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "weather.csv"
    path.write_text(CSV.replace("(°C)", "(°F)"), encoding="utf-8")

    with pytest.raises(ValueError, match="do not match columns"):
        read_weather(path)


def test_asks_only_for_forecasts_made_48_hours_before(tmp_path: Path) -> None:
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text=CSV)

    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        download_weather(
            client, tmp_path, 40.71, -74.01, "gfs_global", date(2024, 2, 1), date(2024, 2, 2)
        )

    variables = requests[0].url.params["hourly"].split(",")
    assert len(variables) == 5
    assert all(name.endswith("_previous_day2") for name in variables)
