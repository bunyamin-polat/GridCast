"""Decides whether a model is good enough to use."""

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str


def check_against_naive(
    scores: pd.DataFrame, model: str, min_improvement: float, naive: str = "naive"
) -> list[Check]:
    """The model must clearly beat the naive forecast overall and never lose in any slice."""
    mae = scores.pivot(index="slice", columns="model", values="mae")
    improvement = 1 - mae.loc["all", model] / mae.loc["all", naive]
    limit = mae.loc["all", naive] * (1 - min_improvement)
    checks = [
        Check(
            name="better than naive",
            passed=bool(mae.loc["all", model] <= limit),
            detail=f"MAE is {improvement:.1%} lower, at least {min_improvement:.0%} needed",
        )
    ]
    for name in mae.index.drop("all"):
        checks.append(
            Check(
                name=f"not worse than naive: {name}",
                passed=bool(mae.loc[name, model] <= mae.loc[name, naive]),
                detail=f"MAE {mae.loc[name, model]:,.0f}, naive {mae.loc[name, naive]:,.0f}",
            )
        )
    return checks


def check_behaviour(name: str, before: pd.Series, after: pd.Series) -> Check:
    """Demand must not fall when the weather gets more extreme."""
    change = after.mean() / before.mean() - 1
    return Check(name=name, passed=bool(change >= 0), detail=f"average forecast {change:+.1%}")
