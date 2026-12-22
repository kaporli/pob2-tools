"""Empowering skills (#329): the client projection, the rules, the cycle and the scored build. Synthetic snapshots only; the client run is
in docs/evidence/EMPOWERING/README.md."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402

from pob2opt.catalog import empowering as em  # noqa: E402
from pob2opt.combat import conversion, empower as emp, empower_claims as claims, warcries  # noqa: E402
from pob2opt.evaluation import empower_score as es  # noqa: E402

CHAOS = "mantra_of_destruction_grant_all_damage_%_to_gain_as_chaos_with_attacks"


def entry(types, constants=None, levels=None, implicit=(), cooldown=None, quality=None, cast_ms=800):
    return {"types": list(types), "cast_ms": cast_ms, "levels": [1], "cooldown": {"1": cooldown} if cooldown else {}, "quality": quality or {},
            "parts": [{"set": "set", "constants": dict(constants or {}), "implicit": list(implicit), "levels": dict(levels or {})}]}


def snapshot():
    return {"schema": em.SCHEMA, "repeat_time_percent": 5, "effects": {
                "InfernalCryPlayer": entry(["Warcry"], None, None, (), [8000, 1]),
                "BarragePlayer": entry(["Spell"], {"empower_barrage_base_number_of_barrage_repeats": 2, emp.LASTS: 5000,
                                                   "empower_barrage_damage_-%_final_with_repeated_projectiles": 50,
                                                   "empowered_barrage_maximum_cooldown_ms": 30000},
                                       {"empower_barrage_cooldown_%_of_attack_time": {"1": 400}}, (), [2000, 1],
                                       {"empower_barrage_damage_-%_final_with_repeated_projectiles": -250}, 700),
                "UnleashPlayer": entry(["Spell"], {"staff_unleash_number_of_seals_for_next_skill": 2, emp.LASTS: 4000},
                                       {"staff_unleash_cooldown_%_of_cast_time": {"1": 1000}}, (), [1000, 1], None, 750),
                "IceTippedArrowsPlayer": entry(["Spell"], {"shearing_bolts_number_of_empowered_attacks": 4, emp.LASTS: 20000,
                                                           "shearing_bolts_non_skill_base_physical_damage_%_to_convert_to_cold": 100},
                                               None, (), [12000, 1], None, 700),
                "MantraOfDestructionPlayer": entry(["Spell"], {"active_skill_required_number_of_combo_stacks": 8, "skill_empowers_next_x_melee_attacks": 1},
                                                   {CHAOS: {"1": 50}}, (), None,
                                                   {"active_skill_required_number_of_combo_stacks": -50, CHAOS: 500}, 600),
                "ManaTempestPlayer": entry(["Spell"], None, {"non_skill_base_all_damage_%_to_gain_as_lightning_with_spells_from_buff": {"1": 40}}, (),
                                           [1000, 1], None, 600)}}


def stats(**kw):
    names = {"keep": warcries.KEEP, "skill": emp.SKILL_SPEED, "cast": emp.CAST_SPEED}
    return tuple(("node", names[k], v) for k, v in kw.items())


def turn(p, use_s, hit_p=F(1), window=F(60), action_ms=None):
    return emp.cycle(p, use_s, hit_p, 5, window, use_s * 1000 if action_ms is None else action_ms)


def test_the_plan_reads_the_builds_modifiers_and_quality():
    p = emp.plan(snapshot(), "MantraOfDestructionPlayer", 1, quality=20)
    assert (p.count, p.gain, p.use_ms, p.recovery, p.cooldown_ms, p.combo) == (1, (("DamageGainAsChaos", 60),), 600, 100, 0, 7)
    p = emp.plan(snapshot(), "IceTippedArrowsPlayer", 1, stats=stats(keep=50, skill=40, cast=35), recovery_increase=25)
    assert (p.count, p.keep, p.use_ms, p.recovery, p.lasts_ms) == (4, 50, 400, 125, 20000)
    assert emp.plan(snapshot(), "UnleashPlayer", 1, stats=stats(keep=50)).keep == 0  # an Empowered Spell is no Empowered Attack
    with pytest.raises(ValueError, match="quality"):
        emp.plan(snapshot(), "UnleashPlayer", 1, quality=-1)


def test_what_has_no_rule_is_refused_with_a_reason():
    with pytest.raises(ValueError, match="score_warcry"):
        emp.plan(snapshot(), "InfernalCryPlayer", 1)
    snap = snapshot()
    snap["effects"]["EchoingStrikesPlayer"] = entry(["Attack"])
    with pytest.raises(ValueError, match="afterimages"):
        emp.plan(snap, "EchoingStrikesPlayer", 1)
    with pytest.raises(ValueError, match="no rule"):
        emp.plan(snapshot(), "FireballPlayer", 1)
    with pytest.raises(ValueError, match="no gem level 2"):
        emp.plan(snapshot(), "UnleashPlayer", 2)
    assert not set(emp.RULES) & set(emp.REFUSED)


def test_the_cycle_holds_all_its_empowered_uses():
    p = emp.plan(snapshot(), "IceTippedArrowsPlayer", 1)
    c = turn(p, F(1))
    assert c.seconds == F(12012, 1000)  # 12 s, up to the server tick
    assert (c.empowered, c.plain) == (4, F(12012, 1000) - F(7, 10) - 4)
    slow = turn(p, F(4))  # four uses take longer than the cooldown: the cycle waits for them
    assert (slow.seconds, slow.empowered, slow.plain) == (F(7, 10) + 16, 4, 0)


def test_the_empowerment_ends_with_its_time_and_the_window():
    p = emp.plan(snapshot(), "IceTippedArrowsPlayer", 1)  # 20 s
    assert [turn(p, F(s)).empowered for s in (5, 7, 10, 20, 30)] == [4, 3, 2, 1, 1]  # the uses that start before it ends
    kept = emp.plan(snapshot(), "IceTippedArrowsPlayer", 1, stats=stats(keep=100))
    assert turn(kept, F(1)).empowered == 20 and turn(kept, F(1), window=F(10)).empowered == 9  # 9.3 s are left for whole uses
    half = turn(emp.plan(snapshot(), "IceTippedArrowsPlayer", 1, stats=stats(keep=50)), F(1))
    assert float(half.empowered) == pytest.approx(8, rel=0.01) and half.plain > 0


def test_barrage_and_unleash_wait_for_the_time_of_the_use_they_repeat():
    p = emp.plan(snapshot(), "BarragePlayer", 1, quality=20)
    assert (p.repeats, p.repeat_pct) == (2, 55)
    c = turn(p, F(1))
    assert c.seconds == F(6006, 1000)  # 2 s + 400% of 1 s
    assert c.plain == F(6006, 1000) - F(7, 10) - F(11, 10)  # two Repeats: the use takes 10% longer
    assert turn(p, F(20)).seconds == F(30030, 1000)  # at most 30 s
    assert turn(emp.plan(snapshot(), "UnleashPlayer", 1), F(7, 10)).seconds == F(8019, 1000)
    waits = turn(p, F(3), action_ms=1000)  # a skill with a cooldown of 3 s: its attack time counts, not the time between two uses
    assert waits.seconds == F(6006, 1000)


def test_combo_is_built_by_strikes_that_hit():
    p = emp.plan(snapshot(), "MantraOfDestructionPlayer", 1)
    c = turn(p, F(1, 2), F(4, 5))  # 8 Combo in 10 Strikes, one of them Empowered
    assert (c.seconds, c.empowered, c.plain) == (F(6, 10) + 5, 1, 9)
    assert turn(emp.plan(snapshot(), "MantraOfDestructionPlayer", 1, quality=20), F(1, 2)).plain == 6  # 7 Combo
    with pytest.raises(ValueError, match="never hits"):
        turn(p, F(1), 0)


def test_a_later_conversion_takes_what_the_skills_own_leaves():
    own = [("SkillPhysicalDamageConvertToFire", 60)]
    late = (("SkillPhysicalDamageConvertToCold", 100), ("DamageGainAsFire", 10))
    assert conversion.after_skill(own, late) == own + [("SkillPhysicalDamageConvertToCold", 40), ("DamageGainAsFire", 10)]
    with pytest.raises(ValueError, match="keystone"):
        conversion.after_skill(own, late, True)
    with pytest.raises(ValueError, match="fractional"):
        conversion.after_skill([("SkillPhysicalDamageConvertToFire", 33)], (("SkillPhysicalDamageConvertToCold", 50),))


# ---------------------------------------------------------------- the scored build

def scorer(*types):
    s = tcs.scorer()
    real = s.replay.skill_tags
    s.replay.skill_tags = lambda skill: frozenset(real(skill)) | set(types)
    return s


def run(skill, *types, scenario=es.EmpowerScenario(), source=None, snap=None, **kw):
    return es.score_empowered(scorer(*types), snap or snapshot(), source or tcs.build(), es.EmpoweringSkill(skill, 1, **kw), tcs.bare(), scenario)


def test_the_plain_score_is_untouched_and_the_mean_of_the_cycle_is_the_dps():
    plain = tcs.scorer().score(tcs.build(), tcs.bare())
    out = run("UnleashPlayer", "Spell", "Unleashable")
    assert out.status == "scored", out.reasons
    assert out.community == plain and not out.declared
    assert out.empowered_damage == plain.damage * 3  # the use and two full Repeats
    c = out.cycle
    assert out.used and out.dps == out.rotation_dps == (c.empowered * plain.damage * 3 + c.plain * plain.damage) / c.seconds
    assert out.empowered_share == c.empowered / (c.empowered + c.plain)


def test_what_a_skill_cannot_empower_is_refused():
    assert "cannot Empower" in run("UnleashPlayer").reasons[0]
    assert "cannot Empower" in run("UnleashPlayer", "Spell", "Unleashable", "Cooldown").reasons[0]
    assert "Quarterstaff" in run("MantraOfDestructionPlayer", "Attack", "Strike").reasons[0]


def test_a_sustained_effect_takes_the_declared_share_of_uses():
    assert "inside_share" in run("ManaTempestPlayer", "Spell").reasons[0]
    half, full = (run("ManaTempestPlayer", "Spell", scenario=es.EmpowerScenario(inside_share=x)) for x in ("0.5", 1))
    assert full.dps == full.community.rate * full.empowered_damage and full.declared
    assert half.dps == (full.dps + full.community.dps) / 2 and full.empowered_damage > full.community.damage
    assert "0 to 1" in run("ManaTempestPlayer", "Spell", scenario=es.EmpowerScenario(inside_share=2)).reasons[0]


def test_the_added_cooldown_reads_the_attack_or_cast_time():
    """The client multiplies the percent with the skill's own time in ms (0x1cade50, 0x15f9820)."""
    out, s, probe = run("UnleashPlayer", "Spell", "Unleashable"), tcs.scorer(), {}
    s._score(tcs.build(), tcs.bare(), probe)
    ms = F(probe["bound"].duration_us, 1000 * probe["bound"].strikes)
    assert out.cycle.seconds == F(emp.trd._tick(1000 + int(ms) * 10, 100), 10 ** 6)


