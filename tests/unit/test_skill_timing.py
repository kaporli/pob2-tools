"""Cooldown recovery, stored uses, skill effect duration and skill cost (#353). Synthetic snapshots only; the client and oracle runs
are in docs/evidence/skill-timing/README.md."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as TS  # noqa: E402

from pob2opt.catalog import skill_durations as sd  # noqa: E402
from pob2opt.combat import skill_timing_mods as tm  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402


def row(source, stat, value):
    return (source, stat, value)


def mods(*stats, tags=(), attack=False, flags=()):
    return tm.read([("declared", s, v) for s, v in stats], set(tags), attack, flags)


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


def test_duration_is_rounded_up_to_the_tick():
    assert tm.TICK_MS == 33
    assert tm.duration_ms(8000, 0) == 8019
    assert tm.duration_ms(8000, 25) == 10032
    assert tm.duration_ms(0, 25) == 0
    with pytest.raises(ValueError):
        tm.duration_ms(8000, -101)


def test_cost_increase_reduction_and_efficiency_match_the_oracle_rows():
    # 81 is the level 20 Mana cost of the oracle's spell
    assert tm.cost(81, mods())["mana"] == 81
    assert tm.cost(81, mods(("base_mana_cost_-%", -10)))["mana"] == 89  # the stat states a reduction: -10 is a 10% increase
    assert tm.cost(81, mods(("base_mana_cost_-%", 10)))["mana"] == 73
    assert tm.cost(81, mods(("base_mana_cost_efficiency_+%", 10)))["mana"] == 74
    assert tm.cost(81, mods(("base_mana_cost_-%", -10), ("base_mana_cost_efficiency_+%", 10)))["mana"] == 81
    assert tm.cost(81, mods(("base_mana_cost_-%", 10), ("base_mana_cost_efficiency_+%", 20)))["mana"] == 61  # no rounding in between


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


def test_attack_stats_do_not_touch_a_spell_and_attacks_can_be_free():
    assert tm.cost(81, mods(("attack_mana_cost_+%", 20), ("base_attack_skill_cost_efficiency_+%", 20)))["mana"] == 81
    attack = mods(("attack_mana_cost_+%", 20), ("base_attack_skill_cost_efficiency_+%", 20), attack=True)
    assert tm.cost(81, attack)["mana"] == 81  # 81 x 1.2 / 1.2
    assert tm.cost(81, mods(("attacks_do_not_cost_mana", 1), attack=True))["mana"] == 0
    assert tm.cost(81, mods(("attacks_do_not_cost_mana", 1)))["mana"] == 81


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
    assert [c[1] for c in out.consumed] == ["base_cooldown_speed_+%"] and out.skipped == ()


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
    assert out.timing["duration"] == {"0": {"base_skill_effect_duration": {"base_ms": 6000, "increase": 25, "ms": 7524}}}
    cost = out.timing["cost"]
    assert cost["resource"] == "mana" and cost["paid"] > 0 and cost["mana"] == (cost["paid"] + 1) // 2  # 100% efficiency halves it
    assert out.dps == out.community.dps  # duration and cost do not change the damage per second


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

def test_the_coverage_map_claims_the_vocabulary_and_the_duration_stats():
    import coverage_map as cm
    mod, skill = cm.timing_claims()
    assert set(mod) == set(tm.VOCAB) and set(skill) == set(tm.DURATION_STATS)
    assert "base_cooldown_speed_+%" in mod and "base_skill_effect_duration" in skill
    # stats that need a state or a skill type the scorer cannot score are not claimed
    assert "grenade_skill_cooldown_speed_+%" not in mod and "warcry_cooldown_speed_+%" not in mod
    assert "base_mana_cost_efficiency_+%_while_on_low_mana" not in mod
