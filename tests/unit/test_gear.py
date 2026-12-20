import json
import sys
from pathlib import Path

import pytest

from pob2opt.catalog import client_stats, passives
from pob2opt.catalog import gear as gear_catalog
from pob2opt.catalog.gear import RETIRED, SCHEMA2, GearIndex, item_modifiers, load, project_item_mods
from pob2opt.domain.identity import content_hash

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_gear  # noqa: E402
import pob_stat_table  # noqa: E402
from hand_stat_text import stat_text  # noqa: E402
from pob_oracle import pob_gear_mod_row, pob_local  # noqa: E402

FLAGS = {"ModFlag": {"Attack": 1, "Spell": 2, "Hit": 4, "Cast": 16, "Weapon2H": 34359738368},
         "KeywordFlag": {"Attack": 65536, "Spell": 131072, "Totem": 16384}}
WEAPONS = [{"base_id": "Bow1"}]
MODS = {
    "Str1": [("additional_strength", (5, 8))],
    "AttackDmg1": [("attack_damage_+%", (10, 20))],
    "EleAttack1": [("elemental_damage_with_attack_skills_+%", (10, 20))],
    "AddFire1": [("local_minimum_added_fire_damage", (1, 2)), ("local_maximum_added_fire_damage", (3, 5))],
    "AddPhys1": [("local_minimum_added_physical_damage", (4, 6)),
                 ("local_maximum_added_physical_damage", (8, 10))],
    "PhysInc1": [("local_physical_damage_+%", (40, 49))],
    "PhysInc2": [("local_physical_damage_+%", (10, 19))],
    "Speed1": [("local_attack_speed_+%", (5, 7))],
    "Crit1": [("local_critical_strike_chance", (101, 150))],
    "CritInc1": [("local_critical_strike_chance_+%", (10, 15))],
    "Acc1": [("local_accuracy_rating", (11, 20))],
    "Life1": [("base_maximum_life", (10, 20))],
    "Cond1": [("damage_+%_while_dual_wielding", (5, 9))],
    "Mix1": [("additional_strength", (1, 2)), ("local_accuracy_rating", (3, 4)),
             ("base_maximum_life", (1, 1))],
    "Hyb1": [("base_cast_speed_+%", (5, 9)), ("gain_as_cold_damage_x", (1, 2))],
    "Hyb2": [("base_cast_speed_+%", (5, 9)), ("base_maximum_mana", (10, 20))],
    "Hyb3": [("local_accuracy_rating", (3, 4)), ("some_new_stat", (1, 2))],
    "Grant1": [("additional_strength", (1, 2))],
}


def _tables(domain_of=None):
    ids = sorted({s for stats in MODS.values() for s, _ in stats})
    rows = []
    for mod_id, stats in MODS.items():
        row = {"Id": mod_id, "Level": 1, "Domain": (domain_of or {}).get(mod_id, 1),
               "GrantedEffectsPerLevel": [0] if mod_id == "Grant1" else []}
        for k in range(1, 9):
            stat = stats[k - 1] if k <= len(stats) else None
            row[f"Stat{k}"] = ids.index(stat[0]) if stat else None
            row[f"Stat{k}Value"] = list(stat[1]) if stat else None
        rows.append(row)
    return {"Stats": [{"Id": s} for s in ids], "Mods": rows}


def _index(plain=None):
    """A gear_mods/2 index of the mods: rows come from the client stat text fixture, as for a real snapshot."""
    plain = plain or project_item_mods(_tables())
    index = GearIndex(plain)
    index.derived = passives.derive_all(stat_text({s for m in plain.values() for s, _ in m["stats"]}))
    return index


INDEX = _index()


def _wear(slot, base, *mods):
    return {"slot": slot, "base_id": base, "mods": [{"mod_id": m, "values": v} for m, v in mods]}


def test_projection_keeps_item_domain_only():
    index = project_item_mods(_tables({"Life1": 3}))
    assert "Life1" not in index and "Str1" in index
    assert index["AddFire1"]["stats"][1] == ["local_maximum_added_fire_damage", [3, 5]]


