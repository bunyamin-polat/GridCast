"""How the charts of both notebooks look: large, dark and sharp."""

from collections.abc import Sequence

import matplotlib.pyplot as plt
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib_inline.backend_inline import set_matplotlib_formats

# Dark enough to read on white, and different enough for people who cannot see all colours.
BLUE, ORANGE, GREEN, BROWN = "#1757ac", "#e0541a", "#008f73", "#b27800"
LIGHT_BLUE = "#6aabf1"  # behind a darker line of the same data
TEXT, MUTED, GRID = "#111111", "#444444", "#d4d4d4"
NOT_KNOWN = "#9a9a9a"

NAMES = {"new_york": "New York State", "zurich": "City of Zurich"}


def use_style() -> None:
    """Call this once at the start of a notebook."""
    set_matplotlib_formats("png2x")  # twice the pixels, 220 for every inch
    plt.rcParams.update(
        {
            "figure.dpi": 110,
            "figure.constrained_layout.use": True,
            "font.size": 12,
            "text.color": TEXT,
            "axes.titlelocation": "left",
            "axes.titlesize": 13,
            "axes.titleweight": "bold",
            "axes.titlepad": 10,
            "axes.labelcolor": TEXT,
            "axes.edgecolor": MUTED,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.spines.left": False,
            "axes.grid": True,
            "axes.grid.axis": "y",
            "axes.axisbelow": True,
            "grid.color": GRID,
            "grid.linewidth": 1,
            "xtick.color": TEXT,
            "ytick.color": TEXT,
            "ytick.left": False,
            "lines.linewidth": 2.6,
            "lines.solid_capstyle": "round",
            "lines.solid_joinstyle": "round",
            "legend.frameon": False,
        }
    )


def region_panels(
    title: str, height: float = 4.4, rows: int = 1, share_y: bool = True, share_x: bool = False
) -> tuple[Figure, Sequence[Axes]]:
    """One chart for each region, next to each other, or below each other with `rows=2`."""
    fig, axes = plt.subplots(
        rows, 2 // rows, figsize=(12, height), sharey=share_y, sharex=share_x, squeeze=False
    )
    fig.suptitle(title, x=0.006, ha="left", fontsize=16, fontweight="bold")
    for ax, name in zip(axes.flat, NAMES.values(), strict=True):
        ax.set_title(name)
        ax.tick_params(labelleft=True)
    return fig, list(axes.flat)


def shared_legend(fig: Figure, ax: Axes) -> None:
    """One legend for both panels, because they have the same colours."""
    handles, labels = ax.get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside lower center", ncols=len(labels))
