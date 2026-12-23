"""Shock, chill, freeze and electrocute (#344). Synthetic snapshots; the expected value of every test is stated in it."""
import math
import random
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
from test_client_score import ALL_V3, attack_engine, bare, build  # noqa: E402

from pob2opt.catalog import elemental_ailments as cat  # noqa: E402
from pob2opt.combat import consume, elemental as em  # noqa: E402
from pob2opt.combat import elemental_taken as et  # noqa: E402
from pob2opt.combat import hit_share as hs  # noqa: E402
from pob2opt.combat import poise_bar as pb  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

POPUPS = {
    "Shock": "Shock is an [Ailments|Ailment] that causes targets to take 20% increased damage, and lasts 4 seconds on players or 8 "
             "seconds on non-players by default.\r\n\r\nBy default a [Hit] has 1% chance to Shock for every 4% of the target's "
             "[AilmentThreshold|Ailment Threshold] dealt.",
    "Chill": "Chill is an [Ailments|Ailment] that [Slow|Slows] the afflicted target, and lasts 2 seconds on players or 8 seconds on "
             "non-players by default. Chill Magnitude depends on the Chilling damage dealt, with a minimum of 30% and a default "
             "maximum of 50%.",
    "Freeze": "Freeze is an [Ailments|Ailment] that causes targets to be unable to move or act. By default, Freeze lasts 4 seconds on "
              "non-players and 2 seconds on players.\r\n\r\nBy default, Freeze can be [Consume|Consumed] 1 additional time from "
              "[Rarity|Rare] enemies before being removed, or 2 additional times from [Rarity|Unique] enemies.",
    "Electrocute": "Electrocution is an [Ailments|Ailment] that interrupts the target's actions, and lasts 5 seconds by default.\r\n\r\n"
                   "By default, Electrocution can be [Consume|Consumed] 1 additional time from [Rarity|Rare] enemies before being "
                   "removed, or 2 additional times from [Rarity|Unique] enemies.",
    "Frozen": "A Frozen target cannot move or act.",
    "Drenched": "Drenched is a [Debuff] that makes hits against the affected target have 50% more chance to [Shock] and 25% more "
                "[Freeze] buildup.",
    "PrimedFreeze": "Normal enemies are Primed for [Freeze] when they have at least 40% Freeze buildup. Magic enemies are instead "
                    "Primed at 50% buildup, Rare at 60%, and Unique at 70%.",
    "PrimedElectrocution": "Normal enemies are Primed for [Electrocute|Electrocution] when they have at least 40% Electrocution "
                           "buildup. Magic enemies are instead Primed at 50% buildup, Rare at 60%, and Unique at 70%.",
    "AilmentThreshold": "x", "AilmentApplication": "x",
    "ElectrifiedImpale": "Electrified Impales cause an explosion that deals unscalable [Lightning] damage equal to 40% of the stored "
                         "damage to the target.",
    "Slow": "Higher [Rarity] enemies are less affected by Slows: 15% less Slow effect on Magic monsters 30% less Slow effect on Rare monsters "
            "50% less Slow effect on Unique monsters. Additionally, Slows have 10% less effect on all monsters for each player in the area "
            "beyond the first and monsters cannot be slowed below 25% of their base speed.",
    "Consume": "Consuming a [Debuff] on an enemy causes the enemy to be immune to that [Debuff] for 1 second.",
    "Jolt": "Each Jolt increases [Lightning] Damage taken by the target by 5%.",
    "Debuff": "Unless otherwise stated, Debuffs of the same type do not stack, only the copy with the strongest effect applies.",
}
CONSTANTS = {"ShockChanceMultiplier": (25, 1), "MiscAilmentChanceMultiplier": (25, 1), "AilmentChanceExponent": (1, 1),
             "BaseShockMagnitude": (20, 1), "ChillEffectMultiplier": (100, 1), "ChillMaxEffect": (50, 1),
             "DrenchedShockChanceMultiplier": (50, 1), "DrenchedFreezeBuildupMultiplier": (25, 1), "BaseChillDuration": (8, 1),
             "BaseChillDurationPlayer": (2, 1), "BaseShockDuration": (8, 1), "BaseShockDurationPlayer": (4, 1),
             "FreezeDuration": (4000, 1000), "FreezeDurationPlayer": (2000, 1000), "FreezeDamageScale": (210, 100),
             "FreezeDamageScalePlayer": (200, 100), "FreezeThresholdModifier": (500, 1), "FreezeModifierDuration": (14000, 1000),
             "ElectrocuteDuration": (5000, 1), "ElectrocuteDurationPlayer": (2000, 1), "ElectrocuteDamageScale": (170, 100),
             "ElectrocuteThresholdModifier": (500, 1), "ElectrocuteModifierDuration": (15000, 1000),
             "ElectrifiedImpaleAOEMoreElectrocutionBuildup": (800, 1), "PlayerAilmentThresholdLifeFactor": (50, 100)}
BUFFS = {b: {"merge_mode": 13, "buff_limit": 0, "description": "", "stats": [], "count_stats": [], "condition_stats": []}
         for b in cat.BUFFS}
CSD = "\n".join(f"\t1 {s}\n\t\tdescription\n\t\t1 \"text of {s}\"" for s in cat.STATS)
THRESHOLD, POISE = 10000, 20000
OT = {"monster": {"poise_decay_delay_ms": 8000, "poise_decay_%_per_second": 5, cat.PLAYERS_STAT: 50},
      "character": {"poise_decay_delay_ms": 2000, "poise_decay_%_per_second": 50}}
RARITY, PLAYERS = {"magic": 26, "rare": 125, "unique": 500}, {"magic": 10, "rare": 30, "unique": 85}
IDS = [*cat.STATS, *cat.OT_DECAY, cat.PLAYERS_STAT, cat.RARITY_STAT]


def snap(**over):
    popups = {**POPUPS, **over.pop("popups", {})}
    constants = {**CONSTANTS, **over.pop("constants", {})}
    return cat.build(constants, popups, BUFFS, [THRESHOLD] * 100, [POISE] * 100, IDS, CSD, ot=OT, rarity=RARITY, players=PLAYERS, **over)


def freeze(snapshot, inp, h, scenario):
    return em.buildup(snapshot, inp, h, scenario)[0]


def electrocute(snapshot, inp, h, scenario):
    return em.buildup(snapshot, inp, h, scenario)[1]


SNAP = snap()


def near(got, want, rel=0.01):
    return float(got) == pytest.approx(float(want), rel=rel)


def hit(ranges, crit=0, mult=2, hit_chance=1, rate=1):
    return em.HitInput(tuple((t, F(lo), F(hi)) for t, lo, hi in ranges), F(mult), F(crit), F(hit_chance), F(rate))


def read(*rows, source="amulet", **ctx):
    return em.read_stats([(source, s, v) for s, v in rows], em.Context(**ctx))


def exact(**k):
    """A scenario without the one byte share, so the expected values are the plain formulas. The byte has its own tests."""
    return em.Scenario(**{"share_rounding": "exact", **k})


SC = exact(enemy_level=82)
LIGHTNING, COLD = hit([("lightning", 100, 100)]), hit([("cold", 1000, 1000)])


# ---------------------------------------------------------------- the snapshot

def test_the_snapshot_parses_the_popups_and_checks_them_against_the_constants():
    r = SNAP["rules"]
    assert (r["shock_percent"], r["shock_duration_other"], r["chill_minimum_percent"], r["chill_maximum_percent"]) == (20, 8, 30, 50)
    assert (r["freeze_duration_other"], r["electrocute_duration"], r["electrified_explosion_percent"]) == (4, 5, 40)
    assert r["primed_percent"]["PrimedFreeze"] == [40, 50, 60, 70] and r["freeze_extra_consumes_unique"] == 2
    assert SNAP["constants"]["FreezeDamageScale"] == 2.1 and SNAP["constants"]["ElectrocuteDuration"] == 5000
    for const in ("BaseShockMagnitude", "ChillMaxEffect", "FreezeDuration", "DrenchedFreezeBuildupMultiplier"):
        with pytest.raises(ValueError, match="differs from the constant"):
            snap(constants={const: (CONSTANTS[const][0] * 3, CONSTANTS[const][1])})
    with pytest.raises(ValueError, match="differs from the constant"):
        snap(constants={"ElectrocuteDuration": (4000, 1)})
    with pytest.raises(ValueError, match="shock chance share"):
        snap(constants={"ShockChanceMultiplier": (20, 1)})
    with pytest.raises(ValueError, match="lacks shock magnitude"):
        snap(popups={"Shock": "Shock lasts 4 seconds on players or 8 seconds on non-players. 1% chance to Shock for every 4% of the target's"})
    with pytest.raises(ValueError, match="strongest-only"):
        snap(popups={"Debuff": "Debuffs stack."})
    with pytest.raises(ValueError, match="stats missing"):
        cat.build(CONSTANTS, POPUPS, BUFFS, [1], [1], ["shock_chance_+%"], CSD, ot=OT, rarity=RARITY, players=PLAYERS)


def test_the_electrocute_constant_is_milliseconds_and_the_freeze_constant_seconds_with_a_divisor():
    assert SNAP["constants"]["ElectrocuteDuration"] // 1000 == 5 and SNAP["constants"]["FreezeDuration"] == 4
    with pytest.raises(ValueError, match="whole seconds"):
        snap(constants={"ElectrocuteDuration": (5500, 1)})


def test_the_vocabulary_is_in_the_snapshot_and_the_unmodelled_stats_are_reported_with_their_reason():
    assert set(SNAP["stats"]) == set(cat.STATS) and set(cat.VOCAB) < set(cat.STATS)
    inp = read(("freeze_buildup_+%_if_chilled", 1), ("shock_effect_+%", 10))
    assert [r[1] for r in inp.consumed] == ["shock_effect_+%"]
    assert [r[1] for r in inp.skipped] == ["freeze_buildup_+%_if_chilled"]


# ---------------------------------------------------------------- shock

def test_shock_chance_is_one_percent_per_four_percent_of_the_threshold_dealt():
    e = em.shock(SNAP, read(("all_damage_can_shock", 1)), hit([("physical", 100, 100)]), SC)
    assert e["chance_on_hit"] == F(100 * 25, THRESHOLD) == F(1, 4) and e["chance_per_hit"] == F(1, 400)
    e = em.shock(SNAP, read(), LIGHTNING, SC)
    assert e["chance_on_hit"] == F(1, 4) and e["chance_on_crit"] == F(1, 2)   # the fixture crit multiplier is 2
    e = em.shock(SNAP, read(), hit([("lightning", 100, 100)], crit=F(1, 2), mult=3), SC)
    assert e["chance_on_hit"] == F(1, 4) and e["chance_on_crit"] == F(3, 4) and e["chance_per_hit"] == F(1, 200)
    # a threshold increase divides it
    e = em.shock(SNAP, read(), LIGHTNING, exact(enemy_level=82, threshold_inc=(("rare", 100),)))
    assert e["chance_on_hit"] == F(1, 8)


