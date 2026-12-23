"""Stun, heavy stun, poise, daze and pin (#345, opt-in): the snapshot, the bar, the player's stun and `ClientScorer.score_stun`.
The snapshot is the committed one of docs/evidence/stun (Steam build 27491293); the scorer runs on the synthetic engine of test_client_score."""
import copy
import json
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402
from test_client_score import ALL_V3, attack_engine, build, profile, v3_entry  # noqa: E402

from pob2opt.catalog import stun as catalog  # noqa: E402
from pob2opt.combat import crowd_control as control, stun as model  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402

EVIDENCE = ROOT / "docs" / "evidence" / "stun"
RAW = json.loads((EVIDENCE / "stun-snapshot.json").read_text(encoding="utf-8"))
SNAP = catalog.load(RAW, content_hash(RAW))


def rows(*pairs):
    return [("declared", s, v) for s, v in pairs]


def inputs(*pairs, **kw):
    return model.read_stats(SNAP, rows(*pairs), **kw)


# ---- the snapshot ---------------------------------------------------------------------------------------------------------------

def test_the_snapshot_holds_the_client_values():
    c, r, ot = SNAP["constants"], SNAP["rules"], SNAP["ot"]
    assert (c["HeavyStunDamageScale"], c["HeavyStunThresholdModifier"], c["HeavyStunModifierDuration"]) == (0.58, 500, 16.5)
    assert (c["PinDamageScale"], c["PinDuration"], c["PinThresholdModifier"], c["PinModifierDuration"]) == (4.2, 3, 500, 13)
    assert (r["player_physical_more"], r["monster_physical_more"], r["monster_melee_more"]) == (50, 100, 33)
    assert (r["primed_normal"], r["primed_magic"], r["primed_rare"], r["primed_unique"]) == (40, 50, 60, 70)
    assert (r["daze_duration"], r["daze_more_buildup"]) == (8, 50)
    assert ot["monster"]["base_heavy_stun_duration_ms"] == 2000 and ot["monster"]["poise_decay_delay_ms"] == 8000
    assert ot["monster"]["poise_decay_%_per_second"] == 5 and ot["character"]["stun_base_duration_override_ms"] == 500
    assert SNAP["rarity_poise_final"] == {"magic": 26, "rare": 125, "unique": 500}
    assert SNAP["poise_threshold"][81] == 236905 and len(SNAP["poise_threshold"]) == 100
    assert all(s in SNAP["stats"] for s in catalog.STATS)


def test_a_snapshot_with_another_digest_or_schema_is_refused():
    with pytest.raises(ValueError):
        catalog.load(RAW, "0" * 64)
    with pytest.raises(ValueError):
        catalog.load({"schema": "x"}, content_hash({"schema": "x"}))


def test_a_popup_that_changes_its_numbers_refuses_the_snapshot():
    popups = copy.deepcopy(SNAP["popups"])
    assert catalog.rules_from_text(popups) == SNAP["rules"]
    popups["Daze"] = popups["Daze"].replace("8 seconds", "9 seconds")
    assert catalog.rules_from_text(popups)["daze_duration"] == 9
    popups["PrimedStun"] = popups["PrimedStun"].replace("at least 40%", "at least forty percent")
    with pytest.raises(ValueError, match="primed"):
        catalog.rules_from_text(popups)
    popups = copy.deepcopy(SNAP["popups"])
    popups["Cold"] = "Cold damage."
    with pytest.raises(ValueError, match="rule this model reads"):
        catalog.rules_from_text(popups)


def test_ot_values_are_parsed_by_name():
    text = "a = 1\r\n\tpoise_decay_delay_ms = 8000\r\n\tbase_heavy_stun_duration_ms = 2000\r\nother = 5\r\n"
    assert catalog.parse_ot(text, catalog.OT_STATS) == {"poise_decay_delay_ms": 8000, "base_heavy_stun_duration_ms": 2000}


# ---- poise ----------------------------------------------------------------------------------------------------------------------

