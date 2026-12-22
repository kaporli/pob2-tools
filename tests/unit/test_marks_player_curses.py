"""Marks, curses on hit and on a cursed target, and curses on the player (#368, opt-in). Synthetic client tables; expected values
stated in each test."""
import copy
import itertools
import math
import random
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_curse_warcry as tcw  # noqa: E402
from test_client_score import bare, build  # noqa: E402
from test_elemental_ailments import SNAP as ELEMENTAL  # noqa: E402

from pob2opt.combat import buffs as B  # noqa: E402
from pob2opt.combat import curses as C  # noqa: E402
from pob2opt.combat import geometry as G  # noqa: E402
from pob2opt.combat import marks as M  # noqa: E402
from pob2opt.combat import self_curses as S  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

FIRE60 = cs.EnemyProfile("r", Enemy(0, (("fire", 60),)), bare().hit, 10.0)


def snapshot():
    snap = tcw.curse_snapshot()

    def skill(kind, stats, cast, cooldown, stored=1):
        return {"name": kind, "types": [kind], "cast_ms": cast, "csd": "x", "empowers": None, "levels": {"20": {"stats": stats, "cooldown_ms": cooldown, "stored_uses": stored}}}
    snap["skills"].update({
        "SnipersMarkPlayer": skill("Mark", {M.DURATION_BASE: 8000, M.CRIT_BONUS: 77}, 500, 6000),
        "FreezingMarkPlayer": skill("Mark", {M.DURATION_BASE: 8000, M.BUFF_DURATION_BASE: 10000, "freezing_mark_damage_buff_damage_%_to_gain_as_cold": 30,
                                             M.FREEZE_MORE: 35}, 500, 500),
        "AssassinsMarkPlayer": skill("Mark", {M.DURATION_BASE: 4000, M.WEAKNESS: 10, M.WEAKNESS_INC: 44, M.WEAKNESS_FLAG: 1, M.IMMOBILISE_INC: 35}, 500, 1000),
        "BloodhoundsMarkPlayer": skill("Mark", {M.DURATION_BASE: 8000}, 500, 500),
        "MapModElementalWeakness": skill("AppliesCurse", {M.DURATION_BASE: 20000, "base_skill_buff_all_elements_resistance_%_to_apply": -30}, 1000, 0),
        "MapModEnfeeble": skill("AppliesCurse", {M.DURATION_BASE: 20000, "base_skill_buff_damage_+%_final_to_apply": -30}, 1000, 0),
        "MapModTemporalChains": skill("AppliesCurse", {M.DURATION_BASE: 20000, "base_skill_debuff_action_speed_+%_final_to_inflict": -30}, 1000, 0)})
    return snap


def make():
    s = tcw.curse_scorer()
    s.curse_warcry = snapshot()
    return s


def crit_build(**kw):
    return build(extra_rows=(cw_row("CritChance", "BASE", 20),), **kw)


def cw_row(name, kind, value):
    from pob2opt.evaluation.curse_warcry_score import row
    return row("test", "x", name, kind, value)


# ---------------------------------------------------------------- mark rules

def test_mark_use_speed_and_duration_follow_the_client():
    assert M.use_s(500, [])[0] == F(1, 2)
    assert M.use_s(500, [("p", "mark_use_speed_+%", 25)])[0] == F(100, 250)
    assert M.use_s(500, [("p", "skill_speed_+%", 100)])[0] == F(1, 2)        # a mark reads no general skill speed
    assert M.use_s(700, [])[0] == F(100, 143)                               # 142.857 casts per hundred seconds, rounded
    assert M.duration_ms(8000, [("p", M.OWN_DURATION, 20), ("q", "skill_effect_duration_+%", 5)], (M.OWN_DURATION,))[0] == 10000
    assert M.duration_ms(8000, [("p", M.OWN_DURATION, 20)])[0] == 8000       # only for a mark
    assert M.duration_ms(8000, [("p", M.OWN_DURATION, -200)], (M.OWN_DURATION,))[0] == 80
    assert [M.scaled(77, e) for e in (0, 10, 50)] == [77, 85, 116]           # 84.7, 115.5
    assert M.scaled(-25, 50) == -38 and M.scaled(30, -200) == 0


