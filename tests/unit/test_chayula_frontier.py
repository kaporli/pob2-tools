"""Tests for the Chayula comparison frontier (protocol v1). Exact Fractions, no solver."""
import random
from fractions import Fraction

import pytest

from pob2opt.chayula import frontier as F

SEEDS = (1, 2, 3)


def mk(cid, spend, stat, clears=None, setup=1, mob=None, seeds=SEEDS, per=None):
    """Complete candidate with explicit values; per maps seed -> Obs overrides."""
    clears = clears if clears is not None else (10,) * len(seeds)
    per = per or {}
    obs = []
    for s, c in zip(seeds, clears):
        kw = dict(seed=s, route_survived=True, route_done=True, stat_ok=True,
                  mob_ok=True, stat_dps=stat, mob_dps=stat if mob is None else mob,
                  clear=c, setup=setup)
        kw.update(per.get(s, {}))
        obs.append(F.Obs(**kw))
    return F.Candidate(cid, spend, tuple(obs))


def ag(cands, seeds=SEEDS, st=None):
    st = st or F.Settings()
    return [F.aggregate(c, seeds, st) for c in cands]


# Independent pairwise oracle on raw values (no use of F.AXES or F.dominates).
# Specs: (id, spend, stat, clear, p90 extra, setup). Clears (c, c, c+d) give
# median c and nearest-rank p90 c+d. Vector is higher-is-better.
def build(specs):
    return [mk(i, sp, st, (c, c, c + d), su) for i, sp, st, c, d, su in specs]


def oracle(specs):
    vec = {i: (1, 1, st, -c, -(c + d), -su, -sp) for i, sp, st, c, d, su in specs}

    def beats(a, b):
        return a != b and all(x >= y for x, y in zip(a, b))

    return tuple(sorted(i for i in vec
                        if not any(beats(vec[j], vec[i]) for j in vec if j != i)))


NAMED = [
    ("A", 3, 100, 10, 2, 1),
    ("B", 4, 90, 11, 2, 1),    # dominated by A
    ("C", 3, 100, 10, 2, 1),   # exact tie with A, both stay
    ("D", 5, 200, 20, 5, 2),   # glass cannon: top DPS, slow, dear
    ("E", 1, 50, 5, 1, 1),     # cheap and fast, low DPS
    ("G", 3, 110, 12, 2, 1),   # more DPS than A, slower
    ("H", 3, 100, 10, 2, 2),   # dominated by A on setup only
]
NAMED_FRONT = ("A", "C", "D", "E", "G")


def test_named_frontier_matches_oracle_under_shuffle():
    assert oracle(NAMED) == NAMED_FRONT
    rng = random.Random(162)
    cs = build(NAMED)
    for _ in range(20):
        rng.shuffle(cs)
        assert F.compare(cs, SEEDS).frontier == NAMED_FRONT


def test_random_frontier_matches_oracle():
    rng = random.Random(1620)
    for _ in range(300):
        specs = [(f"k{i}", rng.randint(0, 5), rng.choice((50, 100, 150, 200)),
                  rng.randint(1, 4), rng.randint(0, 2), rng.randint(1, 2))
                 for i in range(rng.randint(2, 9))]
        cs = build(specs)
        rng.shuffle(cs)
        assert F.compare(cs, SEEDS).frontier == oracle(specs)


def test_equal_totals_and_ties_do_not_dominate():
    p, q = ag([mk("p", 2, 100, (10,) * 3), mk("q", 4, 100, (8,) * 3)])
    assert p.spend + p.clear_med == q.spend + q.clear_med
    assert not F.dominates(p, q) and not F.dominates(q, p)
    assert F.frontier([p, q]) == ("p", "q")
    t1, t2 = ag([mk("t1", 2, 100), mk("t2", 2, 100)])
    assert not F.dominates(t1, t2) and not F.dominates(t1, t1)
    assert F.frontier([t1, t2]) == ("t1", "t2")


