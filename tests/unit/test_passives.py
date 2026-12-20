import json
import sys
from pathlib import Path

import pytest

from pob2opt.catalog import passives
from pob2opt.catalog.passives import SCHEMA, load, node_modifiers, project_passives

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_passives  # noqa: E402
import pob_oracle  # noqa: E402
import pob_stat_table  # noqa: E402
from pob_oracle import pob_mod_row  # noqa: E402
import hand_stat_text  # noqa: E402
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


def _index(nodes, extra=None):
    return hand_stat_text.index(project_passives(_tables(nodes)), extra=extra)


def _rows(stat, value=10):
    return node_modifiers(_index([(1, [(stat, value)])]), [1])["rows"]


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
                            "keywords_required": (), "requires": ()}]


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
                            "damage_types": None, "tags_required": (), "keywords_required": (), "requires": ()}]
    assert pob_stat_table.classify(stat) == "" and pob_stat_table.classify(stat, "hit") != ""  # the gear table


def test_multi_row_defence_stats():
    assert [(r["name"], r["kind"]) for r in _rows("global_armour_evasion_energy_shield_+%")] == [
        ("Armour", "INC"), ("Evasion", "INC"), ("EnergyShield", "INC")]
    assert [r["name"] for r in _rows("fire_and_chaos_damage_resistance_%")] == ["FireResist", "ChaosResist"]


def test_conditional_and_unverified_defence_stats_stay_refused_in_the_gear_table():
    for stat in ("life_regeneration_rate_per_minute_%", "additional_block_%", "armour_if_you_have_blocked_recently",
                 "base_deflection_rating_%_of_evasion_rating", "base_additional_physical_damage_reduction_%",
                 "fire_and_cold_damage_resistance_%", "additional_maximum_all_resistances_%", "resist_all_%"):
        assert pob_stat_table.classify(stat) != ""


def test_weapon_class_rows_carry_the_requirement():
    # The game text does not say "Hit": the lexicon rows leave PoB's Hit tag out.
    row = _rows("bow_damage_+%")[0]
    assert (row["name"], row["kind"], row["tags_required"], row["weapon_class"]) == ("Damage", "INC", (), ("Bow",))
    row = _rows("bow_attack_speed_+%")[0]
    assert (row["name"], row["tags_required"], row["weapon_class"]) == ("Speed", ("Attack",), ("Bow",))
    assert _rows("damage_+%_with_one_handed_melee_weapons")[0]["weapon_class"] == ("Weapon1H", "WeaponMelee")
    assert "weapon_class" not in _rows("damage_+%")[0]
    assert pob_stat_table.classify("bow_damage_+%") == "" and pob_stat_table.classify("bow_damage_+%", "hit") == "weapon specific"  # the gear table


def test_tables_do_not_overlap():
    from pob2opt.catalog import passives
    hit, defence, weapon = set(pob_stat_table._STATS), set(pob_stat_table._DEFENCE_STATS), set(pob_stat_table._WEAPON_STATS)
    assert not (hit & defence or hit & weapon or defence & weapon)
    assert all(t[0] in passives.DEFENCE_NAMES for ts in pob_stat_table._DEFENCE_STATS.values() for t in ts)
    assert all(len(t) == 6 and set(t[5]) <= set(passives.WEAPON_FLAGS)
               for ts in pob_stat_table._WEAPON_STATS.values() for t in ts)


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
    index = _index([(7, [("damage_+%", 5), ("damage_+%_while_synthetic_state", 9),
                         ("display_passive_attribute_text", 2), ("some_new_stat", 1)])],
                   extra={"damage_+%_while_synthetic_state": hand_stat_text.entry(
                       "damage_+%_while_synthetic_state", "{0}% increased Damage while on [LowLife|Low Life]")})
    out = node_modifiers(index, [7])
    assert [(r["stat"], r["requires"]) for r in out["rows"]] == [
        ("damage_+%", ()), ("damage_+%_while_synthetic_state", ("while on Low Life",))]
    assert [(r["stat"], r["reason"]) for r in out["refusals"]] == [
        ("display_passive_attribute_text", "stat not in the Stats table"),
        ("some_new_stat", "stat not in the Stats table")]


