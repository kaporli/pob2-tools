"""The typed-hit/5 audit on a synthetic world."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

from pob2opt.combat.damage_replay import DamageReplay
from pob2opt.domain.identity import content_hash
from hit4_fixtures import NODES, conversions, conversions2, damage, gear_snapshot, passive_snapshot

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import check_typed_v5 as audit  # noqa: E402
from test_check_typed_v4 import pob_scenario  # noqa: E402

P2L = "active_skill_base_physical_damage_%_to_convert_to_lightning"
P2C = "active_skill_base_physical_damage_%_to_convert_to_cold"
ALL_FIRE = "active_skill_base_all_damage_%_to_gain_as_fire"


def setup(attack, rows, crit=None, spell=None):
    args = damage(attack, crit=crit, spell=spell)
    pas, gears = passive_snapshot(*NODES), gear_snapshot()
    snap, digest = conversions2(*rows)
    shared = dict(passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)))
    costs, _, _, _, profiles, _, data, _ = args
    return (audit.make_world(costs, profiles, data, pas, gears), snap, DamageReplay(*args),
            DamageReplay(*args, **shared, conversions=(snap, digest)))


def raw(snap, bump=0):
    """Raw client tables holding the snapshot's mods as constant stats of the fixture level (set row 4)."""
    mods = [m for r in snap["rows"] for m in r["mods"]]
    ids = [m["stat"] for m in mods] + ["damage_+%"]
    empty = {"ConstantStats": [], "ConstantStatsValues": [], "ImplicitStats": []}
    level = {"FloatStats": [], "BaseResolvedValues": [], "AdditionalStats": [], "AdditionalStatsValues": []}
    return {"Stats": [{"Id": i} for i in ids],
            "GrantedEffectStatSets": [empty] * 4 + [{
                "ConstantStats": list(range(len(mods))), "ConstantStatsValues": [m["value"] + bump for m in mods],
                "ImplicitStats": []}],
            "GrantedEffectStatSetsPerLevel": [level] * 10}


def test_grammar_matches_the_catalog_stat_map():
    from pob2opt.catalog.skill_conversions import STAT_MAP
    assert {s for s in STAT_MAP if audit.grammar(s)} == set(STAT_MAP)
    assert audit.grammar("twister_gain_%_elemental_damage_of_corresponding_type") is None
    assert audit.grammar(P2C) == ("convert", "physical", "cold")
    assert audit.grammar(ALL_FIRE) == ("gain", None, "fire")


def test_independent_conversion_hand_arithmetic():
    base = {"physical": (F(100), F(200))}
    assert audit.convert(base, {P2L: 80}) == {"physical": (F(20), F(40)), "lightning": (F(80), F(160))}
    # 70 + 50 scales to 58 and 42 percent
    assert audit.convert(base, {P2L: 70, P2C: 50}) == {"lightning": (F(58), F(116)), "cold": (F(42), F(84))}
    assert audit.convert(base, {P2C: 50, ALL_FIRE: 10})["fire"] == (F(10), F(20))


@pytest.mark.parametrize("attack", [True, False])
def test_conversion_rows_match_the_independent_recomputation(attack):
    spell = None if attack else {"physical": [100, 200]}
    rows = [("fire", 1, 1, [(P2L, 80), (ALL_FIRE, 10)], [])]
    world, snap, _, e5 = setup(attack, rows, spell=spell)
    stats, records = audit.audit_conversions(e5, world, snap, raw(snap))
    assert stats["modeled"] == 1 and records[0][0] == "conv:fire:1:1"
    assert set(records[0][1]) >= {"lightning", "fire"}


def test_refused_rows_are_counted_and_must_carry_the_conversion_reason():
    rows = [("fire", 1, 1, [(P2L, 80)], [("wyvern_devour_gain_as_lightning", "no unconditional PoB stat mapping")])]
    world, snap, _, e5 = setup(False, rows, spell={"physical": [100, 200]})
    assert audit.audit_conversions(e5, world, snap, raw(snap))[0]["refused"] == 1


