import math
import random

import pytest

from pob2opt.chayula.combat_rank import rank


def row(c, s, d=0, sv=0, cl=None):
    return {"candidate": c, "scenario": s, "damage": d, "survival_ms": sv, "clear_ms": cl}


def by_name(res):
    return {r["candidate"]: r for r in res}


def test_single_row_scores_one_and_is_pareto():
    res = rank([row("A", "s", 5, 7, 3)])
    assert res == [{"candidate": "A", "worst": 1.0, "mean": 1.0, "pareto": True}]


def test_two_candidates_one_scenario_analytic():
    res = rank([row("B", "s", 50, 100, 20), row("A", "s", 100, 50, 10)])
    assert [r["candidate"] for r in res] == ["A", "B"]
    assert res[0]["worst"] == pytest.approx(2.5 / 3)
    assert res[1]["worst"] == pytest.approx(2 / 3)
    assert res[0]["mean"] == pytest.approx(res[0]["worst"])
    assert all(r["pareto"] for r in res)  # trade-off, neither dominates


def test_failed_clear_scores_zero_and_is_dominated():
    res = by_name(rank([row("A", "s", 10, 10, None), row("B", "s", 10, 10, 10)]))
    assert res["A"]["worst"] == pytest.approx(2 / 3)
    assert res["B"]["worst"] == pytest.approx(1.0)
    assert res["A"]["pareto"] is False and res["B"]["pareto"] is True


def test_all_clears_failed_skips_clear_metric():
    res = rank([row("B", "s", 50, 100), row("A", "s", 100, 50)])
    assert [r["candidate"] for r in res] == ["A", "B"]  # tie falls back to name
    assert all(r["worst"] == pytest.approx(0.75) for r in res)
    assert all(r["pareto"] for r in res)


def test_all_zero_damage_skips_damage_metric():
    res = by_name(rank([row("A", "s", 0, 10, 10), row("B", "s", 0, 5, 20)]))
    assert res["A"]["mean"] == pytest.approx(1.0)
    assert res["B"]["mean"] == pytest.approx(0.5)


def test_all_zero_survival_skips_survival_metric():
    res = by_name(rank([row("A", "s", 10, 0, 10), row("B", "s", 5, 0, 20)]))
    assert res["A"]["mean"] == pytest.approx(1.0)
    assert res["B"]["mean"] == pytest.approx(0.5)


def test_scenario_without_signal_is_ignored():
    rows = [row("A", "s1", 10), row("B", "s1", 5), row("A", "s2"), row("B", "s2")]
    res = by_name(rank(rows))
    assert res["A"]["worst"] == res["A"]["mean"] == pytest.approx(1.0)
    assert res["B"]["worst"] == res["B"]["mean"] == pytest.approx(0.5)


def test_everything_ignored_gives_zero():
    res = rank([row("A", "s"), row("B", "s")])
    assert [(r["worst"], r["mean"], r["pareto"]) for r in res] == [(0.0, 0.0, True)] * 2


def test_worst_mean_sort_and_pareto_across_scenarios():
    d = {"A": (10, 2), "B": (5, 1), "C": (10, 4), "D": (10, 1)}
    rows = [row(c, f"s{i + 1}", v) for c, vs in d.items() for i, v in enumerate(vs)]
    res = rank(rows)
    assert [r["candidate"] for r in res] == ["C", "A", "D", "B"]
    got = by_name(res)
    assert got["C"]["worst"] == 1.0 and got["C"]["mean"] == 1.0
    assert got["A"]["worst"] == pytest.approx(0.5) and got["A"]["mean"] == pytest.approx(0.75)
    assert got["B"]["worst"] == pytest.approx(0.25) and got["B"]["mean"] == pytest.approx(0.375)
    assert got["D"]["worst"] == pytest.approx(0.25) and got["D"]["mean"] == pytest.approx(0.625)
    assert [r["candidate"] for r in res if r["pareto"]] == ["C"]


def test_better_in_different_scenarios_both_pareto():
    rows = [row("A", "s1", 10), row("B", "s1", 5), row("A", "s2", 2), row("B", "s2", 4)]
    assert all(r["pareto"] for r in rank(rows))


def test_identical_vectors_do_not_dominate_each_other():
    res = rank([row("B", "s", 5, 5, 5), row("A", "s", 5, 5, 5)])
    assert [r["candidate"] for r in res] == ["A", "B"]
    assert all(r["pareto"] for r in res)


def test_order_independent_and_input_unchanged():
    rows = [row(c, s, d, sv, cl) for c, s, d, sv, cl in [
        ("A", "s1", 3, 4, 5), ("B", "s1", 4, 3, 6), ("A", "s2", 9, 1, None), ("B", "s2", 2, 8, 2)]]
    snap = [dict(r) for r in rows]
    expected = rank(rows)
    random.Random(1).shuffle(rows)
    assert rank(rows) == expected
    assert sorted(rows, key=lambda r: (r["candidate"], r["scenario"])) == sorted(snap, key=lambda r: (r["candidate"], r["scenario"]))


def test_accepts_tuple_and_int_values():
    assert rank(tuple([row("A", "s", 1, 1, 1)]))[0]["worst"] == 1.0


BAD = [
    [],
    None,
    [row("A", "s", True)],
    [row("A", "s", -1)],
    [row("A", "s", math.nan)],
    [row("A", "s", math.inf)],
    [row("A", "s", 1, -1)],
    [row("A", "s", 1, 1, 0)],
    [row("A", "s", 1, 1, -2)],
    [row("A", "s", 1, 1, True)],
    [row("A", "s", "1")],
    [row("", "s", 1)],
    [row("A", "", 1)],
    [row(1, "s", 1)],
    [{"candidate": "A", "scenario": "s", "damage": 1}],
    ["not a dict"],
    [row("A", "s", 1), row("A", "s", 2)],
    [row("A", "s1", 1), row("B", "s2", 1)],
    [row("A", "s1", 1), row("A", "s2", 1), row("B", "s1", 1)],
]


@pytest.mark.parametrize("rows", BAD)
def test_invalid_input_raises(rows):
    with pytest.raises(ValueError):
        rank(rows)
