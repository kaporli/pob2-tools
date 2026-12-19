import json
import sys
from pathlib import Path

import pytest

from pob2opt.catalog.passives import SCHEMA, classify, load, node_modifiers, pob_row, project_passives

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_passives  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

FLAGS = {"ModFlag": {"Attack": 1, "Spell": 2, "Hit": 4, "Cast": 16, "Melee": 256, "Area": 512,
                     "Projectile": 1024, "Weapon2H": 34359738368, "SourceMask": 1536},
         "KeywordFlag": {"Attack": 65536, "Spell": 131072, "Totem": 16384, "Hit": 262144}}


def _tables(nodes):
    ids = sorted({s for _, stats in nodes for s, _ in stats})
    rows = []
    for graph, stats in nodes:
        row = {"Id": f"n{graph}", "Name": f"Node {graph}", "PassiveSkillGraphId": graph,
               "Stats": [ids.index(s) for s, _ in stats]}
        row.update({f"Stat{k}Value": v for k, (_, v) in enumerate(stats, 1)})
        rows.append(row)
    return {"Stats": [{"Id": s} for s in ids], "PassiveSkills": rows}


def _rows(stat, value=10):
    return node_modifiers(project_passives(_tables([(1, [(stat, value)])])), [1])["rows"]


@pytest.mark.parametrize("stat,name,types,tags", [
    ("damage_+%", "Damage", None, ()),
    ("fire_damage_+%", "FireDamage", ("fire",), ()),
    ("elemental_damage_+%", "ElementalDamage", ("fire", "cold", "lightning"), ()),
    ("spell_damage_+%", "Damage", None, ("Spell",)),
    ("attack_area_damage_+%", "Damage", None, ("Area", "Attack")),
    ("projectile_damage_+%", "Damage", None, ("Projectile",)),
    ("melee_damage_+%", "Damage", None, ("Melee",)),
    ("critical_strike_chance_+%", "CritChance", None, ()),
    ("base_critical_strike_multiplier_+", "CritMultiplier", None, ()),
    ("accuracy_rating_+%", "Accuracy", None, ()),
    ("attack_speed_+%", "Speed", None, ("Attack",)),
    ("base_cast_speed_+%", "Speed", None, ("Cast",)),
])
def test_inc_stats(stat, name, types, tags):
    assert _rows(stat) == [{"source": "passive:1", "stat": stat, "name": name, "kind": "INC",
                            "value": 10, "damage_types": types, "tags_required": tags,
                            "keywords_required": ()}]


@pytest.mark.parametrize("stat,name,kind", [
    ("base_maximum_life", "Life", "BASE"), ("maximum_life_+%", "Life", "INC"),
    ("base_maximum_mana", "Mana", "BASE"), ("maximum_energy_shield_+%", "EnergyShield", "INC"),
    ("base_evasion_rating", "Evasion", "BASE"), ("base_physical_damage_reduction_rating", "Armour", "BASE"),
    ("evasion_and_physical_damage_reduction_rating_+%", "ArmourAndEvasion", "INC"),
    ("base_fire_damage_resistance_%", "FireResist", "BASE"),
    ("base_chaos_damage_resistance_%", "ChaosResist", "BASE"),
    ("base_resist_all_elements_%", "ElementalResist", "BASE"),
    ("base_maximum_cold_damage_resistance_%", "ColdResistMax", "BASE"),
    ("additional_maximum_all_elemental_resistances_%", "ElementalResistMax", "BASE"),
    ("base_spirit", "Spirit", "BASE"), ("spirit_+%", "Spirit", "INC"),
])
def test_defence_stats(stat, name, kind):
    assert _rows(stat) == [{"source": "passive:1", "stat": stat, "name": name, "kind": kind, "value": 10,
                            "damage_types": None, "tags_required": (), "keywords_required": ()}]
    assert classify(stat) == "" and classify(stat, "hit") != ""
    assert node_modifiers(project_passives(_tables([(1, [(stat, 10)])])), [1], scope="hit")["rows"] == []