def test_rows_need_the_client_stat_text():
    with pytest.raises(ValueError, match="no client stat text"):
        node_modifiers(project_passives(_tables([(1, [("damage_+%", 5)])])), [1])
    index = _index([(1, [("damage_+%", 5)])])
    del index.derived["damage_+%"]
    assert node_modifiers(index, [1])["refusals"][0]["reason"] == passives.NO_STAT_TEXT


def test_pinned_stat_set_refuses_the_others():
    index = hand_stat_text.index(project_passives(_tables([(1, [("damage_+%", 5), ("bow_damage_+%", 6)])])),
                                 only={"damage_+%"})
    out = node_modifiers(index, [1])
    assert [r["stat"] for r in out["rows"]] == ["damage_+%"]
    assert out["refusals"] == [{"source": "passive:1", "stat": "bow_damage_+%", "value": 6, "reason": passives.PINNED}]


def test_allocated_set_aggregates_and_refuses_unknown():
    index = _index([(1, [("damage_+%", 5)]), (2, [("damage_+%", 7)]), (3, [("base_strength", 5)])])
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
    row = pob_mod_row(_mod(flags=34359738368 | 4), FLAGS)
    assert (row["tags_required"], row["weapon_class"]) == (("Hit",), ("Weapon2H",))
    assert "weapon_class" not in pob_mod_row(_mod(flags=4), FLAGS)
    assert pob_mod_row(_mod("EnergyShield", tags=["type=Global"]), FLAGS)["name"] == "EnergyShield"
    with pytest.raises(ValueError, match="condition"):
        pob_mod_row(_mod("Life", tags=["type=Global", "type=Condition,var=X"]), FLAGS)


def test_flag_translation():
    assert pob_mod_row(_mod(flags=513), FLAGS)["tags_required"] == ("Area", "Attack")
    kw = pob_mod_row(_mod("ElementalDamage", kw=65536), FLAGS)
    assert (kw["tags_required"], kw["keywords_required"]) == ((), ("Attack",))
    both = pob_mod_row(_mod(flags=2, kw=262144), FLAGS)
    assert (both["tags_required"], both["keywords_required"]) == (("Spell",), ("Hit",))
    assert pob_mod_row(_mod("FireDamage"), FLAGS)["damage_types"] == ("fire",)
    for bad, msg in ((_mod(kw=16384), "unsupported keyword Totem"),
                     (_mod(flags=1 << 40), "unsupported flag bits"),
                     (_mod(type="LIST"), "unsupported type"),
                     (_mod("Ward"), "unmodeled modifier Ward")):
        with pytest.raises(ValueError, match=msg):
            pob_mod_row(bad, FLAGS)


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
        pob_mod_row(_mod(tags=[tag]), FLAGS)
    assert str(exc.value) == reason


def test_compare_classifies_drift_and_shape():
    index = _index([(1, [("damage_+%", 10)]), (2, [("damage_+%", 10)]),
                    (3, [("spell_damage_+%", 10)]), (4, [("damage_+%", 10)])])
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
    index = _index([(1, [("elemental_damage_with_attack_skills_+%", 10)]), (2, [("skill_speed_+%", 5)]),
                    (3, [("damage_+%", 4), ("some_new_stat", 9)])])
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
    assert ("elemental_damage_with_attack_skills_+%", "ElementalDamage") in check_passives.uncompared(index, verified)


EXCERPT = Path(__file__).resolve().parents[3] / "passive-excerpt" / "passives.json"


@pytest.mark.skipif(not EXCERPT.is_file(), reason="passive excerpt not present")
def test_excerpt_projects():
    index = project_passives(check_passives.excerpt_tables(EXCERPT))
    assert len(index) == 10948


