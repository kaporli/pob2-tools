"""Curses and warcries (#368, opt-in): the snapshot, the client's delay, duration, Power and empowered-count rules, the curse plan, the warcry
rotation and `ClientScorer.score_curses` / `score_warcry`. Synthetic client tables; expected values stated in each test."""
import copy
import itertools
import random
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_skill_buffs as tsb  # noqa: E402
from test_client_score import bare, build, scorer  # noqa: E402

from pob2opt.catalog import curse_warcry as cw  # noqa: E402
from pob2opt.catalog import stat_text  # noqa: E402
from pob2opt.combat import buffs as B  # noqa: E402
from pob2opt.combat import curses as C  # noqa: E402
from pob2opt.combat import geometry as G  # noqa: E402
from pob2opt.combat import warcries as W  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

POPUPS = {  # only the fragments the parser matches, the rest is ours
    "Warcry": "A shout sums enemy [Power], then helps subsequent Melee [Attack|Attacks].",
    "Power": "By rarity.\r\nNormal: 1\r\nMagic: 2\r\nRare: 5\r\n\r\nUnique monsters always have 20 Power. Players have one.",
    "Slow": "They are multiplicative.\r\n15% less for Magic\r\n30% less for Rare\r\n50% less for Unique\r\nThe floor: never below 25% of it.",
    "Intimidate": "The target has 10% increased damage taken, and has 10% reduced damage dealt.",
    "Curse": tsb.POPUPS["Curse"],
    "CriticalWeakness": "Per stack +1% to [TotalPlus|Total] [Critical|Critical Hit] Chance. They stack up to 10. One lasts for 8 seconds.",
}
CRY_CSD = '''description
	2 warcry_empowers_per_X_monster_power warcry_empowers_per_X_monster_power_mp_cap
	3
		# # table_only "table line {0} ({1})"
		1 # "one [Attack] per point,\\nat most {1}"
		# # "one [Attack] per {0} points,\\nat most {1}"
'''
STATS = ["curse_delay_duration_ms", "base_skill_effect_duration", "base_skill_buff_total_armour_-_to_grant", PER := "warcry_empowers_per_X_monster_power",
         "warcry_empowers_per_X_monster_power_mp_cap", "active_skill_base_area_of_effect_radius", "cannot_be_empowered_by_warcries",
         "infernal_cry_exerted_attack_all_damage_%_to_gain_as_fire_%"]
TYPES = ["Spell", "AppliesCurse", "Warcry", "Attack", "Melee"]


def tables():
    ix = {n: i for i, n in enumerate(STATS)}
    sets = [{"Id": "VulnerabilityPlayer", "ImplicitStats": [], "ConstantStats": [ix["curse_delay_duration_ms"]], "ConstantStatsValues": [1500]},
            {"Id": "InfernalCryPlayer", "ImplicitStats": [], "ConstantStats": [ix[PER], ix["warcry_empowers_per_X_monster_power_mp_cap"],
                                                                                ix["active_skill_base_area_of_effect_radius"]],
             "ConstantStatsValues": [10, 50, 40]},
            {"Id": "ShieldPlayer", "ImplicitStats": [ix["cannot_be_empowered_by_warcries"]], "ConstantStats": [], "ConstantStatsValues": []}]
    per = [{"StatSet": 0, "GemLevel": 20, "AdditionalStats": [ix["base_skill_effect_duration"], ix["base_skill_buff_total_armour_-_to_grant"]],
            "AdditionalStatsValues": [9000, 19210], "FloatStats": [], "FloatStatsValues": []},
           {"StatSet": 1, "GemLevel": 20, "AdditionalStats": [ix["infernal_cry_exerted_attack_all_damage_%_to_gain_as_fire_%"]],
            "AdditionalStatsValues": [49], "FloatStats": [], "FloatStatsValues": []}]
    ge = [{"Id": "VulnerabilityPlayer", "IsSupport": False, "StatSet": 0, "AdditionalStatSets": [], "ActiveSkill": 0, "CastTime": 700},
          {"Id": "InfernalCryPlayer", "IsSupport": False, "StatSet": 1, "AdditionalStatSets": [], "ActiveSkill": 1, "CastTime": 800},
          {"Id": "ShieldPlayer", "IsSupport": False, "StatSet": 2, "AdditionalStatSets": [], "ActiveSkill": 2, "CastTime": 1000}]
    gel = [{"GrantedEffect": 1, "Level": 20, "Cooldown": 8000, "StoredUses": 1}]
    t = lambda *n: [TYPES.index(x) for x in n]  # noqa: E731
    active = [{"Id": "vuln", "DisplayedName": "Vulnerability", "ActiveSkillTypes": t("Spell", "AppliesCurse"), "StatDescription": "vuln.csd", "Description": ""},
              {"Id": "cry", "DisplayedName": "Infernal Cry", "ActiveSkillTypes": t("Warcry"), "StatDescription": "cry.csd",
               "Description": "[Empowered|Empowering] subsequent [Melee|Melee] [Attack|Attacks]"},
              {"Id": "shield", "DisplayedName": "Shield", "ActiveSkillTypes": t("Attack", "Melee"), "StatDescription": "shield.csd", "Description": ""}]
    return {"Stats": [{"Id": n} for n in STATS], "ActiveSkillType": [{"Id": n} for n in TYPES], "GrantedEffects": ge,
            "GrantedEffectQualityStats": [{"GrantedEffect": 1, "Stats": [ix[PER]], "StatsValuesPermille": [-50]}],
            "GrantedEffectsPerLevel": gel, "GrantedEffectStatSets": sets, "GrantedEffectStatSetsPerLevel": per, "ActiveSkills": active}