def test_shock_chance_adds_the_base_then_the_increases_and_is_capped_and_drenched_is_more():
    inp = read(("base_chance_to_shock_%", 10), ("shock_chance_+%", 20), ("ailment_chance_+%", 30))
    e = em.shock(SNAP, inp, LIGHTNING, SC)
    assert e["chance_on_hit"] == (F(1, 4) + 10) * F(150, 100)
    assert em.shock(SNAP, read(("base_chance_to_shock_%", 90)), hit([("lightning", 10 ** 6, 10 ** 6)]), SC)["chance_on_hit"] == 100
    d = em.shock(SNAP, read(), LIGHTNING, exact(enemy_level=82, drenched=True))
    assert d["chance_on_hit"] == F(1, 4) * F(3, 2)
    assert em.shock(SNAP, read(("always_shock", 1)), hit([("fire", 1, 1)]), SC)["chance_per_hit"] == 1


def test_shock_magnitude_duration_and_the_damage_taken_multiplier():
    e = em.shock(SNAP, read(("always_shock", 1)), LIGHTNING, SC)
    assert e["magnitude_percent"] == 20 and e["duration_s"] == 8 and e["uptime"] == 1
    assert e["damage_taken_multiplier"] == F(12, 10)
    e = em.shock(SNAP, read(("always_shock", 1), ("shock_effect_+%", 25), ("non_damaging_ailment_effect_+%", 25),
                            ("shock_duration_+%", 50)), LIGHTNING, SC)
    assert e["magnitude_percent"] == 30 and e["duration_s"] == 12
    # a minimum above the computed magnitude wins
    e = em.shock(SNAP, read(("always_shock", 1), ("shock_minimum_damage_taken_increase_%", 35)), LIGHTNING, SC)
    assert e["magnitude_percent"] == 35
    # not always: the share of time is 1 - (1 - p) ^ hits in one duration
    e = em.shock(SNAP, read(), LIGHTNING, SC)
    assert float(e["uptime"]) == pytest.approx(1 - (1 - 1 / 400) ** 8, abs=1e-12)
    assert float(e["damage_taken_multiplier"]) == pytest.approx(1 + 0.2 * (1 - (1 - 1 / 400) ** 8), abs=1e-12)
    assert em.shock(SNAP, read(), hit([("fire", 100, 100)]), SC)["applies"] is False


def test_the_level_is_required_and_checked():
    with pytest.raises(ValueError, match="enemy level"):
        em.shock(SNAP, read(), LIGHTNING, exact())
    with pytest.raises(ValueError, match="enemy level"):
        freeze(SNAP, read(), COLD, exact(enemy_level=101))


# ---------------------------------------------------------------- chill

def test_chill_magnitude_is_the_damage_over_the_threshold_between_the_minimum_and_the_maximum():
    def mag(cold, *rows, crit=0):
        return em.chill(SNAP, read(*rows), hit([("cold", cold, cold)], crit=crit), SC)
    assert mag(4000)["magnitude_percent"] == 40 and mag(4000)["action_speed_factor"] == F(6, 10)
    assert mag(9000)["magnitude_percent"] == 50          # the default maximum
    e = mag(2000)                                        # 20 percent is below the minimum of 30: ignored
    assert e["applies"] is False and e["action_speed_factor"] == 1
    assert mag(2000, ("chill_minimum_slow_%", 30))["magnitude_percent"] == 30   # "always reduce Action Speed by at least"
    assert mag(2000, ("chill_effect_+%", 100))["magnitude_percent"] == 40
    assert mag(4000, ("non_damaging_ailment_effect_+%", 25), ("chill_effect_+%", 25))["magnitude_percent"] == 50
    assert mag(1000, ("chill_duration_+%", 50), ("chill_minimum_slow_%", 30))["duration_s"] == 12
    assert em.chill(SNAP, read(), hit([("fire", 4000, 4000)]), SC)["reason"] == "no cold damage"
    assert em.chill(SNAP, read(("fire_damage_can_chill", 1)), hit([("fire", 4000, 4000)]), SC)["applies"]


def test_chill_takes_the_strongest_instance_over_the_hits_of_one_duration():
    # half of the hits crit at three times the damage: 25 percent (ignored) on a normal hit, 75 capped to 50 on a crit
    e = em.chill(SNAP, read(), hit([("cold", 2500, 2500)], crit=F(1, 2), mult=3), SC)
    assert e["magnitude_on_hit"] == 0 and e["magnitude_on_crit"] == 50
    assert e["uptime"] == 1 - F(1, 2) ** 8 and e["magnitude_percent"] == 50 * (1 - F(1, 2) ** 8)
    # the average over the strongest present: two classes
    two = em.strongest([(F(1, 2), F(50)), (F(1, 2), F(30))], F(1))
    assert two["uptime"] == 1 and two["first"] == F(50, 2) + F(30, 2) == two["both"] and two["product"] == 0
    assert not any(em.strongest([], F(8)).values()) and not any(em.strongest([(F(1, 2), F(5))], F(0)).values())
    # a hit every two durations is on the enemy half of the time
    assert em.strongest([(F(1), F(40))], F(1, 2)) == {"uptime": F(1, 2), "first": 20, "both": 20, "product": 0}


# ---------------------------------------------------------------- freeze

def test_freeze_buildup_is_the_scale_times_the_damage_over_the_poise_threshold():
    e = freeze(SNAP, read(), COLD, SC)
    assert e["buildup_per_hit_percent"] == F(21, 10) / POISE * 100 * 1000 == F(21, 2)
    assert e["time_to_fill_s"] == 10 and e["duration_s"] == 4 and e["threshold_modifier_percent"] == 500 and e["threshold_modifier_s"] == 14
    # Steady state: 4 s frozen, then 10 hits at a sixth of 10.5 percent (4 s to 13 s after the trigger; the modifier ends at 14 s): 17.5.
    # 82.5 / 10.5 = 7.9, so 8 full hits, the last between 21 s and 22 s, as the hits have no fixed phase to the thaw.
    assert near(e["cycle_s"], 21.5) and near(e["downtime"], 4 / 21.5) and near(e["events_per_s"], 1 / 21.5)
    assert e["primed_at_percent"] == [40, 50, 60, 70] and e["consumes_extra"] == {"rare": 1, "unique": 2}


def test_freeze_buildup_increases_come_from_its_stat_and_the_elemental_ailment_application_stat():
    inp = read(("hit_damage_freeze_multiplier_+%", 50), ("elemental_ailment_chance_+%", 10), ("ailment_chance_+%", 70),
               ("freeze_duration_+%", 50), ("chill_and_freeze_duration_+%", 50), ("active_skill_hit_damage_freeze_multiplier_+%_final", 50))
    e = freeze(SNAP, inp, COLD, SC)
    assert e["increased_percent"] == 60 and e["more_factor"] == F(3, 2)   # the chance to inflict Ailments is not in the client's sum
    assert e["buildup_per_hit_percent"] == F(21, 2) * F(16, 10) * F(3, 2)
    assert e["duration_s"] == 8 and e["time_to_fill_s"] == 4
    d = freeze(SNAP, read(), COLD, exact(enemy_level=82, drenched=True))
    assert d["buildup_per_hit_percent"] == F(21, 2) * F(5, 4) and d["time_to_fill_s"] == 8
    assert freeze(SNAP, read(), hit([("fire", 10, 10)]), SC)["downtime"] == 0
    assert read(("freeze_buildup_+%_if_chilled", 20)).skipped[0][1] == "freeze_buildup_+%_if_chilled"


def test_a_freeze_is_harder_on_higher_rarities_and_with_more_players():
    def bar(**kw):
        return freeze(SNAP, read(), COLD, exact(enemy_level=82, **kw))["poise_threshold"]
    assert (bar(), bar(rarity="magic"), bar(rarity="rare"), bar(rarity="unique")) == (POISE, 25200, 45000, 120000)
    assert bar(rarity="unique", poise_percent=938) == 120000 * F(938, 100)
    with pytest.raises(ValueError, match="poise_percent"):
        bar(poise_percent=0)
    assert bar(players=3) == POISE * 2 and bar(rarity="rare", players=2) == 45000 * F(180, 100)


def test_a_slow_hit_rate_loses_buildup_to_the_decay():
    slow = hit([("cold", 1000, 1000)], rate=F(1, 9))   # a hit each 9 s: 1 s past the delay, 5 percent lost, 5.5 net after the first
    e = freeze(SNAP, read(), slow, SC)
    assert e["decay_per_interval_percent"] == 5 and e["time_to_fill_s"] == 9 * 18   # 10.5 + 17 x 5.5 = 104
    e = freeze(SNAP, read(), hit([("cold", 1000, 1000)], rate=F(1, 11)), SC)    # 15 percent lost: never full
    assert e["applies"] is False and e["reason"] == em.NEVER_FULL and e["events_per_s"] == 0


def test_a_chance_to_freeze_freezes_outright():
    e = freeze(SNAP, read(("base_chance_to_freeze_%", 100)), hit([("fire", 1, 1)]), SC)
    assert near(e["cycle_s"], 4.5) and near(e["downtime"], 4 / 4.5)   # frozen again by the first hit after the thaw, whatever the modifier
    e = freeze(SNAP, read(("base_chance_to_freeze_%", 10)), hit([("fire", 1, 1)]), SC)
    assert near(e["cycle_s"], 13.5, 0.03)                        # hits from 4 s on, one in ten on average


def test_a_stat_that_forbids_an_ailment_stops_it_and_counts_as_read():
    inp = read(("never_freeze_or_chill", 1), ("never_shock", 1))
    big = hit([("cold", 9000, 9000), ("lightning", 9000, 9000)])
    fr, _, down = em.buildup(SNAP, inp, big, SC)
    res = {"shock": em.shock(SNAP, inp, big, SC), "chill": em.chill(SNAP, inp, big, SC), "freeze": fr}
    assert not any(v["applies"] for v in res.values()) and down == 0 and em.applied(res) == {"shock", "chill", "freeze"}
    assert res["shock"]["damage_taken_multiplier"] == 1 and res["chill"]["action_speed_factor"] == 1
    assert len(em.used(inp, em.applied(res))[0]) == 2


def test_the_mitigated_damage_feeds_the_ailments_when_it_is_given():
    dealt = ({"cold": F(500)}, {"cold": F(1500)})
    e = em.buildup(SNAP, read(), COLD, SC, dealt)[0]
    assert e["buildup_per_hit_percent"] == F(21, 4)
    c = em.chill(SNAP, read(), hit([("cold", 9000, 9000)]), SC, ({"cold": F(4000)}, {"cold": F(4000)}))
    assert c["magnitude_percent"] == 40
    assert em.shock(SNAP, read(), LIGHTNING, SC, ({"lightning": F(50)}, {"lightning": F(50)}))["chance_on_hit"] == F(1, 8)