def test_four_percent_loss_with_faster_clear_survives_and_tolerance_switches_pick():
    cs = [mk("slow", 3, 100, (10,) * 3), mk("fast", 3, 96, (8,) * 3)]
    rep = F.compare(cs, SEEDS)
    assert rep.frontier == ("fast", "slow")
    assert rep.balanced == "fast"
    # same aggregates, only the tolerance changes: no re-simulation
    assert F.balanced(rep.aggs, 0) == "slow"
    assert F.balanced(rep.aggs, Fraction(1, 10)) == "fast"
    assert F.balanced(rep.aggs, "0.04") == "fast"    # inclusive boundary
    assert F.balanced(rep.aggs, "0.039") == "slow"
    zero = F.compare(cs, SEEDS, F.Settings(tolerance=0))
    assert zero.balanced == "slow"
    assert zero.frontier == rep.frontier
    # losses are disclosed in absolute and relative terms
    assert rep.deltas["slow"]["stat_dps"] == (Fraction(4), Fraction(4, 96))
    assert rep.deltas["slow"]["clear_med"] == (Fraction(2), Fraction(2, 8))
    assert zero.deltas["fast"]["stat_dps"] == (Fraction(-4), Fraction(-1, 25))


def test_glass_cannon_kept_leads_and_loss_disclosed():
    safe = mk("safe", 2, 100, (10,) * 3)
    glass = mk("glass", 2, 300, (10,) * 3, per={2: {"stat_ok": False}})
    rep = F.compare([safe, glass], SEEDS)
    assert rep.frontier == ("glass", "safe")
    assert rep.balanced == "safe"
    assert rep.leaders["stat_dps"] == ("glass",)
    d = rep.deltas["glass"]
    assert d["survival"] == (Fraction(-1, 3), Fraction(-1, 3))
    assert d["stat_dps"] == (Fraction(200), Fraction(2))
    assert "stationary_boss_failed:2" in rep.diagnostics["glass"]
    assert "safe" not in rep.diagnostics


def test_no_life_floor_axis():
    assert "life" not in {k for k, _ in F.AXES}
    assert {k for k, _ in F.AXES} == {"route_success", "survival", "stat_dps",
                                      "clear_med", "clear_p90", "setup", "spend"}


def test_failed_and_unsupported_stay_diagnostic():
    big = mk("big", 1, 1000, per={s: {"supported": False} for s in SEEDS})
    dead = mk("dead", 1, 900, per={s: {"ok": False} for s in SEEDS})
    flaky = mk("flaky", 1, 500, per={2: {"ok": False}})
    good = mk("good", 2, 100)
    rep = F.compare([big, dead, flaky, good], SEEDS)
    assert rep.balanced == "good"
    assert "unsupported:1" in rep.excluded["big"]
    assert "dead" in rep.excluded
    assert "failed_run:2" in rep.diagnostics["flaky"]
    for cid in ("big", "dead"):
        assert cid not in rep.frontier
        assert cid not in rep.leaders["stat_dps"] and cid not in rep.mobile
    assert not ag([flaky])[0].eligible


def test_conditional_picks_when_orders_reverse_ranking():
    x = mk("x", 2, 100, (5, 5, 9))
    y = mk("y", 2, 100, (6, 6, 7))
    rep = F.compare([x, y], SEEDS)
    assert rep.balanced == "x"
    assert set(rep.conditional.values()) == {"x", "y"}


def test_no_conditional_when_all_orders_agree():
    rep = F.compare([mk("x", 1, 100, (5,) * 3), mk("z", 2, 100, (6,) * 3)], SEEDS)
    assert rep.balanced == "x"
    assert rep.conditional == {}