def texts():
    return {"cry.csd": {s: e for s, e in stat_text.parse_csd(CRY_CSD).items() if e}}


# ---------------------------------------------------------------- the snapshot

def test_the_snapshot_keeps_curse_and_warcry_skills_with_their_levels_cast_time_and_cooldown():
    snap = cw.build(tables(), texts(), POPUPS)
    assert sorted(snap["skills"]) == ["InfernalCryPlayer", "VulnerabilityPlayer"]
    vuln = snap["skills"]["VulnerabilityPlayer"]
    assert vuln["cast_ms"] == 700 and vuln["levels"]["20"]["stats"] == {"curse_delay_duration_ms": 1500, "base_skill_effect_duration": 9000,
                                                                          "base_skill_buff_total_armour_-_to_grant": 19210}
    cry = snap["skills"]["InfernalCryPlayer"]
    assert cry["levels"]["20"]["cooldown_ms"] == 8000 and cry["levels"]["20"]["stored_uses"] == 1 and cry["empowers"] == "Attack"
    assert cry["quality"] == {PER: -50} and cry["any_attack"] is False and snap["aftershock_final"] == {}
    assert cw.any_attack("[Empowered|Empowering] subsequent [Attack|Attacks]")
    assert snap["cannot_be_empowered"] == ["ShieldPlayer"]  # an implicit stat of the skill's stat set
    assert snap["power"] == {"normal": 1, "magic": 2, "rare": 5, "unique": 20}
    assert snap["warcry"] == {"counts": "Power", "empowers": "Melee"}
    assert snap["slow"] == {"less_magic_percent": 15, "less_rare_percent": 30, "less_unique_percent": 50, "floor_percent_of_base_speed": 25}
    assert cw.load(snap, content_hash(snap)) is snap
    with pytest.raises(ValueError, match="stale"):
        cw.load({**snap, "power": {}}, content_hash(snap))


def test_a_changed_keyword_text_refuses_the_snapshot():
    for key, old, new in (("Power", "Rare: 5", "Rare 5"), ("Warcry", "subsequent Melee", "next"), ("Slow", "below 25%", "under 25%")):
        with pytest.raises(ValueError, match=key):
            cw.build(tables(), texts(), {**POPUPS, key: POPUPS[key].replace(old, new)})


# ---------------------------------------------------------------- curse rules of the executable

def test_curse_delay_is_the_base_times_the_increases_and_finals_rounded_half_away():
    assert C.delay_ms(1500, []) == (1500, [])
    rows = [("passive:1", "curse_delay_+%", -20), ("item:x", "base_curse_delay_+%", -10)]
    assert C.delay_ms(1500, rows)[0] == 1050                                         # 1500 x 0.7
    focus = rows + [("support:f", "support_focus_curse_curse_delay_+%_final", -50)]
    assert C.delay_ms(1500, focus)[0] == 525                                         # 1050 x 0.5
    assert C.delay_ms(1500, [("passive:2", "keystone_hex_master", 1)])[0] == 3000     # 100% more: double
    assert C.delay_ms(1500, [("passive:3", "curse_delay_+%", -200)])[0] == 0          # the factor stops at 0
    assert C.delay_ms(1500, [("item:u", "unique_no_curse_delay", 1)])[0] == 0
    low = [("item:l", "no_curse_delay_while_on_low_mana", 1)]
    assert C.delay_ms(1500, low)[0] == 1500 and C.delay_ms(1500, low, on_low_mana=True)[0] == 0
    assert C.delay_ms(1001, [("p", "curse_delay_+%", -50)])[0] == 501                 # 500.5 rounds half away


def test_curse_duration_adds_the_increases_and_multiplies_the_finals():
    rows = [("passive:1", "base_curse_duration_+%", 30), ("item:x", "curse_skill_effect_duration_+%", 20)]
    assert C.duration_ms(9000, rows)[0] == 13500
    doom = rows + [("support:d", "support_impending_doom_curse_duration_+%_final", -20)]
    assert C.duration_ms(9000, doom)[0] == 10800                                     # 13500 x 0.8
    assert C.duration_ms(9000, [("p", "skill_effect_duration_+%", -200)])[0] == 90      # that sum stops at -99%
    assert C.duration_ms(9000, [("p", "base_curse_duration_+%", -100)])[0] == 0         # this one is added after the floor
    assert C.duration_ms(9000, [("p", "skill_effect_duration_+%", -200), ("q", "base_curse_duration_+%", 49)])[0] == 4500  # -99 + 49
    assert C.duration_ms(9000, [("p", "buff_duration_+%", 10), ("q", "skill_effect_and_damaging_ailment_duration_+%", 10)])[0] == 10800
    assert C.duration_ms(9000, rows, aura=True) == (0, [])                            # an aura holds the curse
    assert C.cast_us(700, 0) == 700_000 and C.cast_us(700, 40) == 500_000


