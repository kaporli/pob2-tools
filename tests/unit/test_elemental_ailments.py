"""Shock, chill, freeze and electrocute (#344). Synthetic snapshots; the expected value of every test is stated in it."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
from test_client_score import ALL_V3, attack_engine, bare, build  # noqa: E402

from pob2opt.catalog import elemental_ailments as cat  # noqa: E402
from pob2opt.combat import elemental as em  # noqa: E402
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
             "ElectrifiedImpaleAOEMoreElectrocutionBuildup": (800, 1)}
BUFFS = {b: {"merge_mode": 13, "buff_limit": 0, "description": "", "stats": [], "count_stats": [], "condition_stats": []}
         for b in cat.BUFFS}
CSD = "\n".join(f"\t1 {s}\n\t\tdescription\n\t\t1 \"text of {s}\"" for s in cat.STATS)
THRESHOLD, POISE = 10000, 20000


def snap(**over):
    popups = {**POPUPS, **over.pop("popups", {})}
    constants = {**CONSTANTS, **over.pop("constants", {})}
    return cat.build(constants, popups, BUFFS, [THRESHOLD] * 100, [POISE] * 100, list(cat.STATS), CSD)


SNAP = snap()


def hit(ranges, crit=0, mult=2, hit_chance=1, rate=1):
    return em.HitInput(tuple((t, F(lo), F(hi)) for t, lo, hi in ranges), F(mult), F(crit), F(hit_chance), F(rate))


def read(*rows, source="amulet"):
    return em.read_stats([(source, s, v) for s, v in rows])


SC = em.Scenario(enemy_level=82)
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
        cat.build(CONSTANTS, POPUPS, BUFFS, [1], [1], ["shock_chance_+%"], CSD)


def test_the_electrocute_constant_is_milliseconds_and_the_freeze_constant_seconds_with_a_divisor():
    assert SNAP["constants"]["ElectrocuteDuration"] // 1000 == 5 and SNAP["constants"]["FreezeDuration"] == 4
    with pytest.raises(ValueError, match="whole seconds"):
        snap(constants={"ElectrocuteDuration": (5500, 1)})


def test_the_vocabulary_is_in_the_snapshot_and_the_unmodelled_stats_are_reported_with_their_reason():
    assert set(SNAP["stats"]) == set(cat.STATS) and set(cat.VOCAB) < set(cat.STATS)
    inp = read(("can_apply_additional_shock", 1), ("shock_maximum_magnitude_+", 10), ("shock_effect_+%", 10))
    assert [r[1] for r in inp.consumed] == ["shock_effect_+%"]
    assert [r[1] for r in inp.skipped] == ["can_apply_additional_shock", "shock_maximum_magnitude_+"]


# ---------------------------------------------------------------- shock

def test_shock_chance_is_one_percent_per_four_percent_of_the_threshold_dealt():
    e = em.shock(SNAP, read(("all_damage_can_shock", 1)), hit([("physical", 100, 100)]), SC)
    assert e["chance_on_hit"] == F(100 * 25, THRESHOLD) == F(1, 4) and e["chance_per_hit"] == F(1, 400)
    e = em.shock(SNAP, read(), LIGHTNING, SC)
    assert e["chance_on_hit"] == F(1, 4) and e["chance_on_crit"] == F(1, 2)   # the fixture crit multiplier is 2
    e = em.shock(SNAP, read(), hit([("lightning", 100, 100)], crit=F(1, 2), mult=3), SC)
    assert e["chance_on_hit"] == F(1, 4) and e["chance_on_crit"] == F(3, 4) and e["chance_per_hit"] == F(1, 200)
    # a threshold increase divides it
    e = em.shock(SNAP, read(), LIGHTNING, em.Scenario(enemy_level=82, threshold_inc=(("rare", 100),)))
    assert e["chance_on_hit"] == F(1, 8)


def test_shock_chance_adds_the_base_then_the_increases_and_is_capped_and_drenched_is_more():
    inp = read(("base_chance_to_shock_%", 10), ("shock_chance_+%", 20), ("ailment_chance_+%", 30))
    e = em.shock(SNAP, inp, LIGHTNING, SC)
    assert e["chance_on_hit"] == (F(1, 4) + 10) * F(150, 100)
    assert em.shock(SNAP, read(("base_chance_to_shock_%", 90)), hit([("lightning", 10 ** 6, 10 ** 6)]), SC)["chance_on_hit"] == 100
    d = em.shock(SNAP, read(), LIGHTNING, em.Scenario(enemy_level=82, drenched=True))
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
        em.shock(SNAP, read(), LIGHTNING, em.Scenario())
    with pytest.raises(ValueError, match="enemy level"):
        em.freeze(SNAP, read(), COLD, em.Scenario(enemy_level=101))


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
    up, mean = em.strongest([(F(1, 2), F(50)), (F(1, 2), F(30))], F(1))
    assert up == 1 and mean == F(50, 2) + F(30, 2)
    assert em.strongest([], F(8)) == (0, 0) and em.strongest([(F(1, 2), F(5))], F(0)) == (0, 0)


# ---------------------------------------------------------------- freeze

def test_freeze_buildup_is_the_scale_times_the_damage_over_the_poise_threshold():
    e = em.freeze(SNAP, read(), COLD, SC)
    assert e["buildup_per_hit_percent"] == F(21, 10) / POISE * 100 * 1000 == F(21, 2)
    assert e["hits_to_fill"] == 10 and e["time_to_fill_s"] == 10 and e["duration_s"] == 4
    assert e["downtime"] == F(4, 14) and e["cycle_s"] == 14 and e["bar_decay"] == "none stated by the client"
    assert e["primed_at_percent"] == [40, 50, 60, 70] and e["consumes_extra"] == {"rare": 1, "unique": 2}


def test_freeze_buildup_increases_come_from_its_stat_and_the_ailment_application_stats():
    inp = read(("hit_damage_freeze_multiplier_+%", 50), ("ailment_chance_+%", 10), ("freeze_duration_+%", 50),
               ("chill_and_freeze_duration_+%", 50), ("combined_hit_damage_freeze_multiplier_+%_final", 50))
    e = em.freeze(SNAP, inp, COLD, SC)
    assert e["increased_percent"] == 60 and e["more_factor"] == F(3, 2)
    assert e["buildup_per_hit_percent"] == F(21, 2) * F(16, 10) * F(3, 2)
    assert e["duration_s"] == 8 and e["hits_to_fill"] == 4
    d = em.freeze(SNAP, read(), COLD, em.Scenario(enemy_level=82, drenched=True))
    assert d["buildup_per_hit_percent"] == F(21, 2) * F(5, 4) and d["hits_to_fill"] == 8 and d["downtime"] == F(4, 12)
    # buildup while the target is chilled counts for the share of time it is
    c = em.freeze(SNAP, read(("freeze_buildup_+%_if_chilled", 20)), COLD, SC, chill_uptime=F(1, 2))
    assert c["increased_percent"] == 10
    assert em.freeze(SNAP, read(), hit([("fire", 10, 10)]), SC)["downtime"] == 0


def test_the_poise_threshold_is_the_bar_not_the_ailment_threshold():
    e = em.freeze(SNAP, read(), COLD, SC)
    s = snap()
    s["poise_threshold"] = [40000] * 100
    assert em.freeze(s, read(), COLD, SC)["buildup_per_hit_percent"] == e["buildup_per_hit_percent"] / 2
    s["ailment_threshold"] = [1] * 100
    assert em.freeze(s, read(), COLD, SC)["buildup_per_hit_percent"] == e["buildup_per_hit_percent"] / 2
    assert em.freeze(SNAP, read(), COLD, em.Scenario(enemy_level=82, threshold_inc=(("boss", 100),)))["poise_threshold"] == 2 * POISE


def test_freeze_with_crits_uses_the_mean_buildup_per_hit():
    e = em.freeze(SNAP, read(), hit([("cold", 1000, 1000)], crit=F(1, 2), mult=3), SC)
    assert e["buildup_per_hit_percent"] == F(21, 2) * 2 and e["buildup_on_crit_percent"] == F(21, 2) * 3


# ---------------------------------------------------------------- electrocute

def test_electrocute_needs_the_damage_to_be_allowed_to_build_it():
    assert em.electrocute(SNAP, read(), LIGHTNING, SC)["reason"].startswith("no lightning damage allowed")
    e = em.electrocute(SNAP, read(("base_lightning_damage_can_electrocute", 1)), hit([("lightning", 1000, 1000)]), SC)
    assert e["buildup_per_hit_percent"] == F(17, 10) / POISE * 100 * 1000 == F(17, 2)
    assert e["hits_to_fill"] == 12 and e["duration_s"] == 5 and e["downtime"] == F(5, 17)
    only_fire = em.electrocute(SNAP, read(("base_lightning_damage_can_electrocute", 1)), hit([("fire", 1000, 1000)]), SC)
    assert only_fire["applies"] is False
    allp = em.electrocute(SNAP, read(("all_damage_can_electrocute", 1)), hit([("fire", 1000, 1000)]), SC)
    assert allp["applies"] and allp["buildup_per_hit_percent"] == F(17, 2)


def test_electrocute_duration_buildup_increase_and_the_damage_electrocuted_enemies_take():
    inp = read(("all_damage_can_electrocute", 1), ("hit_damage_electrocute_multiplier_+%", 100), ("electrocute_duration_+%", 20),
               ("electrocuted_enemy_damage_taken_+%", 10))
    e = em.electrocute(SNAP, inp, hit([("lightning", 1000, 1000)]), SC)
    assert e["buildup_per_hit_percent"] == F(17, 2) * 2 and e["hits_to_fill"] == 6 and e["duration_s"] == 6
    assert e["downtime"] == F(6, 12) and e["damage_taken_multiplier"] == 1 + F(1, 2) * F(10, 100)
    assert em.electrocute(SNAP, read(("electrocuted_enemy_damage_taken_+%", 10)), LIGHTNING, SC)["damage_taken_multiplier"] == 1


def test_the_electrified_impale_explosion_builds_800_percent_more_electrocution():
    scen = em.Scenario(enemy_level=82, impale_explosions=(("stored 1000", 1000, 1),))
    e = em.electrocute(SNAP, read(), hit([("fire", 1, 1)]), scen)
    # 40 percent of 1000 stored = 400 damage, 1.7 / 20000 * 100 percent per damage, 9 times (800 percent more)
    assert e["explosions"][0]["damage"] == 400 and e["explosions"][0]["buildup_percent"] == F(17, 10) / POISE * 100 * 400 * 9
    assert e["time_to_fill_s"] == 100 / e["buildup_per_second_percent"] and e["downtime"] == 5 / (5 + e["time_to_fill_s"])
    # hits add to it
    both = em.electrocute(SNAP, read(("all_damage_can_electrocute", 1)), hit([("fire", 1000, 1000)]), scen)
    assert both["buildup_per_second_percent"] == e["buildup_per_second_percent"] + F(17, 2)


# ---------------------------------------------------------------- the effects

def test_the_effects_combine_damage_taken_action_speed_and_downtime():
    sh = em.shock(SNAP, read(("always_shock", 1)), LIGHTNING, SC)
    ch = em.chill(SNAP, read(), hit([("cold", 4000, 4000)]), SC)
    fr = em.freeze(SNAP, read(), COLD, SC)
    el = em.electrocute(SNAP, read(("base_lightning_damage_can_electrocute", 1), ("electrocuted_enemy_damage_taken_+%", 10)),
                        hit([("lightning", 1000, 1000)]), SC)
    eff = em.combine(sh, ch, fr, el)
    assert eff["damage_taken_multiplier"] == F(12, 10) * el["damage_taken_multiplier"]
    assert eff["enemy_action_speed"] == F(6, 10) and eff["enemy_downtime"] == 1 - F(10, 14) * F(12, 17)
    assert eff["enemy_output_factor"] == (1 - eff["enemy_downtime"]) * F(6, 10)
    none = em.combine({}, {}, {}, {})
    assert none["damage_taken_multiplier"] == 1 and none["enemy_output_factor"] == 1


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
    out = sc.score_elemental(b, bare(), em.Scenario(enemy_level=82, stats=stats(("all_damage_can_shock", 1), ("always_shock", 1),
                                                                                ("shock_effect_+%", 50))))
    assert out.status == "scored" and out.community.digest == plain.digest and out.hit_dps == plain.dps
    assert out.rule == cs.RULE + "+elemental" and set(k for k, v in out.ailments.items() if v["applies"]) == {"shock"}
    assert out.effects["damage_taken_multiplier"] == F(13, 10) and out.dps == plain.dps * F(13, 10)
    assert out.digest and out.as_dict()["schema"] == "evaluation.elemental_score/1"
    assert scorer().score(b, bare()).digest == plain.digest   # the score of a scorer with the snapshot is the same score
    assert [r[1] for r in out.consumed] == ["all_damage_can_shock", "always_shock", "shock_effect_+%"] or len(out.consumed) == 3


def test_freeze_and_electrocute_downtime_scale_the_enemy_hit_rate_in_the_survival_numbers():
    sc = scorer()
    b = build()
    plain = sc.score(b, bare())
    out = sc.score_elemental(b, bare(), em.Scenario(enemy_level=82, stats=stats(("all_damage_can_freeze", 1), ("physical_damage_can_chill", 1),
                                                                                ("hit_damage_freeze_multiplier_+%", 4000))))
    assert out.status == "scored" and out.effects["enemy_downtime"] > 0 and out.effects["enemy_output_factor"] < 1
    if plain.survival is not None:
        assert out.survival["enemy_hit_rate"] == pytest.approx(bare().hit.hit_rate * float(out.effects["enemy_output_factor"]))
        assert out.survival["time_to_death"] >= plain.survival["time_to_death"]
        assert out.survival["community_time_to_death"] == plain.survival["time_to_death"]


def test_the_scorer_without_the_snapshot_refuses_and_a_missing_level_is_a_refusal():
    engine, costs = attack_engine(ALL_V3, "v3")
    plain = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    with pytest.raises(ValueError, match="elemental ailments snapshot"):
        plain.score_elemental(build(), bare(), em.Scenario(enemy_level=82))
    out = scorer().score_elemental(build(), bare(), em.Scenario(stats=stats(("all_damage_can_shock", 1))))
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
        return em.chill(SNAP, read(), cold, em.Scenario(enemy_level=82, **kw))["action_speed_factor"]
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
    e = em.freeze(SNAP, read(), COLD, em.Scenario(enemy_level=82, consumed=(("freeze", 1),)))
    assert e["held_s"] == 1 and e["consume_immunity_s"] == 1 and e["cycle_s"] == 12 and e["downtime"] == F(1, 12)
    assert em.freeze(SNAP, read(), COLD, SC)["consume_immunity_s"] == 0


def test_electrocute_applies_jolt_to_lightning_damage_for_its_duration():
    el = em.electrocute(SNAP, read(("all_damage_can_electrocute", 1)), hit([("lightning", 1000, 1000)]), SC)
    assert el["jolt_uptime"] == el["downtime"] and el["jolt_lightning_taken_percent"] == 5
    eff = em.combine({}, {}, {}, el, F(1, 2))
    assert eff["jolt_multiplier"] == 1 + F(1, 2) * el["downtime"] * F(5, 100)
    assert em.combine({}, {}, {}, el)["jolt_multiplier"] == 1
