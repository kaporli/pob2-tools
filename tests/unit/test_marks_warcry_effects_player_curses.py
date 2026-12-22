"""Marks, what a warcry gives any build, curses on hit and on a cursed target, and curses on the player (#368, opt-in). Synthetic client tables; expected values
stated in each test."""
import copy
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
from pob2opt.combat import warcries as W  # noqa: E402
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
        "WolfLunarBlessingPlayer": skill("Warcry", {W.RADIUS: 40, W.DURATION_BASE: 5000, W.LUNAR_RAGE: 200, W.LUNAR: 59}, 1000, 22000),
        "MapModElementalWeakness": skill("AppliesCurse", {M.DURATION_BASE: 20000, "base_skill_buff_all_elements_resistance_%_to_apply": -30}, 1000, 0),
        "MapModEnfeeble": skill("AppliesCurse", {M.DURATION_BASE: 20000, "base_skill_buff_damage_+%_final_to_apply": -30}, 1000, 0),
        "MapModTemporalChains": skill("AppliesCurse", {M.DURATION_BASE: 20000, "base_skill_debuff_action_speed_+%_final_to_inflict": -30}, 1000, 0)})
    snap["skills"]["InfernalCryPlayer"]["levels"]["20"]["stats"][W.INTIMIDATE] = 4000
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


# ---------------------------------------------------------------- score_mark

def test_snipers_mark_adds_the_bonus_of_one_crit_per_cycle():
    s = make()
    got = s.score_mark(crit_build(), bare(), M.Scenario(("SnipersMarkPlayer", 20)))
    assert got.status == "scored", got.reasons
    m = got.mark
    assert got.rule.endswith("+mark") and m["use_s"] == F(1, 2) and m["duration_s"] == 8 and m["cooldown_s"] == F(6006, 1000)
    plain = got.community.dps
    assert m["cycle_s"] == max(m["cooldown_s"], m["use_s"] + m["marked_s"]) and m["extra_damage_per_activation"] > 0
    assert got.dps == (plain * (m["cycle_s"] - m["use_s"]) + m["activations_per_cycle"] * m["extra_damage_per_activation"]) / m["cycle_s"]
    strong = s.score_mark(crit_build(), bare(), M.Scenario(("SnipersMarkPlayer", 20), stats=(("d", M.EFFECT, 50),)))
    assert strong.mark["crit_bonus_more_pct"] == 116 and strong.dps > got.dps and ("d", M.EFFECT, 50) in strong.consumed
    fast = s.score_mark(crit_build(), bare(), M.Scenario(("SnipersMarkPlayer", 20), stats=(("d", M.USE_SPEED, 100),)))
    assert fast.mark["use_s"] == F(1, 4) and fast.dps > got.dps


def test_a_marked_enemy_takes_more_and_hits_less():
    s, sc = make(), ("SnipersMarkPlayer", 20)
    base = s.score_mark(crit_build(), bare(), M.Scenario(sc))
    more = s.score_mark(crit_build(), bare(), M.Scenario(sc, stats=(("d", M.TAKEN, 10),)))
    share = base.mark["marked_share"]
    extra = base.community.dps * base.mark["marked_s"] / 10 + base.mark["activations_per_cycle"] * base.mark["extra_damage_per_activation"] / 10
    assert more.dps == base.dps + extra / base.mark["cycle_s"]
    meek = s.score_mark(crit_build(), bare(), M.Scenario(sc, stats=(("d", M.NO_CRIT, 1), ("d", M.ACCURACY, -50))))
    assert meek.survival["total_hits"] > base.survival["total_hits"] and 0 < share < 1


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
    weak = s.score_mark(replace(cold, extra_more=((9900, None),)), bare(), M.Scenario(("AssassinsMarkPlayer", 20)))
    assert weak.status == "scored" and weak.mark["critical_weakness_total_crit_pct"] == F(144, 10)  # 10 stacks of 1.44
    assert max(d for *_, d in weak.states) > weak.community.dps