def test_enemy_effects_scale_with_the_curse_effect_and_a_slow_with_rarity_and_floor():
    slow = cw.slow(POPUPS)
    stats = {"base_skill_buff_all_elements_resistance_%_to_apply": -59, "base_skill_buff_total_armour_-_to_grant": 19210,
             "base_skill_buff_damage_+%_final_to_apply": -29, "base_skill_debuff_action_speed_+%_final_to_inflict": -59}
    fx, read = C.enemy_effects(stats, F(1), "Normal", slow)
    assert fx == {"elemental_resistance": 59, "armour": 19210, "damage_dealt": 29, "action_speed": 59} and len(read) == 4
    half, _ = C.enemy_effects(stats, F(1, 2), "Unique", slow)  # the curse popup's 50% less on a unique, then the slow popup's 50% less
    assert half["elemental_resistance"] == 30 and half["armour"] == 9605 and half["damage_dealt"] == 15  # 14.5 rounds away
    assert half["action_speed"] == 15  # 29.5 rounds to 30, then half of it on a unique
    strong, _ = C.enemy_effects({"base_skill_debuff_action_speed_+%_final_to_inflict": -90}, F(1), "Normal", slow)
    assert strong["action_speed"] == 75  # never below a quarter of the speed


def curse(name, cast_ms=700, delay=1500, duration=9000, aura=False):
    return C.Curse(name, 20, cast_ms, delay, duration, aura, F(1)), C.cast_us(cast_ms, 0)


def test_the_plan_casts_the_curses_in_order_and_keeps_each_up_from_its_landing():
    planned, casting = C.plan([curse("a"), curse("b")], 10)
    (a, la, na, ua, sa, _), (b, lb, nb, ub, sb, _) = planned
    assert sa == ((F(22, 10), 10),) and sb == ((F(29, 10), 10),)
    assert (la, lb) == (F(22, 10), F(29, 10)) and (ua, ub) == (F(78, 100), F(71, 100)) and (na, nb) == (1, 1)
    assert casting == F(14, 10)
    states = C.states(planned, 10)
    assert states == [(F(22, 100), ()), (F(7, 100), ("a",)), (F(71, 100), ("a", "b"))]
    long, casting = C.plan([curse("a", duration=3000)], 20)
    assert long[0][2] == 6 and casting == F(42, 10)  # 17.8 s up over 3 s casts: 6 casts
    aura, casting = C.plan([curse("a", aura=True)], 10)
    assert aura[0][1:4] == (0, 0, 1) and casting == 0
    late, _ = C.plan([curse("a", delay=20000)], 10)
    assert late[0][3] == 0


def test_the_other_duration_terms_of_the_client_and_what_is_reported_instead():
    more = [("support:m", "support_more_duration_skill_effect_duration_+%_final", 30), ("passive:l", "passive_mastery_less_skill_effect_duration_+%_final", -10)]
    assert C.duration_ms(9000, more)[0] == 10530                                       # 1.3 x 0.9 = 1.17
    hexed = [("support:a", C.CONSUME, 80)]
    assert C.duration_ms(9000, hexed)[0] == 9000 and "Power Charge" in C.unread(hexed)[0][3]
    assert C.duration_ms(9000, hexed, power_charge=True)[0] == 16200 and C.unread(hexed, power_charge=True) == []
    assert C.duration_ms(9000, [("d", C.CONSUMED, 80)])[0] == 16200
    fixed = [("d", C.FIXED, 1), ("d", "skill_effect_duration_+%", 100), ("d", "skill_effect_duration_per_100_int", 50)]
    assert C.duration_ms(9000, fixed, counts={"intelligence": 250})[0] == 9100         # added time stays, increases do not
    chaos = [("item:c", C.CHAOS_DURATION, 20)]
    assert C.duration_ms(9000, chaos, types=("Chaos",))[0] == 10800 and C.duration_ms(9000, chaos)[0] == 9000
    assert "Chaos" in C.unread(chaos)[0][3] and C.unread(chaos, types=("Chaos",)) == []
    per = [("d", "skill_effect_duration_+%_per_enemy_frozen_last_8_seconds", 10)]
    assert C.duration_ms(9000, per, counts={"enemies_frozen_last_8_seconds": 9})[0] == 12600   # at most 40%
    assert "enemies_frozen" in C.unread(per)[0][3]
    tribute = [("d", "curse_duration_+%_if_you_have_at_least_100_tribute", 10), ("d", "curse_duration_+%_per_10_tribute", 1)]
    assert C.duration_ms(9000, tribute, counts={"tribute": 99})[0] == 9810 and C.duration_ms(9000, tribute, counts={"tribute": 250})[0] == 12150
    buff = [("d", "buff_effect_duration_+%_per_removable_endurance_charge_limited_to_5", 2)]
    assert C.duration_ms(9000, buff, counts={"endurance_charges": 7})[0] == 9900
    assert C.delay_ms(1500, [("d", "curse_delay_+%_per_20_tribute", -5)], counts={"tribute": 59})[0] == 1350
    with pytest.raises(ValueError, match="counts"):
        C.Scenario(counts={"rage": 3})


