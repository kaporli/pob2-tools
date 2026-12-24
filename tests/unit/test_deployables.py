"""Deployed skills (#333): the catalog reader on synthetic client tables, the plan and the deployed count, the coverage claims."""
import contextlib
import copy
import dataclasses
import json
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from pob2opt.catalog import deployables as cat
from pob2opt.combat import deployables as dep

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import coverage_map as cm  # noqa: E402

STATS = ["base_totem_duration", "base_number_of_totems_allowed", "summon_totem_cast_speed_+%", "skill_used_by_totem", "is_hazard",
         "support_totem_life_+%_final", "number_of_totems_allowed_is_1", dep.NEAR_DAMAGE, dep.NEAR_CAP]
TYPES = ["SummonsTotem", "ThrowsTrap", "Attack", "Hit", "TotemsAreBallistae"]


def effect(eid, stat_set, active, cast, support=False, allowed=()):
    return {"Id": eid, "IsSupport": support, "StatSet": stat_set, "ActiveSkill": active, "CastTime": cast,
            "AllowedActiveSkillTypes": list(allowed), "AddedActiveSkillTypes": [], "ExcludedActiveSkillTypes": [],
            "CannotBeSupported": False, "SupportWeaponRestrictions": [1] if support else []}


def tables():
    def level(stat_set):
        return {"StatSet": stat_set, "GemLevel": 1, "AdditionalStats": [], "AdditionalStatsValues": [], "FloatStats": [],
                "FloatStatsValues": []}

    def active(types, aid="a", mine=8):
        return {"Id": aid, "ActiveSkillTypes": types, "SkillTotemId": 1, "SkillMine": mine, "WeaponRequirements": None}

    def per(effect_row, cd):
        return {"GrantedEffect": effect_row, "Level": 1, "Cooldown": cd, "StoredUses": 4 if cd else 0, "AttackTime": 0}

    return {
        "Stats": [{"Id": s} for s in STATS],
        "ActiveSkillType": [{"Id": t} for t in TYPES],
        "ActiveSkills": [active([0]), active([1, 2]), active([3]), active([3], "smoke_mine", 1), active([3], "cold_projectile_mine", 5),
                         active([3], "plain", 8), active([3], "plain2", 8)],
        "WieldableClasses": [{"ItemClass": 1}, {"ItemClass": 0}], "ItemClasses": [{"Id": "Mace"}, {"Id": "Bow"}],
        "SkillGems": [{"BaseItemType": 0, "GemEffects": [0]}, {"BaseItemType": 1, "GemEffects": [1]}],
        "BaseItemTypes": [{"Name": "Totem"}, {"Name": "[DNT-UNUSED] Trap"}],
        "SkillGemInfo": [{"Id": "StormblastMine1"}, {"Id": "Firebolt"}],
        "GrantedEffects": [effect("TotemPlayer", 0, 0, 600), effect("TrapThrowPlayer", 1, 1, 1000),
                           effect("ChildPlayer", 2, 2, 1000), effect("SupportUrgentPlayer", 3, None, 0, True, [0]),
                           effect("SmokeMineMonster", 0, 3, 1000), effect("SupportHardyPlayer", 4, None, 0, True, [0]),
                           effect("SupportGreatwoodPlayer", 5, None, 0, True, [0])],
        "GrantedEffectStatSets": [
            {"Id": "a", "ImplicitStats": [], "ConstantStats": [0, 1], "ConstantStatsValues": [12000, 1]},
            {"Id": "b", "ImplicitStats": [4], "ConstantStats": [], "ConstantStatsValues": []},
            {"Id": "c", "ImplicitStats": [3], "ConstantStats": [], "ConstantStatsValues": []},
            {"Id": "d", "ImplicitStats": [], "ConstantStats": [2], "ConstantStatsValues": [80]},
            {"Id": "e", "ImplicitStats": [], "ConstantStats": [5], "ConstantStatsValues": [30]},
            {"Id": "f", "ImplicitStats": [6], "ConstantStats": [7, 8], "ConstantStatsValues": [10, 5]}],
        "GrantedEffectStatSetsPerLevel": [level(n) for n in range(6)],
        "GrantedEffectsPerLevel": [per(0, 0), per(1, 3000), per(2, 0), per(3, 0)],
        "GemEffects": [{"Id": "Totem", "GrantedEffect": 0, "AdditionalGrantedEffects": [2]},
                       {"Id": "Trap", "GrantedEffect": 1, "AdditionalGrantedEffects": [2]}],
        "GameConstants": [{"Id": "TrapBaseArmingTimeMs", "Value": 400, "Divisor": 1},
                          {"Id": "TrapBaseExpirationDurationMs", "Value": 0, "Divisor": 1},
                          {"Id": "TrapBaseLimit", "Value": 5, "Divisor": 1}, {"Id": "TrapBaseDetectionRadius", "Value": 16, "Divisor": 1}],
        "SkillTotemVariations": [{"SkillTotemsKey": 1, "TotemSkinId": 1, "MonsterVarietiesKey": None},
                                 {"SkillTotemsKey": 1, "TotemSkinId": 0, "MonsterVarietiesKey": 0}],
        "MonsterVarieties": [{"Id": "T", "MonsterType": 0, "LifeMultiplier": 65}],
        "MonsterTypes": [{"Id": "T", "EnergyShieldFromLife": 0}],
        "MinionGemLevelScaling": [{"GemLevel": 1, "MinionLevel": 2}],
        "DefaultMonsterStats": [{"DisplayLevel": "1", "AllyLife": 60}, {"DisplayLevel": "2", "AllyLife": 100}]}


@pytest.fixture(scope="module")
def snap():
    return cat.build(tables())


def timing(cast_us=0, cd=0, stored=0):
    return {"cast_us": cast_us, "attack_time_raw": 0, "attack_speed_multiplier_raw": 0, "cooldown_us": cd,
            "stored_uses": stored, "cooldown_paused_while_active": False, "cooldown_group_raw": 66, "cooldown_bypass_raw": 5}


def test_catalog_reads_deployers_children_constants_and_supports(snap):
    assert set(snap["deployers"]) == {"TotemPlayer", "TrapThrowPlayer"}
    t = snap["deployers"]["TotemPlayer"]
    assert t["kind"] == "totem" and t["cast_time_ms"] == 600 and t["constants"]["base_totem_duration"] == 12000
    assert [c["effect"] for c in t["children"]] == ["ChildPlayer"]
    assert snap["deployers"]["TrapThrowPlayer"]["kind"] == "trap"
    assert snap["deployers"]["TrapThrowPlayer"]["levels"]["1"]["cooldown_ms"] == 3000
    assert snap["game"]["TrapBaseLimit"] == 5 and snap["game"]["TrapBaseArmingTimeMs"] == 400
    assert "SupportUrgentPlayer" in snap["supports"]
    assert t["totem"] == {"variety": "T", "life_pct": 65} and snap["totem_level"] == {"1": 2}
    assert cat.scored_child(t) == "ChildPlayer"
    assert set(cat.children_of(snap)) == {"ChildPlayer"}


def test_mine_search_reports_mine_rows_and_that_no_gem_registers_them(snap):
    m = snap["mines"]
    assert m["default_skill_mine"] == 8  # the most common value, not a typed one
    assert [(r["active_skill"], r["skill_mine"]) for r in m["mine_rows"]] == [("smoke_mine", 1), ("cold_projectile_mine", 5)]
    assert m["mine_rows"][0]["effects"] == ["SmokeMineMonster"] and m["mine_rows"][0]["registered_by_a_gem"] == []
    assert m["player_mine_skills"] == [] and m["skill_gem_info_ids"] == ["StormblastMine1"]


