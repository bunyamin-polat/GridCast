import pandas as pd

from gridcast.core.quality import fingerprint


def test_fingerprint_changes_with_the_data() -> None:
    table = pd.DataFrame({"time": [1, 2], "demand_mwh": [10.0, None]})

    assert fingerprint(table) == fingerprint(table.copy())
    assert fingerprint(table) != fingerprint(table.assign(demand_mwh=[10.0, 11.0]))
