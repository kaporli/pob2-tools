"""Ailments and damage over time (#315). Synthetic snapshots; the expected value of every test is stated in it."""
import sys
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
from test_client_score import ALL_V3, attack_engine, bare, build  # noqa: E402

from pob2opt.catalog import ailments as cat  # noqa: E402
from pob2opt.catalog import skill_dot as sd  # noqa: E402
from pob2opt.combat import ailments as am  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

POPUPS = {
    "Ailments": "Ailments are a family of common debuffs.",
    "Bleeding": "Bleeding is an Ailment that deals Physical damage over time based on the Physical damage dealt by the inflicting "
                "Hit. By default, Bleeding lasts 5 seconds on players and 8 seconds on non-players. The base Magnitude of Bleeding "
                "is Physical damage per second equal to 30% of the [Premitigation|Pre-mitigation] Physical damage of the Hit. "
                "Bleeding deals an extra 100% damage while the target is moving.",
    "Ignite": "Ignite is an Ailment that deals Fire damage over time, and lasts for 5 seconds by default. The base Magnitude "
              "of Ignite is [Fire] damage per second equal to 20% of the [Fire] damage dealt by the Hit.",
    "Poison": "Poison is an Ailment that deals Chaos damage over time, and lasts 4 seconds by default. The base Magnitude of "
              "Poison is Chaos damage per second equal to 20% of the [Premitigation|Pre-mitigation] [Physical] and Chaos damage.",
    "Flammability": "The base Magnitude of Flammability is 1% chance to Ignite the target for every 5% of the target's Ailment "
                    "Threshold dealt as Fire damage. Each instance of Flammability has its own independent duration, lasting 8 "
                    "seconds by default.",
    "Debuff": "Unless otherwise stated, Debuffs of the same type do not stack \u2014 only the copy with the strongest effect applies.",
    "Withered": "Withered applies 5% increased Damage Over Time Taken, and can be inflicted up to 10 times.",
    "Decay": "Decay is a Debuff.", "AilmentApplication": "x", "Aggravate": "x", "AggravateIgnite": "x",
}
CONSTANTS = {"IgniteHitDamagePercentPerMinute": (1200, 1), "BleedingHitDamagePercentPerMinute": (1800, 1),
             "PoisonHitDamagePercentPerMinute": (1200, 1), "BaseIgniteDuration": (5, 1), "BasePoisonDuration": (4, 1),
             "BaseBleedingDuration": (8, 1), "BaseBleedingDurationPlayer": (5, 1), "IgniteChanceMultiplier": (20, 1),
             "AilmentChanceExponent": (1, 1), "BaseFlammabilityDuration": (8, 1), "PlayerAilmentThresholdLifeFactor": (50, 100)}
BUFFS = {b: {"merge_mode": 3, "buff_limit": 10 if b == "withered" else 0, "description": "", "stats": []} for b in cat.BUFFS}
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
    (dict(popups={"Withered": "Withered applies 5% increased Damage Over Time Taken, and can be inflicted up to 5 times."}), "Withered"),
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
    # 100 to 200 physical, 10% chance, 1 hit a second, 8 s: 0.8 instances held. 150 x 30% x 0.8 = 36 a second.
    out = run("bleed", read(("base_chance_to_inflict_bleeding_%", 10)), hit([("physical", 100, 200)]))
    assert out["chance_per_hit"] == F(1, 10) and out["duration_s"] == 8 and out["concurrent"] == F(4, 5)
    assert out["max_stacks"] == 1 and out["stack_potential"] == F(4, 5) and out["roll_average"] == F(1, 2)
    assert out["dps"] == 36 and out["per_second_of_source"] == F(3, 10)


def test_bleed_and_poison_have_no_chance_of_their_own():
    out = run("bleed", read(), hit([("physical", 100, 200)]))
    assert out["applies"] is False and out["reason"] == "no chance to inflict" and out["dps"] == 0
    assert run("poison", read(), hit([("chaos", 100, 200)]))["applies"] is False
    assert run("bleed", read(("base_chance_to_inflict_bleeding_%", 50)), hit([("fire", 100, 200)]))["reason"] == "no source damage"


def test_poison_takes_physical_and_chaos_and_a_resistance_and_damage_taken_apply():
    inp = read(("base_chance_to_poison_on_hit_%", 20))
    h = hit([("physical", 50, 50), ("chaos", 100, 100), ("fire", 999, 999)])
    # 150 source, 20% of it a second, 20% chance x 4 s = 0.8 held. 150 x 0.2 x 0.8 = 24.
    assert run("poison", inp, h)["dps"] == 24
    # 25% chaos resistance and 10% increased damage taken over time: x 0.75 x 1.1.
    sc = am.Scenario(dot_taken=(("a debuff", 10),))
    assert run("poison", inp, h, sc, Enemy(resistances=(("chaos", 25),)))["dps"] == 24 * F(3, 4) * F(11, 10)


def test_ignite_chance_is_flammability_over_the_threshold_with_the_carry_of_earlier_hits():
    # Threshold 10000, 1000 fire: 1000 / 10000 x 20 = 2 percent. One hit a second for 8 s adds 2 x 7 = 14: 16 percent.
    out = run("ignite", read(), hit([("fire", 1000, 1000)]))
    assert out["chance_on_hit"] == 16 and out["flammability_carried_percent"] == 14 and out["flammability_threshold"] == 10000
    # 0.16 x 5 s = 0.8 held. 1000 x 20% x 0.8 = 160.
    assert out["dps"] == 160 and out["duration_s"] == 5
    # a slow skill: one hit every 10 seconds carries nothing (the earlier one has expired): 2 percent
    slow = run("ignite", read(), hit([("fire", 1000, 1000)], rate=F(1, 10)))
    assert slow["flammability_carried_percent"] == 0 and slow["chance_per_hit"] == F(1, 50)