def test_multi_row_defence_stats():
    assert [(r["name"], r["kind"]) for r in _rows("global_armour_evasion_energy_shield_+%")] == [
        ("Armour", "INC"), ("Evasion", "INC"), ("EnergyShield", "INC")]
    assert [r["name"] for r in _rows("fire_and_chaos_damage_resistance_%")] == ["FireResist", "ChaosResist"]


def test_conditional_and_unverified_defence_stats_stay_refused():
    for stat in ("life_regeneration_rate_per_minute_%", "additional_block_%", "armour_if_you_have_blocked_recently",
                 "base_deflection_rating_%_of_evasion_rating", "base_additional_physical_damage_reduction_%",
                 "fire_and_cold_damage_resistance_%", "additional_maximum_all_resistances_%", "resist_all_%"):
        assert classify(stat) != ""


def test_weapon_class_rows_carry_the_requirement():
    row = _rows("bow_damage_+%")[0]
    assert (row["name"], row["kind"], row["tags_required"], row["weapon_class"]) == (
        "Damage", "INC", ("Hit",), ("Bow",))
    row = _rows("bow_attack_speed_+%")[0]
    assert (row["name"], row["tags_required"], row["weapon_class"]) == ("Speed", ("Attack", "Hit"), ("Bow",))
    assert _rows("damage_+%_with_one_handed_melee_weapons")[0]["weapon_class"] == ("Weapon1H", "WeaponMelee")
    assert "weapon_class" not in _rows("damage_+%")[0]
    assert classify("bow_damage_+%") == "" and classify("bow_damage_+%", "hit") == "weapon specific"
    assert node_modifiers(project_passives(_tables([(1, [("bow_damage_+%", 10)])])), [1], scope="hit") == {
        "rows": [], "refusals": [{"source": "passive:1", "stat": "bow_damage_+%", "value": 10,
                                  "reason": "weapon specific"}]}


def test_tables_do_not_overlap():
    from pob2opt.catalog import passives
    hit, defence, weapon = set(passives._STATS), set(passives._DEFENCE_STATS), set(passives._WEAPON_STATS)
    assert not (hit & defence or hit & weapon or defence & weapon)
    assert all(t[0] in passives.DEFENCE_NAMES for ts in passives._DEFENCE_STATS.values() for t in ts)
    assert all(len(t) == 6 and set(t[5]) <= set(passives.WEAPON_FLAGS)
               for ts in passives._WEAPON_STATS.values() for t in ts)


def test_keyword_stat_is_not_a_hit_tag():
    row = _rows("elemental_damage_with_attack_skills_+%")[0]
    assert (row["tags_required"], row["keywords_required"]) == ((), ("Attack",))
    row = _rows("attack_damage_+%")[0]
    assert (row["tags_required"], row["keywords_required"]) == (("Attack",), ())


def test_base_and_multi_row_stats():
    rows = _rows("base_dexterity_and_intelligence", 5)
    assert [(r["name"], r["kind"], r["value"]) for r in rows] == [("Dex", "BASE", 5), ("Int", "BASE", 5)]
    assert [r["name"] for r in _rows("base_all_attributes")] == ["Str", "Dex", "Int"]
    assert _rows("accuracy_rating", 30)[0]["kind"] == "BASE"


def test_negative_value_kept():
    assert _rows("critical_strike_chance_+%", -20)[0]["value"] == -20


def test_refusals_report_reason_and_keep_modeled_stats():
    index = project_passives(_tables([(7, [("damage_+%", 5), ("damage_+%_while_synthetic_state", 9),
                                           ("display_passive_attribute_text", 2),
                                           ("some_new_stat", 1)])]))
    out = node_modifiers(index, [7])
    assert [r["stat"] for r in out["rows"]] == ["damage_+%"]
    assert [(r["stat"], r["reason"]) for r in out["refusals"]] == [
        ("damage_+%_while_synthetic_state", "condition or enemy state"),
        ("display_passive_attribute_text", "display only"),
        ("some_new_stat", "unmodeled stat")]
    assert classify("damage_+%") == ""


