"""Ailments and damage over time (#315). Synthetic snapshots; the expected value of every test is stated in it."""
import sys
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
from test_client_score import ALL_V3, attack_engine, bare, build, v3_entry  # noqa: E402

from pob2opt.catalog import ailments as cat  # noqa: E402
from pob2opt.catalog import skill_dot as sd  # noqa: E402
from pob2opt.combat import ailments as am  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

# Own words around the key fragments the catalog reads, not the client's text.
POPUPS = {
    "Ailments": "x",
    "Bleeding": "Rate: 30% of the [Premitigation|x] source. Time: 8 seconds on non-players, 5 seconds on players. On the move: extra 100% damage.",
    "Ignite": "Rate: 20% of the [Fire] source. Time: lasts for 5 seconds by default.",
    "Poison": "Rate: 20% of the [Premitigation|x] source. Time: lasts 4 seconds by default.",
    "Flammability": "Share: 1 for every 5% of the target's threshold, lasting 8 seconds by default.",
    "Debuff": "Unless otherwise stated they do not stack: the strongest effect applies.",
    "Withered": "It applies 5% increased Damage Over Time Taken, inflicted up to 10 times.",
    "Decay": "x", "AilmentApplication": "x", "Aggravate": "x", "AggravateIgnite": "x",
}
CONSTANTS = {"IgniteHitDamagePercentPerMinute": (1200, 1), "BleedingHitDamagePercentPerMinute": (1800, 1),
             "PoisonHitDamagePercentPerMinute": (1200, 1), "BaseIgniteDuration": (5, 1), "BasePoisonDuration": (4, 1),
             "BaseBleedingDuration": (8, 1), "BaseBleedingDurationPlayer": (5, 1), "IgniteChanceMultiplier": (20, 1),
             "AilmentChanceExponent": (1, 1), "BaseFlammabilityDuration": (8, 1), "PlayerAilmentThresholdLifeFactor": (50, 100)}
BUFFS = {b: {"merge_mode": 3, "buff_limit": 10 if b == "withered" else 0, "description": "", "stats": [], "count_stats": [],
             "condition_stats": []} for b in cat.BUFFS}
CSD = "\n".join(f"\t1 {s}\n\t\tdescription\n\t\t1 \"text of {s}\"" for s in cat.STATS)
THRESHOLDS = [10000] * 100


def snap(**over):
    popups = {**POPUPS, **over.pop("popups", {})}
    constants = {**CONSTANTS, **over.pop("constants", {})}
    buffs = over.pop("buffs", BUFFS)
    return cat.build(constants, popups, buffs, over.pop("thresholds", THRESHOLDS), list(cat.STATS), CSD)


RULES = SimpleNamespace(monster_max_resist=75)
NO_ENEMY = Enemy()


def hit(ranges, crit=0, mult=2, hit_chance=1, rate=1):
    return am.HitInput(tuple((t, F(lo), F(hi)) for t, lo, hi in ranges), F(mult), F(crit), F(hit_chance), F(rate))


def read(*rows, attack=False, spell=True, source="amulet"):
    return am.read_stats(snap(), [(source, s, v) for s, v in rows], attack, spell)


def run(name, inp, h, scenario=None, enemy=NO_ENEMY):
    return am.ailment(name, snap(), inp, h, scenario or am.Scenario(enemy_level=82), enemy, RULES)


# ---------------------------------------------------------------- the snapshot

def test_the_snapshot_parses_the_popups_and_checks_them_against_the_constants():
    s = snap()
    r = s["rules"]
    assert (r["bleed_percent"], r["ignite_percent"], r["poison_percent"]) == (30, 20, 20)
    assert (r["bleed_duration_other"], r["ignite_duration"], r["poison_duration"], r["flammability_duration"]) == (8, 5, 4, 8)
    assert (r["withered_dot_taken_percent"], r["withered_max_stacks"], r["debuffs_strongest_only"]) == (5, 10, True)
    assert s["constants"]["IgniteHitDamagePercentPerMinute"] == 1200 and s["merge_modes_readable"] is False
    assert cat.load(s, cat.content_hash(s)) is s
    with pytest.raises(ValueError):
        cat.load(s, "0" * 64)


@pytest.mark.parametrize("over,match", [
    (dict(constants={"IgniteHitDamagePercentPerMinute": (900, 1)}), "ignite_percent"),
    (dict(constants={"BaseBleedingDuration": (6, 1)}), "bleed_duration_other"),
    (dict(constants={"IgniteChanceMultiplier": (25, 1)}), "Flammability share"),
    (dict(popups={"Debuff": "Debuffs stack."}), "strongest-only"),
    (dict(popups={"Withered": "It applies 5% increased Damage Over Time Taken, inflicted up to 5 times."}), "Withered"),
])
def test_the_snapshot_refuses_text_and_constants_that_disagree(over, match):
    with pytest.raises(ValueError, match=match):
        snap(**over)


def test_the_snapshot_refuses_a_missing_stat_and_a_missing_constant():
    with pytest.raises(ValueError, match="missing from the client"):
        cat.build(CONSTANTS, POPUPS, BUFFS, THRESHOLDS, list(cat.STATS)[1:], CSD)
    with pytest.raises(ValueError, match="lacks"):
        cat.build({k: v for k, v in CONSTANTS.items() if k != "BaseIgniteDuration"}, POPUPS, BUFFS, THRESHOLDS, list(cat.STATS), CSD)