def test_ignite_needs_the_enemy_level_and_a_level_in_the_table():
    with pytest.raises(ValueError, match="enemy level"):
        am.ailment("ignite", snap(), read(), hit([("fire", 1, 1)]), am.Scenario(), NO_ENEMY, RULES)
    with pytest.raises(ValueError, match="1..100"):
        run("ignite", read(), hit([("fire", 1, 1)]), am.Scenario(enemy_level=101))


def test_chance_increase_magnitude_duration_and_faster_follow_the_stat_roles():
    h = hit([("physical", 100, 200)])
    inp = read(("base_chance_to_inflict_bleeding_%", 10), ("ailment_chance_+%", 50), ("base_bleeding_effect_+%", 30),
               ("base_damaging_ailment_effect_+%", 20), ("base_bleed_duration_+%", 25), ("base_all_ailment_duration_+%", 25),
               ("damaging_ailments_deal_damage_+%_faster", 100))
    out = run("bleed", inp, h)
    # chance 15 percent; duration 8 x 1.5 / 2 = 6 s; held 0.15 x 6 = 0.9; magnitude 1.5; faster x2:
    # 150 x 0.3 x 1.5 x 2 x 0.9 = 121.5
    assert out["chance_per_hit"] == F(3, 20) and out["duration_s"] == 6 and out["concurrent"] == F(9, 10)
    assert out["magnitude_factor"] == F(3, 2) and out["dps"] == F(243, 2)


def test_bleed_deals_the_extra_percent_while_the_target_moves():
    inp = read(("base_chance_to_inflict_bleeding_%", 10))
    h = hit([("physical", 100, 200)])
    assert run("bleed", inp, h, am.Scenario(moving=True))["dps"] == 72
    assert run("poison", read(("base_chance_to_poison_on_hit_%", 20)), hit([("chaos", 100, 100)]), am.Scenario(moving=True))["moving"] is False


def test_overlapping_instances_keep_the_strongest_and_the_stacks_stat_holds_more():
    h = hit([("physical", 100, 200)])
    inp = read(("base_chance_to_inflict_bleeding_%", 100))
    out = run("bleed", inp, h)  # 8 instances in 8 s, one held: the strongest of 8 rolls sits at 8/9 of the range
    assert out["concurrent"] == 8 and out["stack_potential"] == 8 and out["roll_average"] == F(8, 9)
    assert out["dps"] == (100 + F(100) * F(8, 9)) * F(3, 10)
    more = run("bleed", read(("base_chance_to_inflict_bleeding_%", 100), ("bleeding_stacks_up_to_x_times", 4)), h)
    assert more["max_stacks"] == 4 and more["max_stacks_basis"] == "stat" and more["roll_average"] == F(13, 18)
    assert more["dps"] == (100 + F(100) * F(13, 18)) * F(3, 10) * 4
    declared = run("bleed", inp, h, am.Scenario(enemy_level=82, stack_limits=(("bleed", 3, "a unique"),)))
    assert declared["max_stacks"] == 3 and declared["max_stacks_basis"] == "declared: a unique"
    # a debuff the client lets only the strongest apply: the default, and the cap rises only with a stat or a declaration
    assert out["max_stacks_basis"].startswith("client rule")


def test_crit_raises_the_source_damage_and_the_chance_of_a_crit_is_weighted():
    inp = read(("base_chance_to_inflict_bleeding_%", 10))
    # 100 base, a crit multiplies by 2, 50% crit, same chance on both: source 100 x 0.5 + 200 x 0.5 = 150, 0.8 held, 0.3 -> 36
    assert run("bleed", inp, hit([("physical", 100, 100)], crit=F(1, 2)))["dps"] == 36


def test_hit_chance_scales_the_number_of_instances():
    inp = read(("base_chance_to_inflict_bleeding_%", 10))
    assert run("bleed", inp, hit([("physical", 100, 200)], hit_chance=F(1, 2)))["dps"] == 18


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

ROW = {"effect_id": "ContagionPlayer", "level": 20, "part": 1, "dot_per_minute": {"chaos": 5635}, "decay_per_minute": 2817,
       "spell_modifiers_apply": True}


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
    s = {"schema": sd.SCHEMA, "rows": [{"effect_id": "A", "level": 1, "part": 1, "dot_per_minute": {"chaos": 117},
                                       "decay_per_minute": 58, "spell_modifiers_apply": True}]}
    assert sd.load(s, sd.content_hash(s))[("A", 1, 1)]["dot_per_minute"] == {"chaos": 117}
    for bad in ({**s, "schema": "x"}, {**s, "rows": s["rows"] * 2}):
        with pytest.raises(ValueError):
            sd.load(bad, sd.content_hash(bad))
    broken = {**s, "rows": [{**s["rows"][0], "decay_per_minute": 1.5}]}
    with pytest.raises(ValueError, match="malformed"):
        sd.load(broken, sd.content_hash(broken))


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