def test_poise_threshold_is_the_level_row_with_the_variety_and_rarity():
    assert model.poise_threshold(SNAP, 82) == 236905
    assert model.poise_threshold(SNAP, 1) == 30
    assert model.poise_threshold(SNAP, 82, "magic") == int(F(236905 * 126, 100))
    assert model.poise_threshold(SNAP, 82, "unique") == 236905 * 6
    index = next(i for i, (_, p) in enumerate(SNAP["varieties"]) if p == 125)
    vid = SNAP["varieties"][index][0]
    assert model.poise_threshold(SNAP, 82, "normal", (index, vid)) == int(F(236905 * 125, 100))
    # truncated after the variety, rounded after the rarity (client 0x282b9b0, 0x2643be0): 296131.25 to 296131, x 2.25 = 666294.75 to 666295
    assert model.poise_threshold(SNAP, 82, "rare", (index, vid)) == 666295
    index = next(i for i, (_, p) in enumerate(SNAP["varieties"]) if p == 138)  # 326928.9 to 326928, x 6
    assert model.poise_threshold(SNAP, 82, "unique", (index, SNAP["varieties"][index][0])) == 1961568
    with pytest.raises(ValueError, match="not"):
        model.poise_threshold(SNAP, 82, "normal", (index, "Metadata/Other"))
    with pytest.raises(ValueError, match="level"):
        model.poise_threshold(SNAP, 101)
    with pytest.raises(ValueError, match="rarity"):
        model.poise_threshold(SNAP, 82, "boss")


# ---- the bar --------------------------------------------------------------------------------------------------------------------

def test_the_bar_fills_with_a_penalty_window_after_each_stun():
    out = model.cycle(F(10), F(1), F(2), F(500), F(33, 2), F(8), F(5), F(40))
    window = F(29, 2)                      # the 16.5 s of the penalty counted from the stun's start, less the 2 s stunned
    acc = window * F(10, 6)                # a hit builds a sixth while the threshold is six times higher
    fill = window + (100 - acc) / 10
    assert out["stuns"] and out["fill_s"] == fill and out["cycle_s"] == fill + 2 and out["downtime"] == 2 / (fill + 2)
    t_prime = window + (40 - acc) / 10     # 40 percent is passed after the penalty window ends
    assert out["primed_uptime"] == (fill - t_prime + 2) / (fill + 2)


def test_a_bar_that_fills_inside_the_window_takes_the_full_threshold_ratio():
    out = model.cycle(F(100), F(2), F(2), F(500), F(33, 2), F(8), F(5), F(40))
    assert out["fill_s"] == 100 / (F(100) * 2 / 6)


def test_decay_comes_off_each_gap_after_the_delay():
    slow = model.cycle(F(30), F(1, 10), F(2), F(500), F(33, 2), F(8), F(5), F(40))   # a hit every 10 s: 2 s past the delay, 10 percent gone
    assert slow["net_per_hit"] == 20
    dead = model.cycle(F(10), F(1, 10), F(2), F(500), F(33, 2), F(8), F(5), F(40))
    assert not dead["stuns"] and dead["downtime"] == 0 and dead["reason"] == "the bar empties between hits"
    assert not model.cycle(F(0), F(1), F(2), F(500), F(33, 2), F(8), F(5), F(40))["stuns"]


def hit(**types):
    return {t: F(v) for t, v in types.items()}


def deal(inp, scenario, damage, crit=None, crit_p=F(0), rate=F(1), melee=False):
    return model.dealt(SNAP, inp, scenario, damage, crit or {}, crit_p, F(1), rate, melee)


def test_buildup_is_damage_times_scale_over_poise_with_physical_and_melee_bonuses():
    s = model.Scenario(enemy_level=82)
    base = F(29, 50) / 236905 * 100        # percent of the bar per point of damage
    assert deal(inputs(), s, hit(fire=1000))["heavy_stun"]["per_hit"] == 1000 * base
    assert deal(inputs(), s, hit(physical=1000))["heavy_stun"]["per_hit"] == 1000 * base * F(3, 2)
    assert deal(inputs(), s, hit(physical=1000), melee=True)["heavy_stun"]["per_hit"] == 1000 * base * F(9, 4)
    assert deal(inputs(), s, hit(cold=1000, fire=1000))["heavy_stun"]["per_hit"] == 1000 * base   # Cold cannot build Heavy Stun
    inc = deal(inputs(("hit_damage_stun_multiplier_+%", 40)), s, hit(fire=1000))
    assert inc["heavy_stun"]["per_hit"] == 1000 * base * F(14, 10)
    crit = deal(inputs(), s, hit(fire=1000), hit(fire=2000), F(1, 2))
    assert crit["heavy_stun"]["per_hit"] == 1500 * base


