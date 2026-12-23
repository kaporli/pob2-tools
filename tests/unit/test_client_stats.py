"""Templates from client data only (#246, #261): synthetic stat rows and description text."""
import json
import sys
from pathlib import Path

import pytest

from pob2opt.catalog import client_stats as C
import pob_stat_table
from pob2opt.catalog import stat_text as T

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import check_client_stats  # noqa: E402

BODY = '''description
\t1 {stat}
\t1
\t\t# "{text}"{handlers}
'''
STATS = {
    "damage_+%": "{0}% increased Damage",
    "fire_attack_damage_+%_while_low_life": "{0}% increased [Fire] [Attack] Damage while on [LowLife|Low Life]",
    "axe_damage_+%": "{0}% increased Damage with [Axe|Axes]",
    "base_maximum_life": "{0:+d} to maximum Life",
    "base_all_attributes": "{0:+d} to all [Attributes]",
    "spell_damage_more_final": "{0}% more [Spell] Damage",
    "spell_skill_area": "[Spell] Skills have {0}% increased Area of Effect",
    "hits_damage": "{0}% increased Damage with [Hit|Hits] against Frozen Enemies",
    "duration_ms": "{0}% increased Duration of Zorp",
    "odd_stat": "When you gain Combo, gain an additional Combo",
    "weird_subject_stat": "{0}% increased Zorp",
    "life_regen": "Regenerate {0}% of maximum Life per second",
    "gain_extra": "Gain {0}% of Physical Damage as Extra Fire Damage",
    "chance_stat": "{0}% chance to Intimidate on Hit",
    "cannot_crit_global": "Cannot deal Critical Hits",
}
TEXT = "\n".join(BODY.format(stat=k, text=v, handlers=" per_minute_to_per_second 1" if k == "life_regen" else "")
                 for k, v in STATS.items())
TEXT += '''
description
\t1 signed_stat
\t2
\t\t1|# "{0}% increased Cast Speed"
\t\t#|-1 "{0}% reduced Cast Speed" negate 1

description
\t1 unsigned_stat
\t2
\t\t1|# "{0}% increased Cast Speed"
\t\t#|-1 "{0}% reduced Cast Speed"

description
\t1 handler_stat
\t1
\t\t# "{0}% increased Damage" mystery_handler 1

description
\t2 pair_a pair_b
\t1
\t\t# # "{0}% to {1}% thing"

description
	1 reduced_cost
	2
		1|# "{0}% reduced Mana Cost of Skills"
		#|-1 "{0}% increased Mana Cost of Skills" negate 1

description
	1 reduced_cost_plain
	1
		1|# "{0}% less Damage"

description
	1 negate_on_positive
	1
		1|# "{0}% increased Damage" negate 1

description
	1 table_stat
	2
		1|# table_only "{0}% increased Table Thing"
		1|# "{0}% increased Damage"

description
	1 scale_stat
	2
		1|# "{0}% increased Duration" milliseconds_to_seconds 1
		#|-1 "{0}% reduced Duration" negate 1

description
	1 flag_during
	1
		# "Cannot be Stunned during Effect"

description
	1 flag_against
	1
		# "Immune to Ignite against Burning Enemies"

description
	1 flag_per
	1
		# "Gain Onslaught per Frenzy Charge"

no_description level
'''


def row(stat, semantic=1, local=False):
    return {"Id": stat, "IsLocal": local, "IsWeaponLocal": False, "Semantic": semantic}


ENTRIES = T.parse_csd(TEXT)


def derive(stat, semantic=1, local=False):
    return C.derive(stat, row(stat, semantic, local), ENTRIES.get(stat))


def names(result):
    return sorted(t["name"] for t in result["templates"])


def test_plain_kinds_and_names():
    r = derive("damage_+%")
    assert r["templates"] == [{"name": "Damage", "kind": "INC", "tags": [], "keywords": [], "weapons": [],
                               "open": False}] and r["reason"] == "" and r["requires"] == ()
    assert derive("base_maximum_life", 3)["templates"][0]["kind"] == "BASE"
    assert derive("spell_damage_more_final")["templates"][0]["kind"] == "MORE"
    assert names(derive("base_all_attributes", 3)) == ["Dex", "Int", "Str"]


def test_weapon_class_keyword_tag_and_condition_in_the_games_words():
    assert derive("axe_damage_+%")["templates"][0]["weapons"] == ["Axe"]
    r = derive("fire_attack_damage_+%_while_low_life")
    assert (r["templates"][0]["name"], r["templates"][0]["tags"], r["requires"]) == (
        "FireDamage", ["Attack"], ("while on Low Life",))
    r = derive("hits_damage")
    assert r["templates"][0]["keywords"] == ["Hit"] and r["requires"] == ("against Frozen Enemies",)
    r = derive("spell_skill_area")
    assert (r["templates"][0]["name"], r["templates"][0]["keywords"]) == ("AreaOfEffect", ["Spell"])