# ---------------------------------------------------------------- scopes, finals, the skill's own stats

def test_scoped_stats_need_their_hit_and_conditions_need_to_be_declared():
    def inc(stat, role="chance_inc", a="shock", **ctx):
        return getattr(read((stat, 20), **ctx), role)[a]
    assert inc("projectile_ailment_chance_+%") == 0 and inc("projectile_ailment_chance_+%", projectile=True) == 20
    one = "one_handed_attack_ailment_chance_+%"
    assert inc(one, attack=True, weapon_class="Spear") == inc(one, attack=True, weapon_class="One Hand Mace") == 20
    assert inc(one, attack=True, weapon_class="Bow") == inc(one, weapon_class="Spear") == 0
    fr = "quarterstaff_hit_damage_freeze_multiplier_+%"
    assert inc(fr, "buildup_inc", "freeze", attack=True, weapon_class="Warstaff") == 20 and inc(fr, "buildup_inc", "freeze") == 0
    assert inc("fragment_skill_hit_damage_freeze_multiplier_+%", "buildup_inc", "freeze", fragment=True) == 20
    assert inc("ailment_chance_+%_vs_rare_or_unique_enemy", rarity="rare") == 20 and inc("ailment_chance_+%_vs_rare_or_unique_enemy") == 0
    assert inc("ailment_duration_+%_vs_exposed", "duration_inc", conditions=frozenset({"enemy_exposed"})) == 20
    assert read(("ailment_duration_+%_vs_exposed", 20)).skipped[0][3] == "condition not declared: enemy_exposed"
    local = [("item:Weapon 1:x", "local_hits_with_this_weapon_shock_as_though_damage_+%_final", 300)]
    e = em.shock(SNAP, em.read_stats(local, em.Context(attack=True)), LIGHTNING, SC)
    assert e["chance_on_hit"] == 1 and em.read_stats(local).skipped   # 300 percent more damage: 4 times the 0.25


def test_finals_multiply_and_a_critical_hit_can_have_a_stronger_ailment():
    e = em.shock(SNAP, read(("always_shock", 1), ("ailment_effect_+%", 10), ("active_skill_shock_effect_+%_final", 50)), LIGHTNING, SC)
    assert e["magnitude_percent"] == 20 * F(11, 10) * F(3, 2)
    assert em.shock(SNAP, read(("active_skill_shock_chance_+%_final", -100)), LIGHTNING, SC)["reason"] == "no chance to inflict"
    e = em.shock(SNAP, read(("always_shock", 1), ("non_damaging_ailment_effect_+%_with_critical_strikes", 50)),
                 hit([("lightning", 100, 100)], crit=F(1, 2)), SC)
    # 8 hits in one duration: at least one crit (30 percent) with chance 1 - 1/256, else 20
    assert (e["magnitude_on_hit"], e["magnitude_on_crit"]) == (20, 30) and e["magnitude_percent"] == 30 - F(10, 256)
    e = em.chill(SNAP, read(("active_skill_chill_effect_+%_final", 25)), hit([("cold", 3000, 3000)]), SC)
    assert e["magnitude_percent"] == F(75, 2)


def test_the_skills_own_ailment_stats_are_found_by_effect_level_and_part():
    s = snap(skills=[["Icy", 20, 1, {"never_shock": 1, "active_skill_hit_damage_freeze_multiplier_+%_final": 50}], ["Icy", 20, 2, {"always_shock": 1}]])
    assert em.skill_stats(s, "Icy", 20) == [("skill:Icy", "active_skill_hit_damage_freeze_multiplier_+%_final", 50), ("skill:Icy", "never_shock", 1)]
    assert em.skill_stats(s, "Icy", 20, 2) == [("skill:Icy", "always_shock", 1)] and em.skill_stats(s, "Icy", 19) == []


def test_skill_rows_reads_the_stat_sets(monkeypatch):
    held = {(1, 1): [("never_shock", 1)], (2, 2): [("base_chance_to_freeze_%", 5), ("base_chance_to_freeze_%", 5)], (3, 3): []}
    monkeypatch.setattr(cat, "_stat_ids", lambda tables: [])
    monkeypatch.setattr(cat, "_hits", lambda tables, ids, a, b, pattern: [x for x in held[a, b] if pattern.match(x[0])])
    lv = [{"effect_id": "A", "level": 1, "set_row": 1, "stat_level_row": 1}, {"effect_id": "B", "level": 1, "set_row": 3, "stat_level_row": 3}]
    parts = [{"effect_id": "A", "level": 1, "part": 2, "set_row": 2, "stat_level_row": 2}]
    assert cat.skill_rows({}, lv, parts) == [["A", 1, 1, {"never_shock": 1}], ["A", 1, 2, {"base_chance_to_freeze_%": 10, "never_shock": 1}]]


def test_the_poise_threshold_is_the_bar_not_the_ailment_threshold():
    e = freeze(SNAP, read(), COLD, SC)
    s = snap()
    s["poise_threshold"] = [40000] * 100
    assert freeze(s, read(), COLD, SC)["buildup_per_hit_percent"] == e["buildup_per_hit_percent"] / 2
    s["ailment_threshold"] = [1] * 100
    assert freeze(s, read(), COLD, SC)["buildup_per_hit_percent"] == e["buildup_per_hit_percent"] / 2
    assert freeze(SNAP, read(), COLD, exact(enemy_level=82, threshold_inc=(("boss", 100),)))["poise_threshold"] == 2 * POISE


def test_freeze_with_crits_uses_the_mean_buildup_per_hit():
    e = freeze(SNAP, read(), hit([("cold", 1000, 1000)], crit=F(1, 2), mult=3), SC)
    assert e["buildup_per_hit_percent"] == F(21, 2) * 2 and e["buildup_on_crit_percent"] == F(21, 2) * 3


# ---------------------------------------------------------------- electrocute

def test_electrocute_needs_the_damage_to_be_allowed_to_build_it():
    assert electrocute(SNAP, read(), LIGHTNING, SC)["reason"].startswith("no lightning damage allowed")
    e = electrocute(SNAP, read(("base_lightning_damage_can_electrocute", 1)), hit([("lightning", 1000, 1000)]), SC)
    assert e["buildup_per_hit_percent"] == F(17, 10) / POISE * 100 * 1000 == F(17, 2)
    assert e["time_to_fill_s"] == 12 and e["duration_s"] == 4 and e["threshold_modifier_s"] == 15
    # 4 s held, 11 hits at a sixth (4 s to 15 s): 15.58, then 10 full ones (84.42 / 8.5 = 9.9), the last between 24 s and 25 s
    assert near(e["cycle_s"], 24.5) and near(e["downtime"], 4 / 24.5)
    only_fire = electrocute(SNAP, read(("base_lightning_damage_can_electrocute", 1)), hit([("fire", 1000, 1000)]), SC)
    assert only_fire["applies"] is False
    allp = electrocute(SNAP, read(("all_damage_can_electrocute", 1)), hit([("fire", 1000, 1000)]), SC)
    assert allp["applies"] and allp["buildup_per_hit_percent"] == F(17, 2)


def test_electrocute_duration_buildup_increase_and_the_damage_electrocuted_enemies_take():
    inp = read(("all_damage_can_electrocute", 1), ("hit_damage_electrocute_multiplier_+%", 100), ("electrocute_duration_+%", 20),
               ("electrocuted_enemy_damage_taken_+%", 10))
    e = electrocute(SNAP, inp, hit([("lightning", 1000, 1000)]), SC)
    assert e["buildup_per_hit_percent"] == F(17, 2) * 2 and e["time_to_fill_s"] == 6 and e["duration_s"] == F(24, 5)
    # 4.8 s held, 10 hits at a sixth before 15 s (11 when the first comes within 0.2 s), then 5 full ones: 19.3 s, one time in five 20.3 s
    assert near(e["cycle_s"], 19.5) and near(e["damage_taken_percent"], 4.8 / 19.5 * 10)
    assert electrocute(SNAP, read(("electrocuted_enemy_damage_taken_+%", 10)), LIGHTNING, SC)["damage_taken_percent"] == 0


def test_the_electrified_impale_explosion_builds_800_percent_more_electrocution():
    scen = exact(enemy_level=82, impale_explosions=(("stored 1000", 1000, 1),))
    e = electrocute(SNAP, read(), hit([("fire", 1, 1)]), scen)
    # 40 percent of 1000 stored = 400 damage, 1.7 / 20000 * 100 percent per damage, 9 times (800 percent more)
    assert e["explosions"][0]["damage"] == 400 and e["explosions"][0]["buildup_percent"] == F(17, 10) / POISE * 100 * 400 * 9
    assert e["buildup_per_second_percent"] == F(153, 5) and e["time_to_fill_s"] == 4   # 30.6 percent an explosion: 4 of them
    # half of the events are explosions, half are hits that build nothing here
    rate = brute([pb.Bar("electrocute", F(4), F(500), F(15), ((F(1), F(0), F(0)), (F(1, 2), F(153, 5), F(0)))[1:])], F(1, 2))[0]["electrocute"]
    assert near(e["events_per_s"], rate, 0.03)
    # hits add to it
    both = electrocute(SNAP, read(("all_damage_can_electrocute", 1)), hit([("fire", 1000, 1000)]), scen)
    assert both["buildup_per_second_percent"] == e["buildup_per_second_percent"] + F(17, 2)


# ---------------------------------------------------------------- the effects

def test_the_effects_combine_damage_taken_action_speed_and_downtime():
    sh = em.shock(SNAP, read(("always_shock", 1)), LIGHTNING, SC)
    ch = em.chill(SNAP, read(), hit([("cold", 4000, 4000)]), SC)
    both = read(("base_lightning_damage_can_electrocute", 1), ("electrocuted_enemy_damage_taken_+%", 10),
                ("frozen_monsters_take_increased_damage", 20))
    fr, el, down = em.buildup(SNAP, both, hit([("cold", 1000, 1000), ("lightning", 1000, 1000)]), SC)
    assert max(fr["downtime"], el["downtime"]) < down <= fr["downtime"] + el["downtime"]
    eff = em.combine(sh, ch, fr, el, down)
    assert eff["damage_taken_multiplier"] == 1 + (20 + fr["downtime"] * 20 + el["downtime"] * 10) / 100   # increases add up
    assert eff["enemy_action_speed"] == F(6, 10) and eff["enemy_downtime"] == down
    assert eff["enemy_output_factor"] == (1 - down) * F(6, 10)
    hot = hit([("fire", 1, 1)])
    fr, el, down = em.buildup(SNAP, read(), hot, SC)
    none = em.combine(em.shock(SNAP, read(), hot, SC), em.chill(SNAP, read(), hot, SC), fr, el, down)
    assert none["damage_taken_multiplier"] == 1 and none["enemy_output_factor"] == 1
    ch = em.chill(SNAP, read(("enemies_chilled_by_hits_take_damage_increased_by_chill_effect", 1)), hit([("cold", 4000, 4000)]), SC)
    assert em.combine(sh, ch, fr, el, down)["damage_taken_multiplier"] == 1 + F(20 + 40, 100)