def test_score_mark_refusals():
    s = make()
    assert "no rule" in s.score_mark(crit_build(), bare(), M.Scenario(("BloodhoundsMarkPlayer", 20))).reasons[0]
    assert "not a Mark" in s.score_mark(crit_build(), bare(), M.Scenario(("InfernalCryPlayer", 20))).reasons[0]
    with pytest.raises(TypeError):
        s.score_mark(crit_build(), bare(), ("SnipersMarkPlayer", 20))


# ---------------------------------------------------------------- what a warcry gives any build

def test_the_spans_of_a_cycle_refresh_an_effect_and_count_recent_uses():
    timed = [{"seconds": F(3)}, {"seconds": F(4), "stacks": True}]
    assert W.spans(timed, F(1), F(10)) == [(0, 1, ()), (1, 4, (0, 1)), (4, 5, (1,)), (5, 10, ())]
    # A cycle of 3 s: the first effect is always on; a use counts for 4 s, so two count in the first second after each use.
    assert W.spans(timed, F(1), F(3)) == [(0, 1, (0, 1)), (1, 2, (0, 1, 1)), (2, 3, (0, 1))]


def test_a_warcry_with_an_effect_of_its_own_scores_a_skill_it_does_not_empower():
    s, cry = make(), ("InfernalCryPlayer", 20)
    got = s.score_warcry(build(), bare(), W.Scenario(cry))
    assert got.status == "scored", got.reasons
    plain, w = got.community.dps, got.warcry
    assert w["empowered_uses"] == 0 and "Melee Attack" in w["empowered_parts"]["none"]
    cycle = w["rotation"]["cycle_s"]
    assert cycle == F(8019, 1000)
    assert got.dps == plain * (cycle - F(8, 10) + 4 * F(1, 10)) / cycle      # 0.8 s of warcry, 4 s of 10% more damage taken
    assert got.survival["total_hits"] > got.community.survival["total_hits"]
    assert s.score_warcry(build(), bare(), W.Scenario(cry, stats=(("d", "warcry_speed_+%", 40),))).dps > got.dps
    recent = s.score_warcry(build(), bare(), W.Scenario(cry, stats=(("d", W.PER_WARCRY, 20), ("d", W.PER_DIFFERENT, 10))))
    assert recent.dps > got.dps and len(recent.consumed) == 2
    foe = replace(bare(), enemy=Enemy(evasion=2000))
    blind = s.score_warcry(build(), foe, W.Scenario(cry, stats=(("d", W.BLIND, 1),)))
    assert blind.dps > s.score_warcry(build(), foe, W.Scenario(cry)).dps
    weak = s.score_warcry(build(), bare(), W.Scenario(cry, stats=(("d", W.DEBILITATE, 1),)))
    assert weak.survival["total_hits"] > got.survival["total_hits"]
    heal = s.score_warcry(build(), bare(), W.Scenario(cry, stats=(("d", "restore_life_on_warcry_%", 100),)))
    assert heal.survival["recovered_per_s"]["Life"] > 0 and heal.survival["life_left"] >= 0


def test_a_warcry_waits_for_its_longest_effect_when_it_empowers_nothing():
    s, fast = make(), (("d", "warcry_cooldown_speed_+%", 700),)
    got = s.score_warcry(build(), bare(), W.Scenario(("InfernalCryPlayer", 20), stats=fast))
    assert got.warcry["cooldown_us"] < 4_000_000 and got.warcry["rotation"]["cycle_s"] == 4
    heal = s.score_warcry(build(), bare(), W.Scenario(("InfernalCryPlayer", 20), stats=fast + (("d", "restore_life_on_warcry_%", 5),)))
    assert heal.warcry["rotation"]["cycle_s"] == F(heal.warcry["cooldown_us"], 10 ** 6)