# ---------------------------------------------------------------- chance, duration, stacking, magnitude

def test_bleed_is_the_percent_of_the_physical_hit_for_the_expected_number_of_instances():
    # 100 to 200 physical, 10% chance, one hit in 8 s, 8 s: held a tenth of the time. 150 x 30% x 0.1 = 4.5 a second.
    inp = read(("base_chance_to_inflict_bleeding_%", 10))
    out = run("bleed", inp, hit([("physical", 100, 200)], rate=F(1, 8)))
    assert out["chance_per_hit"] == F(1, 10) and out["duration_s"] == 8 and out["concurrent"] == out["active"] == F(1, 10)
    assert out["max_stacks"] == 1 and out["dps"] == F(9, 2) and out["per_second_of_source"] == F(3, 10)
    # One hit a second: 8 hits can hold one instance, which is there 1 - 0.9^8 of the time. Expected strongest roll: 100 of the time it
    # is there plus 100 x (1 - (1 - 0.9^9) / 0.9) = 88.9 of the time.
    out = run("bleed", inp, hit([("physical", 100, 200)]))
    assert out["concurrent"] == F(4, 5) and out["active"] == pytest.approx(1 - 0.9 ** 8)
    assert out["dps"] == pytest.approx(0.3 * 100 * (1 - 0.9 ** 8 + 1 - (1 - 0.9 ** 9) / 0.9))


def test_bleed_and_poison_have_no_chance_of_their_own():
    out = run("bleed", read(), hit([("physical", 100, 200)]))
    assert out["applies"] is False and out["reason"] == "no chance to inflict" and out["dps"] == 0
    assert run("poison", read(), hit([("chaos", 100, 200)]))["applies"] is False
    assert run("bleed", read(("base_chance_to_inflict_bleeding_%", 50)), hit([("fire", 100, 200)]))["reason"] == "no source damage"


def test_poison_takes_physical_and_chaos_and_a_resistance_and_damage_taken_apply():
    inp = read(("base_chance_to_poison_on_hit_%", 20))
    h = hit([("physical", 50, 50), ("chaos", 100, 100), ("fire", 999, 999)], rate=F(1, 4))
    # 150 source, 20% of it a second, 20% chance of one hit in 4 s = 0.2 held. 150 x 0.2 x 0.2 = 6.
    assert run("poison", inp, h)["dps"] == 6
    # 25% chaos resistance and 10% increased damage taken over time: x 0.75 x 1.1.
    sc = am.Scenario(dot_taken=(("a debuff", 10),))
    assert run("poison", inp, h, sc, Enemy(resistances=(("chaos", 25),)))["dps"] == 6 * F(3, 4) * F(11, 10)


def test_ignite_chance_is_flammability_over_the_threshold_with_the_carry_of_earlier_hits():
    # Threshold 10000, 1000 fire: 1000 / 10000 x 20 = 2 percent. One hit a second for 8 s adds 2 x 7 = 14: 16 percent.
    out = run("ignite", read(), hit([("fire", 1000, 1000)]))
    assert out["chance_on_hit"] == 16 and out["flammability_carried_percent"] == 14 and out["flammability_threshold"] == 10000
    # 5 hits in 5 s, one held: there 1 - 0.84^5 of the time. 1000 x 20% of that.
    assert out["dps"] == pytest.approx(200 * (1 - 0.84 ** 5)) and out["duration_s"] == 5
    # a slow skill: one hit every 10 seconds carries nothing (the earlier one has expired): 2 percent
    slow = run("ignite", read(), hit([("fire", 1000, 1000)], rate=F(1, 10)))
    assert slow["flammability_carried_percent"] == 0 and slow["chance_per_hit"] == F(1, 50)


def test_flammability_carry_starts_above_one_hit_in_the_eight_second_window():
    # 2 percent a hit (1000 fire over a threshold of 10000). Carry = 2 x max(hits in 8 s - 1, 0). At exactly one hit in 8 s: none.
    one = run("ignite", read(), hit([("fire", 1000, 1000)], rate=F(1, 8)))
    assert one["flammability_carried_percent"] == 0 and one["chance_per_hit"] == F(1, 50)
    # a quarter of a hit a second: 2 hits in 8 s, one carries: 2 + 2 = 4 percent
    two = run("ignite", read(), hit([("fire", 1000, 1000)], rate=F(1, 4)))
    assert two["flammability_carried_percent"] == 2 and two["chance_on_hit"] == 4
    # hit chance counts: 2 hits attempted a second at 50 percent land 1 a second: 7 carried
    half = run("ignite", read(), hit([("fire", 1000, 1000)], rate=2, hit_chance=F(1, 2)))
    assert half["flammability_carried_percent"] == 14 and half["chance_on_hit"] == 16
    # the carry uses the crit-weighted mean and the base chance: crit 50 percent doubles the damage: mean 3 percent, 7 hits: 21
    crit = run("ignite", read(), hit([("fire", 1000, 1000)], crit=F(1, 2)))
    assert crit["flammability_carried_percent"] == 21 and crit["chance_on_hit"] == 23 and crit["chance_on_crit"] == 25
    # it is capped by the 100 percent limit above the threshold of hits
    fast = run("ignite", read(), hit([("fire", 1000, 1000)], rate=100))
    assert fast["chance_on_hit"] == 100 and fast["flammability_carried_percent"] > 100