def test_a_stat_that_feeds_an_ailment_that_is_not_inflicted_is_not_counted_read():
    inp = read(("shock_effect_+%", 10), ("chill_effect_+%", 10), ("hit_damage_freeze_multiplier_+%", 10),
               ("non_damaging_ailment_effect_+%", 5))
    keep, drop = em.used(inp, {"shock"})
    assert [r[1] for r in keep] == ["shock_effect_+%", "non_damaging_ailment_effect_+%"]
    assert [(r[1], r[3]) for r in drop] == [("chill_effect_+%", "feeds chill: not inflicted"),
                                            ("hit_damage_freeze_multiplier_+%", "feeds freeze: not inflicted")]


# ---------------------------------------------------------------- the scorer

def scorer(snapshot=SNAP, **kw):
    engine, costs = attack_engine(ALL_V3, "v3")
    sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, **kw)
    sc.elemental = snapshot
    return sc


def stats(*rows):
    return tuple(("declared", s, v) for s, v in rows)


def test_the_hit_is_unchanged_and_the_damage_is_the_hit_times_the_damage_taken_multiplier():
    sc = scorer()
    b = build()
    plain = sc.score(b, bare())
    # the fixture skill deals 15 to 30 physical, 5 percent crit, two uses a second
    out = sc.score_elemental(b, bare(), exact(enemy_level=82, stats=stats(("all_damage_can_shock", 1), ("always_shock", 1),
                                                                                ("shock_effect_+%", 50))))
    assert out.status == "scored" and out.community.digest == plain.digest and out.hit_dps == plain.dps
    assert out.rule == cs.RULE + "+elemental" and set(k for k, v in out.ailments.items() if v["applies"]) == {"shock"}
    assert out.effects["damage_taken_multiplier"] == F(13, 10) and out.taken["player_output_factor"] < 1
    assert out.dps == plain.dps * F(13, 10) * out.taken["player_output_factor"]   # the fixture enemy also chills and freezes the player
    assert out.digest and out.as_dict()["schema"] == "evaluation.elemental_score/3"
    assert scorer().score(b, bare()).digest == plain.digest   # the score of a scorer with the snapshot is the same score
    assert [r[1] for r in out.consumed] == ["all_damage_can_shock", "always_shock", "shock_effect_+%"] or len(out.consumed) == 3


def test_freeze_and_electrocute_downtime_scale_the_enemy_hit_rate_in_the_survival_numbers():
    sc = scorer()
    b = build()
    plain = sc.score(b, bare())
    out = sc.score_elemental(b, bare(), exact(enemy_level=82, stats=stats(("all_damage_can_freeze", 1), ("physical_damage_can_chill", 1),
                                                                                ("hit_damage_freeze_multiplier_+%", 4000))))
    assert out.status == "scored" and out.effects["enemy_downtime"] > 0 and out.effects["enemy_output_factor"] < 1
    if plain.survival is not None:
        assert out.survival["enemy_hit_rate"] == pytest.approx(bare().hit.hit_rate * float(out.effects["enemy_output_factor"]))
        assert out.survival["time_to_death"] >= plain.survival["time_to_death"]
        assert out.survival["community_time_to_death"] == plain.survival["time_to_death"]


def test_a_consuming_hit_raises_the_dps_and_not_the_community_score():
    sc, eat = scorer(), ("active_skill_consume_enemy_freeze_to_gain_damage_+%_final", 200)
    free = stats(("base_cannot_be_chilled_or_frozen", 1), ("base_cannot_be_shocked", 1))
    on = exact(enemy_level=82, stats=free + stats(eat), supplied=(("freeze", F(1, 10)),))
    out, none = sc.score_elemental(build(), bare(), on), sc.score_elemental(build(), bare(), exact(enemy_level=82, stats=free))
    assert out.community.digest == none.community.digest and none.dps == none.hit_dps
    assert out.dps == out.hit_dps * out.effects["consume_damage_multiplier"] == out.hit_dps * F(11, 10)   # a Freeze in 20 hits, 200 percent more
    assert eat[0] in [r[1] for r in out.consumed]


def test_the_stats_of_runes_and_cores_are_read_once(monkeypatch):
    """`raw_stats` holds no socketed stats: they come from the rows of the hit model, and from those it has no row for."""
    sc, base = scorer(), stats(("all_damage_can_shock", 1), ("always_shock", 1))
    real, plain = sc.replay.modifier_rows, sc.score_elemental(build(), bare(), exact(enemy_level=82, stats=base))
    left = [("item:Ring 1:socket0:core", "shock_effect_+%", 50), ("item:Ring 1:mod", "shock_effect_+%", 70)]   # the second is an item's own mod
    monkeypatch.setattr(sc.replay, "modifier_rows", lambda r: (*real(r)[:2], left))
    out = sc.score_elemental(build(), bare(), exact(enemy_level=82, stats=base))
    assert plain.effects["damage_taken_multiplier"] == F(12, 10) and out.effects["damage_taken_multiplier"] == F(13, 10)
    assert [r for r in out.consumed if r[1] == "shock_effect_+%"] == [left[0]]


def test_two_weapons_that_alternate_are_refused_with_a_reason(monkeypatch):
    sc = scorer()
    monkeypatch.setattr(sc, "_score", lambda b, e, probe=None: scorer().score(build(), e))
    out = sc.score_elemental(replace(build(), hands=("Weapon 1", "Weapon 2")), bare(), exact(enemy_level=82))
    assert out.status == "refused" and "Build.hands" in out.reasons[0]


def states_of(sc, rows, scenario=None):
    """The enemy states `score_uptime` uses, for a build with `rows`."""
    b, probe = replace(build(), enemy_level=82, extra_stats=rows), {}
    return sc._enemy_states(b, bare(), sc._score(b, bare(), probe), probe, [], {}, scenario)


def test_the_uptime_score_and_the_elemental_score_read_the_same_stats(monkeypatch):
    """Nodes and items, the declared rows of the scenario, and the runes and cores."""
    from pob2opt.combat.uptime import Scenario
    sc, base = scorer(), stats(("all_damage_can_freeze", 1), ("hit_damage_freeze_multiplier_+%", 4000))
    real = sc.replay.modifier_rows
    seen = [states_of(sc, base)["freeze"]["uptime"], states_of(sc, base, Scenario(stats=(("freeze_duration_+%", 50, "x"),)))["freeze"]["uptime"]]
    monkeypatch.setattr(sc.replay, "modifier_rows", lambda r: (*real(r)[:2], [("item:Ring 1:socket0:core", "freeze_duration_+%", 50)]))
    seen.append(states_of(sc, base)["freeze"]["uptime"])
    score = sc.score_elemental(replace(build(), extra_stats=base), bare(), em.Scenario(enemy_level=82)).ailments["freeze"]["downtime"]
    assert 0 < seen[0] < seen[1] == seen[2] == float(score)


def test_every_on_shock_event_counts_the_shocks_a_consuming_skill_applies():
    """Hits that always Shock and consume: one Shock for the hits of the immunity and the next one, not one a hit."""
    from types import SimpleNamespace as NS

    from pob2opt.evaluation import held_buffs_score, resource_score, support_score, trigger_score, triggered_score
    always = stats(("all_damage_can_shock", 1), ("always_shock", 1))

    def rates(rows):
        sc, b = scorer(), replace(build(), enemy_level=82, extra_stats=rows)
        probe = {}
        base = sc._score(b, bare(), probe)
        landing = F(base.rate) * F(base.hit_pct) / 100
        out = [trigger_score._elemental(sc, b, bare(), NS(elemental=None, enemy_level=82, rarity="Normal"), NS(meta="m"))["shock"][0] / landing]
        events = triggered_score._Events(sc, b, bare(), triggered_score.TriggeredScenario("normal", 82), base, probe)
        out.append(events.stream(NS(effect="x", rule=NS(event="shock")))[0].events / landing)
        held = object.__new__(held_buffs_score._Model)
        vars(held).update(scorer=sc, build=b, enemy=bare(), scenario=NS(events=()), hits_per_s=landing, events={})
        out.append(held.event("shock")[0].rate / landing)
        run = object.__new__(resource_score._Run)
        vars(run).update(scorer=sc, build=b, enemy=bare(), scenario=NS(events={}, enemy_level=82, rarity="Normal"), tags=())
        out.append(run.event("shock", base, probe)[1] / (F(base.hit_pct) / 100))
        buff = NS(event="shock", duration_s=1000 / landing)   # as long as one hit takes
        el = sc.score_elemental(b, bare(), em.Scenario(enemy_level=82))
        out.append(support_score._event(sc, b, buff, probe, {"elemental": el}, None)[0])
        return out, landing
    each, landing = rates(always)
    assert each == [1] * 5
    share = 1 / (F(max(math.ceil(landing), 1)) + 1)   # the hits within one second of immunity, and the one that shocks again
    assert rates(always + stats(("base_consume_enemy_shock_on_hit", 1)))[0] == pytest.approx([float(share)] * 5, rel=1e-9)


def test_the_uptime_score_sees_a_shock_its_own_hits_consume_for_its_share_of_the_time():
    always, eat = (("all_damage_can_shock", 1), ("always_shock", 1)), ("base_consume_enemy_shock_on_hit", 1)
    kept, eaten = (states_of(scorer(), stats(*rows))["shock"] for rows in (always, (*always, eat)))
    assert kept["chance"] == 1.0 and "uptime" not in kept
    assert eaten["chance"] == 1.0 and 0 < eaten["uptime"] < 1   # the time in the state counts before the chance (`conditions._hit_state`)


def test_the_scorer_without_the_snapshot_refuses_and_a_missing_level_is_a_refusal():
    engine, costs = attack_engine(ALL_V3, "v3")
    plain = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    with pytest.raises(ValueError, match="elemental ailments snapshot"):
        plain.score_elemental(build(), bare(), exact(enemy_level=82))
    out = scorer().score_elemental(build(), bare(), exact(stats=stats(("all_damage_can_shock", 1))))
    assert out.status == "refused" and "enemy level" in out.reasons[0] and out.dps is None


def test_the_ailment_layer_and_the_digests_of_the_default_scorer_are_unchanged():
    sc = scorer()
    plain = cs.ClientScorer(*attack_engine(ALL_V3, "v3"), None, {"damage": "t"}, cs.THRESHOLD)
    assert sc.score(build(), bare()).digest == plain.score(build(), bare()).digest
    assert "elemental" not in sc.pins