def test_a_curse_shorter_than_its_cast_is_cast_once_and_one_of_no_duration_is_never_up():
    (_, land, casts, up, spans, _), = (planned := C.plan([curse("a", duration=0)], 10))[0]
    assert (land, casts, up, spans) == (F(22, 10), 1, 0, ()) and planned[1] == F(7, 10)
    assert C.states(planned[0], 10) == [(1, ())]
    for ms in (300, 700):  # 700 ms is the cast time itself
        planned, casting = C.plan([curse("a", duration=ms)], 10)
        assert planned[0][2] == 1 and planned[0][3] == F(ms, 10_000) and casting == F(7, 10)
        assert C.states(planned, 10) == [(1 - F(ms, 10_000), ()), (F(ms, 10_000), ("a",))]
    planned, casting = C.plan([curse("a", duration=1000)], 10)  # recast every second, up all the time from the first landing
    assert planned[0][2] == 8 and planned[0][3] == F(78, 100) and casting == F(56, 10)
    # Two short curses wait for each other: 1.4 s of casts for 1 s of duration leaves gaps, and no time for the main skill until the last cast.
    planned, casting = C.plan([curse("a", duration=1000), curse("b", duration=1000)], 10)
    assert all(p[3] < F(78, 100) for p in planned) and casting <= 10
    assert sum(p for p, _ in C.states(planned, 10)) == 1
    assert casting == F(7, 10) * sum(p[2] for p in planned)


# ---------------------------------------------------------------- score_curses (opt-in)

def buffs_snapshot():
    snap = copy.deepcopy(tsb.SNAP)
    for name, stat, value in (("VulnerabilityPlayer", "base_skill_buff_total_armour_-_to_grant", 1000),
                              ("EnfeeblePlayer", "base_skill_buff_damage_+%_final_to_apply", -20),
                              ("TemporalChainsPlayer", "base_skill_debuff_action_speed_+%_final_to_inflict", -40),
                              ("ElementalWeaknessPlayer", "base_skill_buff_all_elements_resistance_%_to_apply", -30)):
        snap["skills"][name] = {"name": name, "types": ["Spell", "AppliesCurse"], "buffs": [], "csd": "none",
                                "sets": [{"set": 0, "id": name, "implicit": [], "constants": {},
                                          "levels": {"20": {stat: value, "base_skill_effect_duration": 9000,
                                                            "skill_curses_cannot_apply_to_targets_above_level": 0}}}]}
    return snap


def curse_snapshot():
    def skill(stats, cast=700, kinds=("Spell", "AppliesCurse")):
        return {"name": "x", "types": list(kinds), "cast_ms": cast, "csd": "x",
                "levels": {"20": {"stats": {"curse_delay_duration_ms": 1500, "base_skill_effect_duration": 9000, **stats},
                                  "cooldown_ms": 0, "stored_uses": 0},
                           "18": {"stats": {"curse_delay_duration_ms": 1500, "base_skill_effect_duration": 9000,
                                            "base_skill_buff_chaos_damage_resistance_%_to_apply": -47}, "cooldown_ms": 0, "stored_uses": 0}}}
    snap = {"schema": cw.SCHEMA, "skills": {
        "DespairPlayer": skill({}), "FlammabilityPlayer": skill({}), "VulnerabilityPlayer": skill({"base_skill_buff_total_armour_-_to_grant": 1000}),
        "EnfeeblePlayer": skill({"base_skill_buff_damage_+%_final_to_apply": -20}),
        "TemporalChainsPlayer": skill({"base_skill_debuff_action_speed_+%_final_to_inflict": -40}),
        "ElementalWeaknessPlayer": skill({"base_skill_buff_all_elements_resistance_%_to_apply": -30}),
        "InfernalCryPlayer": {"name": "Infernal Cry", "types": ["Warcry"], "cast_ms": 800, "csd": "cry", "empowers": "Attack",
                              "levels": {"20": {"stats": {PER: 10, "warcry_empowers_per_X_monster_power_mp_cap": 50,
                                                          "active_skill_base_area_of_effect_radius": 40,
                                                          "infernal_cry_exerted_attack_all_damage_%_to_gain_as_fire_%": 49},
                                                "cooldown_ms": 8000, "stored_uses": 1}}}},
        "cannot_be_empowered": [], "warcry": {"counts": "Power", "empowers": "Melee"}, "power": cw.power(POPUPS), "slow": cw.slow(POPUPS),
        "debuffs": cw.debuffs(POPUPS), "curse_limit": 1}
    return snap


def fire_build(**kw):
    """The bow build with its physical hit gained as fire too, so a resistance changes the hit."""
    return build(extra_gain=(("DamageGainAsFire", 100),), **kw)


def curse_scorer():
    s = tsb.buff_scorer(buffs_snapshot())
    s.curse_warcry = curse_snapshot()
    return s


def test_default_scoring_is_unchanged_with_the_snapshot_attached():
    plain = scorer().score(build(), bare())
    s = scorer()
    s.curse_warcry = curse_snapshot()
    assert s.score(build(), bare()).as_dict() == plain.as_dict()
    assert cs.Build(class_name="Ranger", level=1, skill="fire", skill_level=1).extra_gain == ()


def test_score_curses_mixes_the_curse_states_and_takes_the_casting_time_off():
    s = curse_scorer()
    resist = cs.EnemyProfile("r", Enemy(0, (("fire", 60),)), bare().hit, 10.0)
    despair = B.BuffSkill("FlammabilityPlayer", 18)
    got = s.score_curses(fire_build(buffs=(despair,)), resist)
    assert got.status == "scored" and got.rule.endswith("+buffs+curses")
    on = s.score(fire_build(buffs=(despair,)), resist).dps
    off = s.score(fire_build(), resist).dps
    assert on > off
    # cast 0.7 s, delay 1.5 s: up from 2.2 s of 10 s; one cast covers 9 s
    assert got.curses[0]["landing_s"] == F(22, 10) and got.curses[0]["uptime"] == F(78, 100) and got.curses[0]["casts"] == 1
    assert got.casting_share == F(7, 100)
    assert got.dps == (F(22, 100) * off + F(78, 100) * on) * F(93, 100)
    assert got.digest and got.as_dict()["community_digest"] == got.community.digest