def test_rarity_raises_the_threshold_and_the_primed_share():
    a = deal(inputs(), model.Scenario(enemy_level=82), hit(fire=1000))["heavy_stun"]
    u = deal(inputs(), model.Scenario(enemy_level=82, rarity="unique"), hit(fire=1000))["heavy_stun"]
    assert (a["prime_percent"], u["prime_percent"]) == (40, 70)
    assert u["per_hit"] == a["per_hit"] / 6


def test_daze_adds_its_share_of_buildup_by_its_uptime_and_magnitude():
    s = model.Scenario(enemy_level=82)
    plain = deal(inputs(), s, hit(fire=1000), rate=F(2))
    dazed = deal(inputs(("base_chance_to_daze_%", 100)), s, hit(fire=1000), rate=F(2))
    up = dazed["daze"]["uptime"]
    assert dazed["daze"]["chance_per_hit"] == 1 and 0.99 < up < 1 and dazed["daze"]["extra_buildup"] == F(1, 2)
    assert dazed["heavy_stun"]["per_hit"] == plain["heavy_stun"]["per_hit"] * (1 + up / 2)
    strong = deal(inputs(("base_chance_to_daze_%", 100), ("daze_magnitude_+%", 100)), s, hit(fire=1000), rate=F(2))
    assert strong["daze"]["extra_buildup"] == 1
    assert plain["daze"]["uptime"] == 0


def test_pin_is_declared_and_builds_from_physical_damage_only():
    s = model.Scenario(enemy_level=82, pins=True)
    out = deal(inputs(("hit_damage_pin_multiplier_+%", 50), ("pin_duration_+%", 100)), s, hit(physical=1000, fire=1000))
    assert out["pin"]["per_hit"] == 1000 * F(42, 10) / 236905 * 100 * F(3, 2)
    assert out["pin"]["duration_s"] == 6
    assert "pin" not in deal(inputs(), model.Scenario(enemy_level=82), hit(physical=1000))


def test_a_missing_level_is_refused():
    with pytest.raises(ValueError, match="level"):
        deal(inputs(), model.Scenario(), hit(fire=1))


# ---- stun taken -----------------------------------------------------------------------------------------------------------------

def taken(*pairs, life=1000, es=0, damage=None, rate=0, evade=0, melee=False, shield_pool=None, **kw):
    return model.taken(SNAP, inputs(*pairs, **kw), life, es, damage or {"fire": 300}, rate, evade, melee, shield_pool)


def test_the_threshold_is_life_with_flat_energy_shield_and_increased():
    assert taken()["threshold"] == 1000
    assert taken(("stun_threshold_+", 100), ("stun_threshold_+%", 50))["threshold"] == 1650
    assert taken(("add_%_maximum_energy_shield_to_stun_threshold", 10), es=500)["threshold"] == 1050
    assert taken(("stun_threshold_based_on_energy_shield_instead_of_life", 1), es=400)["threshold"] == 400


def test_the_energy_shield_share_of_the_threshold_is_rounded_and_can_come_from_mana():
    row = ("add_%_maximum_energy_shield_to_stun_threshold", 25)
    assert taken(row, life=1000, es=101)["threshold"] == 1025  # 25.25
    assert taken(row, life=1000, es=102)["threshold"] == 1026  # 25.5
    assert taken(row, life=1000, es=102, shield_pool=400)["threshold"] == 1100


def test_chance_is_damage_over_threshold_with_the_monster_bonuses_and_a_minimum():
    assert taken()["chance_per_hit"] == F(3, 10)
    assert taken(damage={"physical": 300})["chance_per_hit"] == F(6, 10)
    assert taken(damage={"physical": 300}, melee=True)["chance_per_hit"] == F(6, 10) * F(133, 100)
    assert taken(damage={"fire": 100})["chance_per_hit"] == 0   # under 15 percent counts as 0
    assert taken(damage={"fire": 150})["chance_per_hit"] == F(15, 100)
    assert taken(damage={"fire": 5000})["chance_per_hit"] == 1


