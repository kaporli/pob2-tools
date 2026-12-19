"""The typed-hit/4 audit on a synthetic world: recomputation, regression and the PoB comparison."""
import json
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

from pob2opt.combat.damage_replay import DamageReplay
from pob2opt.domain.identity import content_hash
from hit4_fixtures import NODES, conversions, damage, gear_snapshot, passive_snapshot

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_typed_v4 as audit  # noqa: E402


def world_and_engines(attack_crit=900):
    args = damage(True, crit=attack_crit)
    pas, gears = passive_snapshot(*NODES), gear_snapshot()
    e3 = DamageReplay(*args)
    e4 = DamageReplay(*args, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)), conversions=conversions())
    costs, _, _, _, profiles, _, data, _ = args
    return audit.make_world(costs, profiles, data, pas, gears), e3, e4


def test_audit_runs_regression_and_scenarios_on_the_synthetic_world():
    world, e3, e4 = world_and_engines()
    stats, records = audit.audit(e3, e4, world, [("fire", 1, 1, "bow1")], kinds=(True,))
    assert stats["regression_modeled"] == 1 and stats["attack"] > 20
    names = [r[0] for r in records]
    assert "combined" in names and "node:damage_+%" in names and "item:AddPhys" in names
    assert records == audit.audit(e3, e4, world, [], kinds=(True,))[1]


def test_recomputation_matches_hand_arithmetic():
    world, _, _ = world_and_engines()
    scn = {"name": "x", "skill": "fire", "level": 1, "weapon_id": "bow1", "nodes": [1, 8, 12], "items": [],
           "accuracy": 500, "enemy": {"armour": 0, "evasion": 1000, "resistances": {}}}
    want = audit.expect(world, scn)
    # accuracy 500 x 1.1 = 550 -> hit 1.25 x 550 / 850 = 80.9 -> 81 ; crit 9 x 1.4 = 12.6 (skill crit 900)
    assert want["hit"] == 81 and want["crit"] == F(126, 10) and want["multiplier"] == 2
    assert want["ranges"]["physical"] == (F(15) * F(130, 100), F(30) * F(130, 100))


def test_compare_detects_an_engine_difference(monkeypatch):
    world, _, e4 = world_and_engines()
    scn = audit.scenarios(world, "fire", 1, "bow1")[0]
    assert audit.compare(world, e4, scn)
    monkeypatch.setitem(audit.DAMAGE, "damage_+%", (None, ("spell",)))
    scn = {"name": "x", "skill": "fire", "level": 1, "weapon_id": "bow1", "nodes": [1], "items": [],
           "accuracy": 500, "enemy": {"armour": 0, "evasion": 0, "resistances": {}}}
    with pytest.raises(ValueError, match="differs"):
        audit.compare(world, e4, scn)


def test_regression_detects_a_difference():
    world, e3, e4 = world_and_engines()
    other = DamageReplay(*damage(True, crit=1000))
    with pytest.raises(ValueError, match="differs from typed-hit/3"):
        audit.audit(other, e4, world, [("fire", 1, 1, "bow1")], kinds=(True,))


def pob_scenario(**over):
    """One PoB-format scenario: bow, +40% local physical, node 1 (+30% damage), skill crit from the weapon."""
    hit = {"Accuracy": 100, "AccuracyHitChance": 100, "HitChance": 100, "PreEffectiveCritChance": 5,
           "CritChance": 5, "CritMultiplier": 2, "Speed": 2.0, "PhysicalMinBase": 21, "PhysicalMaxBase": 42,
           "PhysicalStoredHitMin": 27, "PhysicalStoredHitMax": 55}
    scn = {"name": "inline", "skill": "Fire", "skill_level": 1, "nodes": [1], "supports": [],
           "items": [{"slot": "Weapon 1", "base": "Parity Bow", "quality": 0, "text": "",
                      "mods": [{"id": "PhysInc", "values": [[40]], "roll_fraction": 0.0}]}],
           "pob_skill_data": {"skill_id": "fire", "effect_list": [{"name": "Fire", "level": 1, "support": False}],
                              "level_data": {"baseMultiplier": 1.5}},
           "pob": {"kind": "attack", "hit": hit, "weapon": {"type": "Bow", "PhysicalMin": 14, "PhysicalMax": 28,
                                                              "AttackRate": 2.0, "CritChance": 5},
                   "enemy": {"Armour": 0, "Evasion": 0, "FireResist": 0, "ColdResist": 0, "LightningResist": 0,
                             "ChaosResist": 0}}}
    scn["pob"]["hit"].update(over.pop("hit", {}))
    scn.update(over)
    return scn