def test_a_chance_activates_the_mark_after_the_expected_hits():
    assert M.by_chance(F(1), F(2), F(8)) == (1, F(1, 2))                     # the first hit, half a second
    acts, time = M.by_chance(F(1, 2), F(1), F(3))
    assert float(acts) == pytest.approx(1 - 0.5 ** 3) and float(time) == pytest.approx(1 + 0.5 + 0.25)
    twice, longer = M.by_chance(F(1, 2), F(1), F(3), 2)
    assert float(twice) == pytest.approx(0.875 + 0.5) and longer > time      # P(at least 1) + P(at least 2 of 3 hits)
    assert M.by_hits(3, F(2), F(8)) == (1, F(3, 2), F(3, 2)) and M.by_hits(3, F(2), F(8), 2) == (2, F(3), F(3, 2))
    assert M.by_hits(30, F(2), F(8)) == (0, F(8), None)
    assert M.hits_to_activate(F(30), 60) == 3 and M.hits_to_activate(F(45), 60) == 3 and M.hits_to_activate(F(100), 60) == 1
    assert M.overlap(F(3), F(4), F(10), F(0), F(5)) == 2 and M.overlap(F(8), F(4), F(10), F(0), F(5)) == 2 and M.overlap(F(1), F(20), F(10), F(2), F(5)) == 3


def test_the_mark_cycle_is_the_mean_of_the_longer_of_cooldown_and_activation():
    q, rate, duration = F(1, 4), F(2), F(8)
    for most in (1, 2):
        for wait in (F(0), F(7, 4), F(3), F(8), F(11)):
            want = 0.0
            for hits in itertools.product((0, 1), repeat=6):  # six hits decide; a mark still up then is followed on by the formula of the rest
                at = [i for i, x in enumerate(hits, 1) if x]
                p = math.prod(0.25 if x else 0.75 for x in hits)
                want += p * max(float(wait), at[most - 1] / 2 if len(at) >= most else 3.0)
            assert float(M.by_chance_or_wait(q, rate, F(3), wait, most)) == pytest.approx(want)
        assert float(M.by_chance_or_wait(q, rate, duration, 0, most)) == pytest.approx(float(M.by_chance(q, rate, duration, most)[1]))
    rng, total_s = random.Random(3), 0.0
    for _ in range(20000):
        n = next((i for i in range(1, 17) if rng.random() < 0.25), None)
        total_s += max(5.5, n / 2 if n else 8.0)
    assert float(M.by_chance_or_wait(q, rate, duration, F(11, 2))) == pytest.approx(total_s / 20000, rel=0.01)


# ---------------------------------------------------------------- score_mark

def test_snipers_mark_adds_the_bonus_of_one_crit_per_cycle():
    s = make()
    got = s.score_mark(crit_build(), bare(), M.Scenario(("SnipersMarkPlayer", 20), forced=True))
    assert got.status == "scored", got.reasons
    m = got.mark
    assert got.rule.endswith("+mark") and m["use_s"] == F(1, 2) and m["duration_s"] == 8 and m["cooldown_s"] == F(6006, 1000)
    plain = got.community.dps
    assert m["cycle_s"] > max(m["cooldown_s"], m["use_s"] + m["marked_s"]) and m["extra_damage_per_activation"] > 0  # the mean of the longer, not the longer mean
    assert got.dps == (plain * (m["cycle_s"] - m["use_s"]) + m["activations_per_cycle"] * m["extra_damage_per_activation"]) / m["cycle_s"]
    left = s.score_mark(crit_build(), bare(), M.Scenario(("SnipersMarkPlayer", 20)))
    assert got.dps < plain and got.used and not left.used and left.dps == plain and left.rotation_dps == got.dps == got.rotation_dps
    assert left.mark == got.mark and left.states == ((F(1), False, False, plain),) and left.survival["total_hits"] == left.community.survival["total_hits"]
    strong = s.score_mark(crit_build(), bare(), M.Scenario(("SnipersMarkPlayer", 20), stats=(("d", M.EFFECT, 50),), forced=True))
    assert strong.mark["crit_bonus_more_pct"] == 116 and strong.dps > got.dps and ("d", M.EFFECT, 50) in strong.consumed
    fast = s.score_mark(crit_build(), bare(), M.Scenario(("SnipersMarkPlayer", 20), stats=(("d", M.USE_SPEED, 100),), forced=True))
    assert fast.mark["use_s"] == F(1, 4) and fast.dps > got.dps