def test_avoidance_and_immunity_remove_the_chance():
    assert taken(("base_avoid_stun_%", 25))["chance_per_hit"] == F(3, 10) * F(3, 4)
    assert taken(("base_avoid_stun_%", 150))["chance_per_hit"] == 0
    assert taken(("base_cannot_be_stunned", 1))["chance_per_hit"] == 0
    assert taken(("cannot_be_light_stunned", 1))["stunned_share"] == 0


def test_duration_is_the_base_scaled_by_duration_and_recovery_and_the_share_follows():
    t = taken(rate=F(1, 100))              # so rare that the repeat rule is negligible
    assert t["duration_s"] == F(1, 2)
    assert taken(("stun_duration_on_self_+%", 100))["duration_s"] == 1
    assert taken(("base_stun_recovery_+%", 100))["duration_s"] == F(1, 4)
    lam = t["stuns_per_s"]
    assert lam == F(1, 100) * t["chance_per_hit"] and t["stunned_share"] == lam / 2 / (1 + lam / 2)
    assert abs(taken(rate=F(1, 100), evade=50)["stuns_per_s"] - lam / 2) < F(1, 10 ** 4)


def test_each_recent_stun_raises_the_threshold_linearly_and_the_count_is_the_steady_state():
    # Character.ot: 50 percent more threshold for each stun in the past 4 s, so the threshold is (100 + 50 N) / 100 times.
    t = taken(rate=1)
    n = t["recent_stuns"]
    assert t["threshold_final_multiplier"] == 1 + n / 2
    assert abs(n - 4 * t["stuns_per_s"]) < F(1, 10 ** 9)                    # N is the stuns in the 4 s window
    assert abs(t["chance_per_hit"] - F(3, 10) / (1 + n / 2)) < F(1, 10 ** 9)   # the chance of the raised threshold
    assert t["chance_per_hit"] < F(3, 10) and n > 0
    assert taken(rate=0)["recent_stuns"] == 0 and taken(rate=0)["threshold_final_multiplier"] == 1


def test_a_chance_the_ramp_pushes_under_the_minimum_rests_at_the_minimum():
    t = taken(rate=10, damage={"fire": 200})                                # 20 percent before the ramp, 15 percent is the floor
    assert t["chance_before_minimum"] == F(1, 5)
    n = t["recent_stuns"]
    assert F(1, 5) / (1 + n / 2) == F(15, 100)                              # the threshold has risen to where the chance is the minimum
    assert abs(n - 4 * t["stuns_per_s"]) < F(1, 10 ** 9)
    assert taken(rate=10, damage={"fire": 100})["stunned_share"] == 0


def test_a_certain_stun_holds_the_cap_until_the_ramp_pulls_it_down():
    t = taken(rate=F(1, 2), damage={"fire": 20000})                          # 20 times the threshold: still over 1 at N = 2
    assert t["chance_per_hit"] == 1 and t["recent_stuns"] == 2 and t["threshold_final_multiplier"] == 2


def test_condition_and_scope_stats_need_their_condition_or_weapon():
    c = inputs(("stun_threshold_+%_when_on_full_life", 40))
    assert c.threshold_inc == 0 and "condition not declared: full_life" in c.skipped[0][3]
    assert inputs(("stun_threshold_+%_when_on_full_life", 40), conditions=frozenset({"full_life"})).threshold_inc == 40
    assert inputs(("melee_hit_damage_stun_multiplier_+%", 30)).buildup_inc == 0
    assert inputs(("melee_hit_damage_stun_multiplier_+%", 30), melee=True).buildup_inc == 30
    assert inputs(("mace_hit_damage_stun_multiplier_+%", 30), weapon_class="Two Hand Mace").buildup_inc == 30
    assert inputs(("mace_hit_damage_stun_multiplier_+%", 30), weapon_class="Bow").buildup_inc == 0
    local = model.read_stats(SNAP, [("item:Weapon 1:x", "local_hit_damage_stun_multiplier_+%", 20)], attack=True)
    assert local.buildup_inc == 20
    assert model.read_stats(SNAP, [("item:Ring 1:x", "local_hit_damage_stun_multiplier_+%", 20)], attack=True).buildup_inc == 0