def test_audit_detects_an_engine_difference(monkeypatch):
    rows = [("fire", 1, 1, [(P2L, 80)], [])]
    world, snap, _, e5 = setup(False, rows, spell={"physical": [100, 200]})
    monkeypatch.setattr(audit, "half_up", lambda x: F(int(x)) + 1)
    with pytest.raises(ValueError, match="differs from the independent conversion"):
        audit.audit_conversions(e5, world, snap, raw(snap))


def test_audit_reads_values_from_the_raw_tables():
    rows = [("fire", 1, 1, [(P2L, 80)], [])]
    world, snap, _, e5 = setup(False, rows, spell={"physical": [100, 200]})
    assert audit.raw_values(raw(snap), world, ("fire", 1, 1)) == {P2L: 80}
    with pytest.raises(ValueError, match="raw client tables"):
        audit.audit_conversions(e5, world, snap, raw(snap, bump=5))


def test_audit_detects_a_mapping_that_leaves_the_grammar(monkeypatch):
    rows = [("fire", 1, 1, [(P2L, 80)], [])]
    world, snap, _, e5 = setup(False, rows, spell={"physical": [100, 200]})
    monkeypatch.setattr(audit, "grammar", lambda stat: None)
    with pytest.raises(ValueError, match="independent grammar"):
        audit.audit_conversions(e5, world, snap, raw(snap))


def test_regression_skips_conversion_rows_and_equals_typed_hit_3():
    world, _, e3, e5 = setup(False, [("fire", 1, 1, [(P2L, 80)], [])], spell={"physical": [100, 200]})
    assert audit.regression(e3, e5, world, [("fire", 1, 1, None)], {("fire", 1, 1)}) == {}
    world, _, e3, e5 = setup(False, [("fire", 2, 1, [(P2L, 80)], [])], spell={"physical": [100, 200]})
    assert audit.regression(e3, e5, world, [("fire", 1, 1, None)], set())["regression_modeled"] == 1


def test_pob_scenario_with_conversion_matches_under_typed_hit_5():
    # bow 10..20 x1.4 local x1.5 = 21..42, 80% to lightning, node 1 +30% damage on every type
    hit = {"PhysicalStoredHitMin": 5, "PhysicalStoredHitMax": 11, "LightningStoredHitMin": 22,
           "LightningStoredHitMax": 44}
    world, _, _, e5 = setup(True, [("fire", 1, 1, [(P2L, 80)], [])])
    res = audit.v4.compare_scenario(world, e5, pob_scenario(hit=hit), {})
    assert res["status"] == "ok", res
    assert {f[0] for f in res["fields"]} >= {"physical_hit_min_max", "lightning_hit_min_max"}
    # under typed-hit/4 the same scenario is refused
    args = damage(True)
    pas, gears = passive_snapshot(*NODES), gear_snapshot()
    e4 = DamageReplay(*args, passives=(pas, content_hash(pas)), gear=(gears, content_hash(gears)),
                      conversions=conversions(("fire", 1, 1, P2L)))
    assert audit.v4.compare_scenario(world, e4, pob_scenario(hit=hit), {})["status"] == "refused"


def test_audit_compares_the_area_flag_with_the_raw_tables():
    rows = [("fire", 1, 1, [(P2L, 80)], [], True)]
    world, snap, _, e5 = setup(False, rows, spell={"physical": [100, 200]})
    tables = raw(snap)
    tables["Stats"].append({"Id": "is_area_damage"})
    tables["GrantedEffectStatSets"][4]["ImplicitStats"] = [len(tables["Stats"]) - 1]
    assert audit.raw_area(tables, world, ("fire", 1, 1)) is True
    assert audit.audit_conversions(e5, world, snap, tables)[0]["area"] == 1
    with pytest.raises(ValueError, match="area flag differs"):
        audit.audit_conversions(e5, world, snap, raw(snap))
    tables = raw(snap)
    tables["Stats"].append({"Id": "is_area_damage"})
    tables["GrantedEffectStatSets"][4]["ConstantStats"] = [len(tables["Stats"]) - 1]
    tables["GrantedEffectStatSets"][4]["ConstantStatsValues"] = [0]
    assert audit.raw_area(tables, world, ("fire", 1, 1)) is False
