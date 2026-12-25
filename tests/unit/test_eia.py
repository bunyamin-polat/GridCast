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


# Real files are sorted by region, so other regions follow New York.
COMPLETE = HEADER + "NYIS,a,b,1,1\nPJM,a,b,1,1\n"
JANUARY = ("NYIS", date(2024, 1, 1), date(2024, 1, 2))


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gridcast.adapters.download.WAIT_SECONDS", 0)


def client_with(*answers: httpx.Response) -> httpx.Client:
    """Give one answer after the other."""
    remaining = iter(answers)
    return httpx.Client(transport=httpx.MockTransport(lambda _: next(remaining)))


def test_download_saves_each_file(tmp_path: Path) -> None:
    urls: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        urls.append(str(request.url))
        return httpx.Response(200, text=COMPLETE)

    with httpx.Client(transport=httpx.MockTransport(answer)) as client:
        paths = download_demand(client, tmp_path, "NYIS", date(2024, 1, 1), date(2024, 12, 31))

    assert [path.parent.name for path in paths] == ["2024_Jan_Jun", "2024_Jul_Dec"]
    assert [url[-16:] for url in urls] == ["2024_Jan_Jun.csv", "2024_Jul_Dec.csv"]
    assert gzip.decompress(paths[0].read_bytes()).decode() == COMPLETE


@pytest.mark.parametrize(
    "bad",
    [
        httpx.Response(503),
        httpx.Response(200, text=HEADER + "AECI,a,b,1,1\n"),
        httpx.Response(200, text=HEADER + "NYIS,a,b,1,1\n"),
        httpx.Response(200, text=HEADER + "NYIS,a,b,1,1\nPJM,a"),
    ],
    ids=["server error", "ends before the region", "ends inside the region", "ends inside a line"],
)
def test_bad_download_is_tried_again_and_never_saved(tmp_path: Path, bad: httpx.Response) -> None:
    with client_with(bad, httpx.Response(200, text=COMPLETE)) as client:
        [path] = download_demand(client, tmp_path, *JANUARY)
    assert gzip.decompress(path.read_bytes()).decode() == COMPLETE

    with client_with(bad, bad, bad) as client, pytest.raises(httpx.HTTPError):
        download_demand(client, tmp_path, *JANUARY)
    with client_with(bad, bad, bad) as client:
        assert download_demand(client, tmp_path, *JANUARY, allow_saved=True) == [path]


def test_operator_forecast_is_read_from_its_own_column(tmp_path: Path) -> None:
    path = write_csv(tmp_path / "a.csv", "NYIS,01/01/2024,01/01/2024 6:00:00 AM,15193,15000")

    assert read_operator_forecast([path], "NYIS")["operator_mwh"].tolist() == [15000.0]