def test_a_stat_of_a_part_that_did_not_run_is_not_counted_read():
    inp = inputs(("hit_damage_pin_multiplier_+%", 50), ("stun_threshold_+%", 10))
    kept, dropped = model.used(inp, {"heavy", "taken"})
    assert [k[1] for k in kept] == ["stun_threshold_+%"] and "not modelled" in dropped[0][-1]


# ---- the scorer -----------------------------------------------------------------------------------------------------------------

def scorer(stun=SNAP):
    engine, costs = attack_engine()
    return cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, stun=stun)


def test_score_stun_needs_the_snapshot_and_changes_nothing_else():
    with pytest.raises(ValueError, match="stun"):
        scorer(None).score_stun(build(), profile(), model.Scenario(enemy_level=50))
    plain, on = tcs.scorer(), scorer()
    assert on.rule == plain.rule and on.score(build(), profile()).digest == plain.score(build(), profile()).digest
    with pytest.raises(ValueError, match="catalog.stun/1"):
        scorer({"schema": "x"})


def test_a_scored_stun_report_carries_the_community_score_and_its_rule():
    out = scorer().score_stun(build(), profile(), model.Scenario(enemy_level=50))
    assert out.status == "scored" and out.rule.endswith("+stun") and out.hit_dps == out.community.dps
    assert out.dealt["poise_threshold"] == SNAP["poise_threshold"][49]
    assert 0 <= out.enemy_downtime < 1 and 0 <= out.player_stunned < 1
    assert abs(out.dps - out.community.dps * (1 - out.player_stunned)) < F(1, 10 ** 9)
    assert out.as_dict()["schema"] == "evaluation.stun_score/1" and out.digest
    assert out.digest == scorer().score_stun(build(), profile(), model.Scenario(enemy_level=50)).digest


def test_the_enemy_level_is_required():
    out = scorer().score_stun(build(), profile(), model.Scenario())
    assert out.status == "refused" and "level" in out.reasons[0]


def test_stun_avoidance_and_threshold_move_the_dps_and_the_survival():
    s = scorer()
    base = s.score_stun(build(), profile(), model.Scenario(enemy_level=50))
    safe = s.score_stun(build(), profile(), model.Scenario(enemy_level=50, stats=rows(("base_avoid_stun_%", 50))))
    tough = s.score_stun(build(), profile(), model.Scenario(enemy_level=50, stats=rows(("stun_threshold_+%", 100))))
    assert safe.player_stunned < base.player_stunned and safe.dps > base.dps
    assert tough.taken["threshold"] == 2 * base.taken["threshold"] and tough.player_stunned < base.player_stunned
    assert [c[1] for c in safe.consumed] == ["base_avoid_stun_%"]


def test_buildup_stats_move_the_enemy_downtime_and_through_it_the_survival():
    s = scorer()
    plain = s.score_stun(build(), profile(), model.Scenario(enemy_level=1))
    more = s.score_stun(build(), profile(), model.Scenario(enemy_level=1, stats=rows(("hit_damage_stun_multiplier_+%", 400))))
    assert more.dealt["heavy_stun"]["per_hit"] > plain.dealt["heavy_stun"]["per_hit"]
    assert more.enemy_downtime > plain.enemy_downtime > 0
    assert more.survival["enemy_hit_rate"] < plain.survival["enemy_hit_rate"] < profile().hit.hit_rate
    assert more.survival["time_to_death"] >= plain.survival["time_to_death"]


def test_unconsumed_stats_are_listed_as_skipped_not_read():
    out = scorer().score_stun(build(), profile(), model.Scenario(enemy_level=50, stats=rows(("hit_damage_pin_multiplier_+%", 50))))
    assert out.consumed == () and out.skipped and "not modelled" in out.skipped[0][-1]
    out = scorer().score_stun(build(), profile(), model.Scenario(enemy_level=50, pins=True, stats=rows(("hit_damage_pin_multiplier_+%", 50))))
    assert [c[1] for c in out.consumed] == ["hit_damage_pin_multiplier_+%"] and "pin" in out.dealt


# ---- bonuses against enemy states --------------------------------------------------------------------------------------------------

