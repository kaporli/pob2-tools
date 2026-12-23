"""Stun, pin and crowd control by the client's functions (#345, opt-in): `combat.crowd_control` and `ClientScorer.score_stun` with its scenario.
Rows are declared through the scenario; the scorer runs on the synthetic engine of test_client_score with the committed stun snapshot."""
import math
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(Path(__file__).resolve().parent)]
import check_stun_pob as pob  # noqa: E402
from test_client_score import build, profile  # noqa: E402
from test_stun import SNAP, scorer  # noqa: E402

from pob2opt.catalog import action_stats  # noqa: E402
from pob2opt.combat import crowd_control as cc, stun  # noqa: E402

RULES = {"pinned_cannot_evade": True, "recently_s": 4, "cull_normal_pct": 35, "cull_magic_pct": 20, "cull_rare_pct": 10, "cull_unique_pct": 5}


def rows(*pairs):
    return [("declared", s, v) for s, v in pairs]


def on():
    s = scorer()
    s.actions = {"schema": action_stats.SCHEMA, "rules": RULES, "stats": [], "effects": {}, "supports": {}}
    return s


def score(*pairs, level=1, **kw):
    return on().score_stun(build(), profile(), cc.Scenario(enemy_level=level, stats=rows(*pairs), **kw))


def read(*pairs, tags=("Attack", "Melee"), attack=True, **kw):
    return cc.read(rows(*pairs), frozenset(tags), attack, cc.Scenario(**kw))


def reasons(out, stat):
    return [r[-1] for r in out.skipped if r[1] == stat]


def names(out):
    return {r[1] for r in out.consumed}


# ---- reading --------------------------------------------------------------------------------------------------------------------

def test_a_weapon_stat_needs_an_attack_with_the_worn_weapon():
    worn = [("item:Weapon 1", cc.LOCAL_DOUBLE, 1)]
    assert cc.read(worn, frozenset({"Attack"}), True, cc.Scenario())["stun_finals"] == [100]
    assert cc.read(worn, frozenset({"Spell"}), False, cc.Scenario())["skipped"] and read((cc.LOCAL_DOUBLE, 1))["skipped"]


def test_pin_flags_name_the_damage_types_and_need_their_kind_of_skill():
    assert read(("base_fire_damage_can_pin", 1))["pin_types"] == {"fire"}
    assert read(("base_all_damage_can_pin", 1))["pin_types"] == set(cc.TYPES)
    assert read(("all_projectile_damage_can_pin", 1))["pin_types"] == set()
    assert read(("all_projectile_damage_can_pin", 1), tags=("Projectile",))["pin_types"] == set(cc.TYPES)
    assert read(("all_spell_damage_can_pin", 1))["pin_types"] == set()
    assert read(("all_spell_damage_can_pin", 1), tags=("Spell",), attack=False)["pin_types"] == set(cc.TYPES)
    assert read(("all_spell_damage_can_pin", 1), tags=("Warcry",), attack=False)["pin_types"] == set()
    assert read(("cannot_be_light_stunned_while_channelling", 1), tags=("Channel",))["no_stun"] and not read(("cannot_be_light_stunned_while_channelling", 1))["no_stun"]
    assert read((cc.CHANNELLING, 9), tags=("Channel",))["threshold"][cc.CHANNELLING] == 9


def test_conditions_and_rage_are_declared():
    assert read(("stun_threshold_+%_per_rage", 1))["skipped"] and not read(("stun_threshold_+%_per_rage", 1), rage=10)["skipped"]
    assert read(("stun_threshold_+%_when_on_full_life", 9))["skipped"]
    assert read(("stun_threshold_+%_when_on_full_life", 9), conditions=frozenset({"full_life"}))["threshold"]["stun_threshold_+%_when_on_full_life"] == 9
    assert read(("stun_threshold_+%_while_channelling", 9))["skipped"]


# ---- the parts ------------------------------------------------------------------------------------------------------------------

def test_cull_share_rounds_half_away_and_is_capped():
    assert cc.cull_share(RULES, "unique", 0) == F(5, 100)
    assert cc.cull_share(RULES, "unique", 30) == F(7, 100)  # 6.5
    assert cc.cull_share(RULES, "normal", 1000) == 1
    assert cc.cull_share(RULES, "rare", -200) == 0


def test_the_recent_threshold_is_consistent_with_the_stun_rate_it_causes():
    got = {"threshold": {s: 0 for s in cc.THRESHOLD}}
    got["threshold"].update({cc.NOT_RECENT: 40, cc.RECENT: 10})
    seen = []

    def solve(inc):
        seen.append(inc)
        return {"stuns_per_s": F(1, 4)}
    inc, _ = cc.recent(solve, got, F(0), F(4))
    u = 1 - math.exp(-1)
    assert abs(float(inc) - (40 * (1 - u) + 10 * u)) < 1e-6 and seen[0] == 40


