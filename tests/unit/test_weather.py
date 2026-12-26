from datetime import date
from pathlib import Path

import httpx
import pandas as pd
import pytest
from pandera.errors import SchemaError

from gridcast.adapters.weather import download_weather, read_weather
from gridcast.config import load_config
from gridcast.jobs.sources import load_recent_weather, load_weather

CSV = """latitude,longitude,elevation,utc_offset_seconds,timezone,timezone_abbreviation
40.7,-74.0,27.0,0,GMT,GMT

time,temperature_2m_previous_day1 (°C),dew_point_2m_previous_day1 (°C),\
wind_speed_10m_previous_day1 (km/h),cloud_cover_previous_day1 (%),\
shortwave_radiation_previous_day1 (W/m²),\
temperature_2m_previous_day2 (°C),dew_point_2m_previous_day2 (°C),\
wind_speed_10m_previous_day2 (km/h),cloud_cover_previous_day2 (%),\
shortwave_radiation_previous_day2 (W/m²)
2024-02-01T22:00,4.1,-0.9,10.1,80,0.0,3.8,-1.0,10.5,100,0.0
2024-02-01T23:00,4.0,-0.8,10.2,70,30.0,,-1.2,11.0,90,25.0
"""


def test_reads_hours_in_utc_and_keeps_missing_values(tmp_path: Path) -> None:
    path = tmp_path / "weather.csv"
    path.write_text(CSV, encoding="utf-8")

    weather = read_weather(path, days_before=2)

    assert weather["time"].tolist() == [
        pd.Timestamp("2024-02-01 22:00", tz="UTC"),
        pd.Timestamp("2024-02-01 23:00", tz="UTC"),
    ]
    assert weather["temperature_c"].isna().tolist() == [False, True]
    assert weather["cloud_cover_pct"].tolist() == [100.0, 90.0]
    assert read_weather(path, days_before=1)["cloud_cover_pct"].tolist() == [80.0, 70.0]


def test_radiation_belongs_to_the_hour_before_its_time_stamp(tmp_path: Path) -> None:
    path = tmp_path / "weather.csv"
    path.write_text(CSV, encoding="utf-8")

    radiation = read_weather(path, days_before=2)["radiation_wm2"]

    # The value stamped 23:00 is the average from 22:00 to 23:00, our hour 22:00.
    assert radiation[0] == 25
    assert pd.isna(radiation[1])


def test_a_change_of_unit_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "weather.csv"
    path.write_text(CSV.replace("(°C)", "(°F)"), encoding="utf-8")

    with pytest.raises(ValueError, match="do not match columns"):
        read_weather(path, days_before=2)


def test_asks_only_for_forecasts_made_one_and_two_days_before(tmp_path: Path) -> None:
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, text=CSV)

    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        download_weather(
            client, tmp_path, 40.71, -74.01, "gfs_global", date(2024, 2, 1), date(2024, 2, 1)
        )

    variables = requests[0].url.params["hourly"].split(",")
    assert len(variables) == 10
    assert {name[-len("_previous_day1") :] for name in variables} == {
        "_previous_day1",
        "_previous_day2",
    }


def test_one_short_problem_of_the_source_does_not_cost_the_forecast(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without weather, the whole day would get the simple forecast."""
    waited: list[float] = []
    monkeypatch.setattr("gridcast.adapters.download.time.sleep", waited.append)
    half, whole = httpx.Response(200, text=CSV[:-30]), httpx.Response(200, text=CSV)
    place = (tmp_path, 40.71, -74.01, "gfs_global", date(2024, 2, 1), date(2024, 2, 1))

    def download(*answers: httpx.Response | Exception) -> Path:
        left = iter(answers)

        def answer(_: httpx.Request) -> httpx.Response:
            result = next(left)
            if isinstance(result, Exception):
                raise result
            return result

        with httpx.Client(transport=httpx.MockTransport(answer)) as client:
            return download_weather(client, *place)

    for problem in (httpx.Response(502), httpx.ReadTimeout("slow"), half):
        assert download(problem, whole).read_text(encoding="utf-8") == CSV
    assert waited == [10, 10, 10]

    # Too many requests in one minute: wait for the next one.
    waited.clear()
    assert download(httpx.Response(429), httpx.Response(429), whole).exists()
    assert waited == [60, 60]
    with pytest.raises(httpx.HTTPStatusError, match="429"):  # not forever
        download(*[httpx.Response(429)] * 3)


def test_a_broken_new_value_only_stops_models_that_use_it(tmp_path: Path) -> None:
    """One download is enough for both choices."""
    config = load_config("zurich", Path(__file__).parents[2] / "configs")
    day = date(2026, 12, 27)
    period = config.weather.period.model_copy(update={"start": day, "end": day})
    config = config.model_copy(
        update={
            "paths": config.paths.model_copy(update={"raw": tmp_path}),
            "weather": config.weather.model_copy(update={"period": period, "complete_from": day}),
        }
    )
    head = CSV[: CSV.index("2024-02-01T22:00")]
    hours = pd.date_range("2026-12-25 23:00", "2026-12-28 00:00", freq="h")
    newest = 5.0
    requests: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        rows = [f"{hour:%Y-%m-%dT%H:%M},{newest},0,5,50,0,4.0,0,5,50,0" for hour in hours]
        return httpx.Response(200, text=head + "\n".join(rows) + "\n")

    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        tables = load_weather(client, config)
        assert len(requests) == 1
        assert set(tables["two_days_before"]["temperature_c"]) == {4.0}
        assert tables["newest"]["temperature_c"].tolist() == [5.0] * 7 + [4.0] * 17

        newest = 99.0
        older = load_recent_weather(client, config, day, day)
        assert set(older["temperature_c"]) == {4.0}
        with pytest.raises(SchemaError, match="temperature_c"):
            load_recent_weather(client, config.with_weather("newest"), day, day)