def test_ignite_needs_the_enemy_level_and_a_level_in_the_table():
    with pytest.raises(ValueError, match="enemy level"):
        am.ailment("ignite", snap(), read(), hit([("fire", 1, 1)]), am.Scenario(), NO_ENEMY, RULES)
    with pytest.raises(ValueError, match="1..100"):
        run("ignite", read(), hit([("fire", 1, 1)]), am.Scenario(enemy_level=101))


def test_chance_increase_magnitude_duration_and_faster_follow_the_stat_roles():
    h = hit([("physical", 100, 200)], rate=F(1, 6))
    inp = read(("base_chance_to_inflict_bleeding_%", 10), ("ailment_chance_+%", 50), ("base_bleeding_effect_+%", 30),
               ("base_damaging_ailment_effect_+%", 20), ("base_bleed_duration_+%", 25), ("base_all_ailment_duration_+%", 25),
               ("damaging_ailments_deal_damage_+%_faster", 100))
    out = run("bleed", inp, h)
    # chance 15 percent; duration 8 x 1.5 / 2 = 6 s; one hit in 6 s holds 0.15; magnitude 1.5; faster x2:
    # 150 x 0.3 x 1.5 x 2 x 0.15 = 20.25
    assert out["chance_per_hit"] == F(3, 20) and out["duration_s"] == 6 and out["concurrent"] == F(3, 20)
    assert out["magnitude_factor"] == F(3, 2) and out["dps"] == F(81, 4)


def test_bleed_deals_the_extra_percent_while_the_target_moves():
    inp = read(("base_chance_to_inflict_bleeding_%", 10))
    h = hit([("physical", 100, 200)], rate=F(1, 8))
    assert run("bleed", inp, h, am.Scenario(moving=True))["dps"] == 9
    assert run("poison", read(("base_chance_to_poison_on_hit_%", 20)), hit([("chaos", 100, 100)]), am.Scenario(moving=True))["moving"] is False


def test_overlapping_instances_keep_the_strongest_and_the_stacks_stat_holds_more():
    h = hit([("physical", 100, 200)])
    inp = read(("base_chance_to_inflict_bleeding_%", 100))
    out = run("bleed", inp, h)  # 8 instances in 8 s, one held: the strongest of 8 rolls sits at 8/9 of the range
    assert out["concurrent"] == 8 and out["stack_potential"] == 8 and out["active"] == 1
    assert out["dps"] == pytest.approx((100 + 100 * 8 / 9) * 0.3)
    more = run("bleed", read(("base_chance_to_inflict_bleeding_%", 100), ("bleeding_stacks_up_to_x_times", 4)), h)
    assert more["max_stacks"] == 4 and more["max_stacks_basis"].startswith("stat") and more["active"] == 4
    assert more["dps"] == pytest.approx((100 + 100 * 13 / 18) * 0.3 * 4)  # the top 4 of 8 rolls: 13/18 of the range on average
    declared = run("bleed", inp, h, am.Scenario(enemy_level=82, stack_limits=(("bleed", 3, "a unique"),)))
    assert declared["max_stacks"] == 3 and declared["max_stacks_basis"] == "declared: a unique"
    # a debuff the client lets only the strongest apply: the default, and the cap rises only with a stat or a declaration
    assert out["max_stacks_basis"].startswith("model choice: base 1")


def instances(ailment, *rows, **kw):
    stat = {"poison": "base_chance_to_poison_on_hit_%", "bleed": "base_chance_to_inflict_bleeding_%", "ignite": "base_chance_to_ignite_%"}[ailment]
    src = {"poison": "chaos", "bleed": "physical", "ignite": "fire"}[ailment]
    return run(ailment, read((stat, 100), *rows, **{k: v for k, v in kw.items() if k in ("attack", "spell", "source")}),
               hit([(src, 100, 100)]), kw.get("scenario"))


def test_the_stacking_stats_set_the_number_of_instances_held():
    base = instances("poison")
    assert base["max_stacks"] == 1 and base["max_stacks_basis"] == "model choice: base 1"
    # +2 additional poisons, a doubling afterwards, and the stat texts: 1 + 2 = 3, doubled 6
    add = instances("poison", ("number_of_additional_poison_stacks", 2))
    assert add["max_stacks"] == 3 and add["max_stacks_basis"] == "model choice: base 1 + 2 from stats"
    dbl = instances("poison", ("number_of_additional_poison_stacks", 2), ("double_number_of_poison_you_can_inflict", 1))
    assert dbl["max_stacks"] == 6 and dbl["max_stacks_basis"].endswith("doubled by a stat")
    assert instances("ignite", ("number_of_additional_ignites_allowed", 1))["max_stacks"] == 2
    assert instances("bleed", ("bleeding_stacks_up_to_x_times", 5))["max_stacks"] == 5
    assert instances("bleed", ("number_of_additional_poison_stacks", 5))["max_stacks"] == 1  # a poison stat does not reach bleed
    # four poisons held at 100 percent chance for 4 s: 4 instances, four times the damage of one at its roll
    four = instances("poison", ("number_of_additional_poison_stacks", 3))
    assert four["concurrent"] == 4 and four["stack_potential"] == 1 and four["dps"] == 4 * 100 * F(1, 5)