def test_load_checks_the_schema_and_the_digest():
    from pob2opt.domain.identity import content_hash
    assert cat.load(SNAP, content_hash(SNAP)) is SNAP
    with pytest.raises(ValueError, match="stale"):
        cat.load(SNAP, "0" * 64)


# ---------------------------------------------------------------- slow, consume, jolt

def test_the_slow_popup_rules_apply_to_chill():
    cold = hit([("cold", 4000, 4000)])
    def factor(**kw):
        return em.chill(SNAP, read(), cold, exact(enemy_level=82, **kw))["action_speed_factor"]
    assert factor() == F(6, 10)
    assert factor(rarity="magic") == 1 - F(40) * F(85, 100) / 100
    assert factor(rarity="rare") == 1 - F(40) * F(70, 100) / 100 and factor(rarity="unique") == 1 - F(20, 100)
    assert factor(players=3) == 1 - F(40) * F(80, 100) / 100
    big = em.chill(SNAP, read(("chill_effect_+%", 300)), hit([("cold", 9000, 9000)]), SC)
    assert big["slow_percent"] == 50
    s = snap()
    s["rules"] = {**s["rules"], "slow_floor_percent_of_base_speed": 60}
    assert em.chill(s, read(), cold, SC)["action_speed_factor"] == F(6, 10)
    assert em.chill(s, read(), hit([("cold", 5000, 5000)]), SC)["action_speed_factor"] == F(6, 10)
    with pytest.raises(ValueError, match="rarity"):
        factor(rarity="boss")
    with pytest.raises(ValueError, match="players"):
        factor(players=0)


def test_a_consumed_freeze_gives_one_second_of_immunity():
    e = freeze(SNAP, read(), COLD, exact(enemy_level=82, consumed=(("freeze", 1),)))
    # held 1 s, immune 1 s, 12 hits at a sixth (2 s to 14 s): 21, then 8 full ones, the last between 21 s and 22 s
    assert e["held_s"] == 1 and e["consume_immunity_s"] == 1 and near(e["cycle_s"], 21.5) and near(e["downtime"], 1 / 21.5)
    assert freeze(SNAP, read(), COLD, SC)["consume_immunity_s"] == 0


def test_electrocute_applies_jolt_to_lightning_damage_for_its_duration():
    lit = hit([("lightning", 1000, 1000)])
    inp = read(("all_damage_can_electrocute", 1), ("never_shock", 1))
    fr, el, down = em.buildup(SNAP, inp, lit, SC)
    assert el["jolt_lightning_taken_percent"] == 5
    args = em.shock(SNAP, inp, lit, SC), em.chill(SNAP, inp, lit, SC), fr, el, down
    assert em.combine(*args, F(1, 2))["damage_taken_multiplier"] == 1 + F(1, 2) * el["downtime"] * F(5, 100)
    assert em.combine(*args)["jolt_damage_taken_percent"] == 0


# ---------------------------------------------------------------- the player side

def suffered(*rows, life=1000, es=0, rate=1, **damage):
    inp = et.read_stats([("amulet", s, v) for s, v in rows])
    return inp, et.taken(SNAP, inp, life, es, damage, rate)


def test_the_players_ailment_threshold_is_half_of_life_plus_the_flat_sources_times_the_increases():
    assert suffered()[1]["threshold"] == 500
    out = suffered(("ailment_threshold_+", 100), ("stun_and_ailment_threshold_+", 50), ("add_%_maximum_energy_shield_to_ailment_threshold", 10),
                   ("ailment_threshold_+%", 20), es=1000)[1]
    assert out["threshold"] == (500 + 150 + 100) * F(12, 10)


def test_shock_on_the_player_raises_the_damage_taken():
    out = suffered(lightning=500)[1]                     # all of the threshold: 25 percent a hit, 4 hits in 4 seconds
    sh = out["shock"]
    assert sh["chance_per_hit"] == F(1, 4) and sh["duration_s"] == 4 and sh["uptime"] == 1 - F(3, 4) ** 4
    assert out["damage_taken_multiplier"] == 1 + sh["uptime"] * F(20, 100) and out["player_output_factor"] == 1
    assert suffered(("base_avoid_shock_%", 20), ("avoid_all_elemental_status_%", 20), lightning=500)[1]["shock"]["chance_per_hit"] == F(15, 100)
    assert suffered(("chance_to_be_shocked_%", 50), lightning=500)[1]["shock"]["chance_per_hit"] == F(3, 4)
    e = suffered(("shocked_effect_on_self_+%", -50), ("base_self_shock_duration_-%", 50), lightning=500)[1]["shock"]
    assert e["magnitude_percent"] == 10 and e["duration_s"] == 2
    inp, out = suffered(("base_cannot_be_shocked", 1), ("shocked_effect_on_self_+%", -50), lightning=500)
    assert out["damage_taken_multiplier"] == 1 and not out["shock"]["applies"]
    keep, drop = et.used(inp, out)
    assert [r[1] for r in keep] == ["base_cannot_be_shocked"] and [r[1] for r in drop] == ["shocked_effect_on_self_+%"]


def test_chill_on_the_player_slows_its_actions():
    def speed(*rows, cold=200):
        return suffered(("base_cannot_be_frozen", 1), *rows, cold=cold)[1]["action_speed_factor"]
    assert speed() == F(6, 10)                            # 200 of 500: 40 percent, on for 2 of every 1 seconds
    assert speed(cold=100) == 1                           # 20 percent is under the minimum
    assert speed(cold=10 ** 6) == F(1, 2)                 # the maximum
    # the effect comes before the limits: 80 percent halved is 40, and 40 percent halved is under the minimum
    assert speed(("chill_effectiveness_on_self_+%", -50), cold=400) == F(6, 10) and speed(("chill_effectiveness_on_self_+%", -50)) == 1
    assert speed(("base_slow_potency_+%", -25)) == F(7, 10) and speed(("slows_have_no_potency_on_you", 1)) == 1
    assert speed(("chill_effect_is_reversed", 1)) == F(14, 10)
    assert speed(("base_avoid_chill_%", 50)) == 1 - F(40, 100) * F(3, 4)
    # a whole percent before and after Slowing Potency, and at most 75 percent (0x2793450, 0x2793040)
    assert speed(cold=203) == F(59, 100) and speed(cold=202) == F(6, 10)                 # 40.6 is 41, 40.4 is 40
    assert speed(("base_slow_potency_+%", -33)) == F(74, 100)                             # 26.8 is cut to 26
    assert speed(("base_slow_potency_+%", 87)) == F(26, 100) and speed(("base_slow_potency_+%", 100)) == F(25, 100)   # 74.8, 80
    assert speed(("base_slow_potency_+%", -150)) == 1
    assert speed(("base_cannot_be_chilled", 1)) == speed(("base_avoid_chill_%", 100)) == 1


def test_freeze_on_the_player_uses_life_as_the_bar_with_its_own_scale_and_decay():
    out = suffered(cold=100)[1]["freeze"]                 # 2 x 100 / 1000 = 20 percent a hit
    assert out["buildup_per_hit_percent"] == 20 and out["first_s"] == 5 and out["duration_s"] == 2
    # 2 s held, 12 hits at a sixth (2 s to 14 s): 40, then 3 full ones, the last between 16 s and 17 s
    assert near(out["events_per_s"], 1 / 16.5) and near(out["share"], 2 / 16.5)
    e = suffered(("ailment_threshold_+", 100), ("freeze_threshold_+%", 25), ("ailment_threshold_+%", 25),
                 ("add_%_maximum_energy_shield_to_freeze_threshold", 10), es=1000, cold=100)[1]["freeze"]
    assert e["buildup_per_hit_percent"] == 20 / (F(12, 10) * F(3, 2))
    assert suffered(("base_self_freeze_duration_-%", 40), ("self_elemental_status_duration_-%", 10), cold=100)[1]["freeze"]["duration_s"] == 1
    slow = suffered(cold=100, rate=F(1, 3))[1]["freeze"]  # 1 s past the delay loses 50 percent: never full
    assert slow["applies"] is False and slow["share"] == 0 if "share" in slow else True


def test_the_score_counts_what_the_enemy_inflicts_on_the_player():
    import dataclasses
    sc = scorer()
    enemy = bare()
    rate = enemy.hit.hit_rate
    cold = dataclasses.replace(enemy, hit=dataclasses.replace(enemy.hit, damage=(("cold", 300.0), ("lightning", 300.0))))
    plain = sc.score_elemental(build(), cold, exact(enemy_level=82))
    assert rate and plain.taken is not None and plain.taken["shock"]["applies"]
    assert plain.dps == plain.hit_dps * plain.effects["damage_taken_multiplier"] * plain.taken["player_output_factor"] < plain.hit_dps
    safe = sc.score_elemental(build(), cold, exact(enemy_level=82, stats=stats(
        ("base_cannot_be_chilled_or_frozen", 1), ("base_cannot_be_shocked", 1))))
    assert safe.dps == safe.hit_dps * safe.effects["damage_taken_multiplier"] > plain.dps
    assert safe.survival["time_to_death"] >= plain.survival["time_to_death"] and len(safe.consumed) == 2
    less = sc.score_elemental(build(), cold, exact(enemy_level=82, stats=stats(("base_slow_potency_+%", -50))))
    assert less.dps > plain.dps and [r[1] for r in less.consumed] == ["base_slow_potency_+%"]


# ---------------------------------------------------------------- the bars

def brute(bars, gap, hits=200000, seed=7):
    """The same process with plain random numbers: events a second of each bar and the share of time at least one holds. The clock restarts
    at a random phase after each trigger, a hit is what its chances say, and nothing is shared with the code under test."""
    rng = random.Random(seed)
    value, opens, last, count, pool, held, t = {}, {}, {}, {b.name: 0 for b in bars}, [], [], float(gap)
    end = hits * float(gap)
    while t < end:
        roll, luck, fired = rng.random(), rng.random(), False
        for b in bars:
            if t < opens.get(b.name, 0):
                continue
            gain = chance = 0
            for w, g, c in b.hits:
                if roll < w:
                    gain, chance = float(g), float(c)
                    break
                roll -= float(w)
            if gain or chance:
                idle = t - last.get(b.name, 0) - float(b.delay)
                had = max(value.get(b.name, 0) - float(b.decay) * max(idle, 0), 0)
                value[b.name] = had + gain / (1 + sum(m for z, m in pool if z > t) / 100)
                last[b.name] = t
                if value[b.name] >= 100 - 1e-9 or luck < chance:
                    count[b.name] += 1
                    value[b.name], opens[b.name], fired = 0, t + float(b.held + b.immune), True
                    pool = [p for p in pool if p[0] > t] + [(t + float(b.modifier_s), float(b.modifier))]
                    held.append((t, t + float(b.held)))
            roll = rng.random() if len(bars) > 1 and any(h[0] < 1 for h in b.hits) else roll
        t += float(gap) * (rng.uniform(0.5, 1.5) if fired else 1)
    covered = reach = 0
    for x, z in held:
        covered, reach = covered + max(z - max(x, reach), 0), max(reach, z)
    return {k: n / end for k, n in count.items()}, covered / end


