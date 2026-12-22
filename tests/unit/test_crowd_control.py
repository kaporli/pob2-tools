"""Stun, pin and crowd control by the client's functions (#345, opt-in): `combat.crowd_control` and `ClientScorer.score_stun` with its scenario.
Rows are declared through the scenario; the scorer runs on the synthetic engine of test_client_score with the committed stun snapshot."""
import math
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests"), str(Path(__file__).resolve().parent)]
from test_client_score import build, profile  # noqa: E402
from test_stun import SNAP, scorer  # noqa: E402

from pob2opt.catalog import action_stats  # noqa: E402
from pob2opt.combat import crowd_control as cc, stun  # noqa: E402

RULES = {"blind_less_pct": 20, "blind_duration_s": 4, "maim_evasion_pct": 15, "maim_duration_s": 4, "intimidate_taken_pct": 10,
         "intimidate_dealt_pct": 10, "intimidate_duration_s": 4, "pinned_cannot_evade": True, "recently_s": 4, "cull_normal_pct": 35,
         "cull_magic_pct": 20, "cull_rare_pct": 10, "cull_unique_pct": 5}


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

def test_scope_decides_which_rows_are_read():
    got = read(("attacks_chance_to_blind_on_hit_%", 10), ("global_chance_to_blind_on_hit_%", 5), ("local_chance_to_blind_on_hit_%", 7))
    assert got["blind"] == 15 and "weapon" in got["skipped"][0][-1]
    spell = read(("attacks_chance_to_blind_on_hit_%", 10), ("global_chance_to_blind_on_hit_%", 5), tags=("Spell",), attack=False)
    assert spell["blind"] == 5
    worn = cc.read([("item:Weapon 1", "local_chance_to_blind_on_hit_%", 7)], frozenset({"Attack"}), True, cc.Scenario())
    assert worn["blind"] == 7


def test_pin_flags_name_the_damage_types_and_need_their_kind_of_skill():
    assert read(("base_fire_damage_can_pin", 1))["pin_types"] == {"fire"}
    assert read(("base_all_damage_can_pin", 1))["pin_types"] == set(cc.TYPES)
    assert read(("all_projectile_damage_can_pin", 1))["pin_types"] == set()
    assert read(("all_projectile_damage_can_pin", 1), tags=("Projectile",))["pin_types"] == set(cc.TYPES)
    assert read(("all_spell_damage_can_pin", 1))["pin_types"] == set()


def test_conditions_and_rage_are_declared():
    assert read(("stun_threshold_+%_per_rage", 1))["skipped"] and not read(("stun_threshold_+%_per_rage", 1), rage=10)["skipped"]
    assert read(("stun_threshold_+%_when_on_full_life", 9))["skipped"]
    assert read(("stun_threshold_+%_when_on_full_life", 9), conditions=frozenset({"full_life"}))["threshold"]["stun_threshold_+%_when_on_full_life"] == 9
    assert read(("stun_threshold_+%_while_channelling", 9))["skipped"]


# ---- the parts ------------------------------------------------------------------------------------------------------------------

def test_share_is_one_minus_the_chance_that_no_hit_landed_it():
    p, up = cc.share(50, 0, F(0), F(2), 4)
    assert p == F(1, 2) and abs(float(up) - (1 - math.exp(-4))) < 1e-9
    p, _ = cc.share(0, 50, F(1, 2), F(1), 4)
    assert p == F(1, 4)
    assert cc.share(300, 0, F(0), F(0), 4) == (F(1), F(0))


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


# ---- the scorer -----------------------------------------------------------------------------------------------------------------

def test_without_crowd_control_stats_the_stun_score_is_unchanged():
    old = on().score_stun(build(), profile(), stun.Scenario(enemy_level=1))
    new = score()
    assert (new.dps, new.enemy_downtime, new.player_stunned, new.survival) == (old.dps, old.enemy_downtime, old.player_stunned, old.survival)
    assert new.rule.endswith("+stun+control") and old.rule.endswith("+stun")
    assert scorer().score_stun(build(), profile(), stun.Scenario(enemy_level=1)).digest == old.digest


def test_it_needs_the_action_snapshot():
    with pytest.raises(ValueError, match="action"):
        scorer().score_stun(build(), profile(), cc.Scenario(enemy_level=1))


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


def test_blind_lowers_the_enemy_evasion_and_accuracy_by_its_effect():
    plain = score()
    blind = score(("global_chance_to_blind_on_hit_%", 100))
    strong = score(("global_chance_to_blind_on_hit_%", 100), ("blind_effect_+%", 100))
    assert plain.dps < blind.dps < strong.dps
    assert strong.dealt["states"]["blind"]["less"] == 2 * blind.dealt["states"]["blind"]["less"]
    alone = score(("blind_effect_+%", 100))
    assert alone.dps == plain.dps and reasons(alone, "blind_effect_+%")
    barred = score(("global_chance_to_blind_on_hit_%", 100), ("cannot_inflict_blind", 1))
    assert barred.dps == plain.dps


def test_maim_and_intimidate_move_the_score():
    plain = score()
    assert score(("global_maim_on_hit", 1)).dps > plain.dps
    out = score(("chance_to_intimidate_on_hit_%", 100))
    up = out.dealt["states"]["intimidate"]["uptime"]
    active = (1 - out.player_stunned) / (1 - plain.player_stunned)  # the weaker enemy hit also stuns less
    assert active > 1 and abs(out.dps - plain.dps * active * (1 + F(1, 10) * up)) < F(1, 10 ** 6)
    assert out.survival["time_to_death"] >= plain.survival["time_to_death"]
    stronger = score(("chance_to_intimidate_on_hit_%", 100), ("base_intimidate_effect_+%", 50))
    assert stronger.dps > out.dps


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


def test_a_skill_that_cannot_be_stunned_is_not():
    assert score(("skill_cannot_be_stunned", 1)).player_stunned == 0


def test_the_immobilisation_final_multiplies_stun_and_pin():
    flag = ("base_physical_damage_can_pin", 1)
    for state, rows in (("heavy_stun", ()), ("pin", (flag,))):
        base, more = score(*rows, level=10), score(*rows, (cc.IMMOBILISE_FINAL, 50), level=10)
        assert abs(more.dealt[state]["per_hit"] / base.dealt[state]["per_hit"] - F(3, 2)) < F(1, 10 ** 6)
    none = score(flag, (cc.IMMOBILISE_FINAL, -100), level=10)
    assert none.enemy_downtime == 0 and none.dealt["pin"]["downtime"] == 0


def test_every_claim_is_partial_with_its_reason():
    claims = cc.partial_claims()
    assert claims[cc.IMMOBILISE][1] == cc.SECOND and all(why for _, why in claims.values())
    assert {cc.CULL, "base_fire_damage_can_pin"} <= set(claims)
    assert not cc.DEBUFFS & (set(claims) | set(cc.skill_claims()))  # claimed by the debuff model