def test_conditional_poison_stats_need_their_condition_declared():
    rows = (("number_of_additional_poison_stacks_while_dual_wielding", 1),
            ("number_of_additional_poison_stacks_if_you_have_at_least_100_tribute", 2))
    assert instances("poison", *rows)["max_stacks"] == 1
    inp = am.read_stats(snap(), [("amulet", s, v) for s, v in rows], False, True, frozenset({"dual wielding"}))
    assert inp.stacks_add["poison"] == 1 and "100 Tribute" in inp.skipped[0][3]
    both = am.read_stats(snap(), [("amulet", s, v) for s, v in rows], False, True, frozenset({"dual wielding", "at least 100 Tribute"}))
    assert both.stacks_add["poison"] == 3


def test_necrotic_poison_has_no_limit_and_a_melee_only_stat_needs_a_melee_skill():
    out = instances("poison", ("poisons_you_inflict_can_stack_infintely", 1))
    assert out["max_stacks"] is None and "Necrotic" in out["max_stacks_basis"] and out["active"] == out["concurrent"] == 4
    assert out["dps"] == 4 * 100 * F(1, 5)
    # beyond the base limit the same chance gives more: 8 s duration worth of bleed would hold 8, poison holds all 4 of its 4 s
    melee = ("poisons_inflicted_with_melee_hits_can_stack_infinitely", 1)
    assert am.read_stats(snap(), [("x", *melee)], True, False, melee=False).unlimited is False
    assert am.read_stats(snap(), [("x", *melee)], True, False, melee=True).unlimited is True
    # the weapon form is a weapon stat
    local = ("local_hits_with_this_weapon_ignore_poison_limit", 1)
    assert am.read_stats(snap(), [("item:Weapon 1:m", *local)], True, False).unlimited is True
    assert am.read_stats(snap(), [("item:Amulet:m", *local)], True, False).unlimited is False


def test_poison_that_can_apply_more_than_once_is_not_capped_at_one_hundred_percent():
    inp = read(("base_chance_to_poison_on_hit_%", 250), ("number_of_additional_poison_stacks", 9))
    plain = run("poison", read(("base_chance_to_poison_on_hit_%", 250)), hit([("chaos", 100, 100)]))
    assert plain["chance_per_hit"] == 1  # capped
    multi = run("poison", read(("base_chance_to_poison_on_hit_%", 250), ("chance_to_poison_on_hit_can_apply_multiple_stacks", 1)),
                hit([("chaos", 100, 100)]))
    assert multi["chance_per_hit"] == F(5, 2) and multi["concurrent"] == 10 and inp.stacks_add["poison"] == 9


def test_a_declared_limit_replaces_the_rest_and_the_debuff_rule_is_quoted_with_its_qualifier():
    declared = instances("poison", ("number_of_additional_poison_stacks", 2),
                         scenario=am.Scenario(enemy_level=82, stack_limits=(("poison", 7, "a unique"),)))
    assert declared["max_stacks"] == 7 and declared["max_stacks_basis"] == "declared: a unique"
    assert "Unless otherwise stated" in snap()["popups"]["Debuff"]
    with pytest.raises(ValueError, match="Unless otherwise stated"):
        snap(popups={"Debuff": "They do not stack: the strongest effect applies."})


def test_crit_raises_the_source_damage_and_the_chance_of_a_crit_is_weighted():
    inp = read(("base_chance_to_inflict_bleeding_%", 10))
    # 100 base, a crit multiplies by 2, 50% crit, same chance on both: source 100 x 0.5 + 200 x 0.5 = 150, 0.1 held, 0.3 -> 4.5
    assert run("bleed", inp, hit([("physical", 100, 100)], crit=F(1, 2), rate=F(1, 8)))["dps"] == F(9, 2)
    # 8 hits in the duration: a crit instance (5% of the hits) wins whenever there is one, else a normal one.
    assert run("bleed", inp, hit([("physical", 100, 100)], crit=F(1, 2)))["dps"] == pytest.approx(30 * (1 - 0.9 ** 8 + 1 - 0.95 ** 8))


def test_hit_chance_scales_the_number_of_instances():
    inp = read(("base_chance_to_inflict_bleeding_%", 10))
    assert run("bleed", inp, hit([("physical", 100, 200)], hit_chance=F(1, 2), rate=F(1, 8)))["dps"] == F(9, 4)


def test_types_the_build_adds_contribute_to_an_ailment():
    h = hit([("fire", 1000, 1000), ("cold", 1000, 1000), ("chaos", 100, 100)])
    assert am.source_types("ignite", read(("cold_damage_can_ignite", 1), ("base_chaos_damage_can_ignite", 1))) == ("fire", "cold", "chaos")
    assert am.source_types("ignite", read(("all_damage_can_ignite", 1))) == am.TYPES
    assert am.source_types("poison", read(("base_fire_damage_can_poison", 1))) == ("physical", "fire", "chaos")
    assert am.source_types("bleed", read(("elemental_damage_can_inflict_bleeding", 1))) == ("physical", "fire", "cold", "lightning")
    only = run("ignite", read(), h)
    both = run("ignite", read(("cold_damage_can_ignite", 1)), h)
    assert both["source_average"] == 2 * only["source_average"] and both["chance_on_hit"] > only["chance_on_hit"]