def test_totem_plan_uses_cast_time_limit_and_duration(snap):
    p = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0)
    assert (p.place_us, p.limit, p.kind, p.child) == (600000, 1, "totem", "ChildPlayer")
    assert p.duration_us == 12000000  # 12 s to the millisecond, no tick
    assert dep.deployed(p)["totems"] == 1


def test_stats_of_the_build_and_supports_change_the_plan(snap):
    stats = [("amulet", "summon_totem_cast_speed_+%", 25), ("amulet", "number_of_additional_totems_allowed", 1),
             ("amulet", "totem_duration_+%", 50), ("amulet", "totem_damage_+%", 40)]
    p = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, stats, (("SupportUrgentPlayer", 1),))
    assert p.place_us == -(-600000 * 100 // 205)  # 25% and the support's 80%, summed
    assert p.limit == 2 and p.duration_us == 18000000
    assert p.rows[0]["stat"] == "totem_damage_+%" and p.rows[0]["kind"] == "INC" and p.rows[0]["value"] == 40


def test_totem_count_is_capped_by_duration_over_placement(snap):
    p = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, [("x", "number_of_additional_totems_allowed", 99)])
    assert dep.deployed(p)["totems"] == Fraction(12000000, 600000)
    assert dep.deployed(p, dep.Scenario(totems=3))["totems"] == 3
    with pytest.raises(ValueError):
        dep.deployed(p, dep.Scenario(totems=500))


def test_trap_plan_throw_cooldown_limit_and_arming(snap):
    p = dep.plan(snap, "TrapThrowPlayer", 1, timing(cd=3000000, stored=4), 556000)
    assert (p.place_us, p.cooldown_us, p.stored_uses, p.limit, p.arming_us, p.duration_us) == (556000, 3000000, 4, 5, 400000, 0)
    out = dep.deployed(p)
    assert out["rate"] == Fraction(1, 3) and out["limited_by"] == "throw rate" and out["triggers_per_trap"] == 1


def test_trap_limit_binds_when_traps_wait_long(snap):
    p = dep.plan(snap, "TrapThrowPlayer", 1, timing(cd=1000000, stored=4), 556000)
    out = dep.deployed(p, dep.Scenario(wait_us=9600000))
    assert out["limited_by"] == "limit" and out["rate"] == Fraction(1, 2)


def trap(snap, stats=(), supports=(), **kw):
    return dep.plan(snap, "TrapThrowPlayer", 1, timing(cd=3000000, stored=4), 556000, stats, supports, **kw)


def test_rearm_chance_adds_one_trigger_per_hundred_percent(snap):
    stats = [("weapon", "trap_rearm_surpassing_%_chance", 100), ("weapon", "trap_implicit_trap_rearm_time_override_ms", 4000)]
    p = trap(snap, stats)
    assert (p.rearm_pct, p.rearm_us) == (100, 4000000)
    out = dep.deployed(p)
    assert out["triggers_per_trap"] == 2 and out["rate"] == Fraction(2, 3)  # one throw per 3 s cooldown, two triggers each
    assert dep.deployed(trap(snap, stats + [("s", "hazard_rearm_surpassing_%_chance", 25)]))["triggers_per_trap"] == Fraction(9, 4)
    # 10.4 s to the first trigger, 14.43 s to the second (a tick, 4 s, 0.4 s, 10 s): a trap every 3 s takes 3.47 of the 5 slots
    late = dep.deployed(p, dep.Scenario(wait_us=10 ** 7))
    again = Fraction(144, 10) + Fraction(1, 30)
    assert late["limited_by"] == "limit" and late["rate"] == Fraction(1, 3) + (5 - Fraction(104, 30)) / again
    assert dep.deployed(trap(snap, stats + [("m", "traps_can_be_manually_triggered", 1)]), dep.Scenario(wait_us=10 ** 7)) == out
    assert trap(snap, stats[:1]).rearm_us == 233000  # no stated rearm time: the animation of the trap's model
    refined = next(iter(dep.REARM_ANIMATION_OTHER_MS))
    assert trap(snap, stats[:1], weapon=refined).rearm_us == 1500000
    assert trap(snap, stats[:1] + [("s", "traps_have_legs", 1)], weapon=refined).rearm_us == 233000


@pytest.mark.parametrize("wait", [0, 2 * 10 ** 6, 10 ** 7, 6 * 10 ** 7])
@pytest.mark.parametrize("rearm_ms", [233, 4000])
def test_more_rearm_limit_or_recovery_never_lowers_the_trigger_rate(snap, wait, rearm_ms):
    def rate(**kw):
        stats = [("w", "trap_rearm_surpassing_%_chance", kw.get("rearm", 0)), ("w", "trap_implicit_trap_rearm_time_override_ms", rearm_ms),
                 ("w", "number_of_additional_traps_allowed", kw.get("limit", 0)), ("w", "base_cooldown_speed_+%", kw.get("recovery", 0))]
        return dep.deployed(trap(snap, stats), dep.Scenario(wait_us=wait))["rate"]
    for key, values in (("rearm", (0, 25, 100, 150, 200, 400)), ("limit", (0, 1, 2, 5)), ("recovery", (0, 20, 100, 900))):
        for other in ({}, {"rearm": 100}, {"limit": 3}, {"recovery": 400}):
            rates = [rate(**{**other, key: v}) for v in values]
            assert rates == sorted(rates), (key, other)


def test_the_traps_of_a_player_go_off_a_fifth_of_a_second_apart(snap):
    out = dep.deployed(trap(snap, [("w", "trap_rearm_surpassing_%_chance", 5000), ("w", "number_of_additional_traps_allowed", 90)]))
    assert out["limited_by"] == "trap spacing" and out["rate"] == 5


def test_limits_add_the_points_of_the_kind_and_double(snap):
    import copy
    typed = copy.deepcopy(snap)
    typed["deployers"]["TrapThrowPlayer"]["types"].append("Fire")
    stats = [("a", "base_limit_+", 1), ("a", "elemental_skill_limit_+", 2)]
    assert trap(snap, stats).limit == 6 and trap(typed, stats).limit == 8
    assert trap(typed, stats + [("s", "skill_has_double_limit", 1)]).limit == 16
    more = [("n", "additional_melee_attacking_totems_allowed", 1), ("n", "additional_attacking_totems_allowed", 1)]
    spell = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, more)
    assert spell.limit == 1 and {u[1] for u in spell.unapplied} == {s for _, s, _ in more}
    typed["deployers"]["TotemPlayer"]["implicit"].append("base_skill_summons_melee_attacking_totems")
    assert dep.plan(typed, "TotemPlayer", 1, timing(cast_us=600000), 0, more + [("n", "keystone_ancestral_bond", 1)]).limit == 6
    typed["deployers"]["TotemPlayer"]["kind"] = "ballista"
    full = dep.plan(typed, "TotemPlayer", 1, timing(cast_us=600000), 0, [("n", dep.FULL_FORMATION[0], 1), ("n", dep.TOTEM_LIMIT[0], 39)])
    assert full.throws == 40 and dep.deployed(full)["totems"] == 40  # one placement places them all


