"""Cooldown recovery, stored uses, skill effect duration and skill cost (#353). Synthetic snapshots only; the client and oracle runs
are in docs/evidence/skill-timing/README.md."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as TS  # noqa: E402

from pob2opt.catalog import action_stats, skill_durations as sd  # noqa: E402
from pob2opt.combat import action_timing as at, skill_timing_mods as tm  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402


def row(source, stat, value):
    return (source, stat, value)


def mods(*stats, tags=(), attack=False, flags=()):
    return tm.read([("declared", s, v) for s, v in stats], set(tags) | (set() if attack else {"Spell"}), attack, flags)


# ---------------------------------------------------------------- the model on its own

def test_cooldown_recovery_adds_the_increases_and_needs_a_positive_whole_percent():
    m = mods(("base_cooldown_speed_+%", 20), ("base_cooldown_speed_+%", 30))
    assert tm.recovery_pct(m) == 150
    assert tm.recovery_pct(mods()) == 100
    with pytest.raises(ValueError):
        tm.recovery_pct(mods(("base_cooldown_speed_+%", -100)))


def test_a_spell_cooldown_stat_applies_to_a_cast_and_not_to_an_attack():
    stat = ("base_spell_cooldown_speed_+%", 25)
    assert mods(stat)["recovery_increase"] == 25
    assert mods(stat, attack=True)["recovery_increase"] == 0
    assert tm.read([("declared", *stat)], {"Warcry"}, False)["recovery_increase"] == 0  # neither a spell nor an attack


def test_duration_is_rounded_to_a_millisecond_without_a_tick():
    assert tm.duration_ms(8000, 0) == 8000
    assert tm.duration_ms(8000, 25) == 10000
    assert tm.duration_ms(333, 50) == 500  # 499.5
    assert tm.duration_ms(0, 25) == 0
    with pytest.raises(ValueError):
        tm.duration_ms(8000, -101)


def cost_mods(*pairs, flags=()):
    return tm.read([("declared", s, v) for s, v in pairs], frozenset({"Spell"}), False, flags)


def test_cost_efficiency_of_every_skill_lowers_the_cost():
    assert tm.cost(100, cost_mods(("base_skill_cost_efficiency_+%", 20))) == {"mana": 83, "life": 0, "energy_shield": 0}


def test_eldritch_battery_doubles_after_the_increases():
    mods = cost_mods(("base_mana_cost_-%", -10), flags=("mana_cost_doubled",))
    assert tm.cost(30, mods)["mana"] == 32  # the replay already doubled 15: 15 + trunc(1.5) = 16, doubled
    assert tm.cost(30, cost_mods(flags=("mana_cost_doubled",)))["mana"] == 30


def test_cost_increase_reduction_and_efficiency_match_the_oracle_rows():
    # 81 is the level 20 Mana cost of the oracle's spell
    assert tm.cost(81, mods())["mana"] == 81
    assert tm.cost(81, mods(("base_mana_cost_-%", -10)))["mana"] == 89  # the stat states a reduction: -10 is a 10% increase
    assert tm.cost(81, mods(("base_mana_cost_-%", 10)))["mana"] == 73
    assert tm.cost(81, mods(("base_mana_cost_efficiency_+%", 10)))["mana"] == 74
    assert tm.cost(81, mods(("base_mana_cost_-%", -10), ("base_mana_cost_efficiency_+%", 10)))["mana"] == 81
    assert tm.cost(81, mods(("base_mana_cost_-%", 10), ("base_mana_cost_efficiency_+%", 20)))["mana"] == 61  # no rounding in between


def test_cost_follows_the_client_order_and_truncates_each_step():
    # 25 Mana, +10% cost: 25 + trunc(2.5) = 27; then 27 x 100 / 140 = 19.29 rounds to 19 (the executable rule, one implementation)
    assert tm.cost(25, mods(("base_mana_cost_-%", -10), ("base_mana_cost_efficiency_+%", 40)))["mana"] == 19
    assert tm.cost(25, mods(("base_mana_cost_-%", 10)))["mana"] == 23  # 25 + trunc(-2.5) = 23
    # the attack-wide efficiency applies to the Mana and the Life part
    both = mods(("base_attack_skill_cost_efficiency_+%", 100), ("skill_cost_base_life_equal_to_base_mana", 1), attack=True)
    assert tm.cost(80, both) == {"mana": 40, "life": 40, "energy_shield": 0}
    with pytest.raises(ValueError):
        tm.cost(80, mods(("base_mana_cost_efficiency_+%", -100)))


def test_the_life_part_is_a_share_of_the_base_cost_not_of_the_increased_cost():
    got = tm.cost(100, mods(("spells_cost_life_instead_of_mana_%", 50), ("base_mana_cost_-%", -100)))
    assert got["life"] == 50  # the share of the base 100, whatever the Mana increases
    assert got["mana"] == 100  # (200 x 50%)


def test_the_conversion_moves_a_share_of_the_cost_to_life():
    assert tm.cost(81, mods(("spells_cost_life_instead_of_mana_%", 40))) == {**tm.cost(81, mods(("spells_cost_life_instead_of_mana_%", 40))),
                                                                          "mana": 48, "life": 32}
    got = tm.cost(81, mods(("spells_cost_life_instead_of_mana_%", 40), ("base_life_cost_efficiency_+%", 20)))
    assert (got["mana"], got["life"]) == (48, 27)
    got = tm.cost(81, mods(("spells_cost_life_instead_of_mana_%", 50)))
    assert (got["mana"], got["life"]) == (40, 41)  # 40.5: the Mana part rounds down, the Life part half up
    assert tm.cost(81, mods(("spells_cost_life_instead_of_mana_%", 100)))["life"] == 81
    assert tm.cost(81, mods(("spells_cost_life_instead_of_mana_%", 250)))["life"] == 81  # capped at all of it


def test_blood_magic_pays_all_in_life_and_the_base_life_cost_keeps_the_mana():
    assert tm.cost(81, mods(flags=("no_mana",)))["life"] == 81
    got = tm.cost(81, mods(("skill_cost_base_life_equal_to_base_mana", 1)))
    assert (got["mana"], got["life"]) == (81, 81)


INSTEAD, GAIN_LIFE, GAIN_ES = ("base_skill_cost_life_instead_of_mana_%", "base_skill_gain_life_cost_%_of_mana_cost",
                               "base_skill_gain_es_cost_%_of_mana_cost")


def test_the_share_of_every_skill_adds_to_the_spell_share_and_the_sum_is_clamped():
    assert tm.cost(100, mods((INSTEAD, 30), attack=True)) == {"mana": 70, "life": 30, "energy_shield": 0}
    assert tm.cost(100, mods((INSTEAD, 30), ("spells_cost_life_instead_of_mana_%", 20)))["life"] == 50
    assert tm.cost(100, mods((INSTEAD, 80), ("spells_cost_life_instead_of_mana_%", 70))) == {"mana": 0, "life": 100, "energy_shield": 0}
    assert tm.cost(100, mods((INSTEAD, 130), ("spells_cost_life_instead_of_mana_%", -40)))["life"] == 90  # the sum is clamped, not each stat
    assert tm.cost(100, mods((INSTEAD, -30))) == {"mana": 100, "life": 0, "energy_shield": 0}


def test_a_gain_stat_adds_a_cost_and_leaves_the_mana():
    assert tm.cost(81, mods((GAIN_LIFE, 10))) == {"mana": 81, "life": 8, "energy_shield": 0}
    assert tm.cost(81, mods((GAIN_ES, 50))) == {"mana": 81, "life": 0, "energy_shield": 41}  # 40.5
    assert tm.cost(100, mods((GAIN_LIFE, 10), flags=("no_mana",))) == {"mana": 0, "life": 110, "energy_shield": 0}
    # Energy Shield takes the efficiency of every resource, not that of Mana or Life
    m = mods((GAIN_ES, 50), ("base_skill_cost_efficiency_+%", 100), ("base_mana_cost_efficiency_+%", 50), ("base_life_cost_efficiency_+%", 50))
    assert tm.cost(100, m)["energy_shield"] == 25
    assert tm.cost(0, mods((GAIN_ES, 50), (GAIN_LIFE, 50))) == {"mana": 0, "life": 0, "energy_shield": 0}


def test_the_final_life_multiplier_follows_the_increases():
    m = mods((INSTEAD, 100), ("base_life_cost_+%", 15), ("blood_magic_skill_life_cost_+%_final", -20))
    assert tm.cost(33, m)["life"] == 30  # 33 + trunc(4.95) = 37, then 37 - trunc(7.4) = 30


def test_a_cost_per_minute_takes_the_same_shares_and_modifiers():
    assert tm.drain(None, mods((INSTEAD, 50))) == {"mana": 0, "life": 0, "energy_shield": 0}
    assert tm.drain(1000, mods()) == {"mana": 1000, "life": 0, "energy_shield": 0}
    assert tm.drain(1000, mods((INSTEAD, 30), (GAIN_LIFE, 10), (GAIN_ES, 20))) == {"mana": 700, "life": 400, "energy_shield": 200}
    m = mods((INSTEAD, 50), ("base_mana_cost_-%", -20), ("base_life_cost_efficiency_+%", 25))
    assert tm.drain(1000, m) == {"mana": 600, "life": 400, "energy_shield": 0}
    assert tm.drain(1000, mods(flags=("mana_cost_doubled",)))["mana"] == 1000  # the replay's amount holds the doubling


def test_attack_stats_do_not_touch_a_spell_and_attacks_can_be_free():
    assert tm.cost(81, mods(("attack_mana_cost_+%", 20), ("base_attack_skill_cost_efficiency_+%", 20)))["mana"] == 81
    attack = mods(("attack_mana_cost_+%", 20), ("base_attack_skill_cost_efficiency_+%", 20), attack=True)
    assert tm.cost(81, attack)["mana"] == 81  # 81 x 1.2 / 1.2
    assert tm.cost(81, mods(("attacks_do_not_cost_mana", 1), attack=True))["mana"] == 0
    assert tm.cost(81, mods(("attacks_do_not_cost_mana", 1)))["mana"] == 81


def test_added_cooldown_uses_are_not_taken_by_an_instant_skill():
    m = mods(("added_cooldown_count_if_not_instant", 1), tags=("Instant",))
    assert m["uses_added"] == 0 and m["consumed"] == () and m["skipped"][0][1] == "added_cooldown_count_if_not_instant"
    assert mods(("added_cooldown_count_if_not_instant", 1))["uses_added"] == 1


def test_a_tagged_stat_needs_the_skill_type():
    stat = ("movement_skills_mana_cost_+%", 50)
    assert tm.cost(100, mods(stat, tags=("Movement",)))["mana"] == 150
    assert tm.cost(100, mods(stat))["mana"] == 100


def test_every_vocabulary_stat_has_a_row_entry_and_a_kind():
    assert set(tm.VOCAB) == set(tm.ROW_NAMES)
    assert set(tm.VOCAB.values()) == {"recovery", "uses", "duration", "cost"}
    assert all(isinstance(v, tuple) for v in tm.ROW_NAMES.values())


# ---------------------------------------------------------------- the durations snapshot

def tables(**kw):
    return {"Stats": [{"Id": "x"}, {"Id": "base_skill_effect_duration"}, {"Id": "base_secondary_skill_effect_duration"}],
            "GrantedEffects": [
                {"Id": "a", "IsSupport": False, "StatSet": 0, "AdditionalStatSets": [1], "ActiveSkill": 0},
                {"Id": "s", "IsSupport": True, "StatSet": 0, "AdditionalStatSets": [], "ActiveSkill": 0},
                {"Id": "n", "IsSupport": False, "StatSet": 2, "AdditionalStatSets": [], "ActiveSkill": 1}],
            "GrantedEffectStatSets": [{"ConstantStats": [0, 1], "ConstantStatsValues": [5, 8000]},
                                      {"ConstantStats": [], "ConstantStatsValues": []},
                                      {"ConstantStats": [0], "ConstantStatsValues": [1]}],
            "GrantedEffectStatSetsPerLevel": [
                {"StatSet": 1, "GemLevel": 3, "FloatStats": [], "BaseResolvedValues": [], "AdditionalStats": [2], "AdditionalStatsValues": [4500]},
                {"StatSet": 1, "GemLevel": 4, "FloatStats": [2], "BaseResolvedValues": [5000], "AdditionalStats": [], "AdditionalStatsValues": []}],
            **kw}


def test_durations_come_from_each_stat_set_constants_and_levels():
    out = sd.project(tables())
    assert set(out) == {"a"}  # a support and a skill without a duration stat are left out
    assert out["a"]["0"] == {"constants": {"base_skill_effect_duration": 8000}, "levels": {}}
    assert out["a"]["1"]["levels"] == {"3": {"base_secondary_skill_effect_duration": 4500},
                                       "4": {"base_secondary_skill_effect_duration": 5000}}
    snap = {"effects": out}
    assert sd.base_ms(snap, "a", 3) == {"0": {"base_skill_effect_duration": 8000}, "1": {"base_secondary_skill_effect_duration": 4500}}
    assert sd.base_ms(snap, "a", 9) == {"0": {"base_skill_effect_duration": 8000}}
    assert sd.base_ms(snap, "zzz", 1) == {}


def test_durations_reject_a_bad_value_and_load_checks_the_digest():
    bad = tables()
    bad["GrantedEffectStatSets"][0] = {"ConstantStats": [1], "ConstantStatsValues": [-1]}
    with pytest.raises(ValueError):
        sd.project(bad)
    snap = {"schema": sd.SCHEMA, "effects": sd.project(tables())}
    assert sd.load(snap, content_hash(snap)) is snap
    with pytest.raises(ValueError):
        sd.load(snap, "0" * 64)
    with pytest.raises(ValueError):
        sd.load({**snap, "schema": "x"}, content_hash({**snap, "schema": "x"}))


# ---------------------------------------------------------------- through the scorer

def stats(*rows):
    return tuple(("declared", s, v) for s, v in rows)


def timing_scorer(cooldown=(4_000_000, 1), durations=True):
    sc = TS.scorer(cooldown=cooldown)
    if durations:
        sc.durations = {"schema": sd.SCHEMA, "effects": {"fire": {"0": {"constants": {"base_skill_effect_duration": 6000}, "levels": {}}}}}
    return sc


def test_recovery_changes_the_rate_and_the_cooldown_and_nothing_else():
    sc = timing_scorer()
    b = TS.build()
    plain = sc.score(b, TS.bare())
    out = sc.score_timing(b, TS.bare(), tm.Scenario(stats(("base_cooldown_speed_+%", 100))))
    assert out.status == "scored" and out.community == plain
    cd = out.timing["cooldown"]
    assert cd["base_us"] == 4_026_000 and cd["recovery_percent"] == 200  # the unmodified cooldown, rounded up to the tick
    assert cd["cooldown_us"] == 2_013_000  # 2 s rounded up to the 33 ms tick (one stored use)
    assert out.rate == F(10 ** 6, cd["cooldown_us"]) > plain.rate
    assert out.dps == plain.damage * out.rate
    assert out.timing["cooldown"]["uses_per_second_base"] == plain.rate
    assert [c[1] for c in out.consumed] == ["base_cooldown_speed_+%"] and out.skipped == () and out.reported == ()


def test_added_uses_drop_the_tick_rounding_and_are_reported():
    sc = timing_scorer()
    b = TS.build()
    out = sc.score_timing(b, TS.bare(), tm.Scenario(stats(("added_cooldown_count_if_not_instant", 2))))
    cd = out.timing["cooldown"]
    assert (cd["stored_uses_base"], cd["stored_uses_added"], cd["stored_uses"]) == (1, 2, 3)
    assert cd["cooldown_us"] == 4_000_000  # three stored uses recover one by one: no tick rounding
    assert sc.score(b, TS.bare()).rate == F(10 ** 6, 4_026_000)  # the plain score rounds 4 s up to the tick: 122 ticks
    assert out.rate == F(1, 4)


def test_a_skill_without_a_cooldown_skips_the_cooldown_stats():
    sc = timing_scorer(cooldown=None)
    out = sc.score_timing(TS.build(), TS.bare(), tm.Scenario(stats(("base_cooldown_speed_+%", 50), ("added_cooldown_count_if_not_instant", 1))))
    assert out.timing["cooldown"] is None and out.consumed == ()
    assert {s[1] for s in out.skipped} == {"base_cooldown_speed_+%", "added_cooldown_count_if_not_instant"}
    assert out.dps == out.community.dps


def test_duration_and_cost_are_reported_per_use():
    sc = timing_scorer()
    out = sc.score_timing(TS.build(), TS.bare(), tm.Scenario(stats(("skill_effect_duration_+%", 25), ("base_mana_cost_efficiency_+%", 100))))
    assert out.timing["duration"] == {"0": {"base_skill_effect_duration": {"base_ms": 6000, "increase": 25, "ms": 7500}}}
    cost = out.timing["cost"]
    assert cost["resource"] == "mana" and cost["paid"] > 0 and cost["mana"] == (cost["paid"] + 1) // 2  # 100% efficiency halves it
    assert out.dps == out.community.dps  # duration and cost do not change the damage per second


def test_duration_and_cost_stats_are_reported_and_not_counted_in_the_coverage():
    sc = timing_scorer()
    plain = sc.score_timing(TS.build(), TS.bare())
    out = sc.score_timing(TS.build(), TS.bare(), tm.Scenario(stats(("skill_effect_duration_+%", 25), ("base_mana_cost_efficiency_+%", 50))))
    assert out.consumed == () and {r[1] for r in out.reported} == {"skill_effect_duration_+%", "base_mana_cost_efficiency_+%"}
    assert out.coverage == plain.coverage and out.dps == plain.dps


def test_the_mana_sustain_check_and_the_timing_report_use_one_cost():
    engine, costs = TS.attack_engine(cooldown=(4_000_000, 1))
    sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, mana=True)
    sc.durations = None
    declared = stats(("base_mana_cost_-%", -10), ("base_mana_cost_efficiency_+%", 40), ("spells_cost_life_instead_of_mana_%", 0))
    out = sc.score_timing(TS.build(nodes=(1,)), TS.profile(), tm.Scenario(declared))
    m = out.survival["mana"]
    assert m["cost_per_use"] == out.timing["cost"]["mana"] and m["life_cost_per_use"] == out.timing["cost"]["life"]
    assert m["cost_increase"] == 10 and m["cost_efficiency"] == 40
    life = sc.score_timing(TS.build(nodes=(1,)), TS.profile(), tm.Scenario(stats(("skill_cost_base_life_equal_to_base_mana", 1))))
    assert life.survival["mana"]["life_cost_per_use"] == life.timing["cost"]["life"] > 0
    assert life.survival["mana"]["cost_per_use"] == life.timing["cost"]["mana"]
    assert life.survival["mana"]["life_cost_per_second"] == pytest.approx(float(life.timing["cost"]["life_per_second"]))


def test_the_cost_stats_of_a_support_come_from_the_action_stats_snapshot():
    engine, costs = TS.attack_engine()
    sc = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, mana=True)
    b = TS.build()
    assert sc._cost_rows(b) == [] and sc.score(b, TS.bare()).survival["mana"]["life_cost_per_use"] == 0
    own = {"1": {"constants": {"base_skill_cost_life_instead_of_mana_%": 100, "base_skill_gain_es_cost_%_of_mana_cost": 50,
                               "skill_effect_duration_+%": 40}, "levels": {}}}
    sc.actions = {"schema": action_stats.SCHEMA, "rules": {}, "stats": [], "effects": {b.skill: {"parts": own}}}
    assert {r[1] for r in sc._cost_rows(b)} == {"base_skill_cost_life_instead_of_mana_%", "base_skill_gain_es_cost_%_of_mana_cost"}
    paid = sc.score(b, TS.bare()).survival["mana"]
    assert paid["cost_per_use"] == 0 and paid["life_cost_per_use"] > paid["energy_shield_cost_per_use"] > 0


def test_a_dual_wield_build_is_refused_not_a_crash():
    sc = timing_scorer()
    b = TS.build(hands=("Weapon 1", "Weapon 2"))
    out = sc.score_timing(b, TS.bare())
    assert out.status == "refused" and "dual wield" in out.reasons[0]


def test_without_the_durations_snapshot_the_duration_stat_is_skipped():
    sc = timing_scorer(durations=False)
    out = sc.score_timing(TS.build(), TS.bare(), tm.Scenario(stats(("skill_effect_duration_+%", 25))))
    assert out.timing["duration"] is None
    assert [s[1] for s in out.skipped] == ["skill_effect_duration_+%"]


def test_the_default_score_and_its_digest_are_unchanged_and_the_rule_is_named():
    sc = timing_scorer()
    b = TS.build()
    before = sc.score(b, TS.bare())
    sc.score_timing(b, TS.bare(), tm.Scenario(stats(("base_cooldown_speed_+%", 50))))
    assert sc.score(b, TS.bare()).digest == before.digest
    assert sc.score_timing(b, TS.bare()).rule == sc.rule + "+timing"
    assert cs.Build("Ranger", 1, "x", 1).recovery_pct == 100 and cs.Build("Ranger", 1, "x", 1).stored_add == 0


def test_a_refused_community_score_refuses_the_timing_score():
    sc = timing_scorer()
    out = sc.score_timing(TS.build(skill="missing"), TS.bare())
    assert out.status == "refused" and out.reasons[0] == "community score refused"


def test_impossible_recovery_is_a_refusal_not_an_error():
    sc = timing_scorer()
    out = sc.score_timing(TS.build(), TS.bare(), tm.Scenario(stats(("base_cooldown_speed_+%", -100))))
    assert out.status == "refused" and "recovery" in out.reasons[0]


def test_the_digest_covers_the_result():
    sc = timing_scorer()
    a = sc.score_timing(TS.build(), TS.bare(), tm.Scenario(stats(("base_cooldown_speed_+%", 10))))
    b = sc.score_timing(TS.build(), TS.bare(), tm.Scenario(stats(("base_cooldown_speed_+%", 20))))
    assert a.digest and a.digest != b.digest
    assert a.as_dict()["schema"] == "evaluation.timing_score/1"


def test_added_uses_in_the_replay_are_validated():
    from pob2opt.combat.damage_replay import HitRequest
    sc = timing_scorer()
    b = TS.build()

    def run(**kw):
        req = HitRequest(0, "fire", 1, "target", items=tuple(b.items), character=("Ranger", 50), **kw)
        return sc.replay.run(cs.Actor(cs.MANA), [cs.Target("target", 10 ** 12)], [req], cs.WINDOW_US)

    assert run(stored_add=1).result
    for bad in (-1, 1.5, True):
        assert not run(stored_add=bad).result


# ---------------------------------------------------------------- the coverage claims

def test_the_coverage_map_claims_scored_stats_modeled_and_report_only_stats_partial():
    import coverage_map as cm
    modeled, partial, skill, declared = cm.timing_claims()
    assert {"base_spell_cooldown_speed_+%", "added_cooldown_count_if_not_instant"} <= set(partial)  # each names a kind of skill
    assert set(modeled) == {"base_cooldown_speed_+%", "base_cooldown_speed_+%_final",
                            "support_cooldown_reduction_cooldown_recovery_+%", "base_cooldown_modifier_ms", "unique_cooldown_modifier_ms",
                            "base_added_cooldown_count", "support_double_number_of_cooldown_uses", "support_triple_number_of_cooldown_uses"}
    more, more_skill = at.claims(cm.skill_kind_counts())
    assert set(modeled) | set(partial) | set(declared) == set(tm.VOCAB) | set(more) and not set(modeled) & set(partial)
    assert set(declared) == {"base_cooldown_speed_+%_per_10_tribute"} and "travel_skill_cooldown_speed_+%" in partial
    assert "skill_effect_duration_+%" in partial and "base_mana_cost_-%" in partial
    assert set(skill) == set(tm.DURATION_STATS) | set(more_skill)
    # stats that need a state or a skill type the scorer cannot score are not claimed
    assert partial["grenade_skill_cooldown_speed_+%"][1] == "scored for 8 of 9 Grenade skills"  # with the open skills snapshot (#391)
    for stat in ("warcry_cooldown_speed_+%", "base_mana_cost_efficiency_+%_while_on_low_mana"):
        assert stat not in modeled and stat not in partial


def test_the_cooldown_recovery_stats_belong_to_the_timing_family():
    import coverage_map as cm
    for stat, text in (("base_cooldown_speed_+%", "Supported Skills have 10% increased Cooldown Recovery Rate"),
                       ("base_spell_cooldown_speed_+%", "Supported Spells have 10% increased Cooldown Recovery Rate"),
                       ("warcry_cooldown_speed_+%", "10% increased Warcry Cooldown Recovery Rate")):
        assert cm.family_of(stat, text)[0] in ("skill timing: cooldown, duration, speed, cost", "curses, marks and warcries")
    assert cm.family_of("life_recovery_rate_+%", "10% increased Life Recovery Rate")[0] == "leech, regeneration and recovery"