def test_a_weapon_stat_applies_to_an_attack_with_the_worn_weapon_only():
    row = ("local_chance_to_bleed_on_hit_%", 25)
    assert read(row, attack=True, source="item:Weapon 1:mod").chance["bleed"] == 25
    spell = read(row, attack=False, source="item:Weapon 1:mod")
    assert spell.chance["bleed"] == 0 and "weapon stat" in spell.skipped[0][3]
    assert read(row, attack=True, source="item:Amulet:mod").chance["bleed"] == 0
    assert read(("spell_damage_+%", 10), spell=False).spell_inc == 0 and read(("spell_damage_+%", 10)).spell_inc == 10


def test_unread_stats_are_ignored_and_the_read_ones_are_listed():
    inp = read(("base_chance_to_poison_on_hit_%", 20), ("fire_damage_over_time_%_taken_as_chaos", 5), ("life", 3))
    assert inp.consumed == [("amulet", "base_chance_to_poison_on_hit_%", 20)]


# ---------------------------------------------------------------- damage over time of a skill

ROW = sd.derived({"effect_id": "ContagionPlayer", "level": 20, "part": 1,
                  "stats": {"base_chaos_damage_to_deal_per_minute": 5635, "base_decay_to_inflict_per_minute": 2817,
                            "spell_damage_modifiers_apply_to_skill_dot": 1}})


def dot(inp, scenario=None, enemy=NO_ENEMY, spell=True, row=ROW):
    return am.skill_dot(row, inp, scenario or am.Scenario(), enemy, RULES, spell, snap())


def test_a_skill_dot_is_the_per_minute_value_over_sixty():
    assert dot(read())[0]["dps"] == F(5635, 60)


def test_increases_add_and_a_spell_flag_lets_spell_damage_in():
    inp = read(("damage_over_time_+%", 20), ("chaos_damage_over_time_+%", 10), ("damage_+%", 15), ("chaos_damage_+%", 5),
               ("fire_damage_+%", 99), ("spell_damage_+%", 10))
    # 20 + 10 + 15 + 5 + 10 = 60 percent increased; the fire increase is another type
    assert dot(inp)[0]["dps"] == F(5635, 60) * F(160, 100)
    assert dot(inp, spell=False)[0]["increased_percent"] == 50
    assert dot(inp, row={**ROW, "spell_modifiers_apply": False})[0]["spell_increased_percent"] == 0


def test_the_enemy_multiplier_of_a_dot_is_resistance_taken_and_withered():
    sc = am.Scenario(dot_taken=(("curse", 10),), withered=4)  # 10 + 4 x 5 = 30 percent
    item = dot(read(), sc, Enemy(resistances=(("chaos", 25),)))[0]
    assert item["enemy_multiplier"] == F(3, 4) * F(13, 10) and item["damage_taken_percent"] == 30
    assert item["dps"] == F(5635, 60) * F(3, 4) * F(13, 10)
    with pytest.raises(ValueError, match="at most 10"):
        dot(read(), am.Scenario(withered=11))
    # exposure lowers the resistance and the cap limits it: 100 percent resistance is capped at 75
    assert dot(read(), enemy=Enemy(resistances=(("chaos", 75),)))[0]["resistance"] == 75
    assert am.enemy_multiplier("physical", Enemy(resistances=(("fire", 50),)), RULES, 0)[0] == 1  # physical has no resistance


def test_a_dot_row_of_another_type_and_a_decay_row():
    row = {**ROW, "dot_per_minute": {"fire": 600, "physical": 1200}}
    assert [(i["type"], i["dps"]) for i in dot(read(("fire_damage_over_time_+%", 50)), row=row)] == [("fire", 15), ("physical", 20)]
    assert ROW["decay_per_minute"] == 2817  # reported by the scorer, never scored


def test_skill_dot_snapshot_rows_are_validated_and_loaded():
    s = {"schema": sd.SCHEMA, "rows": [{"effect_id": "A", "level": 1, "part": 1,
                                       "stats": {"base_chaos_damage_to_deal_per_minute": 117, "base_decay_to_inflict_per_minute": 58,
                                                 "spell_damage_modifiers_apply_to_skill_dot": 1}}]}
    row = sd.load(s, sd.content_hash(s))[("A", 1, 1)]
    assert row["dot_per_minute"] == {"chaos": 117} and row["decay_per_minute"] == 58 and row["spell_modifiers_apply"] is True
    for bad in ({**s, "schema": "x"}, {**s, "schema": sd.RETIRED}, {**s, "rows": s["rows"] * 2}):
        with pytest.raises(ValueError):
            sd.load(bad, sd.content_hash(bad))
    broken = {**s, "rows": [{**s["rows"][0], "stats": {"life": 1}}]}
    with pytest.raises(ValueError, match="malformed"):
        sd.load(broken, sd.content_hash(broken))