def test_a_marked_enemy_takes_more_and_hits_less():
    s, sc = make(), ("SnipersMarkPlayer", 20)
    base = s.score_mark(crit_build(), bare(), M.Scenario(sc, forced=True))
    more = s.score_mark(crit_build(), bare(), M.Scenario(sc, stats=(("d", M.TAKEN, 10),), forced=True))
    share = base.mark["marked_share"]
    extra = base.community.dps * base.mark["marked_s"] / 10 + base.mark["activations_per_cycle"] * base.mark["extra_damage_per_activation"] / 10
    assert more.dps == base.dps + extra / base.mark["cycle_s"]
    meek = s.score_mark(crit_build(), bare(), M.Scenario(sc, stats=(("d", M.NO_CRIT, 1),), forced=True))
    assert meek.survival["total_hits"] > base.survival["total_hits"] and 0 < share < 1
    evasive = replace(bare(), hit=replace(bare().hit, accuracy=20))
    seen = [s.score_mark(crit_build(), evasive, M.Scenario(sc, stats=(("d", M.ACCURACY, v),), forced=True)).survival["total_hits"] for v in (0, -90)]
    assert seen[1] > seen[0]


def test_freezing_mark_gives_its_buff_once_the_target_freezes():
    s = make()
    out = s.score_mark(crit_build(), bare(), M.Scenario(("FreezingMarkPlayer", 20)))
    assert out.status == "refused" and "elemental" in out.reasons[0]
    s.elemental = ELEMENTAL
    cold = replace(crit_build(), extra_gain=(("DamageGainAsCold", 100),), extra_more=((900, None),), enemy_level=1)
    none = s.score_mark(replace(crit_build(), enemy_level=1), bare(), M.Scenario(("FreezingMarkPlayer", 20)))
    assert none.status == "refused" and "never activates" in none.reasons[0]
    got = s.score_mark(cold, bare(), M.Scenario(("FreezingMarkPlayer", 20)))
    assert got.status == "scored", got.reasons
    assert got.mark["activated_by"] == "freeze" and got.mark["buff_s"] >= 10 and any(on for _, _, on, _ in got.states)
    assert sum(p for p, *_ in got.states) + got.mark["use_s"] / got.mark["cycle_s"] == 1
    # The buff outlasts the time the next freeze needs: the mark waits for it, and pays for its use.
    assert got.mark["cycle_s"] == got.mark["buff_s"] and got.dps > got.community.dps
    told = s.score_mark(replace(cold, conditions=frozenset({"for Enemies you Mark"})), bare(), M.Scenario(("FreezingMarkPlayer", 20)))
    assert told.status == "refused" and "condition on marked enemies" in told.reasons[0]
    weak = s.score_mark(replace(cold, extra_more=((9900, None),)), bare(), M.Scenario(("AssassinsMarkPlayer", 20)))
    assert weak.status == "scored" and weak.mark["critical_weakness_total_crit_pct"] == F(144, 10)  # 10 stacks of 1.44
    assert max(d for *_, d in weak.states) > weak.community.dps


def test_more_of_a_helpful_stat_never_lowers_a_mark():
    s, high = make(), replace(crit_build(), extra_rows=(*crit_build().extra_rows, cw_row("CritMultiplier", "BASE", 600)))
    for stat in (M.EFFECT, M.USE_SPEED, M.TAKEN, M.CRIT_VS_MARKED, M.DAMAGE_VS_MARKED, M.COOLDOWN, M.OWN_DURATION):
        last = None
        for v in (0, 7, 15, 30, 60, 120, 250):
            got = s.score_mark(high, bare(), M.Scenario(("SnipersMarkPlayer", 20), stats=(("d", stat, v),) if v else ()))
            assert got.status == "scored" and got.dps >= got.community.dps, (stat, v, got.reasons)
            assert last is None or got.dps >= last, (stat, v)
            last = got.dps


def test_mark_effect_can_end_the_bonuses_against_a_marked_enemy_sooner():
    """The exception of choice 14: activating consumes the mark, so a sooner freeze leaves less marked time."""
    s = make()
    s.elemental = ELEMENTAL
    cold = replace(crit_build(), extra_gain=(("DamageGainAsCold", 100),), extra_more=((400, None),), enemy_level=1)
    runs = [s.score_mark(cold, bare(), M.Scenario(("FreezingMarkPlayer", 20), stats=(("d", M.EFFECT, v), ("d", M.DAMAGE_VS_MARKED, 300)), forced=True)) for v in (0, 400)]
    assert all(r.status == "scored" for r in runs), runs[0].reasons
    assert runs[1].mark["hits_to_activate"] < runs[0].mark["hits_to_activate"] and runs[1].mark["marked_s"] < runs[0].mark["marked_s"]
    assert runs[1].rotation_dps < runs[0].rotation_dps


