"""The client's timing functions (#353, opt-in): `combat.action_timing` and `score_timing` with its scenario. Synthetic snapshots only."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as TS  # noqa: E402
from test_skill_timing import timing_scorer  # noqa: E402

from pob2opt.catalog import action_stats  # noqa: E402
from pob2opt.combat import action_timing as at  # noqa: E402
from pob2opt.combat import skill_timing_mods as tm  # noqa: E402


NONE = ("AppliesCurse", "CommandableMinion", "Grenade", "Guard", "Mark", "Persistent", "ThrowsTrap", "Warcry")
KINDS = {**{k: (1, 2) for k in ("spell", "projectile spell", "not instant", "Movement", "Plant", "CreatesFissure", "Chaos")},
         **{k: (0, 9) for k in NONE}, "Travel": (4, 21)}


def read(*stats, tags=(), attack=False, **kw):
    return at.read([("declared", s, v) for s, v in stats], set(tags), attack, at.Scenario(**kw))


def test_half_away_from_zero():
    assert [at.rounded(F(x, 2)) for x in (-3, -1, 0, 1, 3, 5)] == [-2, -1, 0, 1, 2, 3]


def test_recovery_adds_the_increases_of_the_kind_and_multiplies_the_finals():
    pairs = (("base_cooldown_speed_+%", 20), ("grenade_skill_cooldown_speed_+%", 30), ("warcry_cooldown_speed_+%", 40))
    assert read(*pairs)["recovery_percent"] == 120 and len(read(*pairs)["skipped"]) == 2
    assert read(*pairs, tags=("Grenade",))["recovery_percent"] == 150
    assert read(*pairs, tags=("Warcry",))["recovery_percent"] == 160
    assert read(*pairs, ("base_cooldown_speed_+%_final", -25))["recovery_percent"] == 90
    assert read(("base_cooldown_speed_+%", 5), ("base_cooldown_speed_+%_final", 10))["recovery_percent"] == 116  # 115.5
    assert read(("base_cooldown_speed_+%", -200))["recovery_percent"] == 0
    spell = ("base_spell_cooldown_speed_+%", 25)
    assert read(spell, tags=("Spell",))["recovery_percent"] == 125
    assert read(spell, tags=("Warcry",))["recovery_percent"] == 100  # the client asks whether a spell is cast


def test_recovery_per_tribute_needs_a_declared_amount():
    stat = ("base_cooldown_speed_+%_per_10_tribute", 2)
    assert read(stat)["recovery_percent"] == 100 and read(stat)["skipped"]
    assert read(stat, tribute=59)["recovery_percent"] == 110


def row(cd_ms, uses):
    return {"cooldown_us": cd_ms * 1000, "stored_uses": uses}


def test_the_unique_modifier_stops_at_100_ms():
    assert at.Rules(unique_ms=-1000).row(row(4000, 1)) == row(3000, 1)
    assert at.Rules(unique_ms=-1000).row(row(700, 1)) == row(100, 1)
    assert at.Rules(unique_ms=-1000).row(row(60, 1)) == row(60, 1)  # it never lengthens a shorter cooldown
    assert at.Rules(add_ms=-5000).row(row(4000, 2)) == row(0, 0)


def test_the_stored_uses():
    assert at.Rules(added=1).row(row(4000, 1)) == row(4000, 2)
    assert at.Rules(added=1, multiply=2).row(row(4000, 2)) == row(4000, 6)
    assert at.Rules(add_ms=1500).row(row(0, 0)) == row(1500, 1)
    assert at.Rules(added=3).row(row(0, 0)) == row(0, 0)
    pairs = (("added_cooldown_count_if_not_instant", 1), ("grenade_skill_cooldown_count_+", 2))
    assert read(*pairs)["added"] == 1 and read(*pairs, tags=("Grenade",))["added"] == 3 and read(*pairs, tags=("Instant",))["added"] == 0


def test_duration_has_no_tick_and_rounds_half_away():
    got = read(("base_skill_effect_duration", 8000), ("skill_effect_duration_+%", 25), ("support_more_duration_skill_effect_duration_+%_final", 30))
    assert at.durations(got) == {"base_skill_effect_duration": {"base_ms": 8000, "increase": 25, "final": 30, "ms": 13000}}
    assert at.durations(read(("base_skill_effect_duration", 250), ("skill_effect_duration_+%", 1)))["base_skill_effect_duration"]["ms"] == 253  # 252.5
    fixed = read(("base_skill_effect_duration", 250), ("skill_effect_duration_+%", 50), ("fixed_skill_effect_duration", 1))
    assert at.durations(fixed)["base_skill_effect_duration"]["ms"] == 250
    second = read(("base_secondary_skill_effect_duration", 1000), ("secondary_skill_effect_duration_+%", 10), ("skill_effect_duration_+%", 10))
    assert at.durations(second)["base_secondary_skill_effect_duration"]["ms"] == 1200


def test_a_kind_of_duration_needs_the_kind():
    pair = ("mark_skill_duration_+%", 20)
    assert read(pair)["duration_increase"] == 0 and read(pair, tags=("Mark",))["duration_increase"] == 20


def test_channel_times():
    c = {"base_minimum_channel_time_ms": 200, "channel_start_lock_cancelling_of_attack_time_%": 50,
         "channel_start_lock_cancelling_scales_with_attack_speed": 1, "main_channelling_action_sustains_every_%_of_attack_time": 40}
    assert at.channel_times(c, 1000, 800, True) == {"minimum_ms": 560, "sustained_every_ms": 320}
    del c["channel_start_lock_cancelling_scales_with_attack_speed"]
    assert at.channel_times(c, 1000, 800, True)["minimum_ms"] == 700
    assert at.channel_times(c, 1000, 800, False) == {"minimum_ms": 200}


def test_the_client_cost_truncates_a_use_and_rounds_the_rate():
    assert at.cost(15, 15, 1, 130, "client") == (19, 20)   # 19.5
    assert at.cost(15, 15, 1, 130, "replay") == (19, 19)
    assert at.cost(15, 15, 1, 130, "half-away") == (20, 20)
    assert at.cost(15, None, 2, 130, "client") == (39, None)
    with pytest.raises(ValueError):
        at.cost(1, None, 1, 100, "other")


# ---- the scorer ----------------------------------------------------------------------------------------------------------------

def client_scorer(constants=(), **kw):
    sc = timing_scorer(**kw)
    sc.actions = {"schema": action_stats.SCHEMA, "rules": {}, "stats": [], "effects": {
        "fire": {"support": False, "parts": {"1": {"constants": dict(constants), "levels": {}}}}}}
    return sc


def scored(sc, *stats, **kw):
    out = sc.score_timing(TS.build(), TS.profile(), at.Scenario(stats=tuple(("declared", s, v) for s, v in stats), **kw))
    assert out.status == "scored", out.reasons
    return out


def test_without_modifiers_the_dps_is_the_community_dps():
    sc = client_scorer()
    out = scored(sc)
    assert out.rule == sc.rule + "+timing+client" and out.dps == out.community.dps and not out.consumed


def test_the_unique_cooldown_modifier_raises_the_rate():
    sc = client_scorer()
    out = scored(sc, ("unique_cooldown_modifier_ms", -1000))
    assert out.timing["cooldown"]["cooldown_us"] < out.timing["cooldown"]["base_us"] and out.rate > out.community.rate
    assert [c[1] for c in out.consumed] == ["unique_cooldown_modifier_ms"]


def test_recovery_agrees_with_the_first_timing_model():
    sc = client_scorer()
    stats = (("declared", "base_cooldown_speed_+%", 50),)
    first = sc.score_timing(TS.build(), TS.profile(), tm.Scenario(stats=stats))
    assert scored(sc, ("base_cooldown_speed_+%", 50)).dps == first.dps


def test_a_skill_without_a_cooldown_reads_no_cooldown_stat_but_a_modifier_gives_it_one():
    sc = client_scorer(cooldown=None)
    assert not scored(sc, ("base_cooldown_speed_+%", 50)).consumed
    out = scored(sc, ("base_cooldown_modifier_ms", 5000))
    assert out.timing["cooldown"]["stored_uses"] == 1 and out.rate < out.community.rate


def test_durations_are_reported_and_not_scored():
    out = scored(client_scorer({"base_skill_effect_duration": 6000}), ("skill_effect_duration_+%", 10))
    assert out.timing["duration"]["0"]["base_skill_effect_duration"]["ms"] == 6600 and out.dps == out.community.dps
    assert {r[1] for r in out.reported} == {"base_skill_effect_duration", "skill_effect_duration_+%"} and not out.consumed


def test_the_client_rules_are_the_default_with_the_action_stats_and_leave_the_score_alone():
    with pytest.raises(ValueError, match="action stats"):
        timing_scorer().score_timing(TS.build(), TS.profile(), at.Scenario())
    a, b = timing_scorer(), client_scorer()
    assert a.score_timing(TS.build(), TS.profile()).rule == a.rule + "+timing"
    plain, client = b.score_timing(TS.build(), TS.profile()), b.score_timing(TS.build(), TS.profile(), at.Scenario(client_cost=False))
    assert plain == client and plain.rule == b.rule + "+timing+client" and plain.dps == a.score_timing(TS.build(), TS.profile()).dps
    assert a.score(TS.build(), TS.profile()).digest == b.score(TS.build(), TS.profile()).digest


@pytest.mark.parametrize("stat, value", [("base_cooldown_speed_+%", 50), ("base_cooldown_speed_+%_final", 50), ("support_cooldown_reduction_cooldown_recovery_+%", 50),
                                         ("base_cooldown_modifier_ms", 5000), ("unique_cooldown_modifier_ms", -1000)])
def test_a_modeled_cooldown_stat_changes_the_dps(stat, value):
    assert at.claims(KINDS)[0].get(stat, ("modeled",))[0] == "modeled"
    assert scored(client_scorer(), (stat, value)).dps != scored(client_scorer()).dps


def test_the_client_report_keeps_every_key_of_the_first_model():
    a, b = timing_scorer(), client_scorer()
    first, client = (sc.score_timing(TS.build(), TS.profile()).timing for sc in (a, b))
    for part in ("cooldown", "cost"):
        assert first[part] and set(first[part]) <= set(client[part])


def test_the_support_cost_rounding_of_the_client_is_opt_in():
    assert at.of(tm.Scenario((("declared", "base_cooldown_speed_+%", 5),))) == at.Scenario((("declared", "base_cooldown_speed_+%", 5),), client_cost=False)


def test_a_dual_wield_build_is_refused_not_a_crash():
    out = client_scorer().score_timing(TS.build(hands=("Weapon 1", "Weapon 2")), TS.bare())
    assert out.status == "refused" and "dual wield" in out.reasons[0] and out.rule.endswith("+timing+client")


def test_cost_stats_are_reported_with_the_increases_the_report_states():
    out = scored(client_scorer(), ("base_mana_cost_-%", -100))
    cost = out.timing["cost"]
    assert [r[1] for r in out.reported] == ["base_mana_cost_-%"] and cost["mana_increase"] == 100 and cost["mana"] == 2 * cost["paid"] > 0


def test_a_stat_the_scenario_declares_for_a_source_counts_once():
    sc = client_scorer({"base_cooldown_speed_+%": 50, "support_double_number_of_cooldown_uses": 1})
    own = sc.score_timing(TS.build(), TS.profile())
    given = sc.score_timing(TS.build(), TS.profile(), at.Scenario(stats=(("skill:fire", "base_cooldown_speed_+%", 50),)))
    other = sc.score_timing(TS.build(), TS.profile(), at.Scenario(stats=(("support:x", "base_cooldown_speed_+%", 50),)))
    assert own.timing["cooldown"]["recovery_percent"] == given.timing["cooldown"]["recovery_percent"] == 150
    assert other.timing["cooldown"]["recovery_percent"] == 200


def test_the_claims_name_the_kinds_and_the_reports():
    mods, skills = at.claims(KINDS)
    assert mods["travel_skill_cooldown_speed_+%"][2] == "scored for 4 of 21 Travel skills"
    assert at.claims({**KINDS, "Travel": (21, 21)})[0]["travel_skill_cooldown_speed_+%"][0] == "modeled"
    assert mods["base_spell_cooldown_speed_+%"][0] == mods["added_cooldown_count_if_not_instant"][0] == "partial"
    assert mods["unique_cooldown_modifier_ms"][0] == "modeled" and mods["travel_skill_cooldown_speed_+%"][0] == "partial"
    assert mods["fixed_skill_effect_duration"][0] == "partial" and all(why for status, _, why in mods.values() if status != "modeled")
    assert set(mods) < set(at.SCORED) | set(at.REPORTED)
    assert "travel_skill_cooldown_speed_+%" in mods and "base_added_cooldown_count" in mods
    for stat in ("warcry_cooldown_speed_+%", "grenade_skill_cooldown_count_+", "mark_skill_duration_+%", "trap_skill_added_cooldown_count"):
        assert stat not in mods and stat not in skills  # no skill of the kind has a community score
    assert set(skills) == set(mods) & set(action_stats.STATS)  # a skill's own stats reach the model through the action snapshot
