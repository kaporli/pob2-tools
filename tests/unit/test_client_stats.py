"""Templates from client data only (#246): synthetic stat rows and description text."""
import json
import sys
from pathlib import Path

import pytest

from pob2opt.catalog import client_stats as C
from pob2opt.catalog import passives

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_client_stats  # noqa: E402
import pob_oracle  # noqa: E402

TEXT = '''include "Data/StatDescriptions/stat_descriptions.csd"

no_description level

description
\t1 damage_+%
\t2
\t\t1|# "{0}% increased Damage"
\t\t#|-1 "{0}% reduced Damage" negate 1

description
\t1 fire_attack_damage_+%_while_low_life
\t1
\t\t# "{0}% increased [Fire] [Attack] Damage while on [LowLife|Low Life]"

description
\t1 axe_damage_+%
\t1
\t\t1|# "{0}% increased Damage with [Axe|Axes]"

description
\t1 base_maximum_life
\t1
\t\t# "{0:+d} to maximum Life"

description
\t1 base_all_attributes
\t1
\t\t# "{0:+d} to all [Attributes]"

description
\t1 spell_damage_more_final
\t1
\t\t1|# "{0}% more [Spell] Damage"

description
\t1 duration_ms
\t1
\t\t# "{0}% increased Duration" milliseconds_to_seconds 1

description
\t1 two_stats
\t2
\t\t# "{0}% to {1}% thing"

description
\t1 odd_stat
\t1
\t\t# "Skills have {0}% increased Mood"

description
\t1 weird_subject_stat
\t1
\t\t# "{0}% increased Zorp"

description
\t1 weird_tail_stat
\t1
\t\t# "{0}% increased Damage on a full moon"
'''


def row(stat, semantic=1, local=False):
    return {"Id": stat, "IsLocal": local, "IsWeaponLocal": False, "Semantic": semantic}


def derive(stat, semantic=1, local=False):
    entries = C.parse_descriptions(TEXT)
    return C.derive(stat, row(stat, semantic, local), entries.get(stat))


def test_parse_descriptions():
    e = C.parse_descriptions(TEXT)
    assert e["level"] is None
    assert e["damage_+%"]["lines"][0] == ("1|#", "{0}% increased Damage", [])
    assert e["damage_+%"]["lines"][1][2] == ["negate", "1"]
    assert e["two_stats"]["stats"] == ["two_stats"] and len(e) == 12


def test_a_stat_described_twice_with_different_text_is_refused():
    twice = TEXT + """
description
	1 damage_+%
	1
		1|# "{0}% increased Melee Damage"
"""
    entries = C.parse_descriptions(twice)
    assert C.derive("damage_+%", row("damage_+%"), entries["damage_+%"])[2] == C.SEVERAL
    same = C.parse_descriptions(TEXT + TEXT)
    assert C.derive("damage_+%", row("damage_+%"), same["damage_+%"])[2] == ""


def test_clean_markup():
    assert C.clean("{0}% increased [Fire] [Attack|Attacks] [LowLife|Low Life]") == "{0}% increased Fire Attacks Low Life"


def test_plain_kinds():
    t, needs, why = derive("damage_+%")
    assert (t, needs, why) == ([{"name": "Damage", "kind": "INC", "tags": [], "keywords": [], "weapons": []}], (), "")
    assert derive("base_maximum_life", 3)[0][0]["kind"] == "BASE"
    assert derive("spell_damage_more_final")[0][0] == {"name": "Damage", "kind": "MORE", "tags": ["Spell"],
                                                       "keywords": [], "weapons": []}
    assert [x["name"] for x in derive("base_all_attributes", 3)[0]] == ["Dex", "Int", "Str"] or \
        sorted(x["name"] for x in derive("base_all_attributes", 3)[0]) == ["Dex", "Int", "Str"]


def test_weapon_class_and_condition_in_the_games_words():
    t, needs, _ = derive("axe_damage_+%")
    assert t[0]["weapons"] == ["Axe"] and needs == ()
    t, needs, _ = derive("fire_attack_damage_+%_while_low_life")
    assert (t[0]["name"], t[0]["tags"], needs) == ("FireDamage", ["Attack"], ("while on Low Life",))


@pytest.mark.parametrize("stat,semantic,local,reason", [
    ("level", 3, False, C.NO_TEXT), ("damage_+%", 4, False, C.SEMANTIC), ("damage_+%", 2, False, C.SEMANTIC),
    ("damage_+%", 1, True, C.LOCAL), ("duration_ms", 1, False, C.SCALED), ("two_stats", 1, False, C.SHAPE),
    ("odd_stat", 1, False, C.SHAPE), ("weird_subject_stat", 1, False, C.SUBJECT),
    ("weird_tail_stat", 1, False, C.TAIL)])
def test_refusals_name_their_reason(stat, semantic, local, reason):
    t, _, why = derive(stat, semantic, local)
    assert t is None and why.startswith(reason)


def test_unknown_stat_row_is_refused():
    assert C.derive("x", None, None) == (None, (), C.NOT_STAT)


def test_rows_have_the_hand_table_shape_plus_requires():
    t, needs, _ = derive("fire_attack_damage_+%_while_low_life")
    [r] = C.rows("s", 5, "passive:1", t, needs)
    assert r["requires"] == ("while on Low Life",) and r["damage_types"] == ("fire",)
    t, needs, _ = derive("axe_damage_+%")
    assert C.rows("s", 5, "p", t, needs)[0]["weapon_class"] == ("Axe",)


def test_load_checks_the_snapshot():
    snap = {"schema": "catalog.client_stats/1", "stats": [row("damage_+%")],
            "descriptions": {n: TEXT if n == "stat_descriptions" else "" for n in C.FILES}}
    assert "damage_+%" in C.load(snap)["text"]
    with pytest.raises(ValueError):
        C.load({"schema": "x"})


def test_reproduction_and_oracle_checks():
    # damage_+% matches the hand table; axe_damage_+% differs only by PoB's Hit tag; PoB agrees on the first.
    entries = C.parse_descriptions(TEXT)
    derived = {s: C.derive(s, row(s, 3 if s == "base_maximum_life" else 1), entries[s])
               for s in ("damage_+%", "axe_damage_+%", "base_maximum_life")}
    rep = check_client_stats.reproduction(derived)
    assert rep["same"] == ["base_maximum_life", "damage_+%"] and [d[0] for d in rep["differs"]] == ["axe_damage_+%"]
    cov = check_client_stats.coverage(derived)
    assert (cov["accepted"], cov["unconditional"], cov["with requires"]) == (3, 3, 0)
    bits = {"ModFlag": {"Hit": 4}, "KeywordFlag": {}}
    mod = {"name": "Damage", "type": "INC", "value": 5, "flags": 0, "keywordFlags": 0, "tags": []}
    ids = sorted(derived)
    tables = {"Stats": [{"Id": s} for s in ids], "PassiveSkills": [
        {"Id": "n", "Name": "N", "PassiveSkillGraphId": 1, "Stats": [ids.index("damage_+%")], "Stat1Value": 5}]}
    index = passives.project_passives(tables)
    pob = {"nodes": [{"id": 1, "name": "N", "kind": "small", "lines": [{"sd": "x", "mods": [mod]}]}]}
    res = check_client_stats.oracle(derived, index, pob, bits)
    assert res["agree"] == ["damage_+%"] and res["no pob template"] == ["axe_damage_+%", "base_maximum_life"]
    assert check_client_stats.short("subject not in the lexicon: Zorp") == "subject not in the lexicon"
    assert json.loads(json.dumps(pob_oracle.TYPES))
