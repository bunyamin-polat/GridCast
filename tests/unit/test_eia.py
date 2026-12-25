import gzip
from datetime import date
from pathlib import Path

import httpx
import pandas as pd
import pytest

from gridcast.adapters.eia import download_demand, half_years, read_demand, read_operator_forecast

HEADER = (
    '"Balancing Authority","Data Date","UTC Time at End of Hour",'
    '"Demand (MW)","Demand Forecast (MW)"\n'
)


def write_csv(path: Path, *rows: str) -> Path:
    path.write_text("\ufeff" + HEADER + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_end_of_hour_becomes_start_of_hour(tmp_path: Path) -> None:
    # 01:00 in New York on 1 January is the hour from 00:00 to 01:00.
    path = write_csv(tmp_path / "a.csv", "NYIS,01/01/2024,01/01/2024 6:00:00 AM,15193,15000")

    demand = read_demand([path], "NYIS")

    assert demand["time"].tolist() == [pd.Timestamp("2024-01-01 05:00", tz="UTC")]
    assert demand["demand_mwh"].tolist() == [15193.0]


def test_reads_one_region_from_all_files(tmp_path: Path) -> None:
    first = write_csv(
        tmp_path / "a.csv",
        "NYIS,06/30/2024,07/01/2024 4:00:00 AM,100,",
        "PJM,06/30/2024,07/01/2024 4:00:00 AM,999,",
    )
    second = write_csv(tmp_path / "b.csv", 'NYIS,07/01/2024,07/01/2024 5:00:00 AM,"1,200",')

    assert read_demand([first, second], "NYIS")["demand_mwh"].tolist() == [100.0, 1200.0]


def test_unpublished_hour_is_missing_not_zero(tmp_path: Path) -> None:
    path = write_csv(tmp_path / "a.csv", "NYIS,12/24/2026,12/25/2026 2:00:00 AM,,")

    assert read_demand([path], "NYIS")["demand_mwh"].isna().all()


def test_half_years_cover_the_period() -> None:
    assert half_years(date(2024, 6, 30), date(2025, 1, 1)) == [
        "2024_Jan_Jun",
        "2024_Jul_Dec",
        "2025_Jan_Jun",
    ]


def test_download_saves_each_file(tmp_path: Path) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text=str(request.url)))

    with httpx.Client(transport=transport) as client:
        paths = download_demand(client, tmp_path, date(2024, 1, 1), date(2024, 12, 31))

    assert [path.parent.name for path in paths] == ["2024_Jan_Jun", "2024_Jul_Dec"]
    assert gzip.decompress(paths[0].read_bytes()).endswith(b"EIA930_BALANCE_2024_Jan_Jun.csv")


def test_failed_download_raises_and_saves_nothing(tmp_path: Path) -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(503))

    with httpx.Client(transport=transport) as client, pytest.raises(httpx.HTTPStatusError):
        download_demand(client, tmp_path, date(2024, 1, 1), date(2024, 1, 2))

    assert list(tmp_path.iterdir()) == []


def test_operator_forecast_is_read_from_its_own_column(tmp_path: Path) -> None:
    path = write_csv(tmp_path / "a.csv", "NYIS,01/01/2024,01/01/2024 6:00:00 AM,15193,15000")

    assert read_operator_forecast([path], "NYIS")["operator_mwh"].tolist() == [15000.0]


def test_saved_file_is_used_only_when_allowed(tmp_path: Path) -> None:
    saved = tmp_path / "2024_Jan_Jun" / "20240101T000000Z_abc.csv.gz"
    saved.parent.mkdir()
    saved.write_bytes(b"")
    period = (date(2024, 1, 1), date(2024, 1, 2))

    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503))) as client:
        assert download_demand(client, tmp_path, *period, allow_saved=True) == [saved]
        with pytest.raises(httpx.HTTPStatusError):
            download_demand(client, tmp_path, *period)
