from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pandas as pd
import pytest

from gridcast.adapters.download import IncompleteDownloadError
from gridcast.adapters.ewz import download_city_use, read_city_use

HEADER = "Timestamp,Value_NE5,Value_NE7\n"


def quarters(first: datetime, count: int) -> str:
    """Every quarter of an hour uses 1,000 + 2,000 kWh. The name is the end of the quarter."""
    ends = (first + timedelta(minutes=15 * number) for number in range(1, count + 1))
    return HEADER + "".join(f"{end:%Y-%m-%dT%H:%M:%SZ},1000,2000\n" for end in ends)


def client_with(text: str) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, text=text)))


def test_four_quarters_become_one_hour_in_mwh(tmp_path: Path) -> None:
    path = tmp_path / "use.csv"
    path.write_text(quarters(datetime(2025, 1, 1, tzinfo=UTC), 10))

    use = read_city_use(path)

    # The third hour only has two quarters, so it has no value instead of half a value.
    assert use["time"].tolist() == list(pd.date_range("2025-01-01", periods=3, freq="h", tz="UTC"))
    assert use["demand_mwh"].tolist()[:2] == [12.0, 12.0]
    assert use["demand_mwh"].isna().tolist() == [False, False, True]


@pytest.mark.parametrize(
    "text",
    [
        quarters(datetime(2020, 1, 1, tzinfo=UTC), 8),
        quarters(datetime.now(UTC) - timedelta(days=7), 8)[:-5],
        "<html>maintenance</html>\n",
    ],
    ids=["stops years ago", "stops inside a line", "not the file"],
)
def test_incomplete_file_is_not_saved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    monkeypatch.setattr("gridcast.adapters.download.WAIT_SECONDS", 0)
    good = quarters(datetime.now(UTC) - timedelta(days=7), 8)
    with client_with(text) as client, pytest.raises(IncompleteDownloadError):
        download_city_use(client, tmp_path)
    assert list(tmp_path.iterdir()) == []

    with client_with(good) as client:
        saved = download_city_use(client, tmp_path)
    with client_with(text) as client:
        assert download_city_use(client, tmp_path, allow_saved=True) == saved
    assert len(read_city_use(saved)) >= 2