def test_score_mark_refusals():
    s = make()
    assert "no rule" in s.score_mark(crit_build(), bare(), M.Scenario(("BloodhoundsMarkPlayer", 20))).reasons[0]
    assert "not a Mark" in s.score_mark(crit_build(), bare(), M.Scenario(("InfernalCryPlayer", 20))).reasons[0]
    with pytest.raises(TypeError):
        s.score_mark(crit_build(), bare(), ("SnipersMarkPlayer", 20))


# ---------------------------------------------------------------- curses on hit, area, a cursed target

def test_the_uptime_of_a_curse_applied_on_hit():
    assert C.on_hit_uptime(100, F(2), 1500, 9000, 10) == F(85, 100)                 # every hit: from the delay on
    assert C.on_hit_uptime(100, F(1), 0, 500, 10) == F(1, 2)                         # half a second per hit
    assert C.on_hit_uptime(0, F(2), 0, 9000, 10) == 0 and C.on_hit_uptime(100, F(2), 20000, 9000, 10) == 0
    # one hit per second, 50%, 2 s: the first second 1/2, then two hits count: 3/4
    assert float(C.on_hit_uptime(50, F(1), 0, 2000, 4)) == pytest.approx((0.5 + 3 * 0.75) / 4)
    assert C.with_on_hit([(F(1), ("a",))], [("b", F(1, 4))]) == [(F(3, 4), ("a",)), (F(1, 4), ("a", "b"))]


def test_a_curse_on_hit_needs_no_cast():
    s = make()
    fire = tcw.fire_build()
    got = s.score_curses(fire, FIRE60, C.Scenario(stats=(("item:x", "curse_on_hit_level_flammability", 18),)))
    assert got.status == "scored", got.reasons
    (c,) = got.curses
    assert c["curse"] == "FlammabilityPlayer" and c["level"] == 18 and c["uptime"] == F(85, 100) and got.casting_share == 0
    on = s.score(tcw.fire_build(buffs=(B.BuffSkill("FlammabilityPlayer", 18),)), FIRE60).dps
    assert got.dps == s.score(fire, FIRE60).dps * F(15, 100) + on * F(85, 100)
    told = s.score_curses(fire, FIRE60, C.Scenario(on_hit=(("ElementalWeaknessPlayer", 20, 10),)))
    assert 0 < told.curses[0]["uptime"] < F(85, 100)
    cast = s.score_curses(tcw.fire_build(buffs=(B.BuffSkill("FlammabilityPlayer", 18),)), FIRE60, C.Scenario(on_hit=(("FlammabilityPlayer", 18, 100),)))
    assert len(cast.curses) == 1 and cast.curses[0]["casts"] == 1


def test_every_source_of_a_curse_on_hit_counts_in_any_order():
    assert C.combined([("a", 10, 50), ("b", 3, 100), ("a", 20, 25), ("c", 1, 0)]) == {"a": (F(125, 2), {10: F(2, 3), 20: F(1, 3)}), "b": (100, {3: 1})}
    s, fire = make(), tcw.fire_build()
    s.buffs = copy.deepcopy(s.buffs)
    levels = s.buffs["skills"]["FlammabilityPlayer"]["sets"][0]["levels"]
    levels["20"] = {k: v and v - 10 for k, v in levels["18"].items()}
    two = [("FlammabilityPlayer", 18, 5), ("FlammabilityPlayer", 20, 20)]
    one, both, other = (s.score_curses(fire, FIRE60, C.Scenario(on_hit=tuple(x))) for x in (two[1:], two, two[::-1]))
    assert one.status == both.status == "scored" and both.dps == other.dps and both.states == other.states
    assert both.dps > one.dps and [(c["level"], c["level_share"], c["on_hit_chance"]) for c in both.curses] == [(18, F(1, 5), 24), (20, F(4, 5), 24)]
    alone = [s.score(tcw.fire_build(buffs=(B.BuffSkill("FlammabilityPlayer", lv),)), FIRE60).dps for lv in (18, 20)]
    assert alone[1] > alone[0] and both.states[-1][2] == alone[0] / 5 + alone[1] * 4 / 5


def test_a_source_of_a_curse_on_hit_whose_level_the_enemy_is_above_does_nothing():
    s, fire = make(), tcw.fire_build(enemy_level=50)
    s.buffs = copy.deepcopy(s.buffs)
    levels = s.buffs["skills"]["FlammabilityPlayer"]["sets"][0]["levels"]
    levels["20"] = dict(levels["18"])
    levels["18"]["skill_curses_cannot_apply_to_targets_above_level"] = 1
    low, high = ("FlammabilityPlayer", 18, 50), ("FlammabilityPlayer", 20, 20)
    only, both, none = (s.score_curses(fire, FIRE60, C.Scenario(on_hit=x)) for x in ((high,), (low, high), (low,)))
    assert only.status == both.status == none.status == "scored", none.reasons
    assert both.dps == only.dps and both.states == only.states and both.curses[0]["on_hit_chance"] == 20 and "left_out" in both.curses[1]
    assert none.dps == s.score(fire, FIRE60).dps and "left_out" in none.curses[0]