def taken_rate(raw, land, minimum=0.0):
    """stuns a second of a stand-in for the player's stun: the chance falls with the threshold increase and is none under the minimum."""
    def solve(inc):
        chance = raw / (1 + float(inc) / 100)
        return {"stuns_per_s": F(land * chance if chance >= minimum else 0).limit_denominator(10 ** 9), "stunned_share": F(0)}
    return solve


def test_the_threshold_per_stun_settles_on_the_rate_it_gives_back():
    got = {"threshold": {**{s: 0 for s in cc.THRESHOLD}, cc.PER_STUN: 50}}
    solve = taken_rate(0.5, 6)
    inc, res = cc.recent(solve, got, F(6), F(4))
    s = res["stuns_per_s"]
    assert s > 0 and abs(float(inc) - 50 * float(s) * 4) < 1e-3 and abs(solve(inc)["stuns_per_s"] - s) < F(1, 10 ** 5)


def test_a_threshold_that_falls_under_the_minimum_chance_averages_both_sides():
    got = {"threshold": {**{s: 0 for s in cc.THRESHOLD}, cc.PER_STUN: 50}}
    inc, res = cc.recent(taken_rate(0.2, 6, minimum=0.15), got, F(6), F(4))
    s = float(res["stuns_per_s"])
    assert abs(0.2 / (1 + 50 * s * 4 / 100) - 0.15) < 1e-3 and 0 < s < 6 * 0.15  # stuns come as often as holds the chance at the minimum
    assert abs(float(inc) - 50 * s * 4) < 1e-2


# ---- the scorer -----------------------------------------------------------------------------------------------------------------

def test_the_client_rules_are_the_default_with_the_action_snapshot_and_agree_with_the_first_model():
    first = scorer().score_stun(build(), profile(), stun.Scenario(enemy_level=1))
    plain, new = on().score_stun(build(), profile(), stun.Scenario(enemy_level=1)), score()
    assert plain == new and new.rule.endswith("+stun+control") and first.rule.endswith("+stun")
    assert (new.dps, new.enemy_downtime, new.player_stunned, new.survival) == (first.dps, first.enemy_downtime, first.player_stunned, first.survival)
    assert on().score(build(), profile()).digest == scorer().score(build(), profile()).digest


def test_a_client_scenario_needs_the_action_snapshot():
    with pytest.raises(ValueError, match="action"):
        scorer().score_stun(build(), profile(), cc.Scenario(enemy_level=1))


def test_a_support_row_the_caller_declares_counts_once():
    stat = "support_overpower_hit_damage_stun_multiplier_+%_final"
    s = on()
    b = build()
    s.actions["effects"] = {b.skill: {"parts": {"1": {"constants": {stat: 50}, "levels": {}}}}}
    base, own = score().dealt["heavy_stun"]["per_hit"], s.score_stun(b, profile(), stun.Scenario(enemy_level=1))
    given = s.score_stun(b, profile(), stun.Scenario(enemy_level=1, stats=(("skill:" + b.skill, stat, 50),)))
    assert abs(own.dealt["heavy_stun"]["per_hit"] / base - F(3, 2)) < F(1, 10 ** 6)
    assert given.dealt["heavy_stun"]["per_hit"] == own.dealt["heavy_stun"]["per_hit"]


def test_immobilisation_and_stun_increases_add_and_the_finals_multiply():
    base = score().dealt["heavy_stun"]["per_hit"]
    inc = score(("hit_damage_stun_multiplier_+%", 50), (cc.IMMOBILISE, 50)).dealt["heavy_stun"]["per_hit"]
    assert abs(inc / base - 2) < F(1, 10 ** 6)
    more = score((cc.IMMOBILISE, 100), ("active_skill_hit_damage_stun_multiplier_+%_final", 50))
    assert abs(more.dealt["heavy_stun"]["per_hit"] / base - 3) < F(1, 10 ** 6)
    assert {cc.IMMOBILISE, "active_skill_hit_damage_stun_multiplier_+%_final"} <= names(more)


def test_cannot_heavy_stun_removes_the_buildup_and_the_rows_that_feed_it():
    out = score(("cannot_heavy_stun", 1), (cc.IMMOBILISE, 100))
    assert out.enemy_downtime == 0 and cc.IMMOBILISE not in names(out) and reasons(out, cc.IMMOBILISE)