@pytest.mark.parametrize("field,reasons", [
    ("spend", ["missing_metric:spend"]),
    ("stat", ["missing_metric:stat_dps"]),
    ("clear", ["missing_metric:clear_med", "missing_metric:clear_p90"]),
])
def test_missing_metric_cannot_win_as_zero(field, reasons):
    m = mk("m", None if field == "spend" else 1,
           None if field == "stat" else 200,
           (None,) * 3 if field == "clear" else (1,) * 3)
    r = mk("r", 2, 100, (10,) * 3)
    am = ag([m])[0]
    assert not am.eligible
    for why in reasons:
        assert why in am.reasons
    rep = F.compare([m, r], SEEDS)
    assert rep.balanced == "r"
    assert "m" in rep.diagnostics
    assert F.balanced(ag([m])) is None


def test_missing_spend_is_worse_than_zero_spend():
    z, n = ag([mk("z", 0, 100), mk("n", None, 100)])
    assert F.dominates(z, n) and not F.dominates(n, z)


BAD = [
    {1: {"route_survived": False}},
    {1: {"route_done": False}},
    {1: {"stat_ok": False}},
    {1: {"mob_ok": False}},
    {1: {"ok": False}},
    {1: {"legal": False}},
]


@pytest.mark.parametrize("per", BAD)
def test_balanced_requires_every_seed_and_both_boss_windows(per):
    bad = mk("bad", 1, 500, (1,) * 3, per=per)
    good = mk("good", 3, 100)
    rep = F.compare([bad, good], SEEDS)
    assert not ag([bad])[0].eligible
    assert rep.balanced == "good"
    assert rep.diagnostics.get("bad") or rep.excluded.get("bad")


def test_missing_required_seed_is_not_eligible():
    part = mk("part", 1, 500, (1, 1), seeds=(1, 2))
    a = ag([part])[0]
    assert "missing_seed:3" in a.reasons and not a.eligible
    assert F.compare([part, mk("good", 3, 100)], SEEDS).balanced == "good"


def test_two_of_ten_fast_finisher_loses_to_ten_of_ten():
    seeds = tuple(range(10))
    fast = mk("fast", 2, 300, (1,) * 10, seeds=seeds,
              per={s: {"route_done": False} for s in range(2, 10)})
    slow = mk("slow", 2, 100, seeds=seeds)
    rep = F.compare([fast, slow], seeds)
    assert ag([fast], seeds)[0].route_success == Fraction(1, 5)
    assert rep.balanced == "slow"


def test_no_eligible_means_no_balanced_pick():
    cs = [mk("a", 1, 100, per={1: {"mob_ok": False}}),
          mk("b", 2, 200, per={2: {"stat_ok": False}})]
    rep = F.compare(cs, SEEDS)
    assert rep.balanced is None
    assert rep.frontier
    assert rep.conditional == {}
    assert set(rep.diagnostics) == {"a", "b"}


def test_mobile_reported_separately_and_never_blended():
    a = mk("a", 2, 100, mob=1)
    b = mk("b", 2, 100, mob=1000)
    rep = F.compare([a, b], SEEDS)
    assert rep.mobile == {"a": Fraction(1), "b": Fraction(1000)}
    assert rep.balanced == "a"                 # id tie-break, mobile ignored
    assert rep.frontier == ("a", "b")
    aa, ab = rep.aggs
    assert aa.stat_dps == ab.stat_dps == Fraction(100)
    swapped = F.compare([mk("a", 2, 100, mob=1000), mk("b", 2, 100, mob=1)], SEEDS)
    assert (swapped.frontier, swapped.balanced) == (rep.frontier, rep.balanced)


def test_default_tie_break_chain_and_shuffle_stability():
    rng = random.Random(7)
    cs = [mk("b", 2, 100, (5,) * 3), mk("a", 2, 100, (5,) * 3),
          mk("c", 2, 100, (5, 5, 6)), mk("d", 1, 100, (5,) * 3)]
    for _ in range(10):
        rng.shuffle(cs)
        rep = F.compare(cs, SEEDS)
        assert rep.balanced == "d"          # same clear, lower spend
    rest = [c for c in cs if c.id != "d"]
    rng.shuffle(rest)
    assert F.compare(rest, SEEDS).balanced == "a"   # id last