def simulate(cast, hits, rate, slots, window, runs=4000):
    """The share of the time each set of curses is up when they land one by one. cast: {name: (landings, seconds)}, hits: {name: (chance, delay, seconds)}."""
    rng, got = random.Random(5), {}
    for _ in range(runs):
        events = [(t, 0, 0, n, secs) for n, (lands, secs) in cast.items() for t in lands]
        for n, (chance, delay, secs) in hits.items():
            events += [(k / rate + delay, 1, rng.random(), n, secs) for k in range(int(window * rate) + 1) if rng.random() < chance]
        up, now = [], 0.0

        def spend(until):
            nonlocal up, now
            while now < until:
                up = [x for x in up if x[1] > now + 1e-9]
                stop = min([until, *(x[1] for x in up)])
                key = tuple(sorted(x[0] for x in up))
                got[key] = got.get(key, 0.0) + (stop - now) / window / runs
                now = stop
        for t, _, _, n, secs in sorted(e for e in events if e[0] < window):
            spend(t)
            up = [x for x in up if x[1] > t + 1e-9 and x[0] != n][-(slots - 1):] if slots > 1 else []
            up.append((n, t + secs))
        spend(window)
    return got


def test_over_the_limit_the_curse_that_landed_last_stays():
    def curse(name, delay, duration, aura=False):
        return C.Curse(name, 20, 700, delay, duration, aura, F(1))
    planned, _ = C.plan([(curse("cast", 500, 3000), 700_000)], 12)
    lands = [float(x) for x in planned[0][5]]
    for slots, hits in ((1, {"x": (0.1, 0.5, 2.0)}), (1, {"x": (0.1, 0.5, 2.0), "y": (0.3, 0.5, 1.0)}), (2, {"x": (0.15, 0.0, 2.0), "y": (0.2, 0.5, 4.0)})):
        by_hits = [(curse(n, int(d * 1000), int(t * 1000)), F(p).limit_denominator(100) * 100) for n, (p, d, t) in hits.items()]
        got = {tuple(sorted(up)): float(p) for p, up in C.landed_last_states(planned, by_hits, F(2), slots, 12)}
        want = simulate({"cast": (lands, 3.0)}, hits, 2.0, slots, 12.0)
        assert sum(got.values()) == pytest.approx(1) and max(map(len, got)) <= slots
        for up in set(got) | set(want):
            assert got.get(up, 0) == pytest.approx(want.get(up, 0), abs=0.012), (slots, up)
    sure = [(curse("x", 0, 9000), 100)]
    assert C.landed_last_states(planned, sure, F(2), 1, 12)[-1][1] == ("x",)
    aura, _ = C.plan([(curse("aura", 0, 0, True), 0)], 12)
    assert C.landed_last_states(aura, sure, F(2), 0, 12) == [(1, ("aura",))]                        # it puts its curse back all the time
    assert C.landed_last_states(aura, sure, F(2), 0, 12, exempt={"x"}) == [(1, ("aura", "x"))]      # one that does not count


def test_a_rare_curse_on_hit_displaces_a_cast_one_only_while_it_is_up():
    s = make()
    b = tcw.fire_build(buffs=(B.BuffSkill("ElementalWeaknessPlayer", 20),))
    alone = s.score_curses(b, FIRE60, C.Scenario(forced=True))
    rolled = [s.score_curses(b, FIRE60, C.Scenario(on_hit=(("FlammabilityPlayer", 18, p),), forced=True)) for p in (F(1, 100), 1, 20, 100)]
    assert all(r.status == "scored" and max(len(up) for _, up, _ in r.states) == 1 for r in rolled)
    times = [{c["curse"]: c["uptime"] for c in r.curses} for r in rolled]
    kept = [t["ElementalWeaknessPlayer"] for t in times]
    full = alone.curses[0]["uptime"]
    assert full > kept[0] > full * F(99, 100) and kept == sorted(kept, reverse=True) and float(rolled[0].dps) == pytest.approx(float(alone.dps), rel=1e-3)
    assert [t["FlammabilityPlayer"] for t in times] == sorted(t["FlammabilityPlayer"] for t in times)
    none, on = s.score(tcw.fire_build(), FIRE60).dps, s.score(b, FIRE60).dps
    assert float(rolled[1].dps) >= min(float(none), float(on)) * (1 - float(rolled[1].casting_share))
    s.buffs = {**s.buffs, "curse_limit": 2}
    room = s.score_curses(b, FIRE60, C.Scenario(on_hit=(("FlammabilityPlayer", 18, 1),), forced=True))
    assert room.status == "scored" and max(len(up) for _, up, _ in room.states) == 2 and room.dps > alone.dps


