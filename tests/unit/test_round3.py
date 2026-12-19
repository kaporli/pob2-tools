"""Coverage round 3 (opt-in): gain-as, skill level, attribute choice, maximum resistance override, armour on elemental."""
from functools import partial

import pytest

from client_constants_fixture import RULES
from pob2opt.catalog import client_stats
from pob2opt.combat import incoming, round3

taken = partial(incoming.taken_per_hit, rules=RULES)


def row(name, kind, value, source="item:Body Armour:m", **extra):
    return {"source": source, "stat": "s", "name": name, "kind": kind, "value": value, "damage_types": None,
            "tags_required": (), "keywords_required": (), "requires": (), "unapplied": f"no consumer for {name}", **extra}


def test_gain_as_applies_to_attacks_only():
    gain = row("DamageGainAsLightning", "EXTRA", 10, keywords_required=("Attack",))
    hit = round3.take([gain], {"Hit", "Attack", "Melee"}, True)
    assert hit.gain == [("DamageGainAsLightning", 10)] and hit.rest == [] and len(hit.applied) == 1
    spell = round3.take([gain], {"Hit", "Spell"}, False)
    assert spell.gain == [] and spell.unapplied[0][4] == "scope: needs Attack"


def test_gain_as_condition_and_other_rows_pass_through():
    cond = row("DamageGainAsFire", "EXTRA", 5, requires=("while moving",))
    other = row("Life", "BASE", 3)
    got = round3.take([cond, other], {"Hit", "Attack"}, True)
    assert got.rest == [other] and got.unapplied[0][4].startswith("requires")
    assert round3.take([cond], {"Hit", "Attack"}, True, frozenset({"while moving"})).gain == [("DamageGainAsFire", 5)]


def test_skill_level_needs_the_tag():
    lvl = row("SkillLevel", "BASE", 2, tags_required=("Melee",))
    assert round3.take([lvl], {"Hit", "Attack", "Melee"}, True).level == 2
    miss = round3.take([lvl], {"Hit", "Spell"}, False)
    assert miss.level == 0 and miss.unapplied


def test_attribute_choice():
    node = row("AnyAttribute", "BASE", 5, source="passive:12")
    out = round3.take([node], {"Hit"}, True, choices=((12, "Dex"),))
    assert out.rest[0]["name"] == "Dex" and "unapplied" not in out.rest[0]
    none = round3.take([node], {"Hit"}, True)
    assert none.rest == [] and none.unapplied[0][4] == round3.NEEDS_CHOICE
    with pytest.raises(ValueError):
        round3.take([node], {"Hit"}, True, choices=((12, "Luck"),))
    with pytest.raises(ValueError):
        round3.choices_dict(((1, "Str"), (1, "Dex")))


def test_max_resistance_override_and_armour_rows():
    rows = [row("FireResistMax", "OVERRIDE", 80), row("ArmourAppliesToElemental", "PERCENT", 20),
            row("ArmourAppliesToElemental", "PERCENT", 30), row("Life", "BASE", 1)]
    got = round3.defence_rows(rows)
    assert got.max_resist == {"FireResistMax": 80} and got.armour_elemental == 50 and len(got.rest) == 1
    with pytest.raises(ValueError):
        round3.defence_rows([row("FireResistMax", "OVERRIDE", 80), row("FireResistMax", "OVERRIDE", 75)])
    held = round3.defence_rows([row("FireResistMax", "OVERRIDE", 80, requires=("while moving",))])
    assert held.max_resist == {} and held.ignored


def test_armour_on_elemental_damage():
    hit = incoming.Hit((("fire", 1000.0), ("physical", 0.0)), 1000)
    plain = taken(incoming.Defences(1000, armour=2000), hit).taken["fire"]
    armoured = taken(incoming.Defences(1000, armour=2000, armour_elemental=50), hit).taken["fire"]
    assert plain == 1000 and armoured < plain
    assert armoured == pytest.approx(1000 * (1 - incoming.armour_reduction(1000, 1000) / 100))
    chaos = incoming.Hit((("chaos", 1000.0),), 1000)
    assert taken(incoming.Defences(1000, armour=2000, armour_elemental=100), chaos).taken["chaos"] == 1000
    with pytest.raises(ValueError):
        incoming.Defences(1, armour_elemental=101)
    with pytest.raises(ValueError):
        incoming.max_hit(incoming.Defences(1000, armour=2000, armour_elemental=50), "fire", rules=RULES)


def test_lexicon_v2_is_opt_in():
    v1, v2 = client_stats.lexicon(1), client_stats.lexicon(2)
    assert "melee attack speed" not in v1["subjects"] and "melee attack speed" in v2["subjects"]
    assert "stat_rows" not in v1 and client_stats.lexicon(1) is v1
    entry = {"stats": ["override_maximum_damage_resistance_%"],
             "variants": [{"text": "Your Maximum Resistances are {0}%", "conds": [(None, None, None)], "modes": [], "handlers": []}]}
    row_ = {"IsLocal": False, "IsWeaponLocal": False, "Semantic": 1}
    assert client_stats.derive(entry["stats"][0], row_, entry)["templates"] is None
    got = client_stats.derive(entry["stats"][0], row_, entry, v2)
    assert [t["name"] for t in got["templates"]] == ["FireResistMax", "ColdResistMax", "LightningResistMax", "ChaosResistMax"]
    entry["variants"][0]["text"] = "Your Maximum Resistances are changed {0}%"
    assert client_stats.derive(entry["stats"][0], row_, entry, v2)["templates"] is None
    with pytest.raises(ValueError):
        client_stats.lexicon(3)
