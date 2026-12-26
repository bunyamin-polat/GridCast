import io
import zipfile
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pandas as pd
import pytest

from gridcast.adapters.nyiso import (
    DEMAND,
    download_months,
    read_demand,
    read_operator_forecast,
)

ZONES = {"buffalo": "WEST", "new_york_city": "N.Y.C."}
HEADER = '"Time Stamp","Time Zone","Name","PTID","Integrated Load"\n'
NEW_YORK = ZoneInfo("America/New_York")


def make_zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as file:
        for name, text in files.items():
            file.writestr(name, text)
    return buffer.getvalue()


def write_zip(folder: Path, files: dict[str, str]) -> Path:
    path = folder / "month.zip"
    path.write_bytes(make_zip(files))
    return path


def test_zones_add_up_to_the_state(tmp_path: Path) -> None:
    rows = [
        '"01/01/2024 00:00:00","EST","WEST",61752,1500.5',
        '"01/01/2024 00:00:00","EST","N.Y.C.",61761,5000',
        '"01/01/2024 01:00:00","EST","WEST",61752,1400',
    ]
    path = write_zip(tmp_path, {"20240101palIntegrated.csv": HEADER + "\n".join(rows)})

    demand = read_demand([path], ZONES)

    assert demand["time"].tolist() == [
        pd.Timestamp("2024-01-01 05:00", tz="UTC"),
        pd.Timestamp("2024-01-01 06:00", tz="UTC"),
    ]
    assert demand.loc[0, "demand_mwh"] == 6500.5
    assert demand.loc[0, "demand_mwh_buffalo"] == 1500.5
    # One zone is missing at 01:00, so the state has no value either.
    assert demand["demand_mwh"].isna().tolist() == [False, True]


def test_the_hour_that_happens_twice_is_read_twice(tmp_path: Path) -> None:
    rows = [
        f'"11/02/2025 01:00:00","{zone}","{name}",1,{value}'
        for zone, value in (("EDT", 100), ("EST", 200))
        for name in ZONES.values()
    ]
    path = write_zip(tmp_path, {"20251102palIntegrated.csv": HEADER + "\n".join(rows)})

    demand = read_demand([path], ZONES)

    assert demand["time"].dt.hour.tolist() == [5, 6]
    assert demand["demand_mwh"].tolist() == [200, 400]


def make_forecast(day: date, hours: int) -> str:
    """The first day has 1000, 1001 and so on. The next day has zeros."""
    rows = [f'"{day:%m/%d/%Y} {hour % 24:02d}:00",1,{1000 + hour}' for hour in range(hours)]
    following = pd.Timestamp(day) + pd.Timedelta(days=1)
    rows.append(f'"{following:%m/%d/%Y} 00:00",1,0')
    return '"Time Stamp","West","NYISO"\n' + "\n".join(rows)


@pytest.mark.parametrize(
    ("day", "hours"),
    [(date(2025, 6, 11), 24), (date(2025, 3, 9), 23), (date(2025, 11, 2), 25)],
    ids=["normal day", "clocks go forward", "clocks go back"],
)
def test_operator_forecast_is_the_one_from_the_day_before(
    tmp_path: Path, day: date, hours: int
) -> None:
    path = write_zip(tmp_path, {f"{day:%Y%m%d}isolf.csv": make_forecast(day, hours)})

    forecast = read_operator_forecast([path], NEW_YORK)

    assert forecast["operator_mwh"].tolist() == [1000.0 + hour for hour in range(hours)]
    assert forecast["time"].is_unique
    assert forecast["time"].iloc[0] == pd.Timestamp(day, tz=NEW_YORK)


def test_operator_forecast_with_missing_hours_is_left_out(tmp_path: Path) -> None:
    good, bad = date(2025, 6, 11), date(2025, 6, 12)
    files = {
        f"{good:%Y%m%d}isolf.csv": make_forecast(good, 24),
        f"{bad:%Y%m%d}isolf.csv": make_forecast(bad, 20),
    }

    forecast = read_operator_forecast([write_zip(tmp_path, files)], NEW_YORK)

    assert len(forecast) == 24


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gridcast.adapters.download.WAIT_SECONDS", 0)


def test_downloads_every_month_and_uses_the_saved_file_when_the_source_is_down(
    tmp_path: Path,
) -> None:
    urls: list[str] = []
    content = make_zip({"20241231palIntegrated.csv": HEADER})
    period = (DEMAND, date(2024, 12, 30), date(2025, 1, 2))

    def answer(request: httpx.Request) -> httpx.Response:
        urls.append(request.url.path)
        return httpx.Response(200, content=content)

    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        paths = download_months(client, tmp_path, *period)

    assert [path.parent.name for path in paths] == ["2024_12", "2025_01"]
    assert [url.rpartition("/")[2] for url in urls] == [
        "20241201palIntegrated_csv.zip",
        "20250101palIntegrated_csv.zip",
    ]

    # Half a file is as bad as no file.
    half = httpx.MockTransport(lambda _: httpx.Response(200, content=content[: len(content) // 2]))
    with httpx.Client(transport=half) as client:
        assert download_months(client, tmp_path, *period, allow_saved=True) == paths
        with pytest.raises(httpx.HTTPError):
            download_months(client, tmp_path, *period)


def test_the_file_of_a_month_that_has_not_started_is_not_needed(tmp_path: Path) -> None:
    """On 31 December, the forecast job asks for demand until tomorrow."""
    content = make_zip({"20261231palIntegrated.csv": HEADER})
    december = httpx.Response(200, content=content)

    def answer(request: httpx.Request) -> httpx.Response:
        return december if "20261201" in request.url.path else httpx.Response(404)

    period = (DEMAND, date(2026, 12, 9), date(2027, 1, 1))
    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        [path] = download_months(client, tmp_path, *period, allow_saved=True)
        assert path.parent.name == "2026_12"

        # Without any file there is nothing to forecast with.
        with pytest.raises(httpx.HTTPError):
            download_months(client, tmp_path, DEMAND, date(2027, 1, 1), date(2027, 1, 1), True)