def test_allocated_set_aggregates_and_refuses_unknown():
    index = project_passives(_tables([(1, [("damage_+%", 5)]), (2, [("damage_+%", 7)]),
                                      (3, [("base_strength", 5)])]))
    rows = node_modifiers(index, [3, 1, 2])["rows"]
    assert [(r["source"], r["value"]) for r in rows] == [("passive:1", 5), ("passive:2", 7), ("passive:3", 5)]
    assert node_modifiers(index, [])["rows"] == []
    for bad in ([9], [True], ["1"]):
        with pytest.raises(ValueError, match="unknown passive node"):
            node_modifiers(index, bad)
    with pytest.raises(ValueError, match="repeat"):
        node_modifiers(index, [1, 1])


def test_projection_validation():
    good = _tables([(1, [("damage_+%", 5)])])
    assert project_passives(good)[1]["stats"] == [["damage_+%", 5]]
    for mutate in (lambda t: t["PassiveSkills"][0].update(Stat1Value=True),
                   lambda t: t["PassiveSkills"][0].update(Stat1Value=1.5),
                   lambda t: t["PassiveSkills"][0].update(Stats=[5]),
                   lambda t: t["PassiveSkills"].append(dict(t["PassiveSkills"][0])),
                   lambda t: t["PassiveSkills"][0].pop("Stat1Value")):
        t = json.loads(json.dumps(good))
        mutate(t)
        with pytest.raises(ValueError):
            project_passives(t)


def _mod(name="Damage", flags=0, kw=0, tags=(), type="INC", value=10):
    return {"name": name, "type": type, "value": value, "flags": flags, "keywordFlags": kw,
            "tags": list(tags)}


def test_weapon_flags_and_global_tag():
    row = pob_row(_mod(flags=34359738368 | 4), FLAGS)
    assert (row["tags_required"], row["weapon_class"]) == (("Hit",), ("Weapon2H",))
    assert "weapon_class" not in pob_row(_mod(flags=4), FLAGS)
    assert pob_row(_mod("EnergyShield", tags=["type=Global"]), FLAGS)["name"] == "EnergyShield"
    with pytest.raises(ValueError, match="condition"):
        pob_row(_mod("Life", tags=["type=Global", "type=Condition,var=X"]), FLAGS)


def test_flag_translation():
    assert pob_row(_mod(flags=513), FLAGS)["tags_required"] == ("Area", "Attack")
    kw = pob_row(_mod("ElementalDamage", kw=65536), FLAGS)
    assert (kw["tags_required"], kw["keywords_required"]) == ((), ("Attack",))
    both = pob_row(_mod(flags=2, kw=262144), FLAGS)
    assert (both["tags_required"], both["keywords_required"]) == (("Spell",), ("Hit",))
    assert pob_row(_mod("FireDamage"), FLAGS)["damage_types"] == ("fire",)
    for bad, msg in ((_mod(kw=16384), "unsupported keyword Totem"),
                     (_mod(flags=1 << 40), "unsupported flag bits"),
                     (_mod(type="LIST"), "unsupported type"),
                     (_mod("Ward"), "unmodeled modifier Ward")):
        with pytest.raises(ValueError, match=msg):
            pob_row(bad, FLAGS)


@pytest.mark.parametrize("tag,reason", [
    ("neg=true,type=Condition,var=CritRecently", "condition"),
    ("type=Multiplier,var=PowerCharge", "multiplier"),
    ("type=PerStat,stat=Str,div=10", "per stat"),
    ("actor=enemy,type=Condition,var=Shocked", "actor or enemy condition"),
    ("threshold=60,type=MultiplierThreshold,var=enemyDistance", "distance"),
    ("skillType=39,type=SkillType", "unknown tag SkillType"),
])
def test_tag_refusals(tag, reason):
    with pytest.raises(ValueError) as exc:
        pob_row(_mod(tags=[tag]), FLAGS)
    assert str(exc.value) == reason