def test_leaders_keep_absolute_damage():
    rep = F.compare([mk("slow", 3, 100, (10,) * 3), mk("fast", 3, 96, (8,) * 3)], SEEDS)
    assert rep.leaders == {"stat_dps": ("slow",), "clear": ("fast",)}


def test_settings_validation_and_exact_parse():
    with pytest.raises(ValueError):
        F.Settings(tolerance=2)
    with pytest.raises(ValueError):
        F.Settings(p90=0)
    s = F.Settings.from_json('{"tolerance": 0.04, "digits": 1}')
    assert s.tolerance == Fraction(1, 25) and s.digits == 1


def test_input_errors():
    with pytest.raises(ValueError):
        F.aggregate(mk("a", 1, 1), ())
    dup = F.Candidate("a", 1, (F.Obs(seed=1), F.Obs(seed=1)))
    with pytest.raises(ValueError):
        F.aggregate(dup, SEEDS)
    with pytest.raises(ValueError):
        F.compare([mk("a", 1, 1), mk("a", 2, 2)], SEEDS)


def test_show_half_even_and_missing():
    assert F.show(None) == "n/a"
    assert F.show(Fraction(1, 8)) == "0.12"
    assert F.show(Fraction(3, 8)) == "0.38"
    assert F.show(Fraction(5, 2), 0) == "2"
    assert F.show(Fraction(7, 2), 0) == "4"

def test_protocol_caps_and_mechanic_orders(repo_root):
    text = (repo_root / "benchmarks/chayula/protocol.json").read_text()
    a, b = [F.Settings.from_protocol(text, key) for key in "AB"]
    assert a.cap == 0 and b.cap == 5 and a.tolerance == b.tolerance == Fraction(1, 10)
    x, y = mk("x", 1, 150), mk("y", 0, 100)
    report = F.compare([x, y], iter(SEEDS), a)
    assert report.balanced == "y" and report.leaders["stat_dps"] == ("y",)
    assert "over_budget" in report.excluded["x"]
    cases = {"apply_first": [x, y], "consume_first": [mk("x", 1, 50), y]}
    assert F.order_sensitivity(cases, SEEDS, b) == {"apply_first": "x", "consume_first": "y"}


@pytest.mark.parametrize("field", ["setup", "mob_dps"])
def test_missing_measures_cannot_lead(field):
    gap = mk("gap", 0, 1000, per={1: {field: None}})
    report = F.compare([gap], SEEDS)
    assert report.balanced is None
    if field == "setup":
        assert not report.frontier
    else:
        assert report.leaders["stat_dps"] == ("gap",)
    assert "gap" in report.diagnostics


def test_bad_flags_and_seeds():
    with pytest.raises(ValueError):
        F.Obs(1, supported="false")
    with pytest.raises(ValueError):
        F.compare([mk("x", 1, 10)], [1, 2, 2])
    with pytest.raises(ValueError):
        F.compare([mk("x", 1, 10)], [1, 2])

def test_incomplete_measurements_are_diagnostic_only():
    flaky = mk("partial", 0, 999, per={2: {"ok": False}})
    result = F.compare([flaky], SEEDS)
    assert not result.frontier and not result.leaders["stat_dps"]
    assert result.diagnostics["partial"]


def test_halfway_median_nearest_rank_p90_and_boundary():
    seeds = tuple(range(10))
    a = mk("a", 0, 100, tuple(range(1, 11)), seeds=seeds)
    b = mk("b", 0, 90, (1,) * 10, seeds=seeds)
    report = F.compare([a, b], seeds)
    assert report.aggs[0].clear_med == Fraction(11, 2)
    assert report.aggs[0].clear_p90 == 9
    assert report.tolerance_picks == {0: "a", Fraction(1, 10): "b"}