def test_the_area_of_a_curse_decides_whether_it_reaches_the_declared_target():
    s = make()
    for sk in s.curse_warcry["skills"].values():
        if "AppliesCurse" in sk["types"]:
            for lv in sk["levels"].values():
                lv["stats"][C.RADIUS] = 30
    b = tcw.fire_build(buffs=(B.BuffSkill("FlammabilityPlayer", 18),))
    layout = G.Layout((G.Place("near", 10, 0, 1), G.Place("boss", 36, 0, 1)))
    out = s.score_curses(b, FIRE60, C.Scenario(layout=layout, target="boss", forced=True))
    assert out.status == "scored" and out.curses[0]["not_reached"] == "boss" and out.curses[0]["uptime"] == 0 and out.dps == s.score(tcw.fire_build(), FIRE60).dps * F(93, 100)
    wide = s.score_curses(b, FIRE60, C.Scenario(layout=layout, target="boss", stats=(("d", "curse_area_of_effect_+%", 44),)))
    assert wide.curses[0]["radius_units"] == 36 and wide.curses[0]["reached"] == ("near", "boss") and wide.dps > out.dps
    with pytest.raises(ValueError, match="place of the layout"):
        C.Scenario(layout=layout, target="nobody")


def test_what_the_build_does_to_a_cursed_target():
    s = make()
    b = tcw.fire_build(buffs=(B.BuffSkill("FlammabilityPlayer", 18),))
    base = s.score_curses(b, FIRE60)
    more = s.score_curses(b, FIRE60, C.Scenario(stats=(("d", C.CURSED_TAKEN, 10),)))
    (p0, _, off), (p1, _, on) = base.states
    assert more.states == ((p0, [], off), (p1, ["FlammabilityPlayer"], on * F(11, 10)))
    scared = s.score_curses(b, FIRE60, C.Scenario(stats=(("d", C.CURSED_INTIMIDATED, 1),)))
    assert scared.dps == more.dps and scared.survival["enemy_reduced_pct"] == pytest.approx(7.8)
    chaotic = tcw.build(extra_gain=(("DamageGainAsChaos", 100),), buffs=b.buffs)
    foe = replace(FIRE60, enemy=Enemy(0, (("chaos", 40),)))
    assert s.score_curses(chaotic, foe, C.Scenario(stats=(("d", C.CURSED_CHAOS, -20),))).dps > s.score_curses(chaotic, foe).dps
    spell = "spells_gain_%_of_damage_as_extra_chaos_per_curse_on_target"
    assert s.score_curses(b, FIRE60, C.Scenario(stats=(("d", spell, 30),))).dps == base.dps  # a bow attack
    tags = s.replay.skill_tags
    s.replay.skill_tags = lambda skill: tags(skill) | {"Spell"}
    assert s.score_curses(b, FIRE60, C.Scenario(stats=(("d", spell, 30),))).dps > base.dps
    zero = s.score_curses(b, FIRE60, C.Scenario(stats=(("d", C.MAGNITUDE_FINAL, -100),)))
    assert zero.status == "refused" and C.MAGNITUDE_FINAL in zero.reasons[0]


# ---------------------------------------------------------------- curses on the player

def test_the_magnitude_duration_and_uptime_of_a_curse_on_the_player():
    assert S.magnitude(-30, 25) == -38 and S.magnitude(-30, -50) == -15 and S.magnitude(-30, -150) == 0
    assert S.uptime(5000, 0, None) == 1 and S.uptime(5000, -50, 10) == F(1, 4) and S.uptime(5000, 200, 10) == 1
    rows = [("d", S.DURATION, -20), ("d", S.DURATION_DEVOTION, 2)]
    assert S.duration_on_self(rows, {"devotion": 45})[0] == -12 and S.duration_on_self(rows, None)[2] == [rows[1]]
    assert S.states([F(1, 4), F(1)]) == [(F(3, 4), (1,)), (F(1, 4), (0, 1))]


def curse_me(*names, every=None, **kw):
    return S.Scenario(tuple((n, 20, every) for n in names), **kw)