def bars(fr, el, held=4, **kw):
    """A Freeze and an Electrocute bar; fr and el: percent of one hit, or the whole list of hits."""
    fr, el = (x if isinstance(x, tuple) else ((F(1), F(x), F(0)),) for x in (fr, el))
    return [pb.Bar("freeze", F(held), F(500), F(14), fr, **kw), pb.Bar("electrocute", F(4), F(500), F(15), el)]


def outright(percent):
    return ((F(1), F(0), F(percent, 100)),)


@pytest.mark.parametrize("fr, el, gap, kw", [
    (21, 17, F(1, 2), {}), (F(100, 7), F(507, 7), F(51, 100), {}), (55, 50, F(89, 100), {}), (120, 3, F(3, 10), {}), (9, 40, F(7, 10), {}),
    (F(163, 7), 37, 1, {"immune": F(1)}), (30, 0, 3, {"decay": F(5), "delay": F(2)}), (outright(2), 30, F(1, 2), {}),
    (outright(10), 100, F(1, 2), {}), (((F(1, 2), F(110), F(0)),), 0, 3, {"held": 2, "decay": F(50), "delay": F(2)}),
    (((F(3, 4), F(8), F(0)), (F(1, 8), F(24), F(0))), 0, F(2, 5), {})])
def test_the_bars_match_a_random_simulation(fr, el, gap, kw):
    two = bars(fr, el, **kw)
    got, (rates, share) = pb.run(two, gap), brute(two, gap)
    for name, rate in rates.items():
        assert float(got["bars"][name]["events_per_s"]) == pytest.approx(rate, rel=0.04, abs=2e-4)
    assert float(got["share"]) == pytest.approx(share, rel=0.04, abs=2e-4)


def test_a_trigger_of_the_other_bar_does_not_restart_a_chance_to_freeze():
    """A 2 percent chance at 2 hits a second freezes 1 / (25 + 4 + about a half interval) times a second, with or without Electrocute."""
    alone, both = (pb.run(bars(outright(2), el), F(1, 2))["bars"]["freeze"]["events_per_s"] for el in (0, 30))
    assert float(alone) == pytest.approx(1 / 28.75, rel=0.02) and float(both) == pytest.approx(float(alone), rel=0.03)
    ten = pb.run(bars(outright(10), 100), F(1, 2))
    assert ten["bars"]["electrocute"]["events_per_s"] > 0
    assert float(ten["bars"]["freeze"]["events_per_s"]) == pytest.approx(1 / 8.75, rel=0.03)


def test_avoidance_on_the_freeze_bar_is_whole_hits():
    """Half of the hits avoided and 110 percent of the bar a hit: the first hit that lands freezes. As an average hit of 55 percent it would take
    two, and under a modifier the decay would never let them add up."""
    e = suffered(("base_avoid_freeze_%", 50), cold=550, rate=F(1, 3))[1]["freeze"]
    assert e["buildup_per_hit_percent"] == 110 and e["applies"] and e["first_s"] == 6
    # the chance to land is 1/2 every 3 s, but a hit in the 14 s after a Freeze builds 18 percent only, which is lost again
    assert float(e["events_per_s"]) == pytest.approx(brute([pb.Bar("freeze", F(2), F(500), F(14), ((F(1, 2), F(110), F(0)),), decay=F(50),
                                                                   delay=F(2))], 3)[0]["freeze"], rel=0.03)


def test_a_faster_attack_or_a_longer_freeze_never_lowers_one_bar():
    speeds = [pb.run(bars(F(21, 2), 0), 1 / F(100 + s, 100))["bars"]["freeze"]["events_per_s"] for s in range(0, 20)]
    assert all(b > a * F(998, 1000) for a, b in zip(speeds, speeds[1:])) and speeds[-1] > speeds[0]
    times = [pb.run(bars(F(21, 2), 0, held=F(30 + s, 20)), 1)["bars"]["freeze"]["share"] for s in range(0, 40)]
    assert all(b > a * F(998, 1000) for a, b in zip(times, times[1:])) and times[-1] > times[0]


def test_the_modifiers_of_both_bars_add_up():
    alone = pb.run(bars(20, 0), 1)["bars"]["freeze"]
    # 4 s held, 10 hits at a sixth = 33.3, 4 full ones: the last between 17 s and 18 s
    assert alone["first_s"] == 5 and float(alone["events_per_s"]) == pytest.approx(1 / 17.5, rel=0.005)
    both = pb.run(bars(20, 20), 1)
    assert both["bars"]["freeze"]["events_per_s"] < alone["events_per_s"]
    assert both["share"] <= both["bars"]["freeze"]["share"] + both["bars"]["electrocute"]["share"]
    assert pb.run([], 1)["share"] == 0 and pb.run(bars(0, 0), 1)["bars"]["freeze"]["first_s"] is None
    assert pb.run(bars(20, 20), 1) == both


def test_the_freeze_rate_on_a_boss_with_its_own_poise_percent():
    """Frostbolt level 20 (144 to 216 cold, 12 percent crit at twice the damage, 1.25 hits a second) on a level 20 Unique whose variety has 938
    percent Poise Threshold: 87 hits between two Freezes (the reference row of docs/evidence/TRIGGERS)."""
    s = snap()
    s["poise_threshold"] = [542] * 100
    e = freeze(s, read(), hit([("cold", 144, 216)], crit=F(12, 100), rate=F(5, 4)), exact(enemy_level=20, rarity="unique", poise_percent=938))
    assert near(e["cycle_s"], 87 * 0.8 + 0.4) and float(e["buildup_per_hit_percent"]) == pytest.approx(42336 / 30498, abs=1e-9)  # 542 x 9.38 cut to 5083, x 6


def test_every_number_is_base_times_increased_times_more():
    """50 percent increased and 30 percent more is x 1.95 for chance, magnitude, duration and buildup, not x 1.5 or x 1.8."""
    x = F(195, 100)
    base, lift = em.shock(SNAP, read(), LIGHTNING, SC), read(
        ("shock_chance_+%", 50), ("active_skill_shock_chance_+%_final", 30), ("shock_effect_+%", 50), ("stormweaver_shock_effect_+%_final", 30),
        ("shock_duration_+%", 50), ("active_skill_shock_duration_+%_final", 30))
    got = em.shock(SNAP, lift, LIGHTNING, SC)
    assert got["chance_on_hit"] == base["chance_on_hit"] * x and got["magnitude_on_hit"] == 20 * x and got["duration_s"] == 8 * x
    big = hit([("cold", THRESHOLD * 35 / 100, THRESHOLD * 35 / 100)])   # 35 percent chill, under the maximum of 50 with 20 percent
    chilled = em.chill(SNAP, read(("chill_effect_+%", 10), ("stormweaver_chill_effect_+%_final", 20), ("chill_duration_+%", 50),
                                  ("active_skill_chill_duration_+%_final", 30)), big, SC)
    assert float(chilled["magnitude_on_hit"]) == pytest.approx(35 * 1.1 * 1.2) and chilled["duration_s"] == 8 * x
    f0, f1 = (freeze(SNAP, read(*r), COLD, SC) for r in ((), (
        ("hit_damage_freeze_multiplier_+%", 20), ("hit_damage_immobilisation_multiplier_+%", 30), ("helmet_mod_freeze_as_though_damage_+%_final", 30),
        ("freeze_duration_+%", 50), ("unique_dagger_freeze_duration_+%_final", 30))))
    assert f1["buildup_per_hit_percent"] == f0["buildup_per_hit_percent"] * x and f1["duration_s"] == f0["duration_s"] * x
    on = ("base_lightning_damage_can_electrocute", 1)
    e0, e1 = (electrocute(SNAP, read(on, *r), LIGHTNING, SC) for r in ((), (
        ("hit_damage_electrocute_multiplier_+%", 50), ("active_skill_electrocutes_as_though_dealt_damage_+%_final", 30),
        ("electrocute_duration_+%", 50), ("active_skill_electrocute_duration_+%_final", 30))))
    assert e1["buildup_per_hit_percent"] == e0["buildup_per_hit_percent"] * x and e1["duration_s"] == e0["duration_s"] * x


def test_the_finals_reach_the_flat_shock_chance_twice():
    """10 percent flat with 30 percent more: 13 in the flat stat, then x 1.3 with the rest (functions 0x277e940 and 0x2812510)."""
    none = hit([("fire", 100, 100)])
    out = em.shock(SNAP, read(("base_chance_to_shock_%", 10), ("active_skill_shock_chance_+%_final", 30)), none, SC)
    assert out["chance_on_hit"] == F(169, 10)


def test_the_spell_and_projectile_scopes():
    rows = ("spell_elemental_ailment_magnitude_+%", 50), ("projectile_shock_chance_%", 10)
    assert read(*rows).effect_inc["shock"] == 0 and read(*rows, spell=True).effect_inc["shock"] == 50
    assert read(*rows, projectile=True).chance_base["shock"] == 10


# ---------------------------------------------------------------- two instances, maxima, the share byte, Primed, Consume

def test_the_two_strongest_match_a_count_of_every_outcome():
    import itertools
    classes = [(F(1, 5), F(50)), (F(1, 2), F(30))]
    outcomes = [*classes, (F(3, 10), F(0))]
    want = dict.fromkeys(("uptime", "first", "both", "product"), F(0))
    for combo in itertools.product(outcomes, repeat=3):
        p = combo[0][0] * combo[1][0] * combo[2][0]
        a, b = sorted((m for _, m in combo), reverse=True)[:2]
        for key, x in (("uptime", int(a > 0)), ("first", a), ("both", a + b), ("product", a * b)):
            want[key] += p * x
    got = em.strongest(classes, F(3))
    assert all(abs(got[k] - want[k]) < F(1, 10 ** 6) for k in want)


def test_a_second_shock_adds_its_magnitude():
    always, two = ("always_shock", 1), ("can_apply_additional_shock", 1)
    assert em.shock(SNAP, read(always), LIGHTNING, SC)["damage_taken_multiplier"] == F(12, 10)
    assert em.shock(SNAP, read(always, two), LIGHTNING, SC)["damage_taken_multiplier"] == F(14, 10)
    alone = em.shock(SNAP, read(always, two), hit([("lightning", 100, 100)], rate=F(1, 8)), SC)   # one hit in a duration: no second Shock
    assert alone["damage_taken_multiplier"] == F(12, 10)