def test_unknown_subject_gives_an_open_name_and_no_consumer():
    r = derive("weird_subject_stat")
    assert r["templates"][0]["open"] and r["templates"][0]["name"] == "text:zorp"
    [row_] = C.rows("weird_subject_stat", 5, "passive:1", r)
    assert row_["unapplied"] == "open subject"
    r = derive("duration_ms")  # "Duration of Zorp" is not the vocabulary's "duration"
    assert r["templates"][0]["name"] == "text:duration_of_zorp"


def test_other_shapes_are_open_rows():
    r = derive("gain_extra")
    assert r["templates"][0]["name"] == "PhysicalDamageGainAsFire" and r["templates"][0]["kind"] == "EXTRA"
    assert derive("chance_stat")["templates"][0]["kind"] == "CHANCE"
    r = derive("life_regen")
    assert r["templates"][0]["kind"] == "RECOVER" and r["scale"] == "1/60"
    assert C.rows("life_regen", 60, "p", r)[0]["scale"] == "1/60"


def test_flag_stats_are_boolean_rows():
    r = derive("cannot_crit_global", 4)
    assert r["templates"] == [{"name": "cannot_crit_global", "kind": "FLAG", "tags": [], "keywords": [], "weapons": [],
                               "open": True}]
    assert C.rows("cannot_crit_global", 1, "p", r)[0]["unapplied"] == "open subject"
    # A flag the vocabulary names and the engine consumes is applied.
    r = C.derive("global_cannot_crit", row("global_cannot_crit", 4), None)
    assert r["templates"][0]["name"] == "NeverCrit" and "unapplied" not in C.rows("global_cannot_crit", 1, "p", r)[0]


def test_signs_come_from_the_games_variants():
    assert derive("signed_stat")["signed"] is True
    assert derive("unsigned_stat")["reason"] == C.NO_NEGATE
    assert derive("damage_+%")["signed"] is True or derive("damage_+%")["signed"] is False


@pytest.mark.parametrize("stat,semantic,local,reason", [
    ("level", 3, False, C.NO_TEXT), ("damage_+%", 1, True, C.LOCAL), ("handler_stat", 1, False, C.HANDLER),
    ("odd_stat", 1, False, C.SHAPE), ("pair_a", 1, False, C.MULTI), ("nonexistent", 1, False, C.NO_TEXT)])
def test_refusals_name_their_reason(stat, semantic, local, reason):
    r = derive(stat, semantic, local)
    assert r["templates"] is None and r["reason"].startswith(reason)


def test_unknown_stat_row_is_refused():
    assert C.derive("x", None, None)["reason"] == C.NOT_STAT


def test_several_descriptions_with_different_wording_are_refused():
    twice = TEXT + BODY.format(stat="damage_+%", text="{0}% increased Melee Damage", handlers="")
    e = T.parse_csd(twice)["damage_+%"]
    assert C.derive("damage_+%", row("damage_+%"), e)["reason"] == C.SEVERAL


def test_rows_have_the_hand_table_shape_plus_requires():
    r = derive("fire_attack_damage_+%_while_low_life")
    [out] = C.rows("s", 5, "passive:1", r)
    assert out["requires"] == ("while on Low Life",) and out["damage_types"] == ("fire",)
    assert "unapplied" not in out
    assert C.rows("s", 5, "p", derive("axe_damage_+%"))[0]["weapon_class"] == ("Axe",)


def test_lexicon_is_one_data_file():
    lex = C.lexicon()
    assert lex["subjects"]["fire attack damage"] == [("FireDamage", ("Attack",))]
    assert lex["subjects"]["global physical damage"] == [("PhysicalDamage", ())]
    assert json.loads(C.LEXICON_PATH.read_text(encoding="utf-8"))["consumers"] == ["NeverCrit"]


def test_load_checks_the_snapshot():
    snap = {"schema": "catalog.client_stats/1", "stats": [row("damage_+%")],
            "descriptions": {n: TEXT if n == "stat_descriptions" else "" for n in C.FILES}}
    assert "damage_+%" in C.load(snap)["text"]
    with pytest.raises(ValueError):
        C.load({"schema": "x"})


def test_coverage_reproduction_and_explanations():
    results = {s: derive(s, 3 if s == "base_maximum_life" else 1) for s in
               ("damage_+%", "axe_damage_+%", "base_maximum_life", "weird_subject_stat", "odd_stat")}
    cov = check_client_stats.coverage(results)
    assert (cov["stats"], cov["accepted"], cov["named"], cov["open subject"]) == (5, 4, 3, 1)
    assert cov["refused"] == {"text is not a sentence shape the grammar reads": 1}
    rep = check_client_stats.reproduction(results)
    assert rep["same"] == ["base_maximum_life", "damage_+%"] and [d[0] for d in rep["differs"]] == ["axe_damage_+%"]
    k = check_client_stats.key
    a = lambda **f: k({"name": "Damage", "kind": "INC", "value": 1, "damage_types": None, "tags_required": (),  # noqa: E731
                       "keywords_required": (), **f})
    assert check_client_stats.explain([a(weapon_class=("Axe",))], [a(weapon_class=("Axe",), tags_required=("Hit",))]) \
        == "PoB adds the Hit tag to hit-scoped rows"
    assert check_client_stats.explain([a()], [a(), k({"name": "All", "kind": "INC", "value": 1, "damage_types": None,
                                                      "tags_required": (), "keywords_required": ()})]) \
        == "PoB alias mods (All, StrDex, WarcrySpeed, ...)"
    assert check_client_stats.short("subject not in the lexicon: Zorp") == "subject not in the lexicon"
    assert pob_stat_table.all_templates()


