"""typed-hit/5: skill damage conversion and gain-as (PoB CalcOffence.lua 74-190, 2631-2709, 4320-4390)."""
from fractions import Fraction as F

import pytest

from pob2opt.catalog import skill_conversions
from pob2opt.combat import conversion
from pob2opt.combat.damage_replay import DamageReplay, HitRequest
from pob2opt.combat.encounter import Actor, Target
from pob2opt.combat.mitigation import Enemy
from pob2opt.domain.identity import content_hash
from damage_fixtures import LIMIT
from hit4_fixtures import conversions, conversions2, damage, gear_snapshot, passive_snapshot

P2C = "active_skill_base_physical_damage_%_to_convert_to_cold"
P2F = "active_skill_base_physical_damage_%_to_convert_to_fire"
P2L = "active_skill_base_physical_damage_%_to_convert_to_lightning"
ALL_FIRE = "active_skill_base_all_damage_%_to_gain_as_fire"
SPELL = {"physical": [100, 200]}


def engine(conv, nodes=(), **kw):
    pas, gear = passive_snapshot(*nodes), gear_snapshot()
    return DamageReplay(*damage(False, spell=SPELL, **kw), passives=(pas, content_hash(pas)),
                        gear=(gear, content_hash(gear)), conversions=conv)


def run(eng, **kw):
    req = HitRequest(0, "fire", 1, "t", **kw)
    return eng.run(Actor(30), (Target("t", 10**6),), [req], LIMIT)


def ranges(out):
    assert out.status == "modeled", out.gaps
    return {k: (lo, hi) for k, lo, hi in out.hits[0].breakdown.ranges}


def conv(*mods, refused=()):
    return conversions2(("fire", 1, 1, list(mods), list(refused)))


def test_full_conversion_moves_the_range_and_drops_the_empty_type():
    out = run(engine(conv((P2C, 100))))
    assert out.rule == "typed-hit/5"
    assert ranges(out) == {"cold": (F(100), F(200))}
    assert out.hits[0].breakdown.conversion == (("SkillPhysicalDamageConvertToCold", 100),)


def test_partial_conversion_splits_the_range():
    assert ranges(run(engine(conv((P2C, 40))))) == {"physical": (F(60), F(120)), "cold": (F(40), F(80))}


def test_two_conversions_over_100_scale_and_round_to_whole_percent():
    # 70 + 50 = 120: factors 100/120 give 58.33 and 41.67, stored as 58 and 42
    assert ranges(run(engine(conv((P2C, 70), (P2F, 50))))) == {"cold": (F(58), F(116)), "fire": (F(42), F(84))}
    # 40 + 40 + 40 = 120: 33.33 each is stored as 33, so 1% stays physical
    got = ranges(run(engine(conv((P2C, 40), (P2F, 40), (P2L, 40)))))
    assert got == {"physical": (F(1), F(2)), "lightning": (F(33), F(66)), "cold": (F(33), F(66)),
                   "fire": (F(33), F(66))}


def test_gain_as_adds_without_taking_from_the_source():
    assert ranges(run(engine(conv(("active_skill_base_physical_damage_%_to_gain_as_fire", 20))))) == {
        "physical": (F(100), F(200)), "fire": (F(20), F(40))}


def test_gain_as_takes_converted_damage_too():
    # physical 50% to cold, then every type gains 10% as fire: physical keeps 50 and gives 5, cold holds
    # the 50 converted and gives 5 (calcGainedDamage 173-190)
    got = ranges(run(engine(conv((P2C, 50), (ALL_FIRE, 10)))))
    assert got == {"physical": (F(50), F(100)), "cold": (F(50), F(100)), "fire": (F(10), F(20))}


def test_converted_damage_takes_the_destination_types_modifiers_only():
    # calcDamage (193-232) sums INC for the type being computed, with no recursion into the source type
    nodes = ((1, [("physical_damage_+%", 50)]), (2, [("cold_damage_+%", 20)]))
    out = run(engine(conv((P2C, 100)), nodes), nodes=(1, 2))
    assert ranges(out) == {"cold": (F(120), F(240))}
    half = ranges(run(engine(conv((P2C, 50)), nodes), nodes=(1, 2)))
    assert half == {"physical": (F(75), F(150)), "cold": (F(60), F(120))}


def test_conversion_precedes_increase():
    nodes = ((1, [("damage_+%", 30)]),)
    got = ranges(run(engine(conv((P2C, 50), (ALL_FIRE, 10)), nodes), nodes=(1,)))
    assert got == {"physical": (F(65), F(130)), "cold": (F(65), F(130)), "fire": (F(13), F(26))}