def test_projection_rejects_bool_and_bad_range():
    bad = _tables()
    bad["Mods"][0]["Stat1Value"] = [True, 8]
    with pytest.raises(ValueError, match="expected integer"):
        project_item_mods(bad)
    bad = _tables()
    bad["Mods"][0]["Stat1Value"] = [9, 8]
    with pytest.raises(ValueError, match="invalid range"):
        project_item_mods(bad)


def test_global_affix_row():
    got = item_modifiers([_wear("Ring 1", "Ring1", ("Str1", [6]), ("AttackDmg1", [12]))], INDEX, WEAPONS)
    assert got["local"] == {}
    assert got["rows"][0] == {"source": "item:Ring 1:Str1", "stat": "additional_strength", "name": "Str",
                              "kind": "BASE", "value": 6, "damage_types": None,
                              "tags_required": (), "keywords_required": (), "requires": ()}
    assert got["rows"][1]["name"] == "Damage" and got["rows"][1]["tags_required"] == ("Attack",)


def test_keyword_scope_row():
    row = item_modifiers([_wear("Amulet", "A", ("EleAttack1", [15]))], INDEX, WEAPONS)["rows"][0]
    assert row["tags_required"] == () and row["keywords_required"] == ("Attack",)
    assert row["damage_types"] == ("fire", "cold", "lightning")


def test_local_weapon_block():
    items = [_wear("Weapon 1", "Bow1", ("AddFire1", [2, 4]), ("AddPhys1", [5, 9]), ("PhysInc1", [45]),
                   ("PhysInc2", [10]), ("Speed1", [6]), ("Crit1", [120]), ("CritInc1", [12]),
                   ("Acc1", [15]), ("Str1", [5]))]
    got = item_modifiers(items, INDEX, WEAPONS)
    block = got["local"]["Weapon 1"]
    assert block["added"] == {"fire": [2, 4], "physical": [5, 9]}
    assert (block["physical_increase"], block["attack_speed_increase"], block["accuracy"]) == (55, 6, 15)
    assert (block["crit_bp"], block["crit_increase"]) == (120, 12)
    assert [r["stat"] for r in got["rows"]] == ["additional_strength"]
    assert ("PhysicalMin", "BASE", 0, 5) in pob_local(block)
    assert ("CritChance", "BASE", 0, 1.2) in pob_local(block)


def test_local_mod_is_not_global_on_second_weapon():
    items = [_wear("Weapon 1", "Bow1", ("PhysInc1", [45])), _wear("Weapon 2", "Bow1")]
    got = item_modifiers(items, INDEX, WEAPONS)
    assert got["rows"] == []
    assert got["local"]["Weapon 1"]["physical_increase"] == 45
    assert got["local"]["Weapon 2"]["physical_increase"] == 0


def test_local_mod_on_ring_refused():
    with pytest.raises(ValueError, match="local stat .* on non-weapon Ring 1"):
        item_modifiers([_wear("Ring 1", "Ring1", ("PhysInc1", [45]))], INDEX, WEAPONS)
    with pytest.raises(ValueError, match="non-weapon Weapon 2"):  # a shield is not a weapon base
        item_modifiers([_wear("Weapon 2", "Shield1", ("Acc1", [12]))], INDEX, WEAPONS)


def test_roll_outside_range_refused():
    for mod, value in (("Str1", 9), ("Str1", 4), ("PhysInc1", 50)):
        with pytest.raises(ValueError, match="outside"):
            item_modifiers([_wear("Weapon 1", "Bow1", (mod, [value]))], INDEX, WEAPONS)
    for bad in (True, 6.0):
        with pytest.raises(ValueError, match="expected integer"):
            item_modifiers([_wear("Ring 1", "R", ("Str1", [bad]))], INDEX, WEAPONS)