def test_positive_variant_wording_gives_the_sign():
    r = derive("reduced_cost_plain")
    assert r["sign"] == -1 and r["templates"][0]["kind"] == "MORE"
    assert C.rows("reduced_cost_plain", 5, "p", r)[0]["value"] == -5
    assert derive("damage_+%")["sign"] == 1 and C.rows("damage_+%", 5, "p", derive("damage_+%"))[0]["value"] == 5
    # "reduced" on the positive variant with an "increased ... negate" negative variant: both agree, row is negative.
    r = derive("reduced_cost")
    assert r["reason"] == "" and r["sign"] == -1 and r["signed"] is True
    assert derive("negate_on_positive")["reason"] == C.AMBIGUOUS


def test_table_only_variants_are_not_displayed():
    r = derive("table_stat")
    assert r["templates"][0]["name"] == "Damage"  # not the table wording "Table Thing"


def test_variants_with_different_scales_are_refused():
    assert derive("scale_stat")["reason"] == C.SCALES


def test_flag_conditions_use_the_condition_markers():
    for stat, need in (("flag_during", "during Effect"), ("flag_against", "against Burning Enemies"),
                       ("flag_per", "per Frenzy Charge")):
        assert derive(stat, 4)["requires"] == (need,), stat


NEW = '''
description
\t2 attack_minimum_added_lightning_damage attack_maximum_added_lightning_damage
\t1
\t\t# # "Adds {0} to {1} Lightning damage to Attacks"

description
\t2 value_stat value_stat_cap
\t1
\t\t# # "{0}% increased Area of Effect per Enemy killed Recently, up to a maximum of {1}%"

description
\t1 pen_stat
\t1
\t\t# "Damage Penetrates {0}% Lightning Resistance"

description
\t1 charm_stat
\t1
\t\t# "Charms applied to you have {0}% increased Effect"

description
\t1 attrs_stat
\t1
\t\t# "{0}% increased Attributes"

description
\t1 extra_stat
\t1
\t\t# "Gain {0}% of Damage as Extra Fire Damage"
'''
NEW_ENTRIES = T.parse_csd(NEW)


def derive_new(stat):
    return C.derive(stat, row(stat), NEW_ENTRIES.get(stat))


def test_added_damage_range_gives_min_and_max_rows():
    lo, hi = derive_new("attack_minimum_added_lightning_damage"), derive_new("attack_maximum_added_lightning_damage")
    assert [(t["name"], t["kind"], t["tags"]) for t in lo["templates"]] == [("LightningMin", "BASE", ["Attack"])]
    assert hi["templates"][0]["name"] == "LightningMax"
    assert C.rows("attack_minimum_added_lightning_damage", 3, "p", lo)[0]["unapplied"] == "no consumer for LightningMin"


def test_value_with_cap_gives_the_row_and_its_cap():
    value, cap = derive_new("value_stat"), derive_new("value_stat_cap")
    assert value["templates"][0]["name"] == "AreaOfEffect" and value["requires"] == ("per Enemy killed Recently",)
    assert (cap["templates"][0]["name"], cap["templates"][0]["kind"]) == ("AreaOfEffectCap", "CAP")


def test_other_shapes_have_named_rows():
    assert derive_new("pen_stat")["templates"][0]["name"] == "LightningPenetration"
    assert derive_new("extra_stat")["templates"][0] == {"name": "DamageGainAsFire", "kind": "EXTRA", "tags": [],
                                                        "keywords": [], "weapons": [], "open": False}


def test_scope_prefix_names_the_subject_and_attributes_are_all_three():
    r = derive_new("charm_stat")
    assert r["templates"][0]["name"] == "CharmEffect" and r["requires"] == ()
    assert sorted(t["name"] for t in derive_new("attrs_stat")["templates"]) == ["Dex", "Int", "Str"]


@pytest.mark.parametrize("stat,text,names", [
    ("fire_and_lightning_damage_resistance_%", "{0:+d}% to [Resistances|Fire and Lightning Resistances]", ["FireResist", "LightningResist"]),
    ("cold_and_lightning_damage_resistance_%", "{0:+d}% to [Resistances|Cold and Lightning Resistances]", ["ColdResist", "LightningResist"])])
def test_the_round_3_lexicon_reads_the_lightning_resistance_pairs(stat, text, names):
    entry = T.parse_csd(BODY.format(stat=stat, text=text, handlers=""))[stat]
    got = C.derive(stat, row(stat), entry, C.lexicon(2))
    assert [(t["name"], t["kind"], t["open"]) for t in got["templates"]] == [(n, "BASE", False) for n in names]
    assert C.derive(stat, row(stat), entry)["templates"][0]["open"]  # the pinned default lexicon is unchanged