def test_a_second_chill_multiplies_and_each_has_the_lesser_effect_on_a_rare_enemy():
    cold, two = hit([("cold", 9000, 9000)]), ("can_apply_additional_chill", 1)
    e = em.chill(SNAP, read(two), cold, SC)
    assert e["magnitude_percent"] == 75 and e["slow_percent"] == 75 and e["action_speed_factor"] == F(1, 4)
    # 35 percent at most: 1 - 0.65 x 0.65; on a Rare enemy each is 30 percent less: 1 - 0.755 x 0.755
    capped = read(two, ("elementalist_chill_maximum_magnitude_override", 35))
    assert em.chill(SNAP, capped, cold, SC)["slow_percent"] == F(5775, 100)
    assert em.chill(SNAP, capped, cold, exact(enemy_level=82, rarity="rare"))["action_speed_factor"] == F(755, 1000) ** 2


def test_the_shock_magnitude_stops_at_50_percent_and_the_maximum_stats_raise_it():
    lift = (("always_shock", 1), ("shock_effect_+%", 900))

    def top(*rows):
        return em.shock(SNAP, read(*lift, *rows), LIGHTNING, SC)["magnitude_on_hit"]
    assert top() == 50 and top(("shock_maximum_magnitude_+", 15)) == 65 and top(("shock_maximum_magnitude_is_60%", 1)) == 60
    assert top(("unique_voltaxic_rift_shock_maximum_magnitude_override", 100)) == 90   # a flag: adds 40 whatever its value
    flag = ("shock_maximum_magnitude_is_60%", 1)
    assert top(flag, flag) == top((flag[0], 0), flag) == 60   # a flag from two sources adds its 10 once


def test_the_share_byte_has_32_steps_per_power_of_two_a_smallest_and_a_largest_value():
    assert len(hs.LEVELS) == 255 and hs.LEVELS[1] == F(1, 2048) and hs.LARGEST == F(31, 16)
    assert list(hs.LEVELS) == sorted(set(hs.LEVELS))
    assert hs.stored(F(1, 20)) == F(51, 1024)   # 1/32 x (1 + 19/32); the real 0.6 of the step above is 19.2
    assert hs.stored(F(1, 20), "up") == F(52, 1024) and hs.stored(F(1, 20), "down") == F(51, 1024) and hs.stored(F(1, 20), "exact") == F(1, 20)
    assert hs.stored(F(1, 5000)) == 0 and hs.stored(F(9)) == F(31, 16)
    for mode in ("nearest", "down", "up"):
        assert all(hs.stored(x, mode) == x for x in hs.LEVELS)
    with pytest.raises(ValueError, match="share rounding"):
        hs.stored(F(1), "even")


def test_the_average_share_of_a_damage_range_weighs_each_step_by_its_width():
    # 33/32 .. 35/32: the middle half at 34/32, a quarter at each end
    assert hs.average(F(33, 32), F(35, 32)) == F(34, 32)
    assert hs.average(F(33, 32), F(35, 32), "down") == F(67, 64) and hs.average(F(33, 32), F(35, 32), "up") == F(69, 64)
    assert hs.average(F(1), F(3)) < 2 and hs.average(F(1), F(1)) == 1


def test_freeze_uses_the_stored_share_and_whole_points():
    real = em.Scenario(enemy_level=82)
    e = freeze(SNAP, read(), COLD, real)
    assert e["buildup_per_hit_percent"] == F(51, 1024) * 210 and not e["share_cut"]
    # one enormous hit is worth 31/16 x 2.1 bars, so the bar divided by 6 is not filled by it
    huge = freeze(SNAP, read(), hit([("cold", 10 ** 6, 10 ** 6)], rate=F(1, 5)), real)
    assert huge["share_cut"] and huge["buildup_per_hit_percent"] == F(31, 16) * 210
    assert huge["events_per_s"] < freeze(SNAP, read(), hit([("cold", 10 ** 6, 10 ** 6)], rate=F(1, 5)), SC)["events_per_s"]
    # 0.4 of 60 points rounds to nothing; 0.6 of 60 rounds to 1, but to 0 under a modifier: 60 hits from 14 s on
    small = [pb.Bar("freeze", F(4), F(500), F(14), ((F(1), F(x, 60), F(0)),), points=60) for x in (40, 60)]
    assert pb.run([small[0]], 1)["bars"]["freeze"]["events_per_s"] == 0
    assert near(pb.run([small[1]], 1)["bars"]["freeze"]["events_per_s"], 1 / 73.5)


def test_a_skill_that_freezes_primed_enemies_does_it_at_their_share():
    for rarity, share in (("normal", 40), ("magic", 50), ("rare", 60), ("unique", 70)):
        e = freeze(SNAP, read(("has_freeze_cull", 1)), COLD, exact(enemy_level=82, rarity=rarity))
        assert e["triggers_at_percent"] == share
    plain, primed = freeze(SNAP, read(), COLD, SC), freeze(SNAP, read(("has_freeze_cull", 1)), COLD, SC)
    assert plain["time_to_fill_s"] == 10 and primed["time_to_fill_s"] == 4 and primed["events_per_s"] > plain["events_per_s"]
    allowed = read(("base_lightning_damage_can_electrocute", 1), ("active_skill_can_overload", 1))
    assert electrocute(SNAP, allowed, LIGHTNING, SC)["triggers_at_percent"] == 40
    early = read(("crowd_control_effects_are_triggered_at_%_poise_threshold_instead", 30), ("has_freeze_cull", 1))
    assert freeze(SNAP, early, COLD, SC)["triggers_at_percent"] == 30


def test_a_consuming_skill_ends_its_freeze_early_and_leaves_the_immunity():
    eat = ("base_consume_enemy_freeze_on_hit", 1)
    once = freeze(SNAP, read(eat), COLD, SC)
    assert once["held_s"] == 1 and once["consuming_hits"] == 1 and once["consume_immunity_s"] == 1
    rare = freeze(SNAP, read(eat), COLD, exact(enemy_level=82, rarity="rare"))
    assert rare["held_s"] == 2 and rare["consuming_hits"] == 2
    more = freeze(SNAP, read(eat, ("freeze_consumptions_+", 1)), COLD, SC)
    assert more["held_s"] == 2
    # declared: the Freeze ends after 3 seconds, and the hits consume none (spec choice 8)
    said = freeze(SNAP, read(eat), COLD, exact(enemy_level=82, consumed=(("freeze", 3),)))
    assert said["held_s"] == 3 and said["consuming_hits"] == 0 and said["consume_immunity_s"] == 1
    # three hits meet a Freeze of 4 seconds before it ends; one that takes 9 of them runs its time
    full = freeze(SNAP, read(eat, ("freeze_consumptions_+", 8)), COLD, SC)
    assert full["held_s"] == 4 and full["consuming_hits"] == 3 and full["consume_immunity_s"] == 0


def test_the_bonus_of_a_consuming_hit_counts_for_the_share_of_hits_that_consume():
    rows, own = [("skill:x", "active_skill_consume_enemy_freeze_to_gain_damage_+%_final", 200)], ("x", 1, 1)

    def gain(rows, sc, h=COLD):
        out = em.inflicted(SNAP, own, ("Attack",), None, rows, h, sc, None)
        res = {"shock": out[2], "chill": out[3], "freeze": out[4], "electrocute": out[5]}
        return out[4]["consume_multiplier"], em.used(out[1], em.applied(res))
    mult, _ = gain(rows, SC)
    fr = freeze(SNAP, read((rows[0][1], 200)), COLD, SC)
    assert mult == 1 + 2 * fr["events_per_s"]   # one consuming hit per Freeze, one hit a second
    never = [*rows, ("skill:x", "never_freeze", 1)]
    mult, (kept, dropped) = gain(never, SC)
    assert mult == 1 and rows[0][1] in [r[1] for r in dropped]
    # a Freeze every 10 seconds from another skill: a tenth of the hits deal 200 percent more
    mult, (kept, dropped) = gain(never, exact(enemy_level=82, supplied=(("freeze", F(1, 10)),)))
    assert mult == F(12, 10) and rows[0][1] in [r[1] for r in kept]
    # Shock of 40 percent every 2 seconds or more often: at most one in 2 hits (1 second of immunity); 10 percent per 5 percent of Shock
    bolt = [("skill:x", "lightning_conduit_damage_+%_final_per_5%_increased_damage_taken_from_shock", 10), ("skill:x", "never_shock", 1)]
    mult, _ = gain(bolt, exact(enemy_level=82, supplied=(("shock", 5, 40),)), LIGHTNING)
    assert mult == 1 + F(1, 2) * F(80, 100)
    with pytest.raises(ValueError, match="supplied"):
        gain(bolt, exact(enemy_level=82, supplied=(("chill", 1),)), LIGHTNING)


def test_a_shock_of_the_skill_itself_never_hides_a_better_declared_one():
    bolt = ("lightning_conduit_damage_+%_final_per_5%_increased_damage_taken_from_shock", 10)
    declared = exact(enemy_level=82, supplied=(("shock", 5, 40),))

    def gain(chance, scenario):
        rows = [("skill:x", *bolt), ("amulet", "base_chance_to_shock_%", chance)]
        return em.inflicted(SNAP, ("x", 1, 1), ("Spell",), None, rows, hit([("fire", 100, 100)]), scenario, None)[4]["consume_multiplier"]
    assert gain(0, declared) == F(14, 10) and gain(0, SC) == 1 and gain(100, SC) == 1 + F(1, 2) * F(40, 100)
    curve = [gain(c, declared) for c in range(0, 101, 5)]
    assert all(b >= a for a, b in zip(curve, curve[1:]))


def followed(per_second, count, interval, immune, duration, refreshes, rng):
    """Hits and the debuffs of another skill in the order of time, each at its own rate: the share of hits that consume one."""
    period, eaten, hits, starts = 1 / per_second, 0, 2000, 60
    for k in range(starts):
        supply, free, end, left = (k + rng.random()) / starts * period, 0.0, 0.0, 0
        for n in range(1, hits + 1):
            now = n * interval - 1e-9
            while supply < now:
                here = left and supply < end - 1e-7
                if supply >= free - 1e-7 and (not here or refreshes):
                    left, end = (left if here else count), supply + duration
                supply += period
            if left and now < end:
                eaten, left = eaten + 1, left - 1
                if not left:
                    free = now + immune
    return eaten / hits / starts


def test_the_hits_that_consume_a_supplied_debuff_match_a_simulation():
    """Hits slower than, at and faster than the second of immunity, with debuffs rarer and more frequent than they can be used up."""
    rng = random.Random(344)
    for interval in (F(1, 4), F(7, 10), F(1), F(11, 10), F(12, 5), F(9)):
        for per_second in (F(1, 10), F(9, 20), F(10, 11), F(13, 10), F(5)):
            for count, duration, refreshes in ((1, 8, True), (1, 4, False), (3, 4, False)):
                got = consume.supplied_share(per_second, count, interval, F(1), F(duration), refreshes)
                want = followed(float(per_second), count, float(interval), 1.0, float(duration), refreshes, rng)
                assert abs(float(got) - want) < 0.02, (interval, per_second, count, float(got), want)


