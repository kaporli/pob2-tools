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


def test_wording_rules_read_whole_words_only():
    assert cg.rule(ev("average_damage_stat", "{0}% increased Average Damage")) is None  # not `rage`
    assert cg.rule(ev("x", "{0}% increased Arrange of things")) is None  # not `range`
    assert cg.rule(ev("x", "{0}% increased Stackable thing")) is None  # `stacks?` is a whole word
    assert cg.rule(ev("x", "{0}% increased Mana Reservation"))[0] == "outside"
    assert cg.rule(ev("x", "{0}% increased Rage"))[0] == "outside"
    assert cg.rule(ev("freezing_stat", "{0}% to Freezing thing"))[0] == "outside"  # a stem with a suffix


def test_an_id_prefix_matches_the_start_of_an_id_word_run():
    assert cg.rule(ev("brequel_reward_additional_item_chance_%"))[0] == "outside"
    assert cg.rule(ev("unbrequel_x")) is None


def test_enemy_state_wording_is_a_condition_not_an_ailment_mechanic():
    got = cg.rule(ev("frozen_monsters_take_increased_damage", "Enemies Frozen by you take {0}% increased Damage"))
    assert got[0] == "condition"
    assert cg.rule(ev("x", "{0}% increased Damage against Hindered Enemies"))[0] == "condition"
    assert cg.rule(ev("hit_damage_freeze_multiplier_+%", "{0}% increased Freeze Buildup"))[0] == "outside"


def test_every_verdict_has_a_basis():
    verdict, _, basis = cg.rule(ev("dummy_stat_display_nothing"))
    assert basis.startswith("client-field:no-csd-file") and "wording:" in basis
    assert cg.rule(ev("x", category="Ailments"))[2] == "client-field:Stats.Category=Ailments"
    assert cg.rule(ev("x", "Damage Penetrates {0}% Fire Resistance"))[2].startswith("wording:")
    assert cg.classify("unapplied", "x", "Damage", "scope: needs Spell", None)[2] == "engine:scope"
    assert cg.classify("unread", "local_energy_shield", "", "item-local stat", None)[2].startswith("client-field:")


def test_csd_files_are_kinded():
    assert cg.file_kind("stat_descriptions.csd") == "character"
    assert cg.file_kind("atlas_stat_descriptions.csd") == "content"
    assert cg.file_kind("gem_stat_descriptions.csd") == "skill, gem or other"


def test_a_stat_no_rule_matches_is_unclassified_not_hidden():
    assert cg.classify("unread", "zzz_unknown", "", "no description text", lambda s, n, w: ev(s)) == (
        "unclassified", "no rule", "none")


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


def test_ward_and_deflection_are_outside_by_the_survival_spec():
    ward = cg.rule(ev("ward_+_per_maximum_energy_shield_on_body_armour",
                      "to maximum Runic Ward per 5 Energy Shield on Equipped Body Armour"))
    assert ward[0] == "outside" and "engine:survival omits ward" in ward[2]
    deflect = cg.rule(ev("base_deflection_rating_%_of_evasion_rating", "Gain Deflection Rating equal to {0}% of Evasion Rating"))
    assert deflect[0] == "outside" and "engine:survival omits deflect" in deflect[2]


def test_an_attribute_node_without_a_choice_is_an_input_and_without_a_consumer_is_open():
    text = "+5 to any Attribute"
    asked = cg.rule(ev("display_passive_attribute_text", text, reason="attribute choice required"))
    assert asked[0] == "condition" and "engine:attribute choice required" in asked[2]
    assert cg.rule(ev("display_passive_attribute_text", text, reason="no consumer for AnyAttribute"))[0] == "inside-open"


def test_enemy_state_effect_stats_are_inputs_and_inflicting_a_state_is_outside():
    states = (("exposure_effect_+%", "{0}% increased Exposure Effect"), ("base_intimidate_effect_+%", "{0}% increased effect of Intimidate"),
              ("withered_magnitude_+%", "{0}% increased Withered Magnitude"),
              ("broken_armour_and_sundered_armour_debuff_effect_+%", "{0}% increased effect of Fully Broken Armour"))
    for stat, text in states:
        asked = cg.rule(ev(stat, text, reason="enemy state required"))
        assert asked[0] == "condition" and "engine:enemy state required" in asked[2], stat
        assert cg.rule(ev(stat, text, reason="no consumer for X"))[0] == "inside-open", stat
    assert cg.rule(ev("all_exposure_on_hit_magnitude", "Inflict Elemental Exposure on Hit"))[0] == "outside"
    assert cg.rule(ev("base_inflict_fire_exposure_on_hit_%_chance", "{0}% chance to inflict Exposure on Hit"))[0] == "outside"
    assert cg.rule(ev("armour_break_and_sundered_armour_duration_+%", "{0}% increased Armour Break Duration"))[0] == "outside"
    assert cg.rule(ev("curse_effect_on_self_+%", "{0}% increased effect of Curses on you"))[0] == "outside"
    assert cg.rule(ev("debuff_time_passed_+%", "Debuffs on you expire {0}% faster"))[0] == "outside"
    assert cg.rule(ev("daze_magnitude_+%", "{0}% increased Magnitude of Daze"))[0] == "outside"


def test_hit_affecting_wording_is_not_swallowed_by_the_broad_rules():
    for stat, text in (("spells_gain_%_of_damage_as_extra_chaos_per_curse_on_target", "Spell Hits Gain {0}% of Damage as Extra Chaos Damage per Curse on target"),
                       ("damage_+%_vs_cursed_enemies", "{0}% increased Damage against Cursed Enemies")):
        got = cg.rule(ev(stat, text))
        assert got is None or got[0] not in ("outside", "condition"), got


def test_enemy_hit_and_curse_on_hit_wording_is_not_swallowed_by_the_player_and_chain_rules():
    low = cg.rule(ev("enemy_hits_roll_low_damage", "Enemy hits on you roll low Damage"))
    assert low is None or low[0] == "inside-open"
    temporal = cg.rule(ev("curse_on_hit_%_temporal_chains", "Curse Enemies with Temporal Chains on Hit"))
    assert temporal is None or "chain, fork" not in temporal[1]
    assert cg.rule(ev("number_of_chains", "Skills Chain {0:+d} times"))[0] == "outside"


def test_the_withered_fire_line_is_a_declared_model_choice():
    from pob2opt.combat import round3
    got = cg.classify("unapplied", "", "FireDamageTakenFromHits", round3.WITHERED_FIRE, lambda *a: ev(""))
    assert got[0] == "outside" and got[2] == "engine:Withered chaos only"