def test_pin_builds_from_the_flagged_types_and_removes_evasion():
    none = score(("hit_damage_pin_multiplier_+%", 50), level=10)
    assert "pin" not in none.dealt and reasons(none, "hit_damage_pin_multiplier_+%")
    pinned = score(("base_physical_damage_can_pin", 1), level=10)
    more = score(("base_physical_damage_can_pin", 1), ("hit_damage_pin_multiplier_+%", 100), level=10)
    assert abs(more.dealt["pin"]["per_hit"] - 2 * pinned.dealt["pin"]["per_hit"]) < F(1, 10 ** 6) and more.dealt["pin"]["downtime"] > 0
    assert more.dps > pinned.dps > none.dps  # a pinned enemy evades nothing
    longer = score(("base_physical_damage_can_pin", 1), ("pin_duration_+%", 100), level=10)
    assert longer.dealt["pin"]["duration_s"] == 2 * pinned.dealt["pin"]["duration_s"] and longer.dps > pinned.dps


def test_pin_instead_of_stun_moves_the_stun_buildup_to_pin():
    plain = score(("base_physical_damage_can_pin", 1), ("hit_damage_stun_multiplier_+%", 100))
    out = score(("base_physical_damage_can_pin", 1), ("hit_damage_stun_multiplier_+%", 100), (cc.PIN_INSTEAD, 1))
    assert out.enemy_downtime == 0 and plain.enemy_downtime > 0
    assert out.dealt["pin"]["per_hit"] > plain.dealt["pin"]["per_hit"]


def test_pacified_enemies_hit_less_often_while_pinned():
    pin_only = score(("base_physical_damage_can_pin", 1))
    quiet = score(("base_physical_damage_can_pin", 1), (cc.PACIFY, 1))
    assert quiet.survival["enemy_hit_rate"] < pin_only.survival["enemy_hit_rate"]


def test_blind_maim_and_intimidate_are_left_to_the_debuff_model():
    plain = score()
    out = score(("global_chance_to_blind_on_hit_%", 100), ("global_maim_on_hit", 1), ("chance_to_intimidate_on_hit_%", 100))
    assert (out.dps, out.survival) == (plain.dps, plain.survival) and not out.consumed and "Blind" in out.not_modelled[0]


def test_culling_strike_skips_the_last_share_of_life():
    plain = score()
    unique = score((cc.CULL, 1), rarity="unique")
    base = score(rarity="unique")
    assert abs(unique.dps * F(95, 100) - base.dps) < F(1, 10 ** 6)
    wider = score((cc.CULL, 1), (cc.CULL_THRESHOLD, 100), rarity="unique")
    assert wider.dps > unique.dps
    assert score((cc.CULL_THRESHOLD, 100)).dps == plain.dps  # nothing culls without the strike
    assert reasons(score((cc.CULL, 1), (cc.CULL_RARE, 100)), cc.CULL_RARE)


def test_attribute_and_recent_thresholds_move_the_players_stun():
    base = score()
    out = score(("stun_threshold_+_per_strength", 10), ("stun_threshold_+_per_dexterity", 2))
    assert out.taken["threshold"] == base.taken["threshold"] + 7 * 10 + 15 * 2  # the synthetic class: 7 Str, 15 Dex
    for stat in (cc.NOT_RECENT, cc.RECENT, cc.PER_HIT, cc.PER_STUN):
        more = score((stat, 50))
        assert more.taken["threshold"] > base.taken["threshold"] and more.player_stunned < base.player_stunned, stat
        assert stat in names(more)
    assert score((cc.PER_HIT, 1000)).taken["threshold"] == 2 * base.taken["threshold"]  # up to 100%


def test_the_keystone_takes_the_shield_share_of_the_threshold_from_mana():
    share = ("add_%_maximum_energy_shield_to_stun_threshold", 50)
    base, out = score(share), score(share, (cc.MANA_THRESHOLD, 1))
    assert out.taken["threshold"] == base.taken["threshold"] + 122  # the synthetic build: 244 Mana, no Energy Shield


def test_a_skill_that_cannot_be_stunned_is_not():
    assert score(("skill_cannot_be_stunned", 1)).player_stunned == 0


def test_the_immobilisation_final_multiplies_stun_and_pin():
    flag = ("base_physical_damage_can_pin", 1)
    for state, rows in (("heavy_stun", ()), ("pin", (flag,))):
        base, more = score(*rows, level=10), score(*rows, (cc.IMMOBILISE_FINAL, 50), level=10)
        assert abs(more.dealt[state]["per_hit"] / base.dealt[state]["per_hit"] - F(3, 2)) < F(1, 10 ** 6)
    none = score(flag, (cc.IMMOBILISE_FINAL, -100), level=10)
    assert none.enemy_downtime == 0 and none.dealt["pin"]["downtime"] == 0


