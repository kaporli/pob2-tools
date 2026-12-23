"""Empowered uses shared by `score_warcry` and `score_empowered` (#329, #368): one path for the extra gain rows, whole Empowered uses, the
rotation, and the choice not to use a skill that loses damage. Synthetic snapshots; expected values stated in each test."""
import random
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402
import test_curse_warcry as tcw  # noqa: E402
import test_empowering as te  # noqa: E402

from pob2opt.combat import conversion, empowered_uses as eu, geometry as G, warcries as W  # noqa: E402
from pob2opt.evaluation import client_score as cs, empower_score as es  # noqa: E402

AFTER, AFTER_FINAL = "seismic_cry_slam_skill_additional_aftershocks", "seismic_cry_slam_skill_aftershock_damage_+%_final"
RARE4 = {f"t{i}": "rare" for i in range(4)}
LAYOUT = G.Layout(tuple(G.Place(f"t{i}", 10 * i, 0, 1) for i in range(4)))
TWO, ONE = RARE4, {"t0": "rare", "t1": "rare"}  # 23 Power: two uses; 12 Power: one use


def cry(stats=(), rarities=TWO, *, tags=("Melee",), effect="InfernalCryPlayer", quality=0, build=None, enemy=None, scorer=None, **kw):
    s = scorer or tcw.curse_scorer()
    real = s.replay.skill_tags
    s.replay.skill_tags = lambda skill: frozenset(real(skill)) | set(tags)
    rows = tuple(("declared", k, v) for k, v in stats)
    return s.score_warcry(build or tcs.build(), enemy or tcs.bare(), W.Scenario((effect, 20, quality), LAYOUT, rarities, stats=rows, **kw))


# ---------------------------------------------------------------- one path for the gain rows

def test_an_extra_gain_row_is_applied_once():
    s, b, e = tcs.scorer(), tcs.build(), tcs.bare()
    plain = s.score(b, e).damage
    assert s._score(replace(b, extra_gain=(("DamageGainAsFire", 100),)), e).damage == 2 * plain  # three times on the plain merge of the branches
    assert sum(f == "extra_gain" for f in cs.Build.__dataclass_fields__) == 1
    text = Path(cs.__file__).read_text(encoding="utf-8")
    assert text.count("    extra_gain: tuple") == 1


def test_a_warcry_gain_and_an_empowering_gain_are_the_same_rows():
    got = cry(forced=True)
    plain = got.community.damage
    assert got.warcry["empowered_gain"] == [["DamageGainAsFire", 49]]
    assert got.empowered_dps == got.community.rate * plain * F(149, 100)
    out = te.run("ManaTempestPlayer", "Spell", scenario=es.EmpowerScenario(inside_share=1))
    assert out.empowered_damage == out.community.damage * F(140, 100)


def test_an_extra_conversion_takes_what_the_skills_own_conversion_leaves_and_adds_no_damage():
    s, b, e = tcs.scorer(), tcs.build(), tcs.bare()
    plain = s.score(b, e).damage
    turned = replace(b, extra_gain=(("SkillPhysicalDamageConvertToCold", 100),))
    assert s._score(turned, e).damage == plain  # no resistance and no armour here: the type changes, the damage does not
    assert conversion.after_skill([("SkillPhysicalDamageConvertToFire", 60)], turned.extra_gain)[-1] == ("SkillPhysicalDamageConvertToCold", 40)
    out = te.run("IceTippedArrowsPlayer", "Attack", "Barrageable", scenario=es.EmpowerScenario(forced=True))
    assert out.status == "scored" and out.empowered_damage == out.community.damage


def test_the_empowered_damage_increase_is_counted_once_and_a_declared_wording_is_refused():
    base, more = cry(forced=True), cry((("empowered_attack_damage_+%", 50),), forced=True)
    assert more.empowered_dps == base.empowered_dps * F(150, 100)
    worded = replace(tcs.build(), conditions=frozenset({"for Empowered Attacks"}))
    assert "for Empowered Attacks" in cry(build=worded).reasons[0]
    assert "for Empowered Attacks" in te.run("UnleashPlayer", "Spell", "Unleashable", source=worded).reasons[0]


# ---------------------------------------------------------------- whole Empowered uses