def test_totem_duration_takes_the_general_duration_terms(snap):
    def ms(stats, counts=None):
        p = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, stats, counts=counts)
        return p.duration_us, {u[1] for u in p.unapplied}
    assert ms([("n", "totem_duration_+%", 20), ("n", "skill_effect_duration_+%", 30)]) == (18000000, set())
    more = [("s", "support_more_duration_skill_effect_duration_+%_final", 50)]
    assert ms(more + [("n", "skill_effect_duration_+%", 50)])[0] == 27000000
    assert ms([("n", "skill_effect_duration_+%", -300), ("n", "totem_duration_+%", 49)])[0] == 6000000  # -99 at least, then the totem's own
    per = [("n", "skill_effect_duration_+%_per_10_strength", 1)]
    assert ms(per) == (12000000, {per[0][1]}) and ms(per, {"strength": 509}) == (18000000, set())


def test_a_splintering_totem_is_refused(snap):
    import copy
    own = copy.deepcopy(snap)
    own["supports"]["SupportUrgentPlayer"]["constants"][dep.SPLINTERS] = 2
    assert "not modelled" in dep.refused_supports(own, "TotemPlayer", (("SupportUrgentPlayer", 1),))[0]


def test_arming_time_modifiers_and_the_hold(snap):
    assert trap(snap, [("s", "skill_detonation_time_+%", 50), ("s", "trap_arming_duration_+%", -25)]).arming_us == 500000
    assert trap(snap, [("s", "hazards_cant_trigger_x_seconds_after_creation", 3)]).arming_us == 3400000  # added to it


def test_trap_cooldown_recovery_sums_and_each_trap_spends_a_use(snap):
    p = trap(snap, [("a", "placing_traps_cooldown_recovery_+%", 30), ("a", "base_cooldown_speed_+%", 20),
                    ("a", "trap_skill_added_cooldown_count", 1)])
    assert p.cooldown_us == 2000000 and p.stored_uses == 5
    two = trap(snap, [("s", "base_number_of_additional_traps_to_attempt_to_throw", 1)])
    assert two.throws == 2 and dep.deployed(two)["rate"] == Fraction(1, 3)  # the cooldown, not the throw, sets the rate


def test_placement_speed_is_for_totems_only(snap):
    p = trap(snap, [("a", "summon_totem_cast_speed_+%", 50)])
    assert p.place_us == 556000 and p.unapplied[0][1] == "summon_totem_cast_speed_+%"


def test_totem_speed_rows_follow_the_kind_of_the_skill(snap):
    stats = [("n", "totem_skill_attack_speed_+%", 10), ("n", "totem_skill_cast_speed_+%", 20),
             ("n", "ascendency_tactician_totem_skill_speed_+%_final", 15), ("n", "totems_spells_cast_speed_+%_per_active_totem", 4),
             ("n", "totems_attack_speed_+%_per_active_totem", 5), ("n", "number_of_additional_totems_allowed", 2)]
    p = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, stats)  # its skill is a spell
    speed = [(r["stat"], r["kind"], r["value"], r["source"]) for r in p.rows if r["name"] == "Speed"]
    assert speed == [("totem_skill_cast_speed_+%", "INC", 20, "n"),
                     ("ascendency_tactician_totem_skill_speed_+%_final", "MORE", 15, "deployed:n")]
    assert {u[1] for u in p.unapplied} == {"totem_skill_attack_speed_+%", "totems_attack_speed_+%_per_active_totem"}
    rows = dep.standing_rows(p, dep.deployed(p))
    assert [(r["stat"], r["value"]) for r in rows] == [("totems_spells_cast_speed_+%_per_active_totem", 12)]  # three totems


def test_escalating_speed_is_the_average_over_the_lifetime(snap):
    grow = [("s", dep.AGE_SPEED, 5), ("s", dep.AGE_SPEED_CAP, 20)]
    p = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, grow)
    row, = dep.standing_rows(p, dep.deployed(p))
    assert row["value"] == 16  # 20 less (1 + ... + 20) / 5 / 12.012 = 16.50, cut
    short = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, grow + [("s", "totem_duration_+%", -75)])
    assert dep.standing_rows(short, dep.deployed(short))[0]["value"] == 7  # 15 points in 3.003 s: 15 less 120 / 5 / 3.003 = 7.01


def test_totem_life_and_a_declared_hit_rate_shorten_the_lifetime(snap):
    p = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, [("n", "totem_life_+%", 50)], (("SupportHardyPlayer", 1),))
    assert p.life == 127  # 100 at totem level 2, 65% of it, x 1.5 x 1.3 = 126.75, rounded
    hit = (("fire", 50), ("physical", 10))
    assert dep.lifetime_us(p, dep.Scenario(), hit) == p.duration_us
    assert dep.lifetime_us(p, dep.Scenario(hits_per_second=1), hit) == Fraction(p.life * 10 ** 6, 60)
    assert dep.deployed(p, dep.Scenario(hits_per_second=100), hit)["limited_by"] == "duration"
    tough = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0,
                     [("n", "totem_elemental_resistance_%", 90), ("n", "totem_maximum_all_elemental_resistances_%", 5),
                      ("n", "totem_additional_physical_damage_reduction_%", 50), ("n", "totems_regenerate_%_life_per_minute", 600)])
    # 50 x 20% + 10 x 50% = 15 a second, less 10% of 65 life
    assert dep.lifetime_us(tough, dep.Scenario(hits_per_second=1), hit) == min(p.duration_us, Fraction(65 * 10 ** 6) / Fraction(17, 2))


def test_a_totem_has_the_resistances_of_its_skill(snap):
    import copy
    own = copy.deepcopy(snap)
    own["deployers"]["TotemPlayer"]["levels"]["1"]["stats"] = {"totem_elemental_resistance_%": 75, "totem_chaos_resistance_%": 35}
    p = dep.plan(own, "TotemPlayer", 1, timing(cast_us=600000), 0, [("n", "totem_elemental_resistance_%", 10)])
    assert (p.guard["elemental"], p.guard["chaos"]) == (85, 35)
    one = dep.Scenario(hits_per_second=1)
    assert dep.lifetime_us(p, one, (("fire", 40),)) == Fraction(65 * 10 ** 6, 10)  # 75% at most
    assert dep.lifetime_us(p, one, (("chaos", 20),)) == Fraction(65 * 10 ** 6, 13)


def test_greatwood_sets_the_limit_and_scales_with_declared_totems(snap):
    p = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, [("a", "number_of_additional_totems_allowed", 2)],
                 (("SupportGreatwoodPlayer", 1),))
    assert p.limit == 1 and not dep.standing_rows(p, dep.deployed(p))
    near = dep.Scenario(totems_near=9)
    row, = dep.standing_rows(p, dep.deployed(p, near), near)
    assert (row["kind"], row["value"], row["name"]) == ("MORE", 50, "Damage")  # 10% for each of at most 5


def test_supports_that_do_not_fit_are_refused(snap):
    assert dep.refused_supports(snap, "TotemPlayer", (("SupportUrgentPlayer", 1),)) == []
    assert "does not support" in dep.refused_supports(snap, "TrapThrowPlayer", (("SupportUrgentPlayer", 1),))[0]


def test_gem_levels_of_the_kind(snap):
    stats = [("a", "trap_skill_gem_level_+", 2), ("a", "hazard_skill_gem_level_+", 1), ("a", "totem_skill_gem_level_+", 4)]
    assert dep.level_bonus(snap, "TrapThrowPlayer", stats)[0] == 3 and dep.level_bonus(snap, "TotemPlayer", stats)[0] == 4