# ---------------------------------------------------------------- Decay

def skill(eid, **stats):
    return sd.derived({"effect_id": eid, "level": 1, "part": 1, "stats": stats})


INFLICT = skill("Inflicter", base_decay_to_inflict_per_minute=3000)                      # 50 Decay a second
EATER = skill("Eater", base_decay_to_consume_per_minute=1800, base_chaos_damage_to_deal_per_minute_if_target_has_decay=1800,
              spell_damage_modifiers_apply_to_skill_dot=1)                               # removes 30 a second, 1 chaos per Decay


def dec(rows, inp=None, scenario=None, enemy=NO_ENEMY, h=None, attack=False, spell=True):
    return am.decay(rows, inp or read(), scenario or am.Scenario(), h or hit([("physical", 1, 1)]), enemy, RULES, snap(), attack, spell)


def test_consumers_remove_decay_up_to_their_capacity_and_the_rest_stays_on_the_target():
    out = dec([INFLICT, EATER])
    assert out["inflicted_per_second"] == 50 and out["consumption_capacity_per_second"] == 30
    assert out["consumed_per_second"] == 30 and out["stock_growth_per_second"] == 20 and out["consumers_busy_share"] == 1
    assert out["dps"] == 30  # 30 Decay a second at 1 chaos per Decay
    assert out["consumers"][0]["full_decay_for_three_seconds"] == 90  # the 3 second rule: 3 x 30 Decay is a full target
    starved = dec([skill("Small", base_decay_to_inflict_per_minute=1200), EATER])
    assert starved["inflicted_per_second"] == 20 and starved["consumed_per_second"] == 20 and starved["dps"] == 20
    assert starved["stock_growth_per_second"] == 0 and starved["consumers_busy_share"] == F(2, 3)


def test_damage_per_decay_is_the_ratio_of_the_two_stat_values_and_increases_reach_it():
    # level 20 Soul Extraction values: 90958 damage and 160087 Decay a minute
    eater = skill("SoulExtraction", base_decay_to_consume_per_minute=160087, base_chaos_damage_to_deal_per_minute_if_target_has_decay=90958)
    out = dec([INFLICT, eater])
    assert out["consumers"][0]["damage_per_decay"] == F(90958, 160087)
    # 160087 / 60 = 2668 a second is far above 50 inflicted: all 50 are consumed
    assert out["consumed_per_second"] == 50 and out["dps"] == 50 * F(90958, 160087)
    inp = read(("chaos_damage_over_time_+%", 30), ("damage_over_time_+%", 20), ("spell_damage_+%", 10))
    both = dec([INFLICT, EATER], inp, enemy=Enemy(resistances=(("chaos", 25),)))
    # 30 consumed x (1 + 0.3 + 0.2) (the spell flag is on the row, so + 0.1: 1.6) x 0.75
    assert both["increased_percent"] == 60 and both["dps"] == 30 * F(16, 10) * F(3, 4)


def test_decay_inflicted_increases_add_and_more_multiplies_and_consumer_uptime_scales_capacity():
    inp = read(("decay_inflicted_+%", 50), ("support_decay_decay_inflicted_+%_final", 20))
    out = dec([INFLICT, EATER], inp, am.Scenario(consumer_uptime=(("Eater", F(1, 2), "used half the time"),)))
    assert out["multiplier"] == F(3, 2) * F(6, 5) and out["inflicted_per_second"] == 50 * F(9, 5)
    assert out["consumption_capacity_per_second"] == 15 and out["consumers"][0]["uptime_basis"] == "declared: used half the time"
    with pytest.raises(ValueError, match="uptime"):
        dec([INFLICT, EATER], scenario=am.Scenario(consumer_uptime=(("Eater", 2),)))


def test_decay_per_hit_of_non_herald_attacks_needs_an_attack_and_hits_that_land():
    herald = skill("Herald", skill_grants_apply_X_decay_on_hit_with_non_herald_attacks=10, skill_show_decay_indicator_when_enemies_have_X_decay=41)
    h = hit([("physical", 1, 1)], rate=2, hit_chance=F(1, 2))  # 1 hit lands a second
    assert dec([herald, EATER], h=h, attack=True)["inflicted_per_second"] == 10
    assert dec([herald, EATER], h=h, attack=False)["inflicted_per_second"] == 0
    assert any("41" in n for n in dec([herald, EATER], h=h, attack=True)["notes"])
    flat = dec([EATER], read(("base_decay_inflicted_on_hit", 3)), h=h)
    assert flat["inflicted_per_second"] == 3 and flat["gains"][0]["kind"] == "hits"


def test_a_skill_that_cannot_inflict_decay_and_the_unscored_parts_are_stated():
    wrath = skill("Wrath", skill_deal_X_chaos_damage_per_decay_consumed=1, cannot_inflict_decay=1, base_decay_to_inflict_per_minute=600)
    out = dec([wrath, EATER])
    assert out["inflicted_per_second"] == 0 and any("per Decay consumed" in n for n in out["notes"])
    assert any("killed targets" in n for n in out["notes"])