def test_curse_duration_and_delay_stats_of_the_build_change_the_score():
    s = curse_scorer()
    resist = cs.EnemyProfile("r", Enemy(0, (("fire", 60),)), bare().hit, 10.0)
    despair = (B.BuffSkill("FlammabilityPlayer", 18),)
    base = s.score_curses(fire_build(buffs=despair), resist)
    fast = s.score_curses(fire_build(buffs=despair), resist, C.Scenario(stats=(("declared", "curse_delay_+%", -50),)))
    assert fast.curses[0]["delay_ms"] == 750 and fast.dps > base.dps
    assert ("declared", "curse_delay_+%", -50) in fast.consumed
    short = s.score_curses(fire_build(buffs=despair), resist, C.Scenario(stats=(("declared", "base_curse_duration_+%", -80),), forced=True))
    assert short.curses[0]["duration_ms"] == 1800 and short.curses[0]["casts"] == 5 and short.dps < base.dps  # 7.8 s in 1.8 s casts


def test_vulnerability_elemental_weakness_enfeeble_and_temporal_chains_reach_the_hit_and_the_survival():
    s = curse_scorer()
    armoured = cs.EnemyProfile("a", Enemy(1500, (("fire", 40),)), bare().hit, 10.0)
    plain = s.score_curses(fire_build(buffs=(B.BuffSkill("EnfeeblePlayer", 20),)), armoured, C.Scenario(forced=True))
    vuln = s.score_curses(fire_build(buffs=(B.BuffSkill("VulnerabilityPlayer", 20),)), armoured, C.Scenario(forced=True))
    assert vuln.curses[0]["effects"] == {"armour": 1000} and vuln.dps > plain.dps
    ew = s.score_curses(fire_build(buffs=(B.BuffSkill("ElementalWeaknessPlayer", 20),)), armoured, C.Scenario(forced=True))
    assert ew.curses[0]["effects"] == {"elemental_resistance": 30} and ew.dps > plain.dps
    enf = plain
    assert enf.survival["enemy_reduced_pct"] == pytest.approx(20 * 0.78)
    tc = s.score_curses(fire_build(buffs=(B.BuffSkill("TemporalChainsPlayer", 20),)), armoured, C.Scenario(forced=True))
    assert tc.survival["enemy_hit_rate"] == pytest.approx(bare().hit.hit_rate * (1 - 0.4 * 0.78))
    assert tc.survival["time_to_death"] > enf.community.survival["time_to_death"]
    left = s.score_curses(fire_build(buffs=(B.BuffSkill("EnfeeblePlayer", 20),)), armoured)  # it gives no dps: cast only when forced
    assert left.dps == left.without_dps and left.rotation_dps == enf.dps and not left.curses[0]["used"] and enf.curses[0]["used"]
    assert left.curses[0]["uptime"] == 0 and left.casting_share == 0 and left.survival["enemy_reduced_pct"] == enf.community.survival.get("enemy_reduced_pct", 0)


def test_flags_a_support_holds_as_implicit_stats_reach_the_curse():
    """The client states the aura, the curse zone and the limit exemption as implicit stats of the support's stat set."""
    snap = buffs_snapshot()
    for sid, flag in (("SupportAura", "curse_apply_as_aura"), ("SupportZone", "curse_apply_as_curse_zone"), ("SupportNoLimit", "curse_ignores_curse_limit")):
        snap["supports"][sid] = {"allowed": ["AppliesCurse"], "excluded": [], "sets": [{"set": 0, "id": sid, "implicit": [flag], "constants": {},
                                                                                         "levels": {"1": {}}}]}
    s = tsb.buff_scorer(snap)
    s.curse_warcry = curse_snapshot()
    resist = cs.EnemyProfile("r", Enemy(0, (("fire", 60),)), bare().hit, 10.0)
    got = s.score_curses(fire_build(buffs=(B.BuffSkill("FlammabilityPlayer", 18, (("SupportAura", 1),)),)), resist)
    assert got.status == "scored" and got.curses[0]["aura"] and got.curses[0]["uptime"] == 1 and got.casting_share == 0
    got = s.score_curses(fire_build(buffs=(B.BuffSkill("FlammabilityPlayer", 18, (("SupportZone", 1),)),)), resist)
    assert got.status == "scored" and got.curses[0]["zone"] and got.curses[0]["uptime"] == F(78, 100)  # the target stays in the zone
    both = tuple(B.BuffSkill(e, lv, (("SupportNoLimit", 1),)) for e, lv in (("FlammabilityPlayer", 18), ("ElementalWeaknessPlayer", 20)))
    got = s.score_curses(fire_build(buffs=both), resist)
    assert got.status == "scored" and [c["curse"] for c in got.curses] == ["FlammabilityPlayer", "ElementalWeaknessPlayer"]
    assert all("left_out" not in c for c in got.curses)
    plain = tuple(B.BuffSkill(b.effect, b.level) for b in both)
    assert "left_out" in s.score_curses(fire_build(buffs=plain), resist).curses[1]
    worn = B.resolve(snap, plain, [("item:x", "curse_ignores_curse_limit", 1)], "Normal", 82, ())
    assert all(e.get("applied", True) for e in worn.report)