def test_mitigation_uses_the_final_type():
    out = run(engine(conv((P2C, 100))), enemy=Enemy(resistances=(("cold", 50),)))
    assert dict(out.hits[0].breakdown.after) == {"cold": F(75)}


def test_refused_stats_refuse_the_level_with_a_reason():
    stat = "twister_gain_%_elemental_damage_of_corresponding_type"
    out = run(engine(conv((P2C, 50), refused=[(stat, "x")])))
    assert out.status == "unsupported" and out.rule == "typed-hit/5"
    assert out.gaps == (f"skill damage conversion refused: {stat} (x)",)


def test_rows_for_other_levels_and_parts_are_untouched():
    eng = engine(conversions2(("fire", 2, 1, [(P2C, 100)], []), ("fire", 1, 2, [(P2C, 100)], [])))
    assert ranges(run(eng)) == {"physical": (F(100), F(200))}


def test_empty_conversion_snapshot_equals_typed_hit_4_and_3():
    new, old = run(engine(conversions2())), run(engine(conversions()))
    base = run(DamageReplay(*damage(False, spell=SPELL)))
    assert new.rule == "typed-hit/5" and old.rule == "typed-hit/4" and base.rule == "typed-hit/3"
    assert new.hits == old.hits == base.hits


def test_a_v1_snapshot_keeps_refusing():
    out = run(engine(conversions(("fire", 1, 1, P2C))))
    assert out.rule == "typed-hit/4" and out.gaps == ("skill damage conversion unmodeled",)


# conversion.py arithmetic against PoB's own numbers (pob_hits.json, PoB 0.26.0)

def test_pob_lightning_arrow_numbers():
    # Lightning Arrow, Shortbow, 84% local physical: PhysicalMinBase 10.4..20.8, 80% to lightning
    got = conversion.apply({"physical": (F(104, 10), F(208, 10))}, [("SkillPhysicalDamageConvertToLightning", 80)])
    assert got == {"physical": (F(208, 100), F(416, 100)), "lightning": (F(832, 100), F(1664, 100))}


def test_pob_ice_shot_numbers():
    base = {"physical": (F(95, 10), F(19)), "lightning": (F(95, 100), F(171, 10))}
    got = conversion.apply(base, [("SkillPhysicalDamageConvertToCold", 80)])
    assert got == {"physical": (F(19, 10), F(38, 10)), "lightning": base["lightning"],
                   "cold": (F(76, 10), F(152, 10))}


def test_pob_ice_shot_stored_hit_needs_24_percent_increase():
    # PoB stores cold 9..19 and lightning 1..21: summed base x (1 + 12% elemental + 12% bow damage), rounded
    base = {"physical": (F(95, 10), F(19)), "lightning": (F(95, 100), F(171, 10))}
    got = conversion.apply(base, [("SkillPhysicalDamageConvertToCold", 80)])
    stored = {t: tuple(int(x * F(124, 100) + F(1, 2)) for x in p) for t, p in got.items()}
    assert stored["cold"] == (9, 19) and stored["lightning"] == (1, 21)


def test_tables_negative_values_and_whole_percent():
    conv_, mult, gain = conversion.tables([("SkillPhysicalDamageConvertToCold", -20),
                                           ("SkillPhysicalDamageConvertToFire", 30), ("DamageGainAsChaos", -5)])
    assert conv_["physical"]["cold"] == 0 and conv_["physical"]["fire"] == F(3, 10) and mult["physical"] == F(7, 10)
    assert all(v == 0 for g in gain.values() for v in g.values())


def test_apply_rejects_unknown_names_and_non_int_values():
    for bad in ([("PhysicalDamageConvertToCold", 50)], [("SkillPhysicalDamageConvertToCold", True)],
                [("SkillPhysicalDamageConvertToCold", 5.0)]):
        with pytest.raises(ValueError, match="unmodeled conversion row"):
            conversion.apply({"physical": (1, 2)}, bad)


def test_conversions_do_not_chain():
    # PoB reads each destination from the source's own base: cold converted from physical is not
    # converted again to fire by a cold to fire row (no global conversion pass here)
    got = conversion.apply({"physical": (100, 100)}, [("SkillPhysicalDamageConvertToCold", 100),
                                                      ("SkillColdDamageConvertToFire", 100)])
    assert got == {"cold": (F(100), F(100))}


# snapshot /2