def test_every_claimed_stat_is_one_the_rules_name():
    got = claims.modeled(snapshot())["skills"]
    assert got["MantraOfDestructionPlayer"] == {s: ["modeled", ""] for s in (CHAOS, "active_skill_required_number_of_combo_stacks", "skill_empowers_next_x_melee_attacks")}
    assert {v[0] for v in got["ManaTempestPlayer"].values()} == {"modeled_declared"}
    assert "empowered_barrage_maximum_cooldown_ms" not in got["BarragePlayer"] and emp.LASTS not in got["BarragePlayer"]
    assert "InfernalCryPlayer" not in got  # `warcries.skill_claims`


# ---------------------------------------------------------------- the client projection

def tables():
    names = ["cost", "flag"]
    sets = [{"Id": "S", "ImplicitStats": [1], "ConstantStats": [0], "ConstantStatsValues": [7]},
            {"Id": "Q", "ImplicitStats": [], "ConstantStats": [], "ConstantStatsValues": []}]
    effect = {"IsSupport": False, "AdditionalStatSets": [], "CastTime": 800, "AllowedActiveSkillTypes": [], "ExcludedActiveSkillTypes": []}
    return {"Stats": [{"Id": n} for n in names], "ActiveSkillType": [{"Id": em.EMPOWERS}, {"Id": "Slam"}],
            "ActiveSkills": [{"Id": "a", "ActiveSkillTypes": [0]}, {"Id": "b", "ActiveSkillTypes": [1]}],
            "GrantedEffects": [{**effect, "Id": "Cry", "StatSet": 0, "ActiveSkill": 0}, {**effect, "Id": "Slam", "StatSet": 1, "ActiveSkill": 1},
                               {**effect, "Id": "Loose", "StatSet": 0, "ActiveSkill": 0}],
            "GrantedEffectStatSets": sets, "GemEffects": [{"Id": "g", "GrantedEffect": 0, "AdditionalGrantedEffects": [1]}],
            "GrantedEffectStatSetsPerLevel": [{"StatSet": 0, "GemLevel": 1, "FloatStats": [0], "BaseResolvedValues": [9], "AdditionalStats": [],
                                               "AdditionalStatsValues": []}],
            "GrantedEffectsPerLevel": [{"GrantedEffect": 0, "Level": 1, "Cooldown": 8000, "StoredUses": 1}],
            "GrantedEffectQualityStats": [{"GrantedEffect": 0, "Stats": [0], "StatsValuesPermille": [500]}],
            "KeywordPopups": [{"Id": "Repeat", "Definition": "Skills take 5% longer to perform for each time they [Repeat|Repeat]."}]}


def test_projection_keeps_the_empowering_gem_skills_and_the_rule_texts():
    got = em.project(tables())
    assert list(got["effects"]) == ["Cry"]
    assert got["effects"]["Cry"] == entry([em.EMPOWERS], {"cost": 7}, {"cost": {"1": 9}}, ["flag"], [8000, 1], {"cost": 500}) | {
        "parts": [{"set": "S", "constants": {"cost": 7}, "implicit": ["flag"], "levels": {"cost": {"1": 9}}}]}
    assert got["repeat_time_percent"] == 5
    changed = tables()
    changed["KeywordPopups"][0]["Definition"] = "Skills Repeat."
    with pytest.raises(ValueError, match="changed"):
        em.project(changed)