def test_enfeeble_and_temporal_chains_on_the_player_lower_its_damage():
    s = make()
    got = s.score_cursed(build(), bare(), curse_me("MapModEnfeeble"))
    assert got.status == "scored" and got.rule.endswith("+cursed") and got.dps == got.community.dps * F(7, 10)
    less = s.score_cursed(build(), bare(), curse_me("MapModEnfeeble", stats=(("d", S.EFFECT, -50),)))
    assert less.dps == got.community.dps * F(85, 100) and ("d", S.EFFECT, -50) in less.consumed
    short = s.score_cursed(build(), bare(), curse_me("MapModTemporalChains", every=40, stats=(("d", S.DURATION, -50),)))
    assert short.curses[0]["uptime"] == F(1, 4) and short.dps == got.community.dps * (1 - F(3, 10) / 4)
    for flag in (S.UNAFFECTED, S.IMMUNE):
        free = s.score_cursed(build(), bare(), curse_me("MapModEnfeeble", stats=(("d", flag, 1),)))
        assert free.status == "scored" and free.dps == free.community.dps


def test_physical_damage_taken_and_accuracy_of_a_monster_curse_are_read():
    s = make()
    for name, stats in (("CurseA", {"base_skill_effect_duration": 5000, S.PHYSICAL: 30}), ("CurseB", {"base_skill_effect_duration": 5000, S.ACCURACY: -60})):
        s.curse_warcry["skills"][name] = {**s.curse_warcry["skills"]["MapModEnfeeble"], "levels": {"20": {**s.curse_warcry["skills"]["MapModEnfeeble"]["levels"]["20"],
                                                                                                        "stats": stats}}}
    got = s.score_cursed(build(), bare(), curse_me("CurseA"))
    half = s.score_cursed(build(), bare(), curse_me("CurseA", stats=(("d", S.EFFECT, -50),)))
    assert got.survival["total_hits"] < half.survival["total_hits"] < got.community.survival["total_hits"] and got.dps == got.community.dps
    evasive = replace(bare(), enemy=replace(bare().enemy, evasion=2000))
    blind = s.score_cursed(build(), evasive, curse_me("CurseB"))
    assert blind.status == "scored" and blind.dps < blind.community.dps


def test_the_limit_keeps_the_last_curses_and_an_additional_one_raises_it():
    s, two = make(), ("MapModEnfeeble", "MapModTemporalChains")
    got = s.score_cursed(build(), bare(), curse_me(*two))
    assert got.on_self["limit"] == 1 and got.curses[0]["curse"] == two[1] and got.curses[1] == {"curse": two[0], "left_out": "curse limit 1"}
    both = s.score_cursed(build(), bare(), curse_me(*two, stats=(("d", S.ADDITIONAL, 1),)))
    assert both.dps == both.community.dps * F(49, 100)


def test_a_timed_curse_does_not_push_out_a_permanent_one():
    s, held = make(), ("MapModEnfeeble", 20, None)
    alone = s.score_cursed(build(), bare(), S.Scenario((held,)))
    for scenario in (S.Scenario((held, ("MapModElementalWeakness", 20, 1000))), S.Scenario((("MapModElementalWeakness", 20, 1000), held))):
        got = s.score_cursed(build(), bare(), scenario)
        assert got.dps == alone.dps and got.survival == alone.survival
        assert got.curses[0]["curse"] == held[0] and got.curses[1] == {"curse": "MapModElementalWeakness", "left_out": "curse limit 1"}
    two = s.score_cursed(build(), bare(), S.Scenario((("MapModEnfeeble", 20, 40), ("MapModTemporalChains", 20, 40))))  # 20 s each, one place
    assert all(len(up) <= 1 for _, up, _ in two.states) and [c["uptime"] for c in two.curses] == [F(3, 8), F(3, 8)]
    assert two.dps == two.community.dps * (1 - F(3, 10) * F(3, 4))


def test_timed_curses_on_the_player_share_the_free_slots():
    timed = [(F(5), F(8)), (F(3), F(4)), (F(4), F(20))]
    rng = random.Random(7)
    for slots in (1, 2):
        got, want, runs = {up: float(p) for p, up in S.limited_states(timed, slots)}, {}, 40000
        assert sum(got.values()) == pytest.approx(1)
        for _ in range(runs):
            ages = [rng.random() * float(every) for _, every in timed]
            up = tuple(i for i, (lasts, _) in enumerate(timed) if ages[i] < lasts and sum(a < ages[i] for a in ages) < slots)
            want[up] = want.get(up, 0) + 1 / runs
        for up in set(got) | set(want):
            assert got.get(up, 0) == pytest.approx(want.get(up, 0), abs=0.012), (slots, up)
    # Room for all: independent curses.
    assert S.limited_states(timed, 3) == sorted(S.states([a / b for a, b in timed]), key=lambda x: (len(x[1]), x[1]))


