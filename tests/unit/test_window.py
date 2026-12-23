"""A recovery timeline with nothing to recover answers as `incoming.survival` (#351), and more recovery never kills."""
import random
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402

from pob2opt.combat import flasks, incoming, leech, sustain, window  # noqa: E402

RULES = tcs.cc.RULES
KINDS = ("leech", "flasks", "sustain")


def lasts(kind, *args, **more):
    return run(kind, *args, **more)["survives"]


def run(kind, pools, hit, seconds, life=0.0, shield=0.0):
    counted = incoming.survival(pools, hit, seconds, rules=RULES).time_to_death
    fight = window.aligned(pools, hit, RULES, seconds, counted)
    if kind == "leech":
        return leech.survives(pools, hit, RULES, fight, {"life": life, "mana": 0.0, "energy_shield": shield})
    if kind == "flasks":
        return flasks.survives(pools, hit, RULES, fight, life, 0.0, energy_shield_per_s=shield)
    plan = replace(sustain.Plan(), life=life, energy_shield=shield)
    return sustain.survives(pools, hit, RULES, fight, plan)


def cases():
    rng = random.Random(351)
    for rate in (0.5, 0.77, 1.0, 1.7, 3.3):
        for shield in (0, 137, 900):
            for mana in (0, 250):
                for types in (("physical",), ("physical", "chaos"), ("fire", "cold", "chaos")):
                    for _ in range(6):
                        pools = incoming.Defences(rng.randint(60, 1500), shield, rng.choice((0, 800)), rng.choice((0, 600)), (),
                                                  mana=mana, mana_share=100 if mana else 0)
                        size = (pools.life + shield + mana) / (rate * 10) * rng.uniform(0.7, 1.3) / len(types)
                        yield pools, incoming.Hit(tuple((t, size) for t in types), 800, hit_rate=rate)
                        if types == ("physical",):  # a blocked hit gives some of each pool back
                            blocks = incoming.MitigatedDefences(**{**vars(pools), "block": (("strike", 40),), "block_gain": (size / 4, 0, size / 4 if shield else 0)})
                            yield blocks, incoming.SourcedHit(((types[0], size),), 800, hit_rate=rate, source="strike")
    for n in range(1, 41):  # whole hits that end exactly with the fight
        yield incoming.Defences(100 * n, 0, 0, 0, ()), incoming.Hit((("physical", 100.0),), 10 ** 6, hit_rate=n / 10)


@pytest.mark.parametrize("kind", KINDS)
def test_no_recovery_and_the_limit_to_it_answer_as_the_search(kind):
    seen = set()
    for pools, hit in cases():
        want = not incoming.survival(pools, hit, 10.0, rules=RULES).dies_before
        got = [lasts(kind, pools, hit, 10.0, *x) for x in ((), (1e-9, 0.0), (0.0, 1e-9), (1e-9, 1e-9))]
        assert got == [want] * 4, (pools, hit, want, got)
        seen.add(want)
    assert seen == {True, False}


@pytest.mark.parametrize("kind", KINDS)
def test_more_recovery_never_kills_and_enough_saves(kind):
    for i, (pools, hit) in enumerate(cases()):
        if i % 3:
            continue
        got = [lasts(kind, pools, hit, 10.0, life=x) for x in (0.0, 1.0, 10.0, 60.0, 1e6)]
        assert got == sorted(got), (pools, hit, got)
        if sum(incoming.taken_per_hit(pools, hit, rules=RULES).taken.values()) < pools.life:
            assert got[-1]


@pytest.mark.parametrize("kind", KINDS)
def test_a_death_is_told_on_the_clock_of_the_search(kind):
    moved = gains = 0
    for pools, hit in cases():
        s = incoming.survival(pools, hit, 10.0, rules=RULES)
        got = run(kind, pools, hit, 10.0)
        moved += window.aligned(pools, hit, RULES, 10.0, s.time_to_death).shift != 0
        gains += any(incoming._opt(pools, "block_gain", (0,)))
        if not got["survives"]:
            step = 1 / (hit.hit_rate * (1 - incoming.taken_per_hit(pools, hit, rules=RULES).evade_chance / 100))
            assert s.time_to_death - 1e-9 <= got["died_at_s"] <= min(s.time_to_death + step + 1e-9, 10.0)
    assert moved > 20 and gains


def test_a_window_by_hand():
    # 100 Life, 30 a hit, a hit every 2 s: 3.33 hits, dead at 6.67 s. The fourth hit lands at 8 s, a third of it needed.
    pools, hit = incoming.Defences(100, 0, 0, 0, ()), incoming.Hit((("physical", 30.0),), 10 ** 6, hit_rate=0.5)
    assert window.plain_death(pools, hit, RULES) == pytest.approx(incoming.survival(pools, hit, 7.0, rules=RULES).time_to_death) == pytest.approx(20 / 3)
    assert not lasts("leech", pools, hit, 7.0) and lasts("leech", pools, hit, 6.6)
    # 1 Life a second gives 6 or 7 by then: the fourth hit finds 16 or 17 of 30, dead at 7.07 to 7.13 s
    assert lasts("leech", pools, hit, 7.0, life=1.0) and not lasts("leech", pools, hit, 7.2, life=1.0)
    # a count that differs from the whole hits moves the end of the fight on the timeline, not the seconds gained
    late = window.Window(10.0, plain=12.0, counted=9.0)
    assert late.end == 13.0 and late.shown(12.5) == 9.5 and late.dies(12.0) and late.dies(12.9) and not late.dies(13.0)
    assert window.Window(10.0, plain=12.0, counted=10.0).dies(12.0) is False


