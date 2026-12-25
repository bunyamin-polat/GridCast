from datetime import UTC, datetime
from pathlib import Path

from gridcast.adapters.storage import save_version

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