HEAVY_ROW = v3_entry("SupHeavy", ("x_heavy", "Damage", "MORE", 50, None, (), ("against Heavy Stunned Enemies",), None))
DAZED_ROW = v3_entry("SupDazed", ("x_dazed", "Damage", "MORE", 30, None, (), ("against Dazed Enemies",), None))
STUNNED_ROW = v3_entry("SupStunned", ("x_stunned", "Damage", "MORE", 20, None, (), ("against Stunned Enemies",), None))
OTHER_ROW = v3_entry("SupOther", ("x_other", "Damage", "MORE", 70, None, (), ("while on Low Life",), None))


def state_scorer(*rows):
    engine, costs = attack_engine((*ALL_V3, *rows), "v3")
    return cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, stun=SNAP)


def with_(*ids, **kw):
    return build(supports=tuple((i, 1) for i in ids), **kw)


def test_a_bonus_against_heavy_stunned_enemies_is_weighted_by_the_downtime():
    s = state_scorer(HEAVY_ROW)
    scenario = model.Scenario(enemy_level=1)
    out = s.score_stun(with_("SupHeavy"), profile(), scenario)
    plain = s.score(with_("SupHeavy"), profile()).dps
    held = s.score(with_("SupHeavy", conditions=frozenset({"against Heavy Stunned Enemies"})), profile()).dps
    assert held > plain and out.hit_dps == plain
    d = out.enemy_downtime
    assert abs(out.dps - (plain * (1 - d) + held * d) * (1 - out.player_stunned)) < F(1, 10 ** 8)
    assert out.states == {"heavy": {"uptime": d, "words": ["against Heavy Stunned Enemies", "against Stunned Enemies"]}}
    assert [c[1] for c in out.consumed] == ["Damage"]
    assert out.coverage > s.score(with_("SupHeavy"), profile()).coverage
    plain_out = state_scorer().score_stun(build(), profile(), scenario)
    assert plain_out.states == {}


def test_stunned_and_heavy_stunned_share_a_state_and_dazed_is_its_own():
    s = state_scorer(STUNNED_ROW, DAZED_ROW)
    daze = rows(("base_chance_to_daze_%", 100))
    out = s.score_stun(with_("SupStunned", "SupDazed"), profile(), model.Scenario(enemy_level=1, stats=daze))
    assert sorted(out.states) == ["dazed", "heavy"] and out.states["dazed"]["uptime"] > F(9, 10)
    # without a daze chance the Dazed state has no uptime and is not used
    assert sorted(s.score_stun(with_("SupStunned", "SupDazed"), profile(), model.Scenario(enemy_level=1)).states) == ["heavy"]


def test_a_row_with_another_unmet_condition_or_a_declared_state_is_left_alone():
    assert state_scorer(OTHER_ROW).score_stun(with_("SupOther"), profile(), model.Scenario(enemy_level=1)).states == {}
    given = state_scorer(HEAVY_ROW).score_stun(with_("SupHeavy", conditions=frozenset({"against Heavy Stunned Enemies"})), profile(),
                                               model.Scenario(enemy_level=1))
    assert given.states == {}                              # the caller holds the state: no weighting on top


# ---- coverage and the reference ---------------------------------------------------------------------------------------------------

def test_the_coverage_claims_cover_the_vocabulary_and_name_what_is_only_partial():
    import coverage_map
    modeled, declared, partial = coverage_map.stun_claims()
    first = set(catalog.VOCAB) | set(model.STATE_STATS)
    assert set(modeled) | set(declared) | set(partial) == first | set(control.claims(coverage_map.skill_kind_counts()))
    assert set(partial) == set(control.KIND) and not set(partial) & (set(modeled) | set(declared)) and not set(modeled) & set(declared)
    assert {"stun_threshold_+%", "hit_damage_pin_multiplier_+%", control.IMMOBILISE} <= set(modeled) and control.PER_RAGE in declared
    assert all(reason for _, reason in (*declared.values(), *partial.values()))


def test_the_saved_reference_rows_agree_with_the_engine():
    import check_stun_pob
    pob = json.loads((EVIDENCE / "pob-results.json").read_text(encoding="utf-8"))
    rows_ = check_stun_pob.engine_side(SNAP, pob)
    assert not [r for r in rows_ if r["status"] == "different"]
    assert sum(r["status"] == "equal" for r in rows_) >= 20
    assert json.loads((EVIDENCE / "oracle-rows.json").read_text(encoding="utf-8")) == rows_