def test_trap_damage_row_applies_to_traps_only(snap):
    p = dep.plan(snap, "TrapThrowPlayer", 1, timing(cd=3000000, stored=4), 556000, [("belt", "trap_damage_+%", 30)])
    assert p.rows and p.rows[0]["value"] == 30
    t = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, [("belt", "trap_damage_+%", 30)])
    assert not t.rows and t.unapplied


def test_a_skill_that_deals_no_hit_damage_is_not_scored(snap):
    child = {"effect": "Gas", "support": False, "types": ["Hit"], "implicit": [cat.NO_HIT]}
    assert cat.scored_child({"children": [child]}) is None
    assert cat.scored_child({"children": [{**child, "implicit": []}]}) == "Gas"


def test_unknown_deployer_and_level_refuse(snap):
    with pytest.raises(ValueError):
        dep.plan(snap, "Nope", 1, timing(), 0)
    with pytest.raises(ValueError):
        dep.plan(snap, "TotemPlayer", 9, timing(cast_us=600000), 0)


KINDS = {"DarkEffigyPlayer": "totem", "SummonMetaTotemSpellTotemPlayer": "totem", "MetaMortarCannonPlayer": "ballista",
         "FreezingTrapThrowPlayer": "trap", "WeaverTrapThrowPlayer": "trap"}


def claims(steam_build="27491293", unused=(), **more):
    kinds = {**KINDS, **more}
    scored = {**dict.fromkeys(kinds), "DarkEffigyPlayer": "DarkEffigyProjectilePlayer", "FreezingTrapThrowPlayer": "FreezingTrapPlayer"}
    own = {"totem": (["SummonsTotem"], []), "ballista": (["SummonsTotem"], [cat.BALLISTA_FLAG]), "trap": (["ThrowsTrap"], [])}
    skills = [{"id": k, "types": own[v][0], "stats": own[v][1]} for k, v in kinds.items()]
    return cm.deployed_claims({"deployers": sorted(kinds), "scored": scored, "unused": unused}, skills, steam_build)


def test_a_stat_is_modeled_only_when_every_skill_of_its_kind_is_scored():
    c = claims()
    assert c["deployers"] == set(KINDS) - {"WeaverTrapThrowPlayer"}
    assert c["children"] == {"DarkEffigyProjectilePlayer", "FreezingTrapPlayer"}  # not the other skills a trap sets off
    for stat in ("totem_damage_+%", "summon_totem_cast_speed_+%", "totem_duration_+%", "number_of_additional_totems_allowed",
                 "ballista_damage_+%"):
        status, reader, why = c["mod_stats"][stat]
        assert (status, reader) == ("modeled", dep.READER) and "MetaMortarCannonPlayer 7 of 8" in why, stat
        assert ("SummonMetaTotemSpellTotemPlayer" in why) == (stat != "ballista_damage_+%")
    status, _, why = c["mod_stats"]["trap_damage_+%"]
    assert status == "partial" and "1 of 2" in why and "WeaverTrapThrowPlayer" in why
    # a new totem of the client that nothing scores takes the totem stats back, and leaves the ballista stats alone
    new = claims(NewTotemPlayer="totem")
    status, _, why = new["mod_stats"]["totem_damage_+%"]
    assert status == "partial" and "3 of 4" in why and "NewTotemPlayer" in why
    assert claims(NewTotemPlayer="totem", unused=("NewTotemPlayer",))["mod_stats"]["totem_damage_+%"][0] == "modeled"  # nobody can have it
    assert new["stats"]["base_totem_duration"][0] == "partial" and new["mod_stats"]["ballista_damage_+%"][0] == "modeled"


def test_a_stat_that_names_the_gems_in_a_totem_is_partial_while_some_are_refused(monkeypatch, tmp_path):
    names = ("totem_skill_attack_speed_+%", "totem_skill_cast_speed_+%", "ballista_attack_speed_+%")
    c = claims()
    assert all(c["mod_stats"][s][0] == "partial" and "skills in a totem" in c["mod_stats"][s][2] for s in names)
    assert c["support_stats"][names[0]][0] == "partial"
    other = claims(steam_build="1")  # the recorded counts are of another client
    assert other["mod_stats"][names[0]][0] == "partial" and "not counted" in other["mod_stats"]["totem_damage_+%"][2]
    survey = {"steam_build": "2", "totems": {"MetaMortarCannonPlayer": {"kinds": {"Attack": {"admitted": 8, "scored": 8}}}}}
    monkeypatch.setattr(cm, "SOCKETED", tmp_path / "s.json")
    cm.SOCKETED.write_text(json.dumps(survey), encoding="utf-8")
    assert claims(steam_build="2")["mod_stats"][names[0]][0] == "modeled"


def test_a_claim_that_needs_an_input_says_so_and_what_is_read_for_some_skills_stays_partial():
    c = claims()
    for table, stat in (("mod_stats", "totem_damage_+%_per_rage"), ("mod_stats", "totem_life_+%"), ("stats", dep.CHARGE_LIFE),
                        ("stats", dep.CHARGE_DAMAGE), ("stats", dep.CHARGE_DURATION), ("stats", dep.CHARGES_ANY),
                        ("support_stats", dep.NEAR_DAMAGE)):
        status, _, why = c[table][stat]
        assert status == "modeled_declared" and why.startswith("scenario input declared"), stat
    for table, stat in (("mod_stats", "base_limit_+"), ("mod_stats", dep.TOTEM_ACTIVE_SPEED), ("mod_stats", "hazard_damage_+%"),
                        ("support_stats", "skill_has_double_limit")):
        assert c[table][stat][0] == "partial" and c[table][stat][2], stat
    assert not set(dep.KIND_FLAGS) & (set(c["stats"]) | set(c["mod_stats"]) | set(c["support_stats"]))
    assert cm.deployed_claims(None)["deployers"] == set()


class FakeReplay:
    class _Timed:
        @staticmethod
        def timing_row(skill, level):
            return timing(cast_us=600000) if skill == "TotemPlayer" else timing(cd=3000000, stored=4)

    _timed = _Timed()

    def required_classes(self, skill):
        return {"MacePlayer": ("Any Mace", frozenset({"Mace"})), "Slam": ("Any Mace", frozenset({"Mace"})),
                "Shot": ("Bow", frozenset({"Bow"}))}.get(skill)

    def weapon_class(self, base):
        return {"mace": "Mace", "bow": "Bow"}.get(base)

    @contextlib.contextmanager
    def deploying(self, skill, types, weapon=False):
        self.during = (skill, types, weapon)
        yield

    def weapon_implicit_stats(self, base):
        return ([("trap_rearm_surpassing_%_chance", 100), ("trap_implicit_trap_rearm_time_override_ms", 4000)]
                if base == "trap" else [])

    def resolve(self, request):
        return type("T", (), {"weapon_us": 556000})(), None


class FakeScorer:
    def __init__(self, snap):
        self.deployables, self.replay, self.uptime = snap, FakeReplay(), None
        self.scored = None
        self.rules = type("R", (), {"monster_max_resist": 75})()

    def _request(self, build, enemy, counts):
        return build

    def raw_stats(self, build):
        return [("amulet", "totem_damage_+%", 40)]

    def _score_one(self, build, enemy):
        from pob2opt.evaluation import client_score as cs
        self.scored = build
        return cs.Score("scored", (), True, Fraction(0), Fraction(10), None, Fraction(2), 100, None, Fraction(1), cs.THRESHOLD)