@pytest.mark.parametrize("opt", ["plain", "leech", "sustain", "flasks"])
def test_the_scorer_has_no_step_at_a_rate_of_0(opt):
    import test_flask_scorer as tfs
    import test_sustain as ts
    engine, costs = tcs.attack_engine(tfs.SUPPORTS, "v3")
    extra = {"leech": {"leech": ts.LEECH}, "sustain": {"leech": ts.LEECH, "sustain": ts.SNAP}, "flasks": {"flasks": tfs.INDEX}}.get(opt, {})
    s = tcs.cs.ClientScorer(engine, costs, None, {"damage": "t"}, tcs.cs.THRESHOLD, **extra)
    base = tcs.cs.ClientScorer(engine, costs, None, {"damage": "t"}, tcs.cs.THRESHOLD)
    b = tfs.fb("Ruby Charm", enemy_level=30) if opt == "flasks" else tcs.build(enemy_level=30)
    preset = tcs.enemy_presets.natural(tcs.monster_stats.load(*tcs.monsters()), RULES, 50)
    for rate in (0.77, 1, 1.7, 3.3):
        def alive(scorer, build, **more):
            out = []
            for n in range(1, 81, 2):
                got = scorer.score(replace(build, **more), tcs.cs.profile(preset, {"physical": 1}, F(n, 80), crit_chance=0, hit_rate=rate))
                assert got.status == "scored", got.reasons
                out.append(got.survival["survives"])
            return out
        plain = alive(base, tcs.build(enemy_level=30))
        assert True in plain and False in plain
        assert alive(base, tcs.build(enemy_level=30), extra_energy_shield_per_s=1e-9) == plain
        assert alive(base, tcs.build(enemy_level=30), extra_life_per_s=-1e-9) == plain
        none = alive(s, b)
        assert all(x >= y for x, y in zip(none, plain))
        for more in ({"extra_energy_shield_per_s": 1e-9}, {"extra_life_per_s": 1e-9}, {"extra_life_per_s": -1e-9}):
            assert alive(s, b, **more) == none, (rate, more)


def foe(damage, rate=1.0):
    return incoming.Hit((("fire", damage),), 10 ** 6, hit_rate=rate)


def leeching(rate, gap, resource="life", **kw):
    """A Plan with `rate` leeched per second beside what `kw` holds, gone for `gap` seconds after a hit on a full pool."""
    return sustain.Plan(**{**kw, resource: kw.get(resource, 0.0) + rate}, leech_gap=((resource, rate, gap),))


def test_more_leech_never_kills_when_the_window_ends_between_two_hits():
    # 300 Life, 260.8 a hit, 0.518 s without leech after a hit on a full pool. The second hit finds 39.2 + 0.482 x 512 = 286 Life, or with 607 per
    # second the full 300, again without leech after it. The hit that lands at 11 s must not find the Life of 10.669 s
    pools = incoming.Defences(300, 0, 0, 0, ())
    for rate in (512.0, 607.0):
        assert sustain.survives(pools, foe(260.8), RULES, 10.669, leeching(rate, 0.518))["survives"]
    rng, dead = random.Random(427), 0
    for _ in range(3000):
        pools, gap = incoming.Defences(rng.choice((300, 500, 1000)), 0, 0, 0, ()), rng.uniform(0.01, 0.9)
        hit, seconds, regen = foe(rng.uniform(50, 600)), rng.uniform(3, 30), rng.choice((0, 0, 30, 100))
        fight = window.aligned(pools, hit, RULES, seconds, incoming.survival(pools, hit, seconds, rules=RULES).time_to_death)
        rates = sorted(rng.uniform(0, 900) for _ in range(6))
        got = [sustain.survives(pools, hit, RULES, fight, leeching(r, gap, life=regen))["survives"] for r in rates]
        assert got == sorted(got), (pools, hit, seconds, regen, gap, rates, got)
        dead += len(set(got)) == 2
    assert dead > 300


