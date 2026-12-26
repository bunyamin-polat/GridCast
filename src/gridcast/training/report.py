"""Writes a short comparison of two backtests, for a comment on a pull request."""

import argparse
import sys
from pathlib import Path

import pandas as pd

# Another random seed alone moves the error by a few MWh, so tiny changes mean nothing.
NOTICEABLE = 0.01


def compare_backtests(
    before: pd.DataFrame, after: pd.DataFrame, old_model: str, new_model: str
) -> str:
    """Return a Markdown table with the error of the chosen model before and after a change."""
    old, new, naive = (
        table[table["model"] == name].set_index("slice")["mae"]
        for table, name in ((before, old_model), (after, new_model), (after, "naive"))
    )
    title = f"`{new_model}`" if old_model == new_model else f"`{old_model}`, now `{new_model}`,"
    lines = [
        f"### Model check: {_verdict(old['all'], new['all'])}",
        "",
        f"Average error (MAE, MWh) of {title} on the 2025 validation period.",
        "",
        "| Hours | Before | After | Change | Same hour last week |",
        "|---|---|---|---|---|",
    ]
    for name in new.index:
        change = new[name] / old[name] - 1 if name in old.index else None
        lines.append(
            f"| {name} | {_number(old.get(name))} | {_number(new[name])} "
            f"| {'new' if change is None else f'{change:+.1%}'} | {_number(naive[name])} |"
        )
    worse = [name for name in new.index if new[name] > naive[name]]
    if worse:
        lines += ["", f"**Worse than last week's demand in: {', '.join(worse)}.**"]
    lines += ["", "The 2026 test period is not used here."]
    return "\n".join(lines) + "\n"


def _verdict(old: float, new: float) -> str:
    change = new / old - 1
    if abs(change) < NOTICEABLE:
        return "no real change"
    return f"{abs(change):.1%} {'better' if change < 0 else 'worse'}"


def _number(value: float | None) -> str:
    if value is None:
        return "-"
    # Zurich uses about 300 MWh per hour, so whole numbers would hide every change.
    return f"{value:,.0f}" if value >= 100 else f"{value:.2f}"


def main() -> None:
    """Print the comparison of two backtest files."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("old_model", help="the model that was chosen before the change")
    parser.add_argument("new_model", help="the model that is chosen after the change")
    args = parser.parse_args()
    before, after = pd.read_csv(args.before), pd.read_csv(args.after)
    sys.stdout.write(compare_backtests(before, after, args.old_model, args.new_model))


if __name__ == "__main__":
    main()
