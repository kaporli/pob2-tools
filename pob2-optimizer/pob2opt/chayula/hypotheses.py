"""Carry both #155 order hypotheses into the #162 comparison boundary."""
from dataclasses import dataclass, replace

from . import frontier
from .rules import ORDERS


@dataclass(frozen=True)
class OrderComparison:
    conditional_picks: tuple
    ranking_reversed: bool
    uncertainty: tuple
    reports: tuple


def compare_orders(alternatives, seeds, settings=frontier.Settings()):
    """Compare within each hypothesis and quarantine both from supported picks.

    Observations describe the conditional experiment. Preserve exclusions
    from all other sources even inside the conditional comparison.
    """
    if set(alternatives) != set(ORDERS):
        raise ValueError("both event orders are required")
    seeds = tuple(seeds)
    choices, diagnostics = [], []
    expected = None
    for order in ORDERS:
        candidates = tuple(alternatives[order])
        identities = {c.id: c.spend for c in candidates}
        if expected is not None and identities != expected:
            raise ValueError("order experiments require the same candidates and spend")
        expected = identities
        report = frontier.compare(candidates, seeds, settings)
        choices.append((order, report.balanced))
        quarantined = [replace(c, obs=tuple(replace(o, supported=False) for o in c.obs))
                       for c in candidates]
        diagnostics.append((order, frontier.compare(quarantined, seeds, settings)))
    picks = {pick for _, pick in choices}
    flags = ["unresolved_consumption_order"]
    if None in picks:
        flags.append("missing_conditional_pick")
    reversal = len(picks - {None}) > 1
    if reversal:
        flags.append("order_changes_pick")
    return OrderComparison(tuple(choices), reversal, tuple(flags), tuple(diagnostics))