def timelines(rng):
    """{name: f(window)} of the three timelines with recovery, a cost, leech that a full pool removes, a recharge, recoup and damage over time."""
    pools = incoming.Defences(rng.randint(200, 900), rng.choice((0, 150, 400)), 0, 0, ())
    hit = foe(rng.uniform(100, 400), rng.choice((0.4, 1.0, 1.7)))
    life, shield, burn = rng.uniform(-40, 150), rng.uniform(0, 60), rng.uniform(5, 80)
    rates = {"life": life, "mana": 0.0, "energy_shield": shield}
    plan = leeching(rng.uniform(20, 300), rng.uniform(0.05, 0.6), life=life, energy_shield=shield, recharge=rng.uniform(0, 100), delay_s=0.3,
                    recoup=(("taken", ("fire",), "life", 0.2),), recoup_s={"life": 8.0})

    def burning(life, es, mana, start, end, last):
        left = life - burn * (end - start)
        return max(left, 0.0), es, mana, last, start + life / burn if left <= 0 else None
    return {"leech": lambda w: leech.survives(pools, hit, RULES, w, rates, 50.0, 0.3), "flasks": lambda w: flasks.survives(pools, hit, RULES, w, life),
            "sustain": lambda w: sustain.survives(pools, hit, RULES, w, plan), "between": lambda w: leech.survives(pools, hit, RULES, w, None, between=burning)}


def test_the_time_of_death_does_not_depend_on_where_the_window_ends():
    rng, switched = random.Random(428), dict.fromkeys(("leech", "flasks", "sustain", "between"), 0)
    for _ in range(150):
        for name, lives in timelines(rng).items():
            long = lives(60.0)
            seconds = sorted([rng.uniform(0.2, 20) for _ in range(25)] + ([long["died_at_s"] + x for x in (-0.6, -0.3, -0.1, -0.01, 0.01)] if long["died_at_s"] else []))
            got = [lives(w)["survives"] for w in seconds if w > 0]
            assert got == sorted(got, reverse=True), (name, seconds, got)
            switched[name] += len(set(got)) == 2
    assert min(switched.values()) > 20, switched


def test_the_pools_reported_are_those_at_the_end_of_the_window():
    # 1000 Life, 100 a hit at 1, 2, 3 s, 10 Life per second: 700 + 24.5 at 2.45 s is 1000 - 200 + 14.5
    pools = incoming.Defences(1000, 0, 0, 0, ())
    for got in (leech.survives(pools, foe(100.0), RULES, 2.45, {"life": 10.0, "mana": 0.0, "energy_shield": 0.0}),
                sustain.survives(pools, foe(100.0), RULES, 2.45, sustain.Plan(life=10.0))):
        assert got["survives"] and got["life_left"] == pytest.approx(814.5)


def by_events(leeched, damage, life, shield=0.0, paid=0.0):
    """The second of death with the client's rule and nothing averaged: the build hits at 0.5, 1.5, .. s and the enemy at 1, 2, .. s; leech runs
    from an own hit on a pool that is not full until the pool is full. The pool is the Energy Shield, else Life, which pays `paid` per second."""
    top = pool = shield or life
    runs = False
    for second in range(1, 1000):
        for own_hit in (False, True):
            runs = runs or own_hit and pool < top
            grown = pool + 0.5 * ((leeched if runs else 0.0) - paid)
            if runs and grown >= top:  # full after `filled` seconds, then only the cost
                filled = (top - pool) / (leeched - paid)
                grown, runs = top - paid * (0.5 - filled), False
            pool = grown
        pool -= damage
        if shield and pool < 0:
            life, pool = life + pool, 0.0
        if (life if shield else pool) <= 0:
            return second


def test_where_a_full_pool_removes_leech_more_of_it_can_kill_by_the_rule_alone():
    # Energy Shield leech, 100 Life behind 100 Energy Shield, 100 a hit. 99 per second: 49.5 at the second hit, 99 at each later one, never full:
    # 50.5 Life lost, then 1 per hit: the 52nd hit kills. 101: 50.5 at the second hit, full at the third: 49.5 Life lost at every second hit
    assert [by_events(x, 100.0, 100.0, 100.0) for x in (99.0, 101.0)] == [52, 6]
    # Life leech beside 40 Life paid per second, 100 Life, 45 a hit. 79 finds 99.5 at the first hit and 6 less at each later one. 81 is full just
    # before the first hit, so half a second without leech follows it: 99.5, 55, 51, 47 and 43
    assert [by_events(x, 45.0, 100.0, paid=40.0) for x in (79.0, 81.0)] == [11, 5]


def test_the_timeline_keeps_that_rule_with_the_mean_time_to_the_next_own_hit():
    """Leech runs from the start, and a hit on a full pool meets none for half an interval of the build."""
    pools = incoming.Defences(100, 100, 0, 0, ())
    died = [sustain.survives(pools, foe(100.0), RULES, 1000.0, leeching(rate, 0.5, "energy_shield"))["died_at_s"] for rate in (99.0, 101.0)]
    assert died == [pytest.approx(52), pytest.approx(6)]
    # Life leech beside 40 Life paid per second, 100 Life, 45 a hit. 39: 99, 53, 7 before the hits, the third kills. 41: full at the first hit, then
    # 55 - 40 + 20.5 = 35.5: the second kills
    pools = incoming.Defences(100, 0, 0, 0, ())
    died = [sustain.survives(pools, foe(45.0), RULES, 1000.0, leeching(rate, 0.5, life=-40.0))["died_at_s"] for rate in (39.0, 41.0)]
    assert died == [pytest.approx(3), pytest.approx(2)]