def _tables(const=(), level=()):
    ids = sorted({s for s, _ in list(const) + list(level)} | {"damage_+%"})
    return {"Stats": [{"Id": i} for i in ids],
            "GrantedEffectStatSets": [{"ConstantStats": [ids.index(s) for s, _ in const],
                                       "ConstantStatsValues": [v for _, v in const], "ImplicitStats": []}],
            "GrantedEffectStatSetsPerLevel": [{"FloatStats": [ids.index(s) for s, _ in level],
                                               "BaseResolvedValues": [v for _, v in level],
                                               "AdditionalStats": [], "AdditionalStatsValues": []}]}


LV = [{"effect_id": "a", "level": 1, "set_row": 0, "stat_level_row": 0}]


def test_projection_v2_maps_sums_and_refuses_with_reasons():
    const = [(P2C, 30), ("windstorm_gain_as_corresponding_element_if_empowered", 40),
             ("non_skill_base_all_damage_%_to_gain_as_fire_with_attacks", 5), ("minion_x_convert_y", 1),
             ("wyvern_devour_gain_as_lightning", 20), ("base_physical_damage_%_to_convert_to_cold", 10),
             ("skill_convert_%_physical_damage_to_random_element", 25), ("active_skill_base_physical_damage_%_to_gain_as_fire", 7)]
    (row,) = skill_conversions.project_conversions(_tables(const, [(P2C, 20)]), LV, [], skill_conversions.SCHEMA2)
    assert {(m["stat"], m["name"], m["value"]) for m in row["mods"]} == {
        (P2C, "SkillPhysicalDamageConvertToCold", 50), ("active_skill_base_physical_damage_%_to_gain_as_fire", "PhysicalDamageGainAsFire", 7)}
    assert {r["stat"]: r["reason"] for r in row["refused"]} == {
        "windstorm_gain_as_corresponding_element_if_empowered": "conditional in PoB",
        "non_skill_base_all_damage_%_to_gain_as_fire_with_attacks": "conditional in PoB",
        "minion_x_convert_y": "minion modifier",
        "wyvern_devour_gain_as_lightning": "no unconditional PoB stat mapping",
        "base_physical_damage_%_to_convert_to_cold": "global conversion mod, not a skill conversion",
        "skill_convert_%_physical_damage_to_random_element": "random element conversion"}
    assert len(row["stats"]) == len(row["mods"]) + len(row["refused"]) == 8


def test_projection_v1_is_unchanged_and_ignores_add_as():
    const = [(P2C, 30), ("physical_damage_%_to_add_as_fire", 7)]
    rows = skill_conversions.project_conversions(_tables(const), LV, [])
    assert rows == [{"effect_id": "a", "level": 1, "part": 1, "stats": [P2C]}]


def test_projection_v2_catches_other_gain_wording_v1_does_not():
    odd = "twister_gain_%_elemental_damage_of_corresponding_type"
    const = [(odd, 30), ("base_life_gain_per_target", 5), ("life_gained_on_damage", 4)]
    (row,) = skill_conversions.project_conversions(_tables(const), LV, [], skill_conversions.SCHEMA2)
    assert row["stats"] == [odd] and row["refused"][0]["reason"] == "no unconditional PoB stat mapping"
    assert skill_conversions.project_conversions(_tables(const), LV, []) == []


def test_stat_map_matches_skill_stat_map_shape():
    assert skill_conversions.STAT_MAP[P2C] == "SkillPhysicalDamageConvertToCold"
    assert "active_skill_base_fire_damage_%_to_convert_to_cold" not in skill_conversions.STAT_MAP
    assert skill_conversions.STAT_MAP["active_skill_base_fire_damage_%_to_convert_to_chaos"] == "SkillFireDamageConvertToChaos"
    assert skill_conversions.STAT_MAP["active_skill_base_cold_damage_%_to_convert_to_lightning"] \
        == "SkillColdDamageConvertToLightning"
    assert set(skill_conversions.STAT_MAP.values()) <= conversion.NAMES


def test_snapshot_v2_validation():
    snap, digest = conv((P2C, 50), refused=[("x_convert_y", "no unconditional PoB stat mapping")])
    assert skill_conversions.load(snap, digest) == {("fire", 1, 1): tuple(sorted((P2C, "x_convert_y")))}
    assert skill_conversions.details(snap) == {("fire", 1, 1): (
        [("SkillPhysicalDamageConvertToCold", 50)], [("x_convert_y", "no unconditional PoB stat mapping")])}
    row = snap["rows"][0]
    for bad in ({**row, "mods": [{**row["mods"][0], "name": "Other"}]}, {**row, "mods": []},
                {**row, "refused": [{"stat": "x_convert_y"}]}, {k: v for k, v in row.items() if k != "mods"},
                {**row, "mods": [{**row["mods"][0], "value": True}]}):
        bad_snap = {**snap, "rows": [bad]}
        with pytest.raises(ValueError):
            skill_conversions.load(bad_snap, content_hash(bad_snap))