def test_the_uses_until_the_count_is_spent_match_a_simulation():
    assert eu.attacks(((3, F(1)),), 0, 50) == ((3, F(1)),)
    assert eu.attacks(((3, F(1)),), 0, 2) == ((2, F(1)),)
    assert eu.attacks(((0, F(1)),), 100, 9) == ((0, F(1)),)
    assert eu.attacks(((2, F(1)),), 100, 9) == ((9, F(1)),)  # never spent: every use the window holds
    rng = random.Random(7)
    for counts, keep, most in ((((2, F(1)),), 40, 6), (((1, F(3, 4)), (4, F(1, 4))), 70, 9), (((5, F(1)),), 20, 200)):
        got = eu.attacks(counts, keep, most)
        assert sum(p for _, p in got) == 1
        total, n = 0, 40000
        for _ in range(n):
            left, r = 0, rng.random()
            for value, p in counts:
                r -= float(p)
                if r < 0:
                    left = value
                    break
            used = 0
            while left and used < most:
                used += 1
                left -= rng.random() * 100 >= keep
            total += used
        assert float(eu.mean(got)) == pytest.approx(total / n, rel=0.015)


def test_the_cycle_is_the_mean_over_the_whole_uses_not_the_cycle_of_the_mean():
    uses = ((1, F(1, 2)), (9, F(1, 2)))
    r = W.rotation(F(1), F(6), uses, F(1))
    assert r["cycle_s"] == (6 + 10) / F(2)  # 1 + 1 waits for the cooldown, 1 + 9 does not; the mean of 5 uses would give 6 s
    assert r["empowered_uses"] == 5 and r["uses_per_cycle"] == 7 and r["empowered_share"] == F(5, 7)


# ---------------------------------------------------------------- a helpful stat never lowers the score, and a use that loses is not made

SWEEPS = {"warcry_cooldown_speed_+%": range(0, 1001, 100), "warcry_speed_+%": range(0, 301, 30), "warcry_empowers_next_x_melee_attacks": range(0, 31, 3),
          "warcry_monster_power_+%": range(0, 401, 25), "chance_to_gain_3_additional_exerted_attacks_%": range(0, 121, 10),
          "chance_for_exerted_attacks_to_not_reduce_count_%": (*range(0, 100, 7), 99, 100, 120), "empowered_attack_damage_+%": range(0, 101, 20)}


@pytest.mark.parametrize("stat", sorted(SWEEPS))
@pytest.mark.parametrize("window", [3.0, 10.0, 60.0])
def test_more_of_a_helpful_warcry_stat_never_lowers_the_score(stat, window):
    enemy, scorer = replace(tcs.bare(), window_s=window), tcw.curse_scorer()
    scorer.replay.skill_tags = (lambda real: lambda skill: frozenset(real(skill)) | {"Melee"})(scorer.replay.skill_tags)
    for speed in (0, 200):  # a use of 0.8 s that does not pay at first, and one of 0.27 s that does
        got = [cry(((stat, v), ("warcry_speed_+%", speed)), enemy=enemy, scorer=scorer, tags=()) for v in SWEEPS[stat]]
        assert all(g.status == "scored" for g in got), [g.reasons for g in got]
        assert all(a.dps <= b.dps for a, b in zip(got, got[1:])), [float(g.dps) for g in got]
        assert not speed or (got[-1].used and got[-1].dps > got[0].dps)


def test_a_warcry_that_loses_damage_is_not_used_unless_it_is_forced():
    lost = cry(rarities=ONE, stats=(("warcry_speed_+%", -60),))  # one Empowered use does not pay two seconds of shouting
    assert lost.status == "scored" and lost.used is False and lost.dps == lost.community.dps
    assert lost.rotation_dps < lost.community.dps
    forced = cry(rarities=ONE, stats=(("warcry_speed_+%", -60),), forced=True)
    assert forced.used and forced.dps == forced.rotation_dps == lost.rotation_dps
    won = cry((("warcry_speed_+%", 100),))
    assert won.used and won.dps == won.rotation_dps > won.community.dps
    assert cry(rarities=None).used is False  # nobody in range


def test_a_count_that_is_never_spent_lasts_for_the_window():
    got = cry((("chance_for_exerted_attacks_to_not_reduce_count_%", 100),))
    w, rate = got.warcry, got.community.rate
    most = int((10 - F(8, 10)) * rate)
    assert got.status == "scored" and w["rotation"]["empowered_uses"] == most and w["rotation"]["empowered_share"] == 1
    assert got.dps == got.empowered_dps * most / rate / w["rotation"]["cycle_s"]


# ---------------------------------------------------------------- what #395 adds to the warcry model