def test_unknown_and_malformed_input_refused():
    for item, text in ((_wear("Ring 1", "R", ("Nope1", [1])), "unknown mod"),
                       (_wear("Ring 1", "R", ("Grant1", [1])), "grants effects"),
                       (_wear("Hat", "R"), "unknown slot"),
                       (_wear("Ring 1", "R", ("Str1", [5, 6])), "takes 1 values"),
                       (_wear("Ring 1", "R", ("Str1", [5]), ("Str1", [6])), "repeats")):
        with pytest.raises(ValueError, match=text):
            item_modifiers([item], INDEX, WEAPONS)
    with pytest.raises(ValueError, match="worn twice"):
        item_modifiers([_wear("Ring 1", "R"), _wear("Ring 1", "R")], INDEX, WEAPONS)


def test_unknown_stats_are_refusals_with_the_lexicon_reason():
    got = item_modifiers([_wear("Weapon 1", "Bow1", ("Life1", [15]), ("Cond1", [6]), ("Mix1", [1, 3, 1]))],
                         INDEX, WEAPONS, scope="hit")
    assert [(r["stat"], r["reason"]) for r in got["refusals"]] == [
        ("damage_+%_while_dual_wielding", client_stats.NOT_STAT)]
    assert [r["name"] for r in got["rows"]] == ["Life", "Str", "Life"]


def test_a_mod_with_an_unread_stat_is_never_refused_whole():
    got = item_modifiers([_wear("Weapon 1", "Bow1", ("Hyb1", [6, 1]), ("Hyb3", [3, 1]))], INDEX, WEAPONS)
    assert [r["name"] for r in got["rows"]] == ["Speed"] and got["local"]["Weapon 1"]["accuracy"] == 3
    assert got["partial"] == {"item:Weapon 1:Hyb1": ["gain_as_cold_damage_x"],
                              "item:Weapon 1:Hyb3": ["some_new_stat"]}
    assert len(got["refusals"]) == 2 and "refused_mods" not in got


def test_defence_stats_are_rows_in_both_scopes():
    items = [_wear("Weapon 1", "Bow1", ("Life1", [15]), ("Mix1", [1, 3, 1])),
             _wear("Ring 1", "R", ("Hyb2", [6, 15]))]
    got = item_modifiers(items, INDEX, WEAPONS)
    assert [(r["source"], r["name"], r["kind"], r["value"]) for r in got["rows"]] == [
        ("item:Weapon 1:Life1", "Life", "BASE", 15), ("item:Weapon 1:Mix1", "Str", "BASE", 1),
        ("item:Weapon 1:Mix1", "Life", "BASE", 1), ("item:Ring 1:Hyb2", "Speed", "INC", 6),
        ("item:Ring 1:Hyb2", "Mana", "BASE", 15)]
    assert got["refusals"] == [] and got["partial"] == {}
    assert item_modifiers(items, INDEX, WEAPONS, scope="hit")["rows"] == got["rows"]


def test_a_defence_mod_with_an_unread_stat_keeps_its_rows():
    index = _index({**project_item_mods(_tables()), "LifeJunk": {
        "id": "LifeJunk", "level": 1, "granted": False,
        "stats": [["base_maximum_life", [1, 9]], ["some_new_stat", [1, 2]]]}})
    for scope in ("all", "hit"):
        got = item_modifiers([_wear("Ring 1", "R", ("LifeJunk", [5, 1]))], index, WEAPONS, scope=scope)
        assert [r["name"] for r in got["rows"]] == ["Life"]
        assert got["partial"] == {"item:Ring 1:LifeJunk": ["some_new_stat"]}


def test_an_index_without_stat_text_is_refused():
    with pytest.raises(ValueError, match="no client stat text"):
        item_modifiers([_wear("Ring 1", "R", ("Str1", [5]))], project_item_mods(_tables()), WEAPONS)
    assert item_modifiers([], {}, WEAPONS)["rows"] == []