def test_compare_classifies_drift_and_shape():
    index = project_passives(_tables([(1, [("damage_+%", 10)]), (2, [("damage_+%", 10)]),
                                      (3, [("spell_damage_+%", 10)]), (4, [("damage_+%", 10)])]))
    pob = {"nodes": [
        {"id": 1, "name": "Node 1", "mods": [_mod()]},
        {"id": 2, "name": "Node 2", "mods": [_mod(value=7)]},
        {"id": 3, "name": "Node 3", "mods": [_mod(flags=1)]},
        {"id": 4, "name": "Other", "mods": []}]}
    result, problems, missing, verified, extras = check_passives.compare(index, pob, FLAGS)
    assert result["comparable nodes"] == 1
    assert result["mismatch: drift: value differs"] == 1
    assert result["mismatch: kind or tags differ"] == 1
    assert result["not comparable: node name differs (tree drift)"] == 1
    assert len(problems) == 2
    assert verified == {("damage_+%", "Damage")}


def test_compare_flag_vs_keyword_and_extras():
    index = project_passives(_tables([(1, [("elemental_damage_with_attack_skills_+%", 10)]),
                                      (2, [("skill_speed_+%", 5)]),
                                      (3, [("damage_+%", 4), ("some_new_stat", 9)])]))
    pob = {"nodes": [
        {"id": 1, "name": "Node 1", "mods": [_mod("ElementalDamage", flags=1)]},
        {"id": 2, "name": "Node 2", "mods": [_mod("Speed", value=5), _mod("WarcrySpeed", value=5),
                                             _mod("Mystery", value=5)]},
        {"id": 3, "name": "Node 3", "mods": [_mod(value=4), _mod("Armour", value=9)]}]}
    result, problems, _, verified, extras = check_passives.compare(index, pob, FLAGS)
    assert result["mismatch: kind or tags differ"] == 1
    assert verified == {("skill_speed_+%", "Speed"), ("damage_+%", "Damage")}
    assert sorted((n, ok) for _, _, n, ok in extras) == [
        ("ElementalDamage", False), ("Mystery", False), ("WarcrySpeed", True)]
    assert ("elemental_damage_with_attack_skills_+%", "ElementalDamage") in check_passives.uncompared(verified)


EXCERPT = Path(__file__).resolve().parents[3] / "passive-excerpt" / "passives.json"


@pytest.mark.skipif(not EXCERPT.is_file(), reason="passive excerpt not present")
def test_excerpt_projects():
    index = project_passives(check_passives.excerpt_tables(EXCERPT))
    assert len(index) == 10948


def test_load_checks_schema_and_digest():
    index = project_passives(_tables([(2, [("damage_+%", 5)]), (1, [("base_strength", 5)])]))
    snap = {"schema": SCHEMA, "sources": {"steam_build": 1}, "nodes": [index[g] for g in sorted(index)]}
    digest = content_hash(snap)
    assert load(snap, digest) == index
    stale = json.loads(json.dumps(snap))
    stale["nodes"][0]["stats"][0][1] = 6
    for bad, d in ((stale, digest), ({**snap, "schema": "catalog.passives/0"}, digest),
                   (snap, "0" * 64), ([], digest)):
        with pytest.raises(ValueError, match="invalid or stale passives snapshot"):
            load(bad, d)


def test_load_validates_entries():
    good = {"graph_id": 1, "id": "a", "name": "A", "stats": [["damage_+%", 5]]}
    for node in ({"graph_id": True}, {**good, "graph_id": "1"}, {**good, "stats": [["x"]]},
                 {**good, "stats": [["x", 1.5]]}, {**good, "stats": [[1, 1]]}, {**good, "id": None},
                 {k: v for k, v in good.items() if k != "stats"}, 5):
        snap = {"schema": SCHEMA, "nodes": [node]}
        with pytest.raises(ValueError):
            load(snap, content_hash(snap))
    snap = {"schema": SCHEMA, "nodes": [good, dict(good)]}
    with pytest.raises(ValueError, match="duplicate"):
        load(snap, content_hash(snap))