def test_elemental_weakness_on_the_player_lowers_what_is_not_overcapped():
    s = make()
    got = s.score_cursed(build(), bare(), curse_me("MapModElementalWeakness"))
    assert got.survival["total_hits"] < got.community.survival["total_hits"] and got.dps == got.community.dps
    from pob2opt.evaluation.self_curse_score import _lowered
    from pob2opt.combat.incoming import Defences
    probe = {"pools": Defences(100, resistances=(("fire", 75), ("cold", 40))),
             "resistances": {"Fire": {"overcap": 20}, "Cold": {"overcap": 0}, "Lightning": {"overcap": 0}, "Chaos": {"overcap": 0}}}
    assert dict(_lowered(probe, {"fire": 30, "cold": 30, "lightning": 30})) == {"fire": 65, "cold": 10, "lightning": -30}


def test_the_build_s_own_curses_come_back_when_they_are_reflected():
    s = make()
    b = build(buffs=(B.BuffSkill("EnfeeblePlayer", 20),))
    none = s.score_cursed(b, bare(), S.Scenario())
    assert none.status == "refused" and "none is declared" in none.reasons[0]
    got = s.score_cursed(b, bare(), S.Scenario(stats=(("d", S.REFLECTED, 1),)))
    assert got.status == "scored" and got.curses[0]["origin"] == "reflected" and got.dps == got.community.dps * F(8, 10)
    taken = s.score_cursed(b, bare(), S.Scenario(stats=(("d", S.REFLECTED, 1), ("d", S.TAKEN_FINAL, 20))))
    assert taken.survival["total_hits"] < got.survival["total_hits"]
    none = s.score_cursed(b, bare(), S.Scenario(stats=(("d", S.REFLECTED, 1), ("d", C.MAGNITUDE_FINAL, -100))))
    assert none.dps == none.community.dps and ("d", C.MAGNITUDE_FINAL, -100) in none.consumed


def test_default_scoring_is_unchanged():
    s = make()
    assert s.score(build(), bare()).as_dict() == tcw.curse_scorer().score(build(), bare()).as_dict()


# ---------------------------------------------------------------- coverage claims

def test_a_stat_is_claimed_once_and_scenario_inputs_are_named_so():
    import coverage_map as cm
    sniper = {"id": "SnipersMarkPlayer", "types": ["Mark"], "stats": [M.DURATION_BASE, M.CRIT_BONUS]}
    hound, gone = ({"id": n, "types": ["Mark"], "stats": [M.DURATION_BASE]} for n in ("BloodhoundsMarkPlayer", "GonePlayer"))
    some = cm.curse_warcry_claims([sniper, hound, {**gone, "unused": True}, {"id": "Curse", "types": ["AppliesCurse"], "stats": []}])
    assert M.EFFECT not in some[0] and some[1][M.EFFECT] == some[1][M.TAKEN] == (M.READER, "scored for 1 of 2 marks (not BloodhoundsMark)")
    assert "0 of 0" in cm.curse_warcry_claims(())[1][M.EFFECT][1]
    modeled, partial, sup, sup_partial, by_input = cm.curse_warcry_claims([sniper, {**gone, "unused": True}])  # every mark scored: modeled by itself
    assert not set(modeled) & set(partial) and not set(modeled) & set(by_input) and not set(partial) & set(by_input) and not set(sup) & set(sup_partial)
    assert {S.EFFECT, S.DURATION} <= set(by_input) and all("scenario input" in why for _, why in by_input.values()) and S.REFLECTED in modeled and M.EFFECT in modeled and "warcry_speed_+%" in partial
    got, part = cm.curse_warcry_skill_claims(["Mark"], [M.DURATION_BASE, M.CRIT_BONUS, "number_of_marks_allowed_per_type"])
    assert set(got) == {M.DURATION_BASE, M.CRIT_BONUS} and not part
    got, part = cm.curse_warcry_skill_claims(["Mark"], [M.DURATION_BASE, M.FREEZE_MORE])
    assert not got and set(part) == {M.DURATION_BASE, M.FREEZE_MORE}
    assert cm.curse_warcry_skill_claims(["Mark"], [M.DURATION_BASE]) == ({}, {})