def test_decay_stat_rows_move_the_scorer_and_the_total_includes_the_decay_damage():
    rows = {("Inflicter", 1, 1): INFLICT, ("Eater", 1, 1): EATER}
    sc = scorer(skill_dot=rows)
    out = sc.score_ailments(build(), bare(), am.Scenario(dot_skills=(("Inflicter", 1), ("Eater", 1)),
                                                         stats=stats(("decay_inflicted_+%", 20))))
    assert out.decay["inflicted_per_second"] == 60 and out.decay_dps == 30 and out.dot_dps == 0
    assert out.dps == out.hit_dps + out.ailment_dps + out.decay_dps
    assert ("declared", "decay_inflicted_+%", 20) in out.consumed and any("killed targets" in n for n in out.not_modelled)
    assert out.as_dict()["decay"]["consumed_per_second"] == "30"


# ---------------------------------------------------------------- the scorer

def scorer(**kw):
    engine, costs = attack_engine(ALL_V3, "v3")
    return cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, ailments=snap(), **kw)


def stats(*rows):
    return tuple(("declared", s, v) for s, v in rows)


def test_a_stat_that_feeds_an_ailment_that_is_not_inflicted_is_not_counted_read():
    inp = read(("base_chance_to_poison_on_hit_%", 20), ("base_poison_effect_+%", 10), ("base_bleeding_effect_+%", 10),
               ("damage_over_time_+%", 5), ("ailment_chance_+%", 5))
    keep, drop = am.used(inp, {"poison"}, False)
    assert [r[1] for r in keep] == ["base_chance_to_poison_on_hit_%", "base_poison_effect_+%", "ailment_chance_+%"]
    assert [(r[1], r[3]) for r in drop] == [("base_bleeding_effect_+%", "feeds bleed: not inflicted"),
                                            ("damage_over_time_+%", "feeds dot: no damage over time skill")]
    assert [r[1] for r in am.used(inp, set(), True)[0]] == ["damage_over_time_+%"]


def test_the_hit_is_unchanged_and_the_sum_is_the_hit_plus_the_ailments():
    sc = scorer()
    b = build()
    plain = sc.score(b, bare())
    # the fixture skill deals 15 to 30 physical, 5 percent crit, two uses a second
    out = sc.score_ailments(b, bare(), am.Scenario(stats=stats(("base_chance_to_inflict_bleeding_%", 10),
                                                                ("base_chance_to_poison_on_hit_%", 20))))
    assert out.status == "scored" and out.community.digest == plain.digest and out.hit_dps == plain.dps
    assert out.rule == cs.RULE + "+ailments" and out.dot_dps == 0
    assert set(out.ailments) == {"bleed", "poison"} and out.ailment_dps == sum(o["dps"] for o in out.ailments.values()) > 0
    assert out.ailments["bleed"]["source_average"] == F(45, 2) and out.ailments["bleed"]["chance_per_hit"] == F(1, 10)
    assert out.dps == plain.dps + out.ailment_dps and out.digest and out.as_dict()["schema"] == "evaluation.ailment_score/1"
    assert scorer().score(b, bare()).digest == plain.digest  # the score of a scorer with the snapshot is the same score


def test_the_scorer_without_the_snapshot_or_the_rows_refuses_to_start_the_opt_in():
    engine, costs = attack_engine(ALL_V3, "v3")
    plain = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    with pytest.raises(ValueError, match="ailments snapshot"):
        plain.score_ailments(build(), bare(), am.Scenario())
    with pytest.raises(ValueError, match="skill damage over time snapshot"):
        scorer().score_ailments(build(), bare(), am.Scenario(dot_skills=(("ContagionPlayer", 20),)))
    with pytest.raises(ValueError, match="catalog.ailments/1"):
        cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, ailments={"schema": "x"})


def test_ignite_without_a_level_and_a_missing_dot_row_are_refused_with_the_reason():
    sc = scorer(skill_dot={("ContagionPlayer", 20, 1): ROW})
    out = sc.score_ailments(build(), bare(), am.Scenario(stats=stats(("all_damage_can_ignite", 1))))
    assert out.status == "refused" and "enemy level" in out.reasons[0] and out.dps is None
    # no fire damage and nothing that lets another type ignite: no ignite, no level needed
    assert sc.score_ailments(build(), bare(), am.Scenario()).ailments == {}
    out = sc.score_ailments(build(), bare(), am.Scenario(dot_skills=(("Nothing", 1),)))
    assert out.status == "refused" and "no skill damage over time row" in out.reasons[0]


def test_a_dot_skill_is_added_with_its_decay_listed_as_not_modelled():
    sc = scorer(skill_dot={("ContagionPlayer", 20, 1): ROW})
    out = sc.score_ailments(build(), bare(), am.Scenario(dot_skills=(("ContagionPlayer", 20),),
                                                         stats=stats(("damage_over_time_+%", 20))))
    assert out.dot_dps == F(5635, 60) * F(12, 10) and out.dps == out.hit_dps + out.ailment_dps + out.dot_dps
    assert len(out.dots) == 1 and any("Decay" in n for n in out.not_modelled)