def test_load_checks_schema_and_digest():
    index = project_passives(_tables([(2, [("damage_+%", 5)]), (1, [("base_strength", 5)])]))
    snap = {"schema": SCHEMA, "sources": {"steam_build": 1}, "nodes": [index[g] for g in sorted(index)],
            "stat_text": hand_stat_text.stat_text(["damage_+%", "base_strength"])}
    digest = content_hash(snap)
    loaded = load(snap, digest)
    assert loaded == index and sorted(loaded.derived) == ["base_strength", "damage_+%"]
    assert [r["name"] for r in node_modifiers(loaded, [1, 2])["rows"]] == ["Str", "Damage"]
    assert sorted(load(snap, digest, only={"damage_+%"}).derived["base_strength"]["reason"]) == sorted(passives.PINNED)
    stale = json.loads(json.dumps(snap))
    stale["nodes"][0]["stats"][0][1] = 6
    for bad, d in ((stale, digest), ({**snap, "schema": "catalog.passives/0"}, digest),
                   ({k: v for k, v in snap.items() if k != "stat_text"}, digest),
                   (snap, "0" * 64), ([], digest)):
        with pytest.raises(ValueError, match="invalid or stale passives snapshot"):
            load(bad, d)


def test_load_validates_entries():
    good = {"graph_id": 1, "id": "a", "name": "A", "stats": [["damage_+%", 5]]}
    for node in ({"graph_id": True}, {**good, "graph_id": "1"}, {**good, "stats": [["x"]]},
                 {**good, "stats": [["x", 1.5]]}, {**good, "stats": [[1, 1]]}, {**good, "id": None},
                 {k: v for k, v in good.items() if k != "stats"}, 5):
        snap = {"schema": SCHEMA, "nodes": [node], "stat_text": {}}
        with pytest.raises(ValueError):
            load(snap, content_hash(snap))
    snap = {"schema": SCHEMA, "nodes": [good, dict(good)], "stat_text": {}}
    with pytest.raises(ValueError, match="duplicate"):
        load(snap, content_hash(snap))


def test_malformed_stat_text_is_refused():
    snap = {"schema": SCHEMA, "nodes": [], "stat_text": {"damage_+%": {"row": None}}}
    with pytest.raises(ValueError, match="malformed"):
        load(snap, content_hash(snap))


def _strip_hit(row):
    return {**pob_oracle.comparable(row), "tags_required": tuple(t for t in row["tags_required"] if t != "Hit")}


def test_lexicon_rows_equal_the_hand_rows():
    """Every hand-table stat: the client lexicon gives the hand rows. The one difference allowed is PoB's `Hit` tag
    (on weapon-class and attack speed rows): the game text does not carry it."""
    from pob2opt.catalog import client_stats
    assert len(pob_stat_table.all_templates()) == 97
    differs, hit_only = [], 0
    for stat in sorted(pob_stat_table.all_templates()):
        item = hand_stat_text.HAND_TEXT[stat]
        got = client_stats.rows(stat, 7, "x", client_stats.derive(stat, item["row"], item["entry"]))
        mine = pob_stat_table.make_rows(stat, 7, "x")
        if sorted(map(repr, map(pob_oracle.comparable, got))) == sorted(map(repr, map(pob_oracle.comparable, mine))):
            continue
        if sorted(map(repr, map(_strip_hit, got))) == sorted(map(repr, map(_strip_hit, mine))) and all(
                "Hit" in m["tags_required"] for m in mine) and not any("Hit" in g["tags_required"] for g in got):
            hit_only += 1
        else:
            differs.append(stat)
    assert differs == []
    assert hit_only == 27


def test_hit_table_is_the_typed_v4_stat_list():
    import check_typed_v4 as v4
    assert set(pob_stat_table._STATS) == set(v4.DAMAGE) | set(v4.OTHER) | set(v4.ATTRIBUTES)