def test_pob_scenario_maps_and_matches():
    world, _, e4 = world_and_engines(None)
    args, notes = audit.build_scenario(world, pob_scenario(), {})
    assert args["skill"] == "fire" and args["weapon_id"] == "bow1" and args["nodes"] == (1,)
    assert args["items"] == ({"slot": "Weapon 1", "base_id": "bow1", "mods": [{"mod_id": "PhysInc", "values": [40]}]},)
    assert notes == ["weapon Parity Bow -> bow1 (2 candidates)"]   # bow1 and bow2 are identical bases
    res = audit.compare_scenario(world, e4, pob_scenario(), {})
    assert res["status"] == "ok", res
    assert {f[0] for f in res["fields"]} == {"hit_chance", "crit_chance_base", "crit_chance", "crit_multiplier",
                                              "speed", "physical_hit_min_max"}


def test_pob_scenario_mismatch_unmapped_skipped_and_allow():
    world, _, e4 = world_and_engines(None)
    bad = pob_scenario(hit={"PhysicalStoredHitMin": 30, "CritMultiplier": 2.2})
    res = audit.compare_scenario(world, e4, bad, {})
    assert res["status"] == "mismatch" and res["evidence"]
    assert any(e.startswith("engine timing: engine time 500000 us") for e in res["evidence"])
    assert {f[0] for f in res["fields"] if not f[3]} == {"crit_multiplier", "physical_hit_min_max"}
    odd = pob_scenario(hit={"PreEffectiveCritChance": 5.5})
    assert audit.compare_scenario(world, e4, odd, {})["status"] == "mismatch"
    wrong = pob_scenario()
    wrong["pob_skill_data"]["skill_id"] = "nope"
    assert audit.compare_scenario(world, e4, wrong, {})["status"] == "unmapped"
    assert audit.compare_scenario(world, e4, wrong, {"skill": {"Fire": "fire"}})["status"] == "ok"
    support = pob_scenario(supports=["Deep Cuts I"])
    support["pob_skill_data"]["effect_list"].append({"name": "Deep Cuts I", "level": 1, "support": True})
    res = audit.compare_scenario(world, e4, support, {})
    assert res["status"] == "unmapped" and "SupportDeepCutsPlayer" in res["notes"][0]
    quality = pob_scenario()
    quality["items"][0]["quality"] = 20
    assert audit.compare_scenario(world, e4, quality, {})["status"] == "skipped"
    wrong["name"], bad["name"] = "wrong", "bad"
    doc = {"scenarios": [bad, wrong, quality, pob_scenario(name="fine")]}
    results, failed = audit.compare_pob(world, e4, doc)
    assert failed == ["bad", "wrong"]
    results, failed = audit.compare_pob(world, e4, doc, allow={"bad", "wrong"})
    assert failed == [] and [r["status"] for r in results] == [
        "allowed:mismatch", "allowed:unmapped", "skipped", "ok"]


def test_roll_values_scale_and_fixed_ranges():
    entry = {"id": "m", "stats": [["a", [1, 1]], ["b", [13, 19]]]}
    assert audit.roll_values(entry, [[18]]) == [1, 18]                    # "Adds 1 to (13-19)"
    crit = {"id": "c", "stats": [["local_critical_strike_chance", [101, 150]]]}
    assert audit.roll_values(crit, [[1.38]]) == [138]
    pair = {"id": "p", "stats": [["a", [4, 6]], ["b", [7, 11]]]}
    assert audit.roll_values(pair, [[4, 7]]) == [4, 7]
    with pytest.raises(audit.Unmapped):
        audit.roll_values(pair, [[40, 70]])
    with pytest.raises(audit.Unmapped):
        audit.roll_values(pair, [[4]])


def test_unmatched_weapon_lists_the_pob_block_and_closest_candidates():
    world, _, e4 = world_and_engines(None)
    scn = pob_scenario()
    scn["pob"]["weapon"] = {**scn["pob"]["weapon"], "PhysicalMin": 33, "PhysicalMax": 49, "AttackRate": 1.45}
    res = audit.compare_scenario(world, e4, scn, {})
    assert res["status"] == "unmapped"
    note = res["notes"][0]
    assert "PhysicalMin" in note and "closest client" in note and "ranges" in note


