"""The .csd parser and sentence grammar (#261)."""
from fractions import Fraction

import pytest

from pob2opt.catalog import stat_text as T

MARKERS = ["while", "if", "when", "per", "against", "with", "for", "on"]
TEXT = '''include "Data/StatDescriptions/stat_descriptions.csd"

no_description level other

description
\t1 damage_+%
\t2
\t\t1|# "{0}% increased Damage"
\t\t#|-1 "{0}% reduced Damage" negate 1

description
\t1 life_regeneration_rate_per_minute_%
\t1
\t\t# "Regenerate {0}% of Life per second" per_minute_to_per_second_2dp_if_required 1 reminderstring X

description
\t2 local_minimum local_maximum
\t1
\t\t# # "Adds {0} to {1} Damage"

description
\t1 exact_stat
\t3
\t\t0 "none"
		!0 table_only "some"
\t\t5|10 "range"
'''


def test_parse_variants_conditions_and_handlers():
    e = T.parse_csd(TEXT)
    assert e["level"] is None and e["other"] is None
    v = e["damage_+%"]["variants"]
    assert v[0]["conds"] == [(1, None, None)] and v[1]["conds"] == [(None, -1, None)]
    assert v[1]["handlers"] == {"negate": [1]}
    regen = e["life_regeneration_rate_per_minute_%"]["variants"][0]
    assert regen["handlers"] == {"per_minute_to_per_second_2dp_if_required": [1], "reminderstring": []} or \
        regen["handlers"]["per_minute_to_per_second_2dp_if_required"] == [1]
    assert e["local_minimum"]["stats"] == ["local_minimum", "local_maximum"]
    assert e["local_minimum"]["variants"][0]["conds"] == [(None, None, None)] * 2
    ex = e["exact_stat"]["variants"]
    assert [v["conds"][0] for v in ex] == [(0, 0, None), (None, None, 0), (5, 10, None)]
    assert ex[1]["modes"] == ["table_only"]


def test_admits():
    assert T.admits((1, None, None), 5) and not T.admits((1, None, None), 0)
    assert T.admits((None, -1, None), -3) and not T.admits((None, -1, None), 1)
    assert T.admits((None, None, 0), 1) and not T.admits((None, None, 0), 0)


def test_unknown_condition_is_an_error():
    with pytest.raises(ValueError):
        T._condition("~~")


def test_scale_handlers():
    assert T.scale({"per_minute_to_per_second_2dp_if_required": [1]}) == (Fraction(1, 60), 1, [])
    assert T.scale({"milliseconds_to_seconds": [1]})[0] == Fraction(1, 1000)
    assert T.scale({"negate": [1]}) == (Fraction(1), -1, [])
    assert T.scale({"negate_and_double": [1]}) == (Fraction(2), -1, [])
    assert T.scale({"divide_by_one_hundred_2dp_if_required": [1]})[0] == Fraction(1, 100)
    assert T.scale({"mystery": [1]})[2] == ["mystery"]


def test_clean_markup():
    assert T.clean("{0}% increased [Fire] [Attack|Attacks] [LowLife|Low Life]") == "{0}% increased Fire Attacks Low Life"


@pytest.mark.parametrize("text,kind,scope,verb", [
    ("{0}% increased [Attack] Damage with Bows", "INC", "", "increased"),
    ("{0}% reduced Damage", "INC", "", "reduced"),
    ("{0}% more Damage", "MORE", "", "more"),
    ("{0}% less Damage", "MORE", "", "less"),
    ("{0:+d} to maximum Life", "BASE", "", ""),
    ("{0:+d}% to [Resistances|Fire Resistance]", "BASE", "", ""),
    ("Herald Skills have {0}% increased Area of Effect", "INC", "Herald Skills", "increased"),
    ("Skills deal {0}% increased Damage", "INC", "Skills", "increased"),
    ("{0}% chance to Intimidate on hit", "CHANCE", "", ""),
    ("Recover {0}% of maximum Mana on Kill", "RECOVER", "", "recover"),
    ("{0}% of Damage taken bypasses Energy Shield", "PERCENT", "", ""),
])
def test_phrase_shapes(text, kind, scope, verb):
    p = T.phrase(text, MARKERS)
    assert (p["kind"], p["scope"], p["verb"]) == (kind, scope, verb)


def test_gain_as_extra_and_no_shape():
    p = T.phrase("Gain {0}% of Physical Damage as Extra Fire Damage", MARKERS)
    assert (p["kind"], p["src"], p["dst"]) == ("EXTRA", "Physical", "Fire")
    assert T.phrase("When you gain Combo, gain an additional Combo", MARKERS) is None


def test_split_tails():
    assert T.split_tails("Damage with Bows while on Low Life", MARKERS) == (
        "Damage", [("with", "Bows"), ("while", "on Low Life")])
    assert T.split_tails("with Bows", MARKERS) == ("", [("with", "Bows")])
    assert T.split_tails("Armour", MARKERS) == ("Armour", [])


def test_second_description_with_other_wording_marks_the_first():
    both = TEXT + '''
description
\t1 damage_+%
\t1
\t\t# "{0}% increased Melee Damage"
'''
    assert T.parse_csd(both)["damage_+%"].get("alt") is True
    assert not T.parse_csd(TEXT + TEXT)["damage_+%"].get("alt")