def test_gem_quality_raises_the_warcrys_own_stats():
    s = tcw.curse_scorer()
    s.curse_warcry["skills"]["InfernalCryPlayer"]["quality"] = {"infernal_cry_exerted_attack_all_damage_%_to_gain_as_fire_%": 500}
    assert cry(scorer=s, quality=20).warcry["empowered_gain"] == [["DamageGainAsFire", 59]]  # half a percent per quality
    assert "quality" in cry(quality=-1).reasons[0]


def seismic(own=0):
    s = tcw.curse_scorer()
    row = s.curse_warcry["skills"]["InfernalCryPlayer"]
    stats = {k: v for k, v in row["levels"]["20"]["stats"].items() if "fire" not in k}
    s.curse_warcry["skills"]["SeismicCryPlayer"] = {**row, "empowers": "Slam", "levels": {"20": {**row["levels"]["20"], "stats": {**stats, AFTER: 1, AFTER_FINAL: 20}}}}
    s.curse_warcry["aftershock_final"] = {tcs.build().skill: own} if own else {}
    return s


def test_seismic_cry_adds_an_aftershock_to_its_slams_when_an_enemy_is_heavy_stunned():
    go = lambda s, **kw: cry(scorer=s, effect="SeismicCryPlayer", tags=("Slam",), forced=True, **kw)  # noqa: E731
    assert "Heavy Stunned" in go(seismic()).reasons[0]
    got = go(seismic(), heavy_stunned=True)
    assert got.empowered_dps == got.community.dps * F(220, 100)  # the slam and an aftershock with 20% more
    slow = go(seismic(-70), heavy_stunned=True)  # a slam whose aftershocks deal 70% less by its own text
    assert slow.empowered_dps == slow.community.dps * (1 + F(30, 100) * F(120, 100))


def test_a_warcry_whose_text_names_any_attack_empowers_a_ranged_one():
    s = tcw.curse_scorer()
    assert "Melee" in cry(scorer=s, tags=()).reasons[0]
    s.curse_warcry["skills"]["InfernalCryPlayer"]["any_attack"] = True
    assert cry(scorer=s, tags=()).status == "scored"


# ---------------------------------------------------------------- the skills that are no warcries

def test_a_warcry_is_scored_by_the_warcry_model_only():
    assert "score_warcry" in te.run("InfernalCryPlayer", "Attack", "Melee").reasons[0]


@pytest.mark.parametrize("stat", ["cannot_be_empowered_by_warcries", "cannot_use_warcries", "warcries_bypass_cooldown", "warcry_speed_+%",
                                  "warcry_cooldown_speed_+%", "warcry_empowers_next_x_melee_attacks"])
def test_the_warcry_stats_of_a_build_do_not_touch_another_empowering_skill(stat):
    from pob2opt.combat import empower as emp
    for skill in ("BarragePlayer", "UnleashPlayer", "MantraOfDestructionPlayer", "IceTippedArrowsPlayer"):
        assert emp.plan(te.snapshot(), skill, 1, stats=(("item", stat, 50),)) == emp.plan(te.snapshot(), skill, 1)
    banned = cry(((W.UNUSABLE, 1),))
    assert "cannot use warcries" in banned.reasons[0]
    s = tcw.curse_scorer()
    s.curse_warcry["cannot_be_empowered"] = [tcs.build().skill]
    assert "cannot be empowered" in cry(scorer=s).reasons[0]
    assert cry(((W.BYPASS, 1),)).warcry["cooldown_us"] == 0


def test_an_empowering_skill_that_loses_damage_is_not_used_unless_it_is_forced():
    lost = te.run("IceTippedArrowsPlayer", "Attack", "Barrageable")  # no armour: the conversion gains nothing, the use costs time
    assert lost.status == "scored" and lost.used is False and lost.dps == lost.community.dps > lost.rotation_dps
    forced = te.run("IceTippedArrowsPlayer", "Attack", "Barrageable", scenario=es.EmpowerScenario(forced=True))
    assert forced.used and forced.dps == lost.rotation_dps
    assert te.run("UnleashPlayer", "Spell", "Unleashable").used


@pytest.mark.parametrize("skill", ["BarragePlayer", "UnleashPlayer", "IceTippedArrowsPlayer"])
def test_more_cooldown_recovery_never_lowers_an_empowered_score(skill):
    from pob2opt.combat import empower as emp
    mean = []
    for r in (0, 50, 100, 300, 1000, 5000):
        p = emp.plan(te.snapshot(), skill, 1, recovery_increase=r)
        c = emp.cycle(p, F(1), F(1), 5, F(10), 1000)
        assert c.empowered == p.count  # never clipped by the cooldown
        mean.append((c.empowered * 3 + c.plain) / c.seconds)
    assert mean == sorted(mean)