def test_score_deployed_scores_the_child_with_the_plan(snap):
    from pob2opt.evaluation import client_score as cs, deployed_score as ds
    scorer = FakeScorer(snap)
    r = ds.score_deployed(scorer, cs.Build("Witch", 50, "TotemPlayer", 1, (), (), (), None), None)
    assert r.status == "scored" and r.child == "ChildPlayer" and r.kind == "totem"
    assert scorer.scored.skill == "ChildPlayer" and scorer.scored.extra_rows[0]["value"] == 40
    assert scorer.scored.conditions == {"while you have a Totem"}
    assert (r.damage, r.rate, r.dps_per_unit, r.dps) == (10, 2, 20, 20)
    item = {"slot": "Weapon 1", "base_id": "trap", "mods": []}
    t = ds.score_deployed(scorer, cs.Build("Ranger", 50, "TrapThrowPlayer", 1, (), (item,), (), None), None,
                          dep.Scenario(wait_us=1000000))
    assert t.status == "scored" and t.plan["rearm_pct"] == 100 and t.plan["rearm_us"] == 4000000
    assert "trap_rearm_surpassing_%_chance" in scorer.scored.neutral_weapon_stats
    assert t.dps == Fraction(20, 3)  # one throw per 3 s, two triggers of 10
    refused = ds.score_deployed(scorer, cs.Build("Ranger", 50, "TrapThrowPlayer", 1, (), (item,), (("SupportUrgentPlayer", 1),), None), None)
    assert refused.status == "refused" and "does not support" in refused.reasons[0]
    assert ds.score_deployed(scorer, cs.Build("Witch", 50, "Nope", 1, (), (), (), None), None).status == "refused"
    assert ds.score_deployed(FakeScorer(None), cs.Build("Witch", 50, "TotemPlayer", 1, (), (), (), None), None).status == "refused"


def test_from_client_with_deployables_needs_its_hash_and_uses_the_promoted_inputs(monkeypatch):
    from pob2opt.evaluation import client_score as cs
    keys = {k: "0" * 64 for k in cs.PIN_KEYS}
    with pytest.raises(ValueError, match="deployables"):
        cs.from_client(None, None, keys, deployables=True)
    calls = []

    def captures(install, tools, supports):
        calls.append(supports)
        raise RuntimeError("stop")
    monkeypatch.setattr(cat, "captures", captures)
    with pytest.raises(RuntimeError, match="stop"):
        cs.from_client(None, None, {**keys, "deployables": "0" * 64}, deployables=True)
    assert calls == ["v3"]


def test_a_resolved_level_gets_no_totem_level_a_second_time(snap, monkeypatch):
    from pob2opt.evaluation import client_score as cs, deployed_score as ds
    asked = []
    monkeypatch.setattr(ds.deployables, "level_bonus", lambda *a: asked.append(a) or (0, ()))
    build = cs.Build("Witch", 50, "TotemPlayer", 1, (), (), (), None, level_final=True)
    scorer = FakeScorer(snap)
    assert ds.score_deployed(scorer, build, None).status == "scored" and not asked and scorer.scored.level_final
    ds.score_deployed(scorer, dataclasses.replace(build, level_final=False), None)
    assert len(asked) == 1


# ---------------------------------------------------------------------------------------------------------------------
# Totems with a socketed skill, the charge detonator, damage per count, placement speed
# ---------------------------------------------------------------------------------------------------------------------


def with_meta(snap, constants=None, implicit=(), taken=("Spell",), support=()):
    """The synthetic snapshot with a totem that takes a skill of the types `taken`, no channelled one."""
    s = copy.deepcopy(snap)
    base = s["deployers"]["TotemPlayer"]
    s["deployers"]["MetaPlayer"] = {**base, "effect": "MetaPlayer", "types": ["SummonsTotem", "Meta"], "implicit": list(implicit),
                                    "constants": {**base["constants"], **(constants or {})},
                                    "children": [{"effect": "SupportMeta", "support": True, "types": [], "implicit": []}]}
    s["supports"]["SupportMeta"] = {"allowed": list(taken), "excluded": ["Channel"], "added": ["UsedByTotem"], "implicit": list(support),
                                    "constants": {}, "levels": {}, "weapons": []}
    return s


SPELL_TOTEM = {dep.CHARGES_ANY: 3, dep.CHARGE_DAMAGE: 20, dep.CHARGE_DURATION: 20, dep.CHARGE_LIFE: 20}
BOLT = {"skill": "Bolt", "types": frozenset({"Spell", "UsedByTotem"}), "cooldown_us": 0}


def meta_plan(s, stats=(), socketed=BOLT, charges=(), counts=None, cd=0):
    return dep.plan(s, "MetaPlayer", 1, timing(cast_us=600000, cd=cd, stored=1 if cd else 0), 0, list(stats), socketed=socketed,
                    charges=charges, counts=counts)


def test_the_client_types_decide_which_skill_a_totem_takes(snap):
    s = with_meta(snap)
    assert dep.meta_support(s, "MetaPlayer") == "SupportMeta" and dep.meta_support(s, "TotemPlayer") is None
    assert dep.refused_socketed(s, "MetaPlayer", "Bolt", {"Spell"}) == []
    assert "do not admit" in dep.refused_socketed(s, "MetaPlayer", "Beam", {"Spell", "Channel"})[0]
    assert "do not admit" in dep.refused_socketed(s, "MetaPlayer", "Slam", {"Attack"})[0]
    assert "not a skill" in dep.refused_socketed(s, "MetaPlayer", "Nope", frozenset())[0]
    assert dep.socketed_types(s, "MetaPlayer", {"Spell"}) == {"Spell", "UsedByTotem"}


def test_each_charge_mix_gives_its_own_damage_duration_and_life(snap):
    s = with_meta(snap, SPELL_TOTEM)
    mixes = dep.charge_mixes(s, "MetaPlayer")
    assert [dict(m) for m in mixes] == [{"power": 3 - e, "endurance": e} for e in range(4)]
    assert dep.charge_mixes(s, "MetaPlayer", [("node", "keystone_ancestral_bond", 1)]) == [()]  # it asks none, so none are consumed
    assert dep.charge_mixes(s, "TotemPlayer") == [()]
    plain, power, both = (meta_plan(s, charges=c) for c in ((), mixes[0], mixes[2]))
    assert plain.duration_us == power.duration_us == 12000000 and plain.life == power.life and not plain.rows
    assert [(r["kind"], r["value"]) for r in power.rows] == [("MORE", 60)]
    assert both.duration_us == 16800000 and both.life == Fraction(plain.life * 14, 10)  # 12 s x 1.4
    assert [r["value"] for r in both.rows] == [20]


def test_charges_per_second_cap_the_totems(snap):
    s = with_meta(snap, SPELL_TOTEM)
    p = meta_plan(s, [("x", "number_of_additional_totems_allowed", 9)], charges=(("power", 3), ("endurance", 0)))
    assert dep.deployed(p)["totems"] == 0  # no charges are assumed
    free = dep.deployed(p, dep.Scenario(charges_per_s={"power": 100}))
    assert free["totems"] == 10 and free["charges_per_s"]["power"] == Fraction(30 * 10 ** 6, 12000000)
    capped = dep.deployed(p, dep.Scenario(charges_per_s={"power": 0.5}))
    assert capped["totems"] == Fraction(12000000, 6 * 10 ** 6) and capped["limited_by"] == "charges"
    assert capped["charges_per_s"]["power"] == Fraction(1, 2)
    assert dep.deployed(p, dep.Scenario(charges_per_s={"endurance": 5}))["totems"] == 0
    counts = [dep.deployed(p, dep.Scenario(charges_per_s={"power": c}))["totems"] for c in (0, 0.1, 0.5, 1, 3, 50)]
    assert counts == sorted(counts) and counts[-1] == 10