def test_the_immunity_costs_the_hits_that_land_in_it():
    def share(interval, per_second=5, count=1):
        return consume.supplied_share(F(per_second), count, interval, F(1), F(8), True)
    assert share(F(12, 5), 50) == share(F(11, 10), 50) == 1        # the enemy is shocked again before each hit
    assert share(F(1), 50) == F(1, 2) and share(F(1, 4), 50) == F(1, 5)   # no time for a Shock at the end of the immunity; the 5th hit after it
    assert share(F(1, 4), F(1, 10)) == F(1, 40)                    # rare: each one is used once


def test_a_supplied_shock_needs_a_magnitude_and_stops_at_the_maximum():
    bolt = ("lightning_conduit_damage_+%_final_per_5%_increased_damage_taken_from_shock", 10)

    def gain(entry, *rows):
        rows = [("skill:x", *bolt), *(("node", *r) for r in rows)]
        out = em.inflicted(SNAP, ("x", 1, 1), ("Spell",), None, rows, hit([("fire", 100, 100)]), exact(enemy_level=82, supplied=(entry,)), None)
        return out[4]["consume_multiplier"]
    assert gain(("shock", F(1, 10), 50)) == F(11, 10) == gain(("shock", F(1, 10), 500))   # 50 percent: 100 percent more, a hit in ten
    assert gain(("shock", F(1, 10), 500), ("shock_maximum_magnitude_+", 10)) == F(112, 100)
    for bad in (("shock", 1), ("shock", 1, 0), ("shock", 1, -20), ("shock", 0, 20), ("freeze", -1)):
        with pytest.raises(ValueError, match="supplied"):
            gain(bad)
    with pytest.raises(ValueError, match="supplied"):   # also when nothing consumes
        em.inflicted(SNAP, ("x", 1, 1), ("Spell",), None, [], LIGHTNING, exact(enemy_level=82, supplied=(("shock", 1),)), None)
    out = scorer().score_elemental(build(), bare(), exact(enemy_level=82, supplied=(("shock", 1),)))
    assert out.status == "refused" and "magnitude" in out.reasons[0]


def test_the_hit_that_consumes_the_skills_own_ailment_is_the_one_that_meets_it():
    def total(rows, h):
        out = em.inflicted(SNAP, ("x", 1, 1), ("Spell",), None, [("skill:x", *r) for r in rows], h, SC, None)
        eff = em.combine(*out[2:6], out[6])
        return eff["damage_taken_multiplier"] * eff["consume_damage_multiplier"]
    shocks = (("always_shock", 1), ("lightning_conduit_damage_+%_final_per_5%_increased_damage_taken_from_shock", 20))
    assert total(shocks, LIGHTNING) == F(1, 2) + F(1, 2) * F(12, 10) * F(18, 10)   # 1.58, not 1.1 x 1.4
    crits = hit([("lightning", 100, 100)], crit=F(1, 2))   # half of the Shocks are 40 percent
    assert total((*shocks, ("non_damaging_ailment_effect_+%_with_critical_strikes", 100)), crits) == \
        F(1, 2) + F(1, 4) * (F(12, 10) * F(18, 10) + F(14, 10) * F(26, 10))
    # a frozen enemy that takes 50 percent more: the hit that consumes the Freeze deals 200 percent more to it
    eat = (("active_skill_consume_enemy_freeze_to_gain_damage_+%_final", 200), ("frozen_monsters_take_increased_damage", 50))
    fr = freeze(SNAP, read(*eat), COLD, SC)
    assert total(eat, COLD) == 1 + fr["downtime"] * F(1, 2) + fr["events_per_s"] * 2 * F(15, 10)


def test_the_search_for_readers_fails_when_one_appears_or_goes():
    import sqlite3

    import check_elemental_score as check
    db = sqlite3.connect(":memory:")
    db.execute("create table stats(idx, id, status)")
    db.execute("create table refs(stat, func, role)")
    for i, stat in enumerate((*check.NO_READER, *check.READER)):
        db.execute("insert into stats values(?, ?, ?)", (i, stat, "read in code" if stat in check.READER else "no reference found"))
        if stat in check.READER:
            db.execute("insert into refs values(?, ?, 'read')", (i, check.READER[stat]))
    assert check.readers(db) == []
    db.execute("update stats set status='read in code' where id=?", (check.NO_READER[0],))
    db.execute("delete from refs where func=?", (0x2793b70,))
    assert [w.split(":")[0] for w in check.readers(db)] == [check.NO_READER[0], "action_speed_+%_final_from_second_chill"]


def test_only_one_benefit_of_consuming_counts():
    rows = [("skill:x", "active_skill_consume_enemy_freeze_to_gain_damage_+%_final", 100),
            ("skill:x", "consume_enemy_shock_to_gain_damage_+%_final_per_5%_increased_damage_taken_from_shock", 10)]
    both = exact(enemy_level=82, supplied=(("freeze", F(1, 10)), ("shock", F(1, 10), 50)))
    fr = em.inflicted(SNAP, ("x", 1, 1), ("Attack",), None, rows, hit([("fire", 100, 100)]), both, None)[4]
    assert fr["consume_multiplier"] == F(11, 10)   # a tenth of the hits, 100 percent more each from either: once, not 1.1 x 1.1


def test_a_skill_that_consumes_its_own_shock_keeps_it_for_one_hit():
    e = em.shock(SNAP, read(("always_shock", 1), ("base_consume_enemy_shock_on_hit", 1)), LIGHTNING, SC)
    assert e["uptime"] == F(1, 2) and e["damage_taken_multiplier"] == F(11, 10)   # shock, consume, shock again one second later
    fast = em.shock(SNAP, read(("always_shock", 1), ("base_consume_enemy_shock_on_hit", 1)), hit([("lightning", 100, 100)], rate=4), SC)
    assert fast["uptime"] == F(1, 5)   # the hits within the second of immunity do nothing


def test_the_final_threshold_modifiers_of_the_monster():
    assert em.shock(SNAP, read(), LIGHTNING, exact(enemy_level=82, threshold_more=100))["threshold"] == 2 * THRESHOLD
    more = exact(enemy_level=82, poise_more=50)
    assert em.poise_threshold(SNAP, more) == F(15, 10) * POISE and em.poise_points(SNAP, more)[0] == POISE
    assert freeze(SNAP, read(), COLD, more)["buildup_per_hit_percent"] == F(21, 2) / F(15, 10)


def test_the_stats_that_move_some_skills_only_are_claimed_partial():
    partial, full = em.partial_claims(), em.claims()
    for stat in ("freeze_consumptions_+", "base_consume_enemy_shock_on_hit", "has_freeze_cull", "active_skill_can_overload",
                 "active_skill_consume_enemy_freeze_to_gain_damage_+%_final", "can_apply_additional_shock", "can_apply_additional_chill"):
        assert stat in partial and stat not in full and stat not in em.skill_claims()
    bonus = "lightning_conduit_damage_+%_final_per_5%_increased_damage_taken_from_shock"   # read as a number for a declared Shock
    assert bonus in em.declared_claims() and not any(bonus in c for c in (partial, full, em.skill_claims()))
    assert "no readable table" in partial["can_apply_additional_chill"][1]   # the value of the second one
    assert {"elementalist_chill_maximum_magnitude_override", "shock_maximum_magnitude_+"} <= set(full)


def test_a_duration_holds_a_whole_number_of_hits():
    half = em.strongest([(F(1), F(40))], F(1, 2))      # a hit every two durations is on the enemy half of the time
    assert half["uptime"] == F(1, 2) and half["first"] == 20
    assert em.strongest([(F(1, 2), F(40))], F(3, 2))["uptime"] == (F(1, 2) + F(3, 4)) / 2


def test_a_threshold_reduced_to_nothing_is_refused_with_a_reason():
    with pytest.raises(ValueError, match="threshold_inc"):
        em.shock(SNAP, read(), LIGHTNING, exact(enemy_level=82, threshold_inc=(("x", -100),)))
    sc = scorer()
    out = sc.score_elemental(build(), bare(), exact(enemy_level=82, threshold_inc=(("x", -100),)))
    assert out.status == "refused" and "threshold_inc" in out.reasons[0]


def test_a_stat_read_for_a_part_of_what_it_does_is_claimed_partial():
    partial, whole, declared = em.partial_claims(), em.claims(), em.declared_claims()
    for stat in ("base_slow_potency_+%", "base_debuff_slow_magnitude_+%", "hit_damage_immobilisation_multiplier_+%", "ailment_threshold_+%",
                 "stun_and_ailment_threshold_+", "avoid_all_elemental_status_%", "self_elemental_status_duration_-%"):
        assert partial[stat][1] and stat not in whole and stat not in em.skill_claims()
    assert set(declared) == set(cat.CONDITION) | set(cat.DECLARED) and not set(declared) & (set(whole) | set(partial))
    assert "level" in whole["shock_effect_+%"] and "hit" in whole["base_avoid_shock_%"]
    assert read(("active_skill_never_freeze_shock_ignite", 1)).never == {"shock", "freeze"}


def test_the_same_support_counts_once():
    sc = scorer()
    row = ("support:X", "shock_chance_+%", 50)
    once = sc.score_elemental(build(), bare(), em.Scenario(enemy_level=82, stats=(row,)))
    assert once.status == "scored"
    out = sc.score_elemental(build(), bare(), em.Scenario(enemy_level=82, stats=(row, row)))
    assert out.status == "refused" and out.reasons == ("support:X shock_chance_+%: given twice",) and out.dps is None
    out = sc.score_elemental(replace(build(), supports=(("X", 1), ("X", 1))), bare(), em.Scenario(enemy_level=82))
    assert out.status == "refused" and "support X: listed twice" in out.reasons


def test_a_stat_shared_with_ignite_bleeding_and_poison_is_whole_when_both_models_read_it():
    from pob2opt.combat import dot_rules
    whole, partial, dots, supports = em.claims(), em.partial_claims(), dot_rules.claims(), dot_rules.claims("supports")
    shared = dot_rules.ALSO_ELEMENTAL & set(cat.VOCAB)
    assert {"ailment_effect_+%", "base_all_ailment_duration_+%", "active_skill_never_freeze_shock_ignite"} <= shared
    for stat in shared:
        assert (stat in whole) != (stat in partial)
        assert (dots[stat][2].startswith(dot_rules.HALF)) == (stat in partial)
        assert supports[stat][0] == "partial"          # this model reads no support stats
    assert dots["physical_damage_can_ignite_freeze_shock"][0] == "partial" and "physical_damage_can_ignite_freeze_shock" not in cat.VOCAB


def test_a_stat_for_one_kind_of_skill_is_claimed_partial():
    kinds = {s for s, k in cat.SCOPE.items() if k in cat._KINDS}
    assert kinds and all(em.partial_claims()[s][1].startswith("read only for: ") for s in kinds) and not kinds & set(em.claims())