def test_a_curse_the_limit_leaves_out_applies_in_no_state():
    """Limit 1, two curses, one chosen or picked: while the chosen one is not up, the other must not act."""
    s = curse_scorer()
    resist = cs.EnemyProfile("r", Enemy(1500, (("fire", 60),)), bare().hit, 10.0)
    none = s.score(fire_build(), resist).dps
    both = (B.BuffSkill("FlammabilityPlayer", 18), B.BuffSkill("VulnerabilityPlayer", 20))
    alone = {b.effect: s.score_curses(fire_build(buffs=(b,)), resist) for b in both}
    assert s.score(fire_build(buffs=both[:1]), resist).dps > none
    declared = s.score_curses(fire_build(buffs=both, curses=("VulnerabilityPlayer",)), resist)
    assert declared.status == "scored" and "left_out" in declared.curses[1]
    assert dict((up[0] if up else "", d) for _, up, d in declared.states)[""] == none
    assert declared.dps == alone["VulnerabilityPlayer"].dps
    picked = s.score_curses(fire_build(buffs=both), resist)  # the strongest by resistance: Flammability
    assert picked.states[0][1:] == ([], none) and picked.dps == alone["FlammabilityPlayer"].dps
    turned = s.score_curses(fire_build(buffs=both[::-1], curses=("FlammabilityPlayer",)), resist)
    assert turned.dps == picked.dps


def test_each_curse_is_cast_as_often_as_pays_and_never_when_it_costs_dps():
    s = curse_scorer()
    resist = cs.EnemyProfile("r", Enemy(0, (("fire", 60),)), bare().hit, 10.0)
    b = fire_build(buffs=(B.BuffSkill("FlammabilityPlayer", 18),))
    none = s.score(fire_build(), resist).dps
    for pct in range(-100, 101, 10):  # more duration never lowers the score, and a cast never does
        got = s.score_curses(b, resist, C.Scenario(stats=(("d", "base_curse_duration_+%", pct),)))
        assert got.dps >= max(none, got.rotation_dps) and got.without_dps == none
        assert pct == -100 or got.dps >= last
        last = got.dps
    # 2.7 s of duration, casts of 0.7 s: with the plan's last casts landing late, fewer pay more.
    some = s.score_curses(b, resist, C.Scenario(stats=(("d", "base_curse_duration_+%", -70),)))
    kept = s.score_curses(b, resist, C.Scenario(stats=(("d", "base_curse_duration_+%", -70),), forced=("FlammabilityPlayer",)))
    assert kept.dps == some.rotation_dps and kept.curses[0]["casts"] >= some.curses[0]["casts"]
    assert some.dps >= kept.dps
    out = s.score_curses(b, resist, C.Scenario(forced=("DespairPlayer",)))
    assert out.status == "refused" and "does not have" in out.reasons[0]
    with pytest.raises(ValueError, match="forced"):
        C.Scenario(forced="FlammabilityPlayer")


def test_the_best_casts_match_a_search_over_every_count():
    rng = random.Random(1)
    for _ in range(40):
        n, window = rng.choice((1, 2, 3)), rng.choice((6.0, 10.0, 20.0))
        planned = [(C.Curse(str(i), 1, 700, rng.choice((0, 1500)), rng.choice((900, 3000, 6000)), False, F(1), {}), rng.choice((200000, 700000))) for i in range(n)]
        gain = [rng.choice((3, 8, 20, 50)) for _ in planned]

        def value(most):
            plan, casting = C.plan(planned, window, most)
            return sum(p * (100 + sum(gain[int(x)] for x in up)) for p, up in C.states(plan, window)) * (1 - casting / F(window))

        counts = [range(C.plan([x], window)[0][0][2] + 1) for x in planned]
        every = max(value({str(i): k for i, k in enumerate(ks)}) for ks in itertools.product(*counts))
        assert value(C.best_casts(planned, window, value)) == every


def test_a_support_listed_twice_is_refused():
    snap = buffs_snapshot()
    snap["supports"]["SupportZone"] = {"allowed": ["AppliesCurse"], "excluded": [], "sets": [
        {"set": 0, "id": "SupportZone", "implicit": ["curse_apply_as_curse_zone"], "constants": {}, "levels": {"1": {}}}]}
    s = tsb.buff_scorer(snap)
    s.curse_warcry = curse_snapshot()
    out = s.score_curses(fire_build(buffs=(B.BuffSkill("FlammabilityPlayer", 18, (("SupportZone", 1), ("SupportZone", 1))),)), bare())
    assert out.status == "refused" and "twice" in out.reasons[0]


def test_curse_scores_at_the_edges_of_the_duration_and_declared_rows_the_model_does_not_read():
    s = curse_scorer()
    resist = cs.EnemyProfile("r", Enemy(0, (("fire", 60),)), bare().hit, 10.0)
    b = fire_build(buffs=(B.BuffSkill("FlammabilityPlayer", 18),))
    none = s.score(fire_build(), resist).dps
    gone = s.score_curses(b, resist, C.Scenario(stats=(("declared", "base_curse_duration_+%", -100),), forced=True))
    assert gone.curses[0]["duration_ms"] == 0 and gone.curses[0]["uptime"] == 0 and gone.curses[0]["casts"] == 1
    assert gone.dps == none * F(93, 100)
    short = s.score_curses(b, resist, C.Scenario(stats=(("declared", "base_curse_duration_+%", -97),), forced=True))
    assert short.curses[0]["duration_ms"] == 270 and short.curses[0]["casts"] == 1 and short.curses[0]["uptime"] == F(27, 1000)
    assert short.dps > gone.dps
    odd = s.score_curses(b, resist, C.Scenario(stats=(("declared", "mark_skill_duration_+%", 50),)))
    assert odd.status == "refused" and "mark_skill_duration_+%" in odd.reasons[0]
    told = s.score_curses(b, resist, C.Scenario(stats=(("declared", "hex_skill_duration_+%", 50),)))
    assert told.status == "scored" and told.unread[0][:4] == ("FlammabilityPlayer", "declared", "hex_skill_duration_+%", 50)