def test_a_fixed_limit_takes_no_limit_modifier_and_the_pause_is_reported(snap):
    s = with_meta(snap, {dep.FIXED_LIMIT: 10, dep.IDLE: 50, dep.CHARGES_ENDURANCE: 3})
    del s["deployers"]["MetaPlayer"]["constants"]["base_number_of_totems_allowed"]
    p = meta_plan(s, [("x", "number_of_additional_totems_allowed", 2), ("x", "base_limit_+", 1), ("x", "keystone_ancestral_bond", 1)])
    assert p.limit == 10 and p.idle_pct == 50
    assert {st for _, st, _ in p.unapplied} >= {"number_of_additional_totems_allowed", "base_limit_+", "keystone_ancestral_bond"}
    assert [dict(m) for m in dep.charge_mixes(s, "MetaPlayer")] == [{"power": 0, "endurance": 3}]


def test_the_cooldown_of_the_socketed_grenade_joins_the_totems_own(snap):
    s = with_meta(snap, {}, (cat.BALLISTA_FLAG,), ("Grenade",), (dep.ADDS_COOLDOWN,))
    nade = {"skill": "Nade", "types": frozenset({"Attack", "Grenade"}), "cooldown_us": 3000000}
    p = meta_plan(s, socketed=nade, cd=1000000)
    assert p.kind == "ballista" and p.cooldown_us == 4026000  # 1 s and 3 s, on the next tick
    faster = meta_plan(s, [("x", "grenade_skill_cooldown_speed_+%", 100)], socketed=nade, cd=1000000)
    assert faster.cooldown_us == 2013000 and faster.child_recovery_pct == p.child_recovery_pct + 100
    many = meta_plan(s, [("x", "number_of_additional_totems_allowed", 9)], socketed=nade, cd=1000000)
    out = dep.deployed(many)
    assert out["totems"] == Fraction(12000000, 4026000) and out["limited_by"] == "cooldown"


def test_totem_damage_per_count_needs_the_count_except_devotion(snap):
    stats = [("x", "totem_damage_+%_per_rage", 1), ("x", "totem_damage_+%_per_active_curse_on_self", 10),
             ("x", "totem_damage_+%_per_10_devotion", 4), ("x", "base_devotion", 25)]

    def rows(more=(), counts=None):
        p = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, stats + list(more), counts=counts)
        return {r["stat"]: r["value"] for r in p.rows}, {st for _, st, _ in p.unapplied}
    got, left = rows()
    assert got == {"totem_damage_+%_per_10_devotion": 8}  # 25 Devotion are two whole tens
    assert left == {"totem_damage_+%_per_rage", "totem_damage_+%_per_active_curse_on_self"}
    got, left = rows([("x", "rage_effect_+%", 50)], {"rage": 15, "curses_on_self": 2})
    assert got["totem_damage_+%_per_rage"] == 22 and got["totem_damage_+%_per_active_curse_on_self"] == 20 and not left
    assert "totem_damage_+%_per_rage" not in rows([("x", "keystone_druidic_rage", 1)], {"rage": 15})[0]
    assert "totem_damage_+%_per_rage" not in rows([("x", "rage_effect_+%", -150)], {"rage": 15})[0]


def test_skill_speed_joins_the_placement_speed_of_a_totem_only_without_a_state(snap):
    p = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0,
                 [("x", "skill_speed_+%", 20), ("x", "summon_totem_cast_speed_+%", 30), ("x", "skill_speed_+%_while_shapeshifted", 40)])
    assert p.place_us == 400000 and [st for _, st, _ in p.unapplied] == ["skill_speed_+%_while_shapeshifted"]
    with pytest.raises(ValueError):
        dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, [("x", "skill_speed_+%", -100)])


def test_pulses_set_off_a_full_limit_of_traps_and_one_more_totem_never_sets_off_fewer(snap):
    trap = dep.plan(snap, "TrapThrowPlayer", 1, timing(cd=3000000, stored=4), 556000)
    # armed again after 0.67 s: every pulse of 2.5 s finds all five traps ready
    assert dep.pulsed(trap, Fraction(5, 2), 1) == 2
    rates = [dep.pulsed(trap, Fraction(5, 2), n) for n in (1, Fraction(3, 2), 2, 3, 4, 5, 20)]
    assert rates == sorted(rates) and rates[1] == 3 and rates[-1] == 5  # traps of one player go off 0.2 s apart
    slow = dep.plan(snap, "TrapThrowPlayer", 1, timing(cd=3000000, stored=4), 556000,
                    [("x", "trap_implicit_trap_rearm_time_override_ms", 4000)])
    assert dep.pulsed(slow, Fraction(5, 2), 1) == 1  # 4.4 s to arm: every second pulse
    # known case where a faster pulse is worse: 2.2 s falls just short of the arming, 2.5 s does not wait longer than 5 s
    assert dep.pulsed(slow, Fraction(22, 10), 1) < dep.pulsed(slow, Fraction(25, 10), 1)


class MetaScorer(FakeScorer):
    """Damage follows the rows and the rate the speed rows, so the best charge mix is the client's rule and not the order of the mixes."""

    stats = ()

    def __init__(self, snap):
        super().__init__(snap)
        self.replay.skill_tags = lambda skill: {"Bolt": frozenset({"Spell"}), "Slam": frozenset({"Attack"})}.get(skill, frozenset())
        self.replay._timed = type("T", (), {"timing_row": staticmethod(
            lambda skill, level: None if level > 20 else timing(cast_us=600000) if skill != "TrapThrowPlayer" else timing(cd=3000000, stored=4))})()

    def raw_stats(self, build):
        return list(self.stats)

    def _score_one(self, build, enemy):
        from pob2opt.evaluation import client_score as cs
        self.scored, damage = build, Fraction(10)
        for r in build.extra_rows:
            if r["name"] == "Damage":
                damage *= Fraction(100 + r["value"], 100)
        return cs.Score("scored", (), True, Fraction(0), damage, None, Fraction(3), 100, None, Fraction(1), cs.THRESHOLD)


def meta_build(skill="MetaPlayer", weapon=(), supports=()):
    from pob2opt.evaluation import client_score as cs
    return cs.Build("Witch", 50, skill, 1, (), weapon, supports, None)


