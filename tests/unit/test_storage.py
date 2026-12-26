import gzip
from datetime import UTC, datetime
from pathlib import Path

from gridcast.adapters.storage import newest_versions, save_version

MORNING = datetime(2026, 12, 25, 10, tzinfo=UTC)
EVENING = datetime(2026, 12, 25, 20, tzinfo=UTC)


def test_changed_content_is_a_new_version_and_the_old_one_stays(tmp_path: Path) -> None:
    old = save_version(b"old", tmp_path, ".csv", MORNING)
    new = save_version(b"new", tmp_path, ".csv", EVENING)

    assert old.read_bytes() == b"old"
    assert new.read_bytes() == b"new"
    assert sorted(tmp_path.iterdir()) == [old, new]


def test_same_content_is_not_saved_twice(tmp_path: Path) -> None:
    first = save_version(b"same", tmp_path, ".csv", MORNING)
    second = save_version(b"same", tmp_path, ".csv", EVENING)

    assert second == first
    assert list(tmp_path.iterdir()) == [first]


def test_compressed_version_is_recognised_by_its_content(tmp_path: Path) -> None:
    first = save_version(b"same" * 1000, tmp_path, ".csv.gz", MORNING)
    second = save_version(b"same" * 1000, tmp_path, ".csv.gz", EVENING)

    assert second == first
    assert gzip.decompress(first.read_bytes()) == b"same" * 1000
    assert first.stat().st_size < 1000


def test_newest_version_of_each_folder(tmp_path: Path) -> None:
    for month in ("2026-11", "2026-12"):
        save_version(b"old", tmp_path / month, ".csv", MORNING)
        save_version(b"new", tmp_path / month, ".csv", EVENING)

    names = newest_versions(tmp_path)

    assert [Path(name).parent.name for name in names] == ["2026-11", "2026-12"]
    assert all("20261225T200000Z" in name for name in names)
    assert newest_versions(tmp_path / "nothing-here") == []