def test_score_curses_refusals():
    s = curse_scorer()
    out = s.score_curses(build(), bare())
    assert out.status == "refused" and "no curse skill" in out.reasons[0]
    out = s.score_curses(build(buffs=(B.BuffSkill("DespairPlayer", 18, uptime=0.5),)), bare())
    assert out.status == "refused" and "derives the uptime" in out.reasons[0]
    bare_scorer = scorer()
    with pytest.raises(ValueError, match="curse and warcry snapshot"):
        bare_scorer.score_curses(build(), bare())


# ---------------------------------------------------------------- warcry rules of the executable

def test_power_counts_the_declared_enemies_in_the_radius_by_rarity():
    layout = G.Layout((G.Place("a", 30, 0, 1), G.Place("b", 0, 40, 1), G.Place("c", 41, 0, 1)))
    p, names = W.power_hundred(layout, {"b": "rare"}, (0, 0), 40, cw.power(POPUPS))
    assert p == 600 and names == ("a", "b")  # 1 + 5, c is outside
    assert W.scaled_power(600, [("passive:1", "warcry_monster_power_+%", 50)])[0] == 900
    assert W.scaled_power(601, [("passive:1", "warcry_monster_power_+%", 50),
                                ("support:e", "support_echoing_cry_warcry_monster_power_+%_final", -50)])[0] == 450  # 450.75 truncated
    assert W.radius({"active_skill_base_area_of_effect_radius": 40}, [("p", "warcry_skill_area_of_effect_+%", 44)])[0] == 48


def sure(n):
    return ((n, F(1)),)


def test_empowered_count_is_power_over_x_with_the_cap_the_minimum_and_the_additional_attacks():
    stats = {PER: 10, "warcry_empowers_per_X_monster_power_mp_cap": 50}
    assert W.empowered(stats, [], 2900)[0] == sure(2)              # 29 Power / 10
    assert W.empowered(stats, [], 9000)[0] == sure(5)              # capped at 50 Power
    assert W.empowered(stats, [], 500)[0] == sure(0)
    assert W.empowered({**stats, "warcry_minimum_benefit_if_monster_power_present": 1}, [], 500)[0] == sure(1)
    rows = [("passive:1", "warcry_empowers_next_x_melee_attacks", 1), ("passive:2", "chance_to_gain_3_additional_exerted_attacks_%", 25)]
    counts, parts, used = W.empowered(stats, rows, 2900)
    assert counts == ((3, F(3, 4)), (6, F(1, 4))) and parts["chance_of_3_expected"] == F(3, 4) and len(used) == 2


def test_warcry_speed_and_cooldown_follow_the_client_rules():
    assert W.use_us(800, [])[:2] == (800_000, 0)
    assert W.use_us(800, [("p", "warcry_speed_+%", 20), ("q", "skill_speed_+%", 5)])[:2] == (640_000, 25)
    assert W.cooldown_us(8000, 1, [])[:2] == (8_019_000, 100)   # rounded up to the 33 ms tick
    assert W.cooldown_us(8000, 1, [("p", "warcry_cooldown_speed_+%", 25)])[:2] == (6_402_000, 125)
    assert W.cooldown_us(8000, 2, [("p", "base_cooldown_speed_+%", 25)])[:2] == (6_400_000, 125)


def test_minimum_power_kept_empowerments_and_bypassed_cooldown():
    assert W.scaled_power(0, [("passive:1", "warcries_have_minimum_10_power", 1)])[0] == 1000
    assert W.scaled_power(2900, [("passive:1", "warcries_have_minimum_10_power", 1)])[0] == 2900
    stats = {PER: 10, "warcry_empowers_per_X_monster_power_mp_cap": 50}
    for chance, kept in ((20, 20), (100, 100), (130, 100)):
        counts, parts, used = W.empowered(stats, [("item:x", "chance_for_exerted_attacks_to_not_reduce_count_%", chance)], 4000)
        assert counts == sure(4) and parts["kept_chance"] == kept and len(used) == 1
    assert W.cooldown_us(8000, 1, [("passive:2", "warcries_bypass_cooldown", 1)])[0] == 0
    chained = W.rotation(F(8, 10), F(0), 4, F(2))
    assert chained["cycle_s"] == F(28, 10) and chained["empowered_share"] == 1
    assert W.rotation(F(8, 10), F(0), 0, F(2))["warcry_time_share"] == 1  # nothing but shouting: `score_warcry` does not use it
    with pytest.raises(ValueError, match="no cycle"):
        W.rotation(F(0), F(0), 0, F(2))
    assert C.duration_ms(9000, [("passive:3", "curses_never_expire", 1)])[0] == 2 ** 31 - 1


