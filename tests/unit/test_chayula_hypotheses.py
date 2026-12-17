"""Conditional rankings stay diagnostic while the consumption order is unknown."""
import pytest

from pob2opt.chayula.frontier import Candidate, Obs
from pob2opt.chayula.hypotheses import compare_orders
from pob2opt.chayula.rules import ORDERS


def candidate(identity, seconds, *, supported=True):
    return Candidate(identity, 0, tuple(
        Obs(seed, supported=supported, route_survived=True, route_done=True,
            stat_ok=True, mob_ok=True, stat_dps=100, mob_dps=90,
            clear=seconds, setup=1) for seed in (11, 23)))


def test_one_missing_order_or_different_domains_cannot_be_compared():
    one = [candidate("a", 9)]
    with pytest.raises(ValueError):
        compare_orders({ORDERS[0]: one}, [11, 23])
    with pytest.raises(ValueError):
        compare_orders(dict(zip(ORDERS, (one, [candidate("b", 9)]))), [11, 23])


def test_agreement_does_not_remove_uncertainty_or_other_exclusions():
    rows = [candidate("a", 9), candidate("b", 1, supported=False)]
    r = compare_orders({order: iter(rows) for order in ORDERS}, iter([11, 23]))
    assert r.conditional_picks == tuple((o, "a") for o in ORDERS)
    assert not r.ranking_reversed
    assert r.uncertainty == ("unresolved_consumption_order",)
    for _, report in r.reports:
        assert report.balanced is None and not report.frontier
        assert set(report.excluded) == {"a", "b"}


def test_reversal_from_resolved_stores_not_preselected_scores():
    from pob2opt.chayula.chains import Target, Ev, alternatives, OWNER
    from pob2opt.chayula.contact import Stack
    # Second enemy has 30 life. A manual pop spends the transferred
    # amount and remaining life is cleared at 1 hp/s in this toy race.
    targets = [Target("a", (0, 0), 1), Target("b", (2, 0), 30)]
    stacks = [Stack(OWNER, "a", 0, 1000, 100, "attack")]
    events = [Ev(10, "damage", "a", 1), Ev(20, "pop", "b")]
    alt = alternatives(iter(targets), iter(stacks), iter(events), transfer="1/5",
                       radius=2, blast=0, blast_radius=0)
    assert alt.order_sensitive
    assert [dict(alt.results[o].health)["b"] for o in ORDERS] == [10, 30]
    experiments = {o: [candidate("transfer", dict(result.health)["b"]),
                       candidate("steady", 20)] for o, result in alt.results.items()}
    ranked = compare_orders(experiments, (11, 23))
    assert ranked.ranking_reversed
    assert dict(ranked.conditional_picks) == {ORDERS[0]: "transfer", ORDERS[1]: "steady"}
    assert all(not report.balanced for _, report in ranked.reports)


def test_late_application_never_reaches_a_dead_target():
    from pob2opt.chayula.chains import Target, Ev, run, OWNER
    from pob2opt.chayula.contact import Stack
    outcome = run([Target("a", (0, 0), 1), Target("b", (1, 0), 30)],
                  [Stack(OWNER, "a", 100, 1000, 100, "attack")],
                  [Ev(10, "damage", "a", 1)], ORDERS[0],
                  transfer="1/5", radius=1, blast=1, blast_radius=2)
    assert outcome.transferred == 0 and not outcome.stacks
    assert dict(outcome.health)["b"] == 30
    assert [e.kind for e in outcome.ledger] == ["damage", "death", "apply_dead"]
