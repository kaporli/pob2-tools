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

    def active(types, aid="a", mine=8):
        return {"Id": aid, "ActiveSkillTypes": types, "SkillTotemId": 1, "SkillMine": mine, "WeaponRequirements": None}

    def per(effect_row, cd):
        return {"GrantedEffect": effect_row, "Level": 1, "Cooldown": cd, "StoredUses": 4 if cd else 0, "AttackTime": 0}

    return {
        "Stats": [{"Id": s} for s in STATS],
        "ActiveSkillType": [{"Id": t} for t in TYPES],
        "ActiveSkills": [active([0]), active([1, 2]), active([3]), active([3], "smoke_mine", 1), active([3], "cold_projectile_mine", 5),
                         active([3], "plain", 8), active([3], "plain2", 8)],
        "SkillGemInfo": [{"Id": "StormblastMine1"}, {"Id": "Firebolt"}],
        "GrantedEffects": [effect("TotemPlayer", 0, 0, 600), effect("TrapThrowPlayer", 1, 1, 1000),
                           effect("ChildPlayer", 2, 2, 1000), effect("SupportUrgentPlayer", 3, None, 0, True, [0]),
                           effect("SmokeMineMonster", 0, 3, 1000)],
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


def test_mine_search_reports_mine_rows_and_that_no_gem_registers_them(snap):
    m = snap["mines"]
    assert m["default_skill_mine"] == 8  # the most common value, not a typed one
    assert [(r["active_skill"], r["skill_mine"]) for r in m["mine_rows"]] == [("smoke_mine", 1), ("cold_projectile_mine", 5)]
    assert m["mine_rows"][0]["effects"] == ["SmokeMineMonster"] and m["mine_rows"][0]["registered_by_a_gem"] == []
    assert m["player_mine_skills"] == [] and m["skill_gem_info_ids"] == ["StormblastMine1"]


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
    assert out["rate"] == Fraction(1, 3) and out["limited_by"] == "throw rate" and out["triggers_per_trap"] == 1


def test_trap_limit_binds_when_traps_wait_long(snap):
    p = dep.plan(snap, "TrapThrowPlayer", 1, timing(cd=1000000, stored=4), 556000)
    out = dep.deployed(p, dep.Scenario(wait_us=9600000))
    assert out["limited_by"] == "limit" and out["rate"] == Fraction(1, 2)


def test_rearm_repeat_manual_and_hold_come_from_client_stats(snap):
    stats = [("weapon", "trap_rearm_surpassing_%_chance", 100), ("weapon", "trap_implicit_trap_rearm_time_override_ms", 4000)]
    base = (snap, "TrapThrowPlayer", 1, timing(cd=3000000, stored=4), 556000)
    p = dep.plan(*base, stats)
    assert (p.rearm_pct, p.rearm_us) == (100, 4000000)
    out = dep.deployed(p, dep.Scenario(wait_us=1000000))
    assert out["rate"] == 1 and out["triggers_per_trap"] is None  # limit 5 / (4 s + 1 s)
    assert dep.deployed(p)["rate"] == Fraction(5, 4)  # no wait: limit / rearm time
    manual = dep.plan(*base, stats + [("m", "traps_can_be_manually_triggered", 1)])
    assert manual.manual and dep.deployed(manual, dep.Scenario(wait_us=10 ** 7))["rate"] == Fraction(5, 4)
    some = dep.plan(*base, [("s", "hazard_rearm_surpassing_%_chance", 25), ("s", "trap_repeat_count", 1)])
    assert dep.deployed(some)["triggers_per_trap"] == Fraction(2) / Fraction(3, 4)
    held = dep.plan(*base, [("s", "hazards_cant_trigger_x_seconds_after_creation", 3)])
    assert held.arming_us == 3000000
    with pytest.raises(ValueError):
        dep.deployed(dep.plan(*base, [("w", "trap_rearm_surpassing_%_chance", 100)]))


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
    assert not set(dep.KIND_FLAGS) & c["stats"]  # recognition flags are not consumed as numbers
    assert cm.deployed_claims(None)["deployers"] == set()
    assert set(dep.VERIFIED_MOD_STATS) <= set(dep.STATS) and set(dep.VERIFIED_SUPPORT_STATS) <= set(dep.STATS)


class FakeReplay:
    class _Timed:
        @staticmethod
        def timing_row(skill, level):
            return timing(cast_us=600000) if skill == "TotemPlayer" else timing(cd=3000000, stored=4)

    _timed = _Timed()

    def weapon_implicit_stats(self, base):
        return ([("trap_rearm_surpassing_%_chance", 100), ("trap_implicit_trap_rearm_time_override_ms", 4000)]
                if base == "trap" else [])

    def resolve(self, request):
        return type("T", (), {"weapon_us": 556000})(), None


class FakeScorer:
    def __init__(self, snap):
        self.deployables, self.replay = snap, FakeReplay()
        self.scored = None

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
    assert (r.damage, r.rate, r.dps_per_unit, r.dps) == (10, 2, 20, 20)
    item = {"slot": "Weapon 1", "base_id": "trap", "mods": []}
    t = ds.score_deployed(scorer, cs.Build("Ranger", 50, "TrapThrowPlayer", 1, (), (item,), (), None), None,
                          dep.Scenario(wait_us=1000000))
    assert t.status == "scored" and t.plan["rearm_pct"] == 100 and t.plan["rearm_us"] == 4000000
    assert "trap_rearm_surpassing_%_chance" in scorer.scored.neutral_weapon_stats
    assert t.dps == 10  # limit 5 / (4 s + 1 s) = 1 trigger per second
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