def test_the_blasts_a_totem_leaves_behind_count_and_a_blast_that_cannot_be_scored_is_named(snap, monkeypatch):
    from pob2opt.evaluation import blast_score, deployed_score as ds
    scorer, bolt = MetaScorer(with_meta(snap, SPELL_TOTEM)), dep.Socketed("Bolt", 7, part=2)
    paid = dep.Scenario(charges_per_s={"power": 100, "endurance": 100})
    plain, seen = ds.score_deployed(scorer, meta_build(), None, paid, bolt), []
    assert "blast" not in plain.deployed and scorer.scored.part == 2
    monkeypatch.setattr(blast_score, "in_totem", lambda s, b: (dataclasses.replace(b, part=1), "blast"))
    monkeypatch.setattr(blast_score, "deployed", lambda s, b, enemy, blast, rate, totems: seen.append((b.part, blast, rate, totems)) or (
        {"open": "not covered yet: x"}, Fraction(5), None))
    got = ds.score_deployed(scorer, meta_build(), None, paid, bolt)
    totems = got.deployed["totems"]
    assert seen[-1] == (1, "blast", got.rate, totems) and got.deployed["blast"] == {"open": "not covered yet: x"}
    assert scorer.scored.part == 1 and got.dps == plain.dps + 5 * totems and got.dps_per_unit == plain.dps_per_unit + 5
    assert got.not_covered is None
    scorer.mode = "standard/1"  # there a blast that is not counted is a gap of the totem's score
    assert ds.score_deployed(scorer, meta_build(), None, paid, bolt).not_covered == {
        "kind": "not covered yet", "missing": ["x"], "hits_err": "low"}
    after = dataclasses.replace(scorer._score_one(scorer.scored, None), coverage=Fraction(1, 2), unapplied=(("a", "b", "c", 1, "d"),))
    scorer.threshold, scorer._finish = 0, lambda s: s
    monkeypatch.setattr(blast_score, "deployed", lambda *a: ({}, Fraction(5), after))
    got = ds.score_deployed(scorer, meta_build(), None, paid, bolt)
    assert got.damage * got.rate == got.dps_per_unit == plain.dps_per_unit + 5  # a use counts its blasts
    assert got.coverage == Fraction(1, 2) and got.unapplied


def test_score_deployed_scores_the_socketed_skill_with_the_best_charges(snap):
    from pob2opt.evaluation import deployed_score as ds
    scorer = MetaScorer(with_meta(snap, SPELL_TOTEM))
    bolt = dep.Socketed("Bolt", 7)
    paid = dep.Scenario(charges_per_s={"power": 100, "endurance": 100})
    r = ds.score_deployed(scorer, meta_build(), None, paid, bolt)
    assert r.status == "scored" and r.child == "Bolt" and scorer.scored.skill_level == 7
    assert scorer.replay.during == ("Bolt", {"Spell", "UsedByTotem"}, False) and r.deployed["charge_supply"]["basis"] == "declared"
    assert r.plan["charges"] == {"power": 3, "endurance": 0} and r.dps == 48  # 10 x 1.6 x 3, one totem at the limit
    scorer.stats = (("x", "number_of_additional_totems_allowed", 99),)
    r = ds.score_deployed(scorer, meta_build(), None, paid, bolt)
    assert r.plan["charges"]["endurance"] > 0  # the duration binds, so it is worth charges
    last = 0
    for n in range(0, 60, 3):
        scorer.stats = (("x", "number_of_additional_totems_allowed", n),)
        dps = ds.score_deployed(scorer, meta_build(), None, paid, bolt).dps
        assert dps >= last
        last = dps
    scorer.stats = ()
    r = ds.score_deployed(scorer, meta_build(), None, None, bolt)
    assert r.dps == 0 and "no charges" in r.reasons[0] and r.deployed["charge_supply"]["basis"].startswith("none")
    scorer.stats = (("tree", "keystone_ancestral_bond", 1),)
    for scenario in (None, paid):  # two totems, no charges and no bonus
        r = ds.score_deployed(scorer, meta_build(), None, scenario, bolt)
        assert r.dps == 60 and r.plan["charges"] == {}


def test_charges_come_from_the_charge_model_when_none_are_declared(snap, monkeypatch):
    from pob2opt.combat import uptime
    from pob2opt.evaluation import deployed_score as ds
    scorer = MetaScorer(with_meta(snap, SPELL_TOTEM))
    scorer.uptime = {"enablers": {}, "generators": {}, "random": {}, "more": {}, "duration": {}, "character_maxima": dict.fromkeys(uptime.TYPES, 3),
                     "base_duration": {"seconds": 15}, "periodic": {"power_every_ms": {"charge": "power"}}}
    scorer._uptime_stats = lambda build, scenario, s: ([("tree", "power_every_ms", 8000)], [])
    enemy = type("E", (), {"hit": type("H", (), {"hit_rate": 1.0, "damage": ()})()})()
    r = ds.score_deployed(scorer, meta_build(), enemy, None, dep.Socketed("Bolt", 1))
    # a Power Charge every 8 s is a totem every 24 s, which stands 12 s
    assert r.plan["charges"] == {"power": 3, "endurance": 0} and r.deployed["totems"] == Fraction(1, 2) and r.dps == 24
    assert r.deployed["charge_supply"]["basis"].startswith("charge model")
    assert ds.score_deployed(scorer, meta_build(), enemy, dep.Scenario(charges_per_s={}), dep.Socketed("Bolt", 1)).dps == 0  # declared: none


def test_batches_of_charges_against_a_simulation():
    import random
    assert dep.batches_per_s(3, 0.125, 0, 15, 3, True) == 0.125
    assert dep.batches_per_s(3, 0.05, 0, 15, 3, True) == 0  # each charge is gone before the next
    assert dep.batches_per_s(3, 0.125, 100, 15, 3, True) == 3 / 16 and dep.batches_per_s(3, 1, 0, 15, 2) == 0 == dep.batches_per_s(3, 0, 0, 15, 3)
    for rate, more in ((0.05, 0), (0.1, 50), (0.3, 130)):
        rng, t, have, made = random.Random(7), 0.0, 0, 0
        for _ in range(200000):
            gap = rng.expovariate(rate)
            t += gap
            have = (have if gap <= 15 else 0) + 1 + more // 100 + (rng.random() < more % 100 / 100)
            if have >= 3:
                have, made = 0, made + 3
        assert dep.batches_per_s(3, rate, more, 15, 3) == pytest.approx(made / t, rel=0.02)
    rates = [dep.batches_per_s(3, r / 50, 0, 15, 3) for r in range(1, 200)]
    assert rates == sorted(rates)


def test_a_stat_the_charge_model_cannot_read_gives_no_charges_and_no_error(snap):
    from pob2opt.evaluation import deployed_score as ds
    scorer = MetaScorer(with_meta(snap, SPELL_TOTEM))
    scorer.uptime = {}
    build = dataclasses.replace(meta_build(), extra_stats=(("tree", "x", Fraction(1, 2)),))
    r = ds.score_deployed(scorer, build, None, None, dep.Socketed("Bolt", 1))
    assert r.dps == 0 and "charge model refuses" in r.deployed["charge_supply"]["basis"]


def test_a_collection_without_the_unused_gems_is_refused():
    with pytest.raises(ValueError, match="collect again"):
        cm.deployed_claims({"deployers": [], "scored": {}})


def test_a_rate_of_charges_that_is_no_rate_is_refused():
    for bad in ({"power": -1}, {"power": float("nan")}, {"power": float("inf")}, {"power": True}, {"power": "1"}, {"frenzy": 1}):
        with pytest.raises(ValueError, match="charges_per_s"):
            dep.Scenario(charges_per_s=bad)


