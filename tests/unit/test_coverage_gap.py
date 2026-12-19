"""The coverage gap classifier (scripts/coverage_gap.py): a unit's verdict follows from the client evidence."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import coverage_gap as cg  # noqa: E402


def ev(stat, text="", category=None, files=(), local=False, reason=""):
    row = {"IsLocal": local, "IsWeaponLocal": False, "Semantic": 1}
    return {"stat": stat, "text": text, "row": row, "name": "", "reason": reason, "category": category,
            "files": set(files)}


def test_a_stat_described_only_in_a_content_file_is_outside():
    got = cg.rule(ev("map_pack_size_+%", files=["atlas_stat_descriptions.csd", "map_stat_descriptions.csd"]))
    assert got[0] == "outside" and "content file" in got[1]


def test_a_stat_a_character_file_describes_is_not_content():
    got = cg.rule(ev("attack_damage_+%", "increased Attack Damage",
                     files=["stat_descriptions.csd", "atlas_stat_descriptions.csd"]))
    assert got is None


def test_dummy_and_art_stats_with_no_description_are_outside():
    assert cg.rule(ev("dummy_stat_display_nothing"))[0] == "outside"
    assert cg.rule(ev("werewolf_art_variation_from_unique"))[0] == "outside"


def test_item_quality_is_outside_by_islocal_but_a_local_stat_without_the_words_is_not():
    assert cg.rule(ev("local_quality_does_not_increase_damage", local=True))[0] == "outside"
    assert cg.rule(ev("local_unknown_thing", local=True)) is None


def test_ailments_follow_the_stats_category():
    got = cg.rule(ev("some_stat", category="Ailments"))
    assert got[0] == "outside" and got[1].startswith("ailments, status and debuffs")


def test_penetration_and_gain_as_extra_are_inside_the_model_and_open():
    got = cg.rule(ev("base_reduce_enemy_fire_resistance_%", "Damage Penetrates {0}% Fire Resistance"))
    assert got[0] == "inside-open"
    assert cg.rule(ev("non_skill_base_all_damage_%_to_gain_as_lightning_with_attacks",
                      "Attacks Gain {0}% of Damage as Extra Lightning Damage"))[0] == "inside-open"


def test_the_model_decides_scope_and_conditions_are_an_input():
    never = lambda *a: pytest.fail("no client evidence needed")  # noqa: E731
    plain = lambda s, n, w: ev("attack_damage_+%_while_moving", "{0}% increased Attack Damage while moving")  # noqa: E731
    assert cg.classify("unapplied", "x", "Damage", "scope: needs Projectile", never)[0] == "judged"
    assert cg.classify("unapplied", "x", "Damage", "weapon class: needs Bow", never)[0] == "judged"
    assert cg.classify("unapplied", "x", "Damage", "requires while moving", plain)[0] == "condition"
    minions = lambda s, n, w: ev("minion_damage_+%", "Minions deal {0}% increased Damage")  # noqa: E731
    assert cg.classify("unapplied", "x", "Damage", "requires for Minions", minions)[0] == "outside"
    # a `for ...` scope no rule explains is a gap of the scope vocabulary, not a condition
    assert cg.classify("unapplied", "x", "Damage", "requires for Fancy Skills", plain)[0] == "inside-open"
    assert cg.classify("applied", "", "Life", "", never)[0] == "applied"


def test_a_local_armour_stat_the_defences_applied_is_not_a_gap():
    stat = "local_base_physical_damage_reduction_rating"
    assert cg.classify("unread", stat, "", "item-local stat", None)[0] == "applied-elsewhere"
    got = cg.classify("unread", "jewellery_speed_quality", "", "item-local stat",
                      lambda s, n, w: ev(s, local=True))
    assert got[0] == "outside"


def test_a_stat_no_rule_matches_is_unclassified_not_hidden():
    assert cg.classify("unread", "zzz_unknown", "", "no description text", lambda s, n, w: ev(s)) == (
        "unclassified", "no rule")


def test_units_join_rows_and_unread_stats_once():
    score = {"applied": [["item:A:m", "Life", "BASE", 5]],
             "unapplied": [["passive:1", "Damage", "INC", 3, "scope: needs Spell"]],
             "refused": [["item:A:m", "some_stat", "no description text"]],
             "partial": [["item:A:m", ["some_stat", "other_stat"]]]}
    units = cg.units_of(score, lambda src, name: "damage_+%")
    assert units == [("applied", "item:A:m", "", "Life", ""),
                     ("unapplied", "passive:1", "damage_+%", "Damage", "scope: needs Spell"),
                     ("unread", "item:A:m", "some_stat", "", "no description text"),
                     ("unread", "item:A:m", "other_stat", "", "partly read")]