def test_conversion_refusal_is_counted_not_a_regression():
    world, e3, _ = world_and_engines()
    args = damage(True, crit=900)
    pas, gears = passive_snapshot(*NODES), gear_snapshot()
    e4 = DamageReplay(*args, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)),
                      conversions=conversions(("fire", 1, 1, "x_to_convert_to_y")))
    stats, _ = audit.audit(e3, e4, world, [("fire", 1, 1, "bow1")], kinds=())
    assert stats["conversion_refused"] == 1 and not stats["regression_modeled"]


def test_pob_crit_multiplier_is_not_compared_when_the_hit_cannot_crit():
    world, _, e4 = world_and_engines(None)
    res = audit.compare_scenario(world, e4, pob_scenario(hit={"PreEffectiveCritChance": 0}), {})
    assert "crit_multiplier" not in {f[0] for f in res["fields"]}


def test_expect_follows_any_weapon_slot_and_rejects_unlisted_item_stats():
    world, _, e4 = world_and_engines(None)
    base = {"name": "x", "skill": "fire", "level": 1, "weapon_id": "bow1", "nodes": [],
            "accuracy": 500, "enemy": {"armour": 0, "evasion": 0, "resistances": {}}}
    mods = [{"mod_id": "PhysInc", "values": [40]}, {"mod_id": "WeaponCritMult", "values": [20]}]
    for slot in ("Weapon 1", "Weapon 2"):
        scn = {**base, "weapon_id": "bow2", "items": [{"slot": slot, "base_id": "bow2", "mods": mods}]}
        want = audit.expect(world, scn)
        assert want["ranges"]["physical"] == (F(21), F(42)) and want["multiplier"] == F(22, 10)
        assert audit.compare(world, e4, scn)
    bad = {**base, "items": [{"slot": "Ring 1", "base_id": "ring", "mods": [{"mod_id": "Life", "values": [12]}]}]}
    with pytest.raises(ValueError, match="unlisted stat"):
        audit.expect(world, bad)


def test_audit_compares_applied_rows():
    world, _, e4 = world_and_engines(None)
    scn = {"name": "x", "skill": "fire", "level": 1, "weapon_id": "bow1", "nodes": [13], "items": [],
           "accuracy": 500, "enemy": {"armour": 0, "evasion": 0, "resistances": {}}}
    assert audit.compare(world, e4, scn)           # attack speed row is applied but not otherwise compared
    assert audit.expect(world, scn)["applied"] == [20]


def test_pinned_engine_reproduces_the_scenario_audit_and_the_lexicon_group_accounts_for_the_rest():
    from pob2opt.catalog import passives
    args = damage(True, crit=900)
    pas, gears = passive_snapshot(*NODES), gear_snapshot()
    pinned = DamageReplay(*args, passives=(pas, content_hash(pas), audit.PINNED), gear=(gears, content_hash(gears)),
                          conversions=conversions())
    world, e3, e4 = world_and_engines()
    assert audit.audit(e3, pinned, world, [], kinds=(True,))[1] == audit.audit(e3, e4, world, [], kinds=(True,))[1]
    index = passives.load(pas, content_hash(pas))
    stats, records = audit.audit_lexicon(e4, world, index, kinds=(True,))
    assert records and all(r[0].startswith("lexicon:") for r in records)
    by = {r[0]: r[4] for r in records}
    assert by["lexicon:base_maximum_life"] == [["base_maximum_life", "Life", "modifier name not used by the hit"]]
    assert stats["attack"] == len(records) and not stats["spell"]


def test_lexicon_group_fails_when_a_lexicon_row_changes_the_hit(monkeypatch):
    from pob2opt.catalog import passives
    world, _, e4 = world_and_engines()
    pas = passive_snapshot(*NODES)
    index = passives.load(pas, content_hash(pas))
    # A row the hit would apply for a stat outside PINNED: the independent recomputation must notice.
    monkeypatch.setattr(audit, "PINNED", audit.PINNED - {"damage_+%"})
    monkeypatch.delitem(audit.DAMAGE, "damage_+%")
    with pytest.raises(ValueError, match="applied rows differ|changed the hit"):
        audit.audit_lexicon(e4, world, index, kinds=(True,))