def test_the_weapon_of_the_totem_and_of_its_support(snap):
    from pob2opt.evaluation import deployed_score as ds
    s = with_meta(snap, taken=("Attack",))
    s["supports"]["SupportMeta"]["weapons"] = ["Mace"]
    s["deployers"]["MacePlayer"] = {**s["deployers"]["MetaPlayer"], "effect": "MacePlayer"}
    scorer = MetaScorer(s)
    tags = scorer.replay.skill_tags
    scorer.replay.skill_tags = lambda skill: frozenset({"Attack"}) if skill in ("Shot", "Any") else tags(skill)

    def score(skill, weapon):
        items = ({"slot": "Weapon 1", "base_id": weapon, "mods": []},) if weapon else ()
        return ds.score_deployed(scorer, meta_build("MacePlayer", items), None, None, dep.Socketed(skill, 1))
    assert score("Slam", "mace").status == score("Any", "mace").status == "scored"  # a skill without a weapon requirement is let in
    assert "takes skills for Mace" in score("Shot", "mace").reasons[0]
    for weapon in ("bow", None):
        assert "needs another weapon (Any Mace)" in score("Slam", weapon).reasons[0]


def test_declared_cooldown_recovery_joins_the_builds(snap):
    trap = [dep.plan(snap, "TrapThrowPlayer", 1, timing(cd=3000000, stored=4), 556000, [("x", "placing_traps_cooldown_recovery_+%", 50)],
                     recovery_pct=r).cooldown_us for r in (100, 200)]
    assert trap == [2000000, 1200000]  # 3 s at 150% and at 250%
    s = with_meta(snap, {}, (cat.BALLISTA_FLAG,), ("Grenade",), (dep.ADDS_COOLDOWN,))
    nade = {"skill": "Nade", "types": frozenset({"Attack", "Grenade"}), "cooldown_us": 3000000}
    p = dep.plan(s, "MetaPlayer", 1, timing(cast_us=600000, cd=1000000, stored=1), 0, [], socketed=nade, recovery_pct=200)
    assert p.cooldown_us == 2013000 and p.child_recovery_pct == 200
    with pytest.raises(ValueError, match="recovery"):
        dep.plan(s, "MetaPlayer", 1, timing(cast_us=600000, cd=1000000, stored=1), 0, [], socketed=nade, recovery_pct=0)


def test_a_support_that_excludes_the_types_a_totem_adds_is_refused_in_the_totem():
    from pob2opt.catalog import hit_supports
    from pob2opt.combat.damage_replay import DamageReplay
    replay = DamageReplay.__new__(DamageReplay)
    replay.deployed_skills, replay._tags = frozenset(), {"Bolt": frozenset({"Spell"})}
    mod = {"stat": "x", "name": "Damage", "kind": "MORE", "value": 20, "types": None, "tags": [], "requires": []}
    index = {("SupportX", 1): {"effect_id": "SupportX", "level": 1, "allowed": ["Spell"], "excluded": ["UsedByProxy"], "required": [], "mods": [mod]}}

    def scaled():
        return hit_supports.scale({"fire": (10, 10)}, replay._tags["Bolt"], (("SupportX", 1),), index)
    alone = scaled()
    with replay.deploying("Bolt", {"Spell", "UsedByTotem", "UsedByProxy"}):
        with pytest.raises(ValueError, match="does not support this skill"):
            scaled()
    assert scaled() == alone and not replay.deployed_skills


def test_only_the_cannon_opens_the_weapon_of_a_grenade(snap):
    from pob2opt.combat.damage_replay import DamageReplay
    from pob2opt.evaluation import deployed_score as ds
    replay = DamageReplay.__new__(DamageReplay)
    replay.deployed_skills, replay._tags = frozenset({"ChildPlayer"}), {}
    scorer, during = MetaScorer(with_meta(snap, taken=("Grenade", "Spell"))), []
    tags = scorer.replay.skill_tags
    scorer.replay.skill_tags = lambda skill: frozenset({"Attack", "Grenade"}) if skill == "Nade" else tags(skill)
    scorer.replay.deploying = replay.deploying
    score = scorer._score_one
    scorer._score_one = lambda build, enemy: during.append(replay.deployed_skills) or score(build, enemy)
    for skill in ("Nade", "Bolt"):
        assert ds.score_deployed(scorer, meta_build(), None, None, dep.Socketed(skill, 1)).status == "scored"
    assert during == [{"ChildPlayer", "Nade"}, {"ChildPlayer"}]
    with pytest.raises(ValueError):
        with replay.deploying("Nade", {"Attack"}, True):
            assert replay._tags == {"Nade": {"Attack"}}
            raise ValueError
    assert replay.deployed_skills == {"ChildPlayer"} and not replay._tags


def test_score_deployed_refuses_a_missing_wrong_or_unknown_socketed_skill(snap):
    from pob2opt.evaluation import deployed_score as ds
    scorer = MetaScorer(with_meta(snap))
    for build, socketed, why in ((meta_build(), None, "name it"), (meta_build(), dep.Socketed("Slam", 1), "do not admit"),
                                 (meta_build(), dep.Socketed("Nope", 1), "not a skill"), (meta_build(), dep.Socketed("Bolt", 99), "no level 99"),
                                 (meta_build("TotemPlayer"), dep.Socketed("Bolt", 1), "of its own"),
                                 (meta_build(), dep.Socketed("Bolt", 1, 1, (("SupportUrgentPlayer", 1),)), "build.supports")):
        r = ds.score_deployed(scorer, build, None, None, socketed)
        assert r.status == "refused" and why in r.reasons[0], why


def with_detonator(snap):
    s = copy.deepcopy(snap)
    s["deployers"]["PulsePlayer"] = {
        **s["deployers"]["TotemPlayer"], "effect": "PulsePlayer", "implicit": [dep.DETONATOR],
        "children": [{"effect": "Pulse", "support": False, "types": ["Area"], "implicit": [], "levels": {"1": {"stats": {}}},
                      "constants": {dep.PULSE_EVERY: 2500, dep.PULSE_DAMAGE: -30}}]}
    return s


def test_the_detonator_scores_the_traps_it_sets_off_and_is_not_placed_when_it_costs_dps(snap):
    from types import SimpleNamespace
    from pob2opt.evaluation import deployed_score as ds
    enemy = SimpleNamespace(hit=SimpleNamespace(damage=(), crit_chance=0, crit_bonus=0))
    scorer = MetaScorer(with_detonator(snap))
    trap = dep.Socketed("TrapThrowPlayer", 1)
    r = ds.score_deployed(scorer, meta_build("PulsePlayer"), enemy, None, trap)
    assert r.status == "scored" and r.deployed["placed"]
    assert r.deployed["dps_without"] == Fraction(10, 3) and r.dps == 14  # two triggers a second at 7 damage
    last = 0
    for n in range(5):
        scorer.stats = (("x", "number_of_additional_totems_allowed", n),)
        dps = ds.score_deployed(scorer, meta_build("PulsePlayer"), enemy, None, trap).dps
        assert dps >= last
        last = dps
    scorer.stats = ()
    s = scorer.deployables["deployers"]["PulsePlayer"]["children"][0]["constants"]
    s[dep.PULSE_EVERY] = 60000
    r = ds.score_deployed(scorer, meta_build("PulsePlayer"), enemy, None, trap)
    assert not r.deployed["placed"] and r.dps == r.deployed["dps_without"] == Fraction(10, 3)
    for wrong in (None, dep.Socketed("TotemPlayer", 1), dep.Socketed("Nope", 1)):
        assert "name the trap" in ds.score_deployed(scorer, meta_build("PulsePlayer"), enemy, None, wrong).reasons[0]
    r = ds.score_deployed(scorer, meta_build("PulsePlayer", supports=(("Unknown", 1),)), enemy, None, trap)
    assert r.status == "refused" and "Unknown" in r.reasons[0]
