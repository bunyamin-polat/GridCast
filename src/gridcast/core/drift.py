"""Finds inputs that are unlike anything the model has learned from."""

import pandas as pd

# These are labels or follow directly from other inputs.
NOT_CHECKED = ("hour", "day_of_week", "month", "is_", "heating_", "cooling_", "time")


def find_unseen_values(training: pd.DataFrame, current: pd.DataFrame) -> pd.DataFrame:
    """Return the inputs that are below or above everything in the training data.

    A tree model treats such an hour like the most extreme one it knows, so its forecast can be
    far off. We also tried a common drift score, PSI. It gave a warning in every week of 2025 and
    said nothing about the real error, so we do not use it.
    """
    names = [name for name in current if not name.startswith(NOT_CHECKED) and name in training]
    low, high = training[names].min(), training[names].max()
    below, above = current[names] < low, current[names] > high
    rows = []
    for name in names:
        hours = int((below[name] | above[name]).sum())
        if hours > 0:
            is_high = above[name].any()
            value = current[name].max() if is_high else current[name].min()
            limit = high[name] if is_high else low[name]
            rows.append({"feature": name, "hours": hours, "value": value, "limit_seen": limit})
    return pd.DataFrame(rows, columns=["feature", "hours", "value", "limit_seen"])
