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
