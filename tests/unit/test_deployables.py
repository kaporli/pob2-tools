"""Deployed skills (#333): the catalog reader on synthetic client tables, the plan and the deployed count, the coverage claims."""
import sys
from fractions import Fraction
from pathlib import Path

import pytest

from pob2opt.catalog import deployables as cat
from pob2opt.combat import deployables as dep

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import coverage_map as cm  # noqa: E402

STATS = ["base_totem_duration", "base_number_of_totems_allowed", "summon_totem_cast_speed_+%", "skill_used_by_totem", "is_hazard"]
TYPES = ["SummonsTotem", "ThrowsTrap", "Attack", "Hit", "TotemsAreBallistae"]


def effect(eid, stat_set, active, cast, support=False, allowed=()):
    return {"Id": eid, "IsSupport": support, "StatSet": stat_set, "ActiveSkill": active, "CastTime": cast,
            "AllowedActiveSkillTypes": list(allowed), "AddedActiveSkillTypes": [], "ExcludedActiveSkillTypes": [],
            "CannotBeSupported": False}


def tables():
    def level(stat_set):
        return {"StatSet": stat_set, "GemLevel": 1, "AdditionalStats": [], "AdditionalStatsValues": [], "FloatStats": [],
                "FloatStatsValues": []}

    def active(types):
        return {"ActiveSkillTypes": types, "SkillTotemId": 1, "SkillMine": 8, "WeaponRequirements": None}

    def per(effect_row, cd):
        return {"GrantedEffect": effect_row, "Level": 1, "Cooldown": cd, "StoredUses": 4 if cd else 0, "AttackTime": 0}

    return {
        "Stats": [{"Id": s} for s in STATS],
        "ActiveSkillType": [{"Id": t} for t in TYPES],
        "ActiveSkills": [active([0]), active([1, 2]), active([3])],
        "GrantedEffects": [effect("TotemPlayer", 0, 0, 600), effect("TrapThrowPlayer", 1, 1, 1000),
                           effect("ChildPlayer", 2, 2, 1000), effect("SupportUrgentPlayer", 3, None, 0, True, [0])],
        "GrantedEffectStatSets": [
            {"Id": "a", "ImplicitStats": [], "ConstantStats": [0, 1], "ConstantStatsValues": [12000, 1]},
            {"Id": "b", "ImplicitStats": [4], "ConstantStats": [], "ConstantStatsValues": []},
            {"Id": "c", "ImplicitStats": [3], "ConstantStats": [], "ConstantStatsValues": []},
            {"Id": "d", "ImplicitStats": [], "ConstantStats": [2], "ConstantStatsValues": [80]}],
        "GrantedEffectStatSetsPerLevel": [level(0), level(1), level(2), level(3)],
        "GrantedEffectsPerLevel": [per(0, 0), per(1, 3000), per(2, 0), per(3, 0)],
        "GemEffects": [{"Id": "Totem", "GrantedEffect": 0, "AdditionalGrantedEffects": [2]},
                       {"Id": "Trap", "GrantedEffect": 1, "AdditionalGrantedEffects": [2]}],
        "GameConstants": [{"Id": "TrapBaseArmingTimeMs", "Value": 400, "Divisor": 1},
                          {"Id": "TrapBaseExpirationDurationMs", "Value": 0, "Divisor": 1},
                          {"Id": "TrapBaseLimit", "Value": 5, "Divisor": 1}, {"Id": "TrapBaseDetectionRadius", "Value": 16, "Divisor": 1}]}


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
    assert set(cat.children_of(snap)) == {"ChildPlayer"}
    assert snap["mines"]["player_effect_ids"] == [] and snap["mines"]["skill_types"] == []


def test_totem_plan_uses_cast_time_limit_and_tick_rounded_duration(snap):
    p = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0)
    assert (p.place_us, p.limit, p.kind, p.child) == (600000, 1, "totem", "ChildPlayer")
    assert p.duration_us == 12012000  # 12 s rounded up to a whole 33 ms tick
    assert dep.deployed(p)["totems"] == 1


def test_stats_of_the_build_and_supports_change_the_plan(snap):
    stats = [("amulet", "summon_totem_cast_speed_+%", 25), ("amulet", "number_of_additional_totems_allowed", 1),
             ("amulet", "totem_duration_+%", 50), ("amulet", "totem_damage_+%", 40)]
    p = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, stats, (("SupportUrgentPlayer", 1),))
    assert p.place_us == -(-600000 * 100 // 205)  # 25% and the support's 80%, summed
    assert p.limit == 2 and p.duration_us == 18018000
    assert p.rows[0]["stat"] == "totem_damage_+%" and p.rows[0]["kind"] == "INC" and p.rows[0]["value"] == 40


def test_totem_count_is_capped_by_duration_over_placement(snap):
    p = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, [("x", "number_of_additional_totems_allowed", 99)])
    assert dep.deployed(p)["totems"] == Fraction(12012000, 600000)
    assert dep.deployed(p, dep.Scenario(totems=3))["totems"] == 3
    with pytest.raises(ValueError):
        dep.deployed(p, dep.Scenario(totems=500))


def test_trap_plan_throw_cooldown_limit_and_arming(snap):
    p = dep.plan(snap, "TrapThrowPlayer", 1, timing(cd=3000000, stored=4), 556000)
    assert (p.place_us, p.cooldown_us, p.stored_uses, p.limit, p.arming_us, p.duration_us) == (556000, 3000000, 4, 5, 400000, 0)
    out = dep.deployed(p)
    assert out["rate"] == Fraction(1, 3) and out["limited_by"] == "throw rate"


def test_trap_limit_binds_when_traps_wait_long(snap):
    p = dep.plan(snap, "TrapThrowPlayer", 1, timing(cd=1000000, stored=4), 556000)
    out = dep.deployed(p, dep.Scenario(wait_us=9600000))
    assert out["limited_by"] == "limit" and out["rate"] == Fraction(1, 2)


def test_trap_damage_row_applies_to_traps_only(snap):
    p = dep.plan(snap, "TrapThrowPlayer", 1, timing(cd=3000000, stored=4), 556000, [("belt", "trap_damage_+%", 30)])
    assert p.rows and p.rows[0]["value"] == 30
    t = dep.plan(snap, "TotemPlayer", 1, timing(cast_us=600000), 0, [("belt", "trap_damage_+%", 30)])
    assert not t.rows and t.unapplied


def test_unknown_deployer_and_level_refuse(snap):
    with pytest.raises(ValueError):
        dep.plan(snap, "Nope", 1, timing(), 0)
    with pytest.raises(ValueError):
        dep.plan(snap, "TotemPlayer", 9, timing(cast_us=600000), 0)


def test_coverage_claims_follow_the_verified_lists():
    info = {"deployers": ["DarkEffigyPlayer", "MetaMortarCannonPlayer"],
            "children": {"DarkEffigyProjectilePlayer": "DarkEffigyPlayer", "Other": "MetaMortarCannonPlayer"}}
    c = cm.deployed_claims(info)
    assert c["deployers"] == {"DarkEffigyPlayer"} and c["children"] == {"DarkEffigyProjectilePlayer"}
    assert "base_totem_duration" in c["stats"] and "summon_totem_cast_speed_+%" in c["mod_stats"]
    assert cm.deployed_claims(None)["deployers"] == set()
    assert set(dep.VERIFIED_MOD_STATS) <= set(dep.STATS) and set(dep.VERIFIED_SUPPORT_STATS) <= set(dep.STATS)
