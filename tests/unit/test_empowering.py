"""Empowering skills (#329): the client projection, the rules, the cycle and the scored build. Synthetic snapshots only; the client run is
in docs/evidence/EMPOWERING/README.md."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402

from pob2opt.catalog import empowering as em  # noqa: E402
from pob2opt.combat import conversion, empower as emp, empower_claims as claims  # noqa: E402
from pob2opt.evaluation import empower_score as es  # noqa: E402

FIRE = "infernal_cry_exerted_attack_all_damage_%_to_gain_as_fire_%"


def entry(types, constants=None, levels=None, implicit=(), cooldown=None, quality=None, cast_ms=800):
    return {"types": list(types), "cast_ms": cast_ms, "levels": [1], "cooldown": {"1": cooldown} if cooldown else {}, "quality": quality or {},
            "parts": [{"set": "set", "constants": dict(constants or {}), "implicit": list(implicit), "levels": dict(levels or {})}]}


def snapshot():
    cry = {emp.PER_POWER: 10, emp.POWER_CAP: 50}
    return {"schema": em.SCHEMA, "power": {"Normal": 1, "Magic": 2, "Rare": 5, "Unique": 20, "average": 1}, "repeat_time_percent": 5,
            "aftershock_final": {"slow": -70}, "effects": {
                "InfernalCryPlayer": entry(["Warcry"], cry, {FIRE: {"1": 30}}, [emp.MINIMUM], [8000, 1], {FIRE: 500}),
                "SeismicCryPlayer": entry(["Warcry"], {**cry, "seismic_cry_slam_skill_additional_aftershocks": 1}, None, [emp.MINIMUM], [8000, 1],
                                          {"seismic_cry_slam_skill_aftershock_damage_+%_final": 500}),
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
                                                   {"mantra_of_destruction_grant_all_damage_%_to_gain_as_chaos_with_attacks": {"1": 50}}, (), None,
                                                   {"active_skill_required_number_of_combo_stacks": -50}, 600),
                "ManaTempestPlayer": entry(["Spell"], None, {"non_skill_base_all_damage_%_to_gain_as_lightning_with_spells_from_buff": {"1": 40}}, (),
                                           [1000, 1], None, 600)}}


def stats(**kw):
    names = {"power": emp.MORE_POWER, "attacks": emp.MORE_ATTACKS, "keep": emp.KEEP_COUNT, "speed": emp.WARCRY_SPEED, "recovery": emp.WARCRY_RECOVERY,
             "three": emp.THREE_MORE, "skill": emp.SKILL_SPEED, "cast": emp.CAST_SPEED}
    return tuple(("node", names[k], v) for k, v in kw.items())


def test_a_warcry_empowers_by_the_power_it_counts():
    count = lambda power, inc=0, minimum=True, cap=50: emp.counted(10, cap, power, minimum, inc)  # noqa: E731
    assert [count(p) for p in (0, 1, 9, 10, 19, 20, 50, 200)] == [0, 1, 1, 1, 1, 2, 5, 5]
    assert count(1, minimum=False) == 0
    assert count(19, 10) == 2  # 20.9 Power
    assert count(200, cap=0) == 20


def test_the_plan_of_a_warcry_reads_the_builds_modifiers_and_quality():
    p = emp.plan(snapshot(), "InfernalCryPlayer", 1, quality=20, power=20)
    assert (p.count, p.gain, p.use_ms, p.recovery, p.cooldown_ms) == (2, (("DamageGainAsFire", 40),), 800, 100, 8000)
    p = emp.plan(snapshot(), "InfernalCryPlayer", 1, power=20, stats=stats(attacks=1, keep=50, speed=40, skill=20, cast=99, recovery=25))
    assert (p.count, p.use_ms, p.recovery) == (6, 500, 125)  # (2 + 1) uses, half of them not counted
    assert emp.plan(snapshot(), "InfernalCryPlayer", 1, power=0, stats=stats(attacks=1)).count == 1  # nobody in range: only the added one
    assert emp.plan(snapshot(), "InfernalCryPlayer", 1, power=20, stats=stats(three=25)).count == F(11, 4)
    assert emp.plan(snapshot(), "InfernalCryPlayer", 1, stats=stats(keep=100)).count is None
    # cast speed is for the Spells, warcry speed is not
    assert emp.plan(snapshot(), "UnleashPlayer", 1, stats=stats(cast=50, speed=900)).use_ms == 500


def test_what_has_no_rule_is_refused_with_a_reason():
    with pytest.raises(ValueError, match="Glory"):
        emp.plan(snapshot(), "AncestralCryPlayer", 1)
    with pytest.raises(ValueError, match="no rule"):
        emp.plan(snapshot(), "FireballPlayer", 1)
    with pytest.raises(ValueError, match="no gem level 2"):
        emp.plan(snapshot(), "UnleashPlayer", 2)
    assert not set(emp.RULES) & set(emp.REFUSED)


def test_the_cycle_of_a_warcry():
    p = emp.plan(snapshot(), "InfernalCryPlayer", 1, power=20)
    c = emp.cycle(p, F(1), F(1), 5)
    assert c.seconds == F(8019, 1000)  # 8 s, up to the server tick
    assert (c.empowered, c.plain) == (2, F(8019, 1000) - F(8, 10) - 2)
    slow = emp.cycle(p, F(5), F(1), 5)  # fewer uses than it Empowers
    assert slow.empowered == (F(8019, 1000) - F(8, 10)) / 5 and slow.plain == 0


def test_barrage_and_unleash_wait_for_the_time_of_the_use_they_repeat():
    p = emp.plan(snapshot(), "BarragePlayer", 1, quality=20)
    assert (p.repeats, p.repeat_pct) == (2, 55)
    c = emp.cycle(p, F(1), F(1), 5)
    assert c.seconds == F(6006, 1000)  # 2 s + 400% of 1 s
    assert c.plain == F(6006, 1000) - F(7, 10) - F(11, 10)  # two Repeats: the use takes 10% longer
    assert emp.cycle(p, F(20), F(1), 5).seconds == F(30030, 1000)  # at most 30 s
    assert emp.cycle(emp.plan(snapshot(), "UnleashPlayer", 1), F(7, 10), F(1), 5).seconds == F(8019, 1000)


def test_combo_is_built_by_strikes_that_hit():
    p = emp.plan(snapshot(), "MantraOfDestructionPlayer", 1)
    c = emp.cycle(p, F(1, 2), F(4, 5), 5)  # 8 Combo in 10 Strikes, one of them Empowered
    assert (c.seconds, c.empowered, c.plain) == (F(6, 10) + 5, 1, 9)
    assert emp.cycle(emp.plan(snapshot(), "MantraOfDestructionPlayer", 1, quality=20), F(1, 2), F(1), 5).plain == 6  # 7 Combo
    with pytest.raises(ValueError, match="never hits"):
        emp.cycle(p, F(1), 0, 5)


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
    assert out.dps == (c.empowered * plain.damage * 3 + c.plain * plain.damage) / c.seconds
    assert out.empowered_share == c.empowered / (c.empowered + c.plain)


def test_what_a_skill_cannot_empower_is_refused():
    assert "cannot Empower" in run("UnleashPlayer").reasons[0]
    assert "cannot Empower" in run("UnleashPlayer", "Spell", "Unleashable", "Cooldown").reasons[0]
    assert "cannot Empower" in run("InfernalCryPlayer").reasons[0]
    assert "Quarterstaff" in run("MantraOfDestructionPlayer", "Attack", "Strike").reasons[0]
    assert "Heavy Stunned" in run("SeismicCryPlayer", "Attack", "Slam").reasons[0]
    assert "afterimages" in run("EchoingStrikesPlayer").reasons[0]


def test_a_sustained_effect_takes_the_declared_share_of_uses():
    assert "inside_share" in run("ManaTempestPlayer", "Spell").reasons[0]
    half, full = (run("ManaTempestPlayer", "Spell", scenario=es.EmpowerScenario(inside_share=x)) for x in ("0.5", 1))
    assert full.dps == full.community.rate * full.empowered_damage and full.declared
    assert half.dps == (full.dps + full.community.dps) / 2 and full.empowered_damage > full.community.damage
    assert "0 to 1" in run("ManaTempestPlayer", "Spell", scenario=es.EmpowerScenario(inside_share=2)).reasons[0]


def test_every_claimed_stat_is_one_the_rules_name():
    got = claims.modeled(snapshot())
    assert got["skills"]["InfernalCryPlayer"] == {s: ["modeled", ""] for s in (FIRE, emp.PER_POWER, emp.POWER_CAP, emp.MINIMUM)}
    assert {v[0] for v in got["skills"]["SeismicCryPlayer"].values()} == {v[0] for v in got["skills"]["ManaTempestPlayer"].values()} == {"modeled_declared"}
    assert "empowered_barrage_maximum_cooldown_ms" not in got["skills"]["BarragePlayer"] and emp.LASTS not in got["skills"]["BarragePlayer"]
    assert set(got["mods"]) == set(emp.MODS) and {v[0] for v in got["mods"].values()} == {"partial"}


# ---------------------------------------------------------------- the client projection

def tables():
    names = ["cost", "flag", em.AFTERSHOCK]
    text = ("Monster Power is a number.\r\n\r\nNormal: 1\r\nMagic: 2\r\nRare: 5\r\n\r\nUnique monsters always have 20 Power.\r\n"
            "An average monster has a Power of 1.")
    sets = [{"Id": "S", "ImplicitStats": [1], "ConstantStats": [0], "ConstantStatsValues": [7]},
            {"Id": "Q", "ImplicitStats": [], "ConstantStats": [2], "ConstantStatsValues": [-70]}]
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
            "KeywordPopups": [{"Id": "Power", "Definition": text}, {"Id": "Repeat", "Definition": "Skills take 5% longer to perform for each time they [Repeat|Repeat]."},
                              {"Id": "Aftershock", "Definition": "If not otherwise specified, the [Aftershock|Aftershock] will deal the same damage as the initial impact, in the same area."}]}


def test_projection_keeps_the_empowering_gem_skills_and_the_rule_texts():
    got = em.project(tables())
    assert list(got["effects"]) == ["Cry"]
    assert got["effects"]["Cry"] == entry([em.EMPOWERS], {"cost": 7}, {"cost": {"1": 9}}, ["flag"], [8000, 1], {"cost": 500}) | {
        "parts": [{"set": "S", "constants": {"cost": 7}, "implicit": ["flag"], "levels": {"cost": {"1": 9}}}]}
    assert (got["power"]["Unique"], got["repeat_time_percent"], got["aftershock_final"]) == (20, 5, {"Slam": -70})
    changed = tables()
    changed["KeywordPopups"][1]["Definition"] = "Skills Repeat."
    with pytest.raises(ValueError, match="changed"):
        em.project(changed)