# Area flag: from the stat set (is_area_damage), not the skill types

AREA_SUPPORT = {"effect_id": "SupArea", "level": 1, "effect_row": 1, "level_row": 1, "stat_level_row": 1,
                "required": ["Area"], "allowed": [], "excluded": [], "added": [], "neutral": [], "ignored": [],
                "mods": [{"stat": "support_area_concentrate_area_damage_+%_final", "kind": "MORE", "value": 30}]}


def area_engine(area, nodes=()):
    pas, gear = passive_snapshot(*nodes), gear_snapshot()
    return DamageReplay(*damage(False, spell=SPELL, supports=(AREA_SUPPORT,)), passives=(pas, content_hash(pas)),
                        gear=(gear, content_hash(gear)), conversions=conversions2(area=area))


def test_area_support_applies_only_when_the_stat_set_is_area_damage():
    off = run(area_engine(False), supports=(("SupArea", 1),))
    assert ranges(off) == {"physical": (F(100), F(200))} and off.hits[0].breakdown.modifiers == ()
    on = run(area_engine(True), supports=(("SupArea", 1),))
    assert ranges(on) == {"physical": (F(130), F(260))} and len(on.hits[0].breakdown.modifiers) == 1


def test_area_flag_scopes_character_rows():
    nodes = ((1, [("area_damage_+%", 20)]),)
    b = run(area_engine(False, nodes), nodes=(1,)).hits[0].breakdown
    assert b.applied == () and b.unapplied[0][4] == "scope: needs Area"
    assert ranges(run(area_engine(True, nodes), nodes=(1,))) == {"physical": (F(120), F(240))}


def test_typed_hit_4_still_refuses_a_support_that_needs_area():
    pas, gear = passive_snapshot(), gear_snapshot()
    eng = DamageReplay(*damage(False, spell=SPELL, supports=(AREA_SUPPORT,)), passives=(pas, content_hash(pas)),
                       gear=(gear, content_hash(gear)), conversions=conversions())
    out = run(eng, supports=(("SupArea", 1),))
    assert out.status == "unsupported" and "requires" in out.gaps[0]


def test_a_level_without_an_area_row_is_refused():
    out = run(engine(conversions2(("fire", 2, 1, [], []))))
    assert out.status == "modeled"  # fire 1 row is added by the fixture
    snap, _ = conversions2()
    snap["rows"] = []
    out = run(engine((snap, content_hash(snap))))
    assert out.status == "unsupported" and out.gaps == ("no area flag for this level or part",)


def test_projection_v2_area_flag_and_rows_for_every_level():
    levels = LV + [{"effect_id": "b", "level": 1, "set_row": 0, "stat_level_row": 0}]
    tables = _tables([("is_area_damage", 1)])
    rows = skill_conversions.project_conversions(tables, levels, [], skill_conversions.SCHEMA2)
    assert [(r["effect_id"], r["area"], r["stats"], r["mods"], r["refused"]) for r in rows] == [
        ("a", True, [], [], []), ("b", True, [], [], [])]
    none = skill_conversions.project_conversions(_tables([(P2C, 30)]), LV, [], skill_conversions.SCHEMA2)
    assert none[0]["area"] is False and none[0]["stats"] == [P2C]
    only_per_level = _tables([], [("is_area_damage", 0)])
    assert skill_conversions.project_conversions(only_per_level, LV, [], skill_conversions.SCHEMA2)[0]["area"] is False
    snap = {"schema": skill_conversions.SCHEMA2, "rows": rows}
    assert skill_conversions.load(snap, content_hash(snap)) == {}
    assert skill_conversions.areas(snap) == {("a", 1, 1): True, ("b", 1, 1): True}
    bad = {"schema": skill_conversions.SCHEMA2, "rows": [{**rows[0], "area": 1}]}
    with pytest.raises(ValueError, match="area"):
        skill_conversions.load(bad, content_hash(bad))
    assert skill_conversions.project_conversions(tables, LV, []) == []   # /1 lists conversion rows only