def test_coverage_counts_the_stats_the_ailment_model_read_as_applied():
    sc = scorer()
    score = cs.Score("scored", (), True, applied=(("passive:1", "Life", "BASE", 5),),
                     unapplied=(("passive:2", "IgniteMagnitude", "INC", 20, "no consumer for IgniteMagnitude"),
                                ("passive:3", "Other", "INC", 5, "no consumer")),
                     refused=(("passive:4", "base_chance_to_poison_on_hit_%", "no lexicon"),), partial=())
    cov, moved = sc._coverage_with_ailments(score, [("passive:2", "base_ignite_effect_+%", 20),
                                                   ("passive:4", "base_chance_to_poison_on_hit_%", 20),
                                                   ("passive:9", "ailment_chance_+%", 5)])
    # 4 units before (1 applied of 4): the two read units move, the stat of a source the score never listed does nothing
    assert cov == F(3, 4) and [m[1] for m in moved] == ["base_ignite_effect_+%", "base_chance_to_poison_on_hit_%"]


def test_all_rows_that_the_oracle_compared_agree():
    import json
    rows = json.loads((Path(__file__).resolve().parents[2] / "docs/evidence/ailments/oracle-rows.json").read_text(encoding="utf-8"))
    assert rows["rows"] and all(r["agree"] for r in rows["rows"])
    assert {r["ailment"] for r in rows["rows"]} >= {"ignite", "bleed", "poison", "chaos damage over time"}


def test_the_unlimited_rows_of_the_full_vocabulary_are_read_too():
    """#388: (1 + increased) x (1 + more) magnitude, each ailment's own faster damage, more ignite chance, whole poison multiplier."""
    h, poison = hit([("physical", 100, 100)], rate=F(1, 10)), ("base_chance_to_poison_on_hit_%", 20)
    out = run("poison", read(poison, ("base_poison_effect_+%", 50), ("active_skill_poison_effect_+%_final", 30)), h)
    assert out["magnitude_factor"] == F(195, 100)
    assert run("poison", read(poison, ("faster_poison_%", 20), ("damaging_ailments_deal_damage_+%_faster", 10)), h)["damage_rate_factor"] == F(13, 10)
    assert [run("poison", read(poison, ("poison_chance_+%", x)), h)["chance_per_hit"] for x in (49, 50)] == [F(1, 5), F(2, 5)]
    fire, base = hit([("fire", 100, 100)], rate=F(1, 10)), ("base_chance_to_ignite_%", 10)
    plain = run("ignite", read(base), fire)["chance_per_hit"]
    more = run("ignite", read(base, ("ailment_chance_+%", 50), ("active_skill_ignite_chance_+%_final", 30)), fire)["chance_per_hit"]
    assert more == plain * F(195, 100)


def test_a_limited_row_of_the_full_vocabulary_is_skipped_with_the_reason():
    inp = read(("faster_burn_from_attacks_%", 20))
    assert inp.skipped == [("amulet", "faster_burn_from_attacks_%", 20, "read by score_dot only")] and not inp.consumed


def test_skill_damage_over_time_and_decay_take_the_multiplier_and_the_more_factors():
    """#388: 100 base, 50 percent increased, 30 percent more: 195."""
    row = {**ROW, "dot_per_minute": {"chaos": 6000}}
    inc = ("damage_over_time_+%", 50)
    for more in ("support_deliberation_damage_+%_final", "wand_mod_all_spell_damage_+%_final", "chaos_dot_multiplier_+"):
        assert dot(read(inc, (more, 30)), row=row)[0]["dps"] == 195
    assert dot(read(inc, ("wand_mod_all_spell_damage_+%_final", 30), spell=False), spell=False, row=row)[0]["dps"] == 150


def test_the_stats_of_supports_are_named_and_those_of_jewels_are_read(monkeypatch):
    sup = {**v3_entry("SupVenom", ("support_x_damage_+%_final", "Damage", "MORE", 30, None, (), (), None)), "ignored": ["base_poison_effect_+%", "art"]}
    engine, costs = attack_engine((*ALL_V3, sup), "v3")
    sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, ailments=snap())
    chance = ("declared", "base_chance_to_poison_on_hit_%", 20)
    b, scenario = build(supports=(("SupVenom", 1),)), am.Scenario(enemy_level=82, stats=(chance,))
    out = sc.score_ailments(b, bare(), scenario)
    assert out.status == "scored"
    assert ("support:SupVenom", "base_poison_effect_+%", None, "a support's stat: read by score_dot only") in out.skipped
    assert any("SupVenom base_poison_effect_+%" in n and "art" not in n.split("here: ")[1] for n in out.not_modelled)
    assert not sc.score_ailments(build(), bare(), scenario).not_modelled
    # Rows the caller gives for the support are read, so they are not named.
    given = am.Scenario(enemy_level=82, stats=(chance, ("support:SupVenom", "base_poison_effect_+%", 50)))
    more = sc.score_ailments(b, bare(), given)
    assert not more.not_modelled and more.ailments["poison"]["magnitude_factor"] == F(3, 2)
    monkeypatch.setattr(sc, "raw_stats", lambda build: [("jewel:7:m", "base_poison_effect_+%", 20)])
    jewel = sc.score_ailments(b, bare(), scenario)
    assert jewel.ailments["poison"]["magnitude_factor"] == F(6, 5) and jewel.ailments["poison"]["dps"] == out.ailments["poison"]["dps"] * F(6, 5)