def test_unpaired_added_damage_refused():
    index = project_item_mods(_tables())
    index["AddFire1"] = dict(index["AddFire1"], stats=index["AddFire1"]["stats"][:1])
    with pytest.raises(ValueError, match="unpaired added fire"):
        item_modifiers([_wear("Weapon 1", "Bow1", ("AddFire1", [1]))], index, WEAPONS)


def test_flag_translation_splits_flags_and_keywords():
    def mod(name, flags=0, keyword=0, tags=(), kind="INC"):
        return {"name": name, "type": kind, "value": 10, "flags": flags, "keywordFlags": keyword,
                "tags": list(tags)}
    assert pob_gear_mod_row(mod("Damage", 1), FLAGS)["tags_required"] == ("Attack",)
    row = pob_gear_mod_row(mod("ElementalDamage", 0, 65536), FLAGS)
    assert row["tags_required"] == () and row["keywords_required"] == ("Attack",)
    row = pob_gear_mod_row(mod("Speed", 16), FLAGS)
    assert row["tags_required"] == ("Cast",) and row["keywords_required"] == ()
    row = pob_gear_mod_row(mod("Damage", 34359738368 | 4), FLAGS)
    assert (row["tags_required"], row["weapon_class"]) == (("Hit",), ("Weapon2H",))
    for bad, text in ((mod("Damage", 1 << 40), "unsupported flag bits"),
                      (mod("Damage", 0, 16384), "unsupported keyword Totem"),
                      (mod("Damage", tags=["type=Condition,var=X"]), "condition"),
                      (mod("Ward"), "unmodeled modifier Ward"),
                      (mod("Damage", kind="FLAG"), "unsupported type")):
        with pytest.raises(ValueError, match=text):
            pob_gear_mod_row(bad, FLAGS)


def test_snapshot_roundtrip():
    plain = project_item_mods(_tables())
    snap = {"schema": SCHEMA2, "sources": {}, "mods": [plain[m] for m in sorted(plain)],
            "stat_text": stat_text({s for m in plain.values() for s, _ in m["stats"]})}
    assert load(snap, content_hash(snap))["Str1"] == plain["Str1"]
    assert load(snap, content_hash(snap)).derived["additional_strength"]["templates"]
    with pytest.raises(ValueError, match="invalid or stale"):
        load(snap, "0" * 64)
    with pytest.raises(ValueError, match="invalid or stale"):
        load(dict(snap, schema="x"), content_hash(dict(snap, schema="x")))
    old = {**snap, "schema": RETIRED}
    with pytest.raises(ValueError, match="retired"):
        load(old, content_hash(old))


EXCERPT = Path(r"C:\Users\Elias\PycharmProjects\pob2-tools\runs\gear-excerpt")
FLAGS_FILE = Path(r"C:\Users\Elias\PycharmProjects\pob2-tools\runs\passive-excerpt\pob_flags.json")


def test_excerpt_parity_with_pob():
    if not (EXCERPT / "mods.json").is_file() or not FLAGS_FILE.is_file():
        pytest.skip("gear excerpt not present")
    stats = EXCERPT.parent / "lexicon-excerpt" / "client_stats_snapshot.json"
    if not stats.is_file():
        pytest.skip("client stats snapshot not present")
    index = check_gear.excerpt_index(EXCERPT / "mods.json", stats)
    pob = json.loads((EXCERPT / "pob_item_mods.json").read_text(encoding="utf-8"))
    out, problems, _, extras = check_gear.compare(index, pob, json.loads(FLAGS_FILE.read_text(encoding="utf-8")))
    # The lexicon reads more item stats than the hand table did (and PoB's item list parses fewer of them): the
    # comparison covers the stats of the hand table and the local stats, as before, and every other stat is a drift.
    hand = set(pob_stat_table.all_templates()) | set(gear_catalog._LOCAL) | set(gear_catalog._LOCAL_ARMOUR)
    assert not [p for p in problems if p[3] in hand]
    assert not [e for e in extras if not e[4] and all(s in hand for s, _ in index[e[0]]["stats"])]
    assert out["comparable rolls"] > 0 and out["compared local entries"] > 0