@pytest.mark.parametrize("name", sorted({**pob.HEAVY, **pob.TAKEN}))
def test_the_oracle_rows_give_the_same_numbers_as_the_first_model(name):
    """`docs/evidence/stun/oracle-rows.json` compares the first model with the oracle; the client rules agree with it on each row's stats."""
    stats, _, config = {**pob.HEAVY, **pob.TAKEN}[name]
    scenario = stun.Scenario(enemy_level=config.get("enemyLevel", 82), stats=rows(*stats))
    first, client = scorer().score_stun(build(), profile(), scenario), on().score_stun(build(), profile(), scenario)
    assert first.rule.endswith("+stun") and client.rule.endswith("+stun+control")
    assert client.dealt["heavy_stun"]["per_hit"] == first.dealt["heavy_stun"]["per_hit"] > 0
    assert [client.taken[k] for k in ("threshold", "avoid")] == [first.taken[k] for k in ("threshold", "avoid")]


def test_a_dual_wield_build_is_refused_not_a_crash():
    out = on().score_stun(build(hands=("Weapon 1", "Weapon 2")), profile(), cc.Scenario(enemy_level=1))
    assert out.status == "refused" and out.reasons


PIN = ("base_physical_damage_can_pin", 1)
DAZE = ("base_chance_to_daze_%", 100)
SHIELD = ("add_%_maximum_energy_shield_to_stun_threshold", 50)
# modeled stat: (value, the rows it needs beside it, scenario)
CASES = {
    cc.IMMOBILISE: (100, (), {}), cc.IMMOBILISE_FINAL: (100, (), {}), cc.CULL: (1, (), {}), cc.CULL_THRESHOLD: (50, ((cc.CULL, 1),), {}),
    cc.CULL_VS_RARE: (1, (), {"rarity": "rare"}), cc.CULL_RARE: (100, ((cc.CULL, 1),), {"rarity": "rare"}), "stun_threshold_+_per_strength": (10, (), {}),
    "stun_threshold_+_per_dexterity": (10, (), {}), cc.NOT_RECENT: (50, (), {}), cc.RECENT: (50, (), {}), cc.PER_STUN: (50, (), {}),
    cc.PER_HIT: (50, (), {}), "hit_damage_pin_multiplier_+%": (100, (PIN,), {"level": 10}), "pin_duration_+%": (100, (PIN,), {"level": 10}),
    cc.PIN_INSTEAD: (1, (PIN,), {}), "base_physical_damage_can_pin": (1, (), {}), "support_pin_physical_damage_can_pin": (1, (), {}),
    "base_all_damage_can_pin": (1, (), {}), "cannot_pin": (1, (PIN,), {}), "cannot_stun": (1, (), {}), "cannot_heavy_stun": (1, (), {}),
    "cannot_daze": (1, (DAZE,), {}), cc.PACIFY: (1, (PIN,), {}), cc.MANA_THRESHOLD: (1, (SHIELD,), {}), "skill_cannot_be_stunned": (1, (), {}),
}
# read by `read` for a kind of damage, skill or weapon the synthetic skill does not have (tested there)
ELSEWHERE = {s for s, kind in cc.PIN_FLAGS.items() if kind not in ("all", "physical")} | {cc.LOCAL_DOUBLE, cc.CHANNELLING,
                                                                                        "cannot_be_light_stunned_while_channelling"}


@pytest.mark.parametrize("stat", sorted(CASES))
def test_a_modeled_stat_changes_the_dps_or_the_survival(stat):
    value, beside, kw = CASES[stat]
    without, with_it = score(*beside, **kw), score(*beside, (stat, value), **kw)
    assert stat in names(with_it) or stat.startswith("base_chance")
    assert (with_it.dps, with_it.survival) != (without.dps, without.survival)


def test_the_claims_are_the_tested_stats():
    kinds = {"Projectile": (37, 93), "spell": (1, 2), "Channel": (1, 2), "Melee": (1, 2)}
    claims, full = cc.claims(kinds), cc.claims({k: (2, 2) for k in kinds})
    assert {s for s, v in claims.items() if v[0] == "partial"} == set(cc.KIND)  # a stat that names a kind of skill
    assert claims["all_projectile_damage_can_pin"][2] == "scored for 37 of 93 Projectile skills"
    assert {s for s, v in full.items() if v[0] == "modeled"} >= (set(CASES) | ELSEWHERE) - set(cc.DECLARED)
    assert {s for s, v in claims.items() if v[0] == "modeled"} == (set(CASES) | ELSEWHERE) - set(cc.KIND)
    assert {s for s, v in claims.items() if v[0] == "modeled_declared"} == {cc.PER_RAGE, cc.FULL_LIFE, *cc.SHAPESHIFTED}
    assert not any("blind" in s or "maim" in s or "intimidate" in s or "armour" in s for s in {**claims, **cc.skill_claims(kinds)})
    assert set(cc.skill_claims(kinds)) <= set(action_stats.STATS)