def test_lunar_blessing_gains_cold_for_its_duration_and_the_declared_rage():
    s, cry = make(), ("WolfLunarBlessingPlayer", 20)
    got = s.score_warcry(build(), bare(), W.Scenario(cry))
    (e,) = got.warcry["effects"]
    assert e["seconds"] == 5 and e["gain"] == (("DamageGainAsCold", 59),) and got.dps > got.community.dps * F(21, 22)
    long = s.score_warcry(build(), bare(), W.Scenario(cry, stats=(("d", "warcry_duration_+%", 20), ("d", W.BUFF_EFFECT, 50)), rage=10))
    assert long.warcry["effects"][0]["seconds"] == 8 and long.warcry["effects"][0]["gain"] == (("DamageGainAsCold", 89),)  # 88.5
    quick = s.score_warcry(build(), bare(), W.Scenario(cry, stats=(("d", "warcry_cooldown_speed_+%", 40),)))
    assert quick.dps > got.dps and quick.warcry["rotation"]["cycle_s"] < got.warcry["rotation"]["cycle_s"]
    both = s.score_warcry(build(counts={W.WORDS: 1}), bare(), W.Scenario(cry))
    assert both.status == "refused" and "counts it itself" in both.reasons[0]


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


def test_the_area_of_a_curse_decides_whether_it_reaches_the_declared_target():
    s = make()
    for sk in s.curse_warcry["skills"].values():
        if "AppliesCurse" in sk["types"]:
            for lv in sk["levels"].values():
                lv["stats"][C.RADIUS] = 30
    b = tcw.fire_build(buffs=(B.BuffSkill("FlammabilityPlayer", 18),))
    layout = G.Layout((G.Place("near", 10, 0, 1), G.Place("boss", 36, 0, 1)))
    out = s.score_curses(b, FIRE60, C.Scenario(layout=layout, target="boss"))
    assert out.status == "scored" and out.curses[-1]["left_out"].endswith("does not reach boss") and out.dps == s.score(tcw.fire_build(), FIRE60).dps * F(93, 100)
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


def test_the_limit_keeps_the_last_curses_and_an_additional_one_raises_it():
    s, two = make(), ("MapModEnfeeble", "MapModTemporalChains")
    got = s.score_cursed(build(), bare(), curse_me(*two))
    assert got.on_self["limit"] == 1 and got.curses[0]["curse"] == two[1] and got.curses[1] == {"curse": two[0], "left_out": "curse limit 1"}
    both = s.score_cursed(build(), bare(), curse_me(*two, stats=(("d", S.ADDITIONAL, 1),)))
    assert both.dps == both.community.dps * F(49, 100)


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


def test_default_scoring_is_unchanged():
    s = make()
    assert s.score(build(), bare()).as_dict() == tcw.curse_scorer().score(build(), bare()).as_dict()


# ---------------------------------------------------------------- coverage claims

def test_a_stat_is_claimed_once_and_declared_ones_are_named_so():
    import coverage_map as cm
    modeled, partial, sup, sup_partial, declared = cm.curse_warcry_claims()
    assert not set(modeled) & set(partial) and not set(modeled) & set(declared) and not set(partial) & set(declared) and not set(sup) & set(sup_partial)
    assert {S.EFFECT, S.DURATION} <= set(declared) and S.REFLECTED in modeled and M.EFFECT in modeled and "warcry_speed_+%" in modeled
    got, part = cm.curse_warcry_skill_claims(["Mark"], [M.DURATION_BASE, M.CRIT_BONUS, "number_of_marks_allowed_per_type"])
    assert set(got) == {M.DURATION_BASE, M.CRIT_BONUS} and not part
    got, part = cm.curse_warcry_skill_claims(["Mark"], [M.DURATION_BASE, M.FREEZE_MORE])
    assert not got and set(part) == {M.DURATION_BASE, M.FREEZE_MORE}
    assert cm.curse_warcry_skill_claims(["Mark"], [M.DURATION_BASE]) == ({}, {})