def test_the_rotation_waits_for_the_cooldown_and_the_empowered_uses():
    r = W.rotation(F(8, 10), F(8), 4, F(2))
    assert r["cycle_s"] == 8 and r["uses_per_cycle"] == F(72, 5) and r["empowered_share"] == F(4) / F(72, 5)
    assert r["warcry_time_share"] == F(1, 10)
    busy = W.rotation(F(8, 10), F(2), 10, F(2))  # ten empowered uses take 5 s: the cycle is 5.8 s
    assert busy["cycle_s"] == F(58, 10) and busy["empowered_share"] == 1


# ---------------------------------------------------------------- score_warcry (opt-in)

def melee(s):
    tags = s.replay.skill_tags
    s.replay.skill_tags = lambda skill: tags(skill) | {"Melee"}
    return s


def test_score_warcry_mixes_plain_and_empowered_uses_by_the_rotation():
    s = melee(curse_scorer())
    layout = G.Layout(tuple(G.Place(f"t{i}", 10 * i, 0, 1) for i in range(4)))
    sc = W.Scenario(("InfernalCryPlayer", 20), layout, {"t0": "rare", "t1": "rare", "t2": "rare", "t3": "rare"}, forced=True)
    got = s.score_warcry(build(), bare(), sc)
    assert got.status == "scored" and got.rule.endswith("+warcry")
    w = got.warcry
    assert w["power_hundred"] == 2000 and w["empowered_uses"] == 2 and w["use_us"] == 800_000 and w["cooldown_us"] == 8_019_000
    plain = got.community.dps
    assert got.empowered_dps > plain and w["empowered_gain"] == [["DamageGainAsFire", 49]]
    r = w["rotation"]
    assert got.dps == (plain * (1 - r["empowered_share"]) + got.empowered_dps * r["empowered_share"]) * (1 - r["warcry_time_share"])
    more = s.score_warcry(build(), bare(), W.Scenario(("InfernalCryPlayer", 20), layout, sc.rarities,
                                                       stats=(("declared", "empowered_attack_damage_+%", 50),)))
    assert more.empowered_dps > got.empowered_dps and ("declared", "empowered_attack_damage_+%", 50) in more.consumed


def test_score_warcry_refuses_a_skill_it_does_not_empower():
    s = curse_scorer()
    out = s.score_warcry(build(), bare(), W.Scenario(("InfernalCryPlayer", 20)))
    assert out.status == "refused" and "Melee Attack" in out.reasons[0]
    banned = melee(curse_scorer()).score_warcry(build(), bare(), W.Scenario(("InfernalCryPlayer", 20), stats=(("item:x", "cannot_use_warcries", 1),)))
    assert banned.status == "refused" and "cannot use warcries" in banned.reasons[0]
    with pytest.raises(TypeError):
        s.score_warcry(build(), bare(), ("InfernalCryPlayer", 20))


# ---------------------------------------------------------------- coverage claims

def test_a_skill_is_claimed_only_for_the_stats_its_score_reads():
    import coverage_map as cm
    got, part = cm.curse_warcry_skill_claims(["Spell", "AppliesCurse"], ["base_skill_buff_total_armour_-_to_grant", "curse_delay_duration_ms",
                                                                          "base_deal_no_damage", C.LEVEL_CAP])
    assert set(got) == {"base_skill_buff_total_armour_-_to_grant", "curse_delay_duration_ms"} and set(part) == {C.LEVEL_CAP}
    assert cm.curse_warcry_skill_claims(["AppliesCurse"], ["curse_delay_duration_ms"]) == ({}, {})  # no enemy effect the model reads
    got, part = cm.curse_warcry_skill_claims(["Warcry"], [PER, W.RADIUS, "warcry_intimidate_for_ms"])
    assert got == {} and set(part) == {PER, W.RADIUS} and part[PER][1] == W.SOME
    for own, why in ((next(iter(W.GAIN)), W.IN_RANGE), (W.AFTERSHOCKS, W.STUNNED)):
        got, part = cm.curse_warcry_skill_claims(["Warcry"], [PER, W.RADIUS, own, "base_skill_effect_duration"])
        assert got == {} and set(part) == {PER, W.RADIUS, own} and part.pop(W.RADIUS)[1] == W.AREA
        assert {r[1] for r in part.values()} == {why} <= set(W.DECLARED_REASONS)
    assert cm.curse_warcry_skill_claims(["Warcry"], [W.RADIUS]) == ({}, {})  # refused by score_warcry


def test_the_modifiers_of_every_warcry_count_the_warcries_scored():
    fire, shout = {"id": "FirePlayer", "types": ["Warcry"], "stats": [next(iter(W.GAIN))]}, {"id": "ShoutPlayer", "types": ["Warcry"], "stats": []}
    modeled, partial = W.claims([fire, shout, {"id": "Hit", "types": ["Attack"], "stats": []}])
    assert not modeled and partial[W.COOLDOWN][1] == "scored for 1 of 2 warcries (not Shout)"
    modeled, partial = W.claims([fire, {**shout, "unused": True}])
    assert W.COOLDOWN in modeled and set(partial) == {W.KEEP}  # other skills also empower attacks


def test_a_warcry_belongs_to_its_own_family_not_to_the_triggers():
    import coverage_map as cm
    assert cm.skill_family(["Warcry", "EmpowersOtherSkill"], []) == (cm.WARCRY_FAMILY, "effect")
    assert cm.skill_family(["EmpowersOtherSkill"], [])[0] == "triggers and meta skills"
    assert cm.skill_family(["Meta", "Warcry"], [])[0] == "triggers and meta skills"
