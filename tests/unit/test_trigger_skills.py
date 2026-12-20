"""Energy trigger skills (#329): the client projection, the Energy and trigger rate rules, and the scored build.
Synthetic snapshots only; the client run and the oracle rows are in docs/evidence/TRIGGERS/README.md."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402

from pob2opt.catalog import trigger_skills as ts  # noqa: E402
from pob2opt.combat import triggers as trg  # noqa: E402
from pob2opt.evaluation import client_score as cs, trigger_score as tr  # noqa: E402

CRIT = "cast_on_crit_gain_X_centienergy_per_monster_power_on_crit"
POWER_TEXT = ("Monster Power is a number.\r\n\r\nNormal: 1\r\nMagic: 2\r\nRare: 5\r\n\r\nUnique monsters always have 20 Power.\r\n"
              "An average monster has a Power of 1.")


def snapshot(cast_ms=1000, cooldown=None, divisor=100):
    spell = {"support": False, "cast_ms": cast_ms, "types": ["Spell"], "constants": {}, "implicit": [], "levels": {}}
    if cooldown:
        spell["cooldown"] = {"1": cooldown}
    return {
        "schema": ts.SCHEMA,
        "monster_power": {"Normal": 1, "Magic": 2, "Rare": 5, "Unique": 20, "average": 1},
        "ailment_threshold": [100 * n for n in range(1, 101)],
        "stat_text": {CRIT: {"text": "t", "divisor": divisor}},
        "effects": {
            "meta": {"support": False, "cast_ms": 0, "types": ["Meta", "TriggersOtherSkill"], "constants": {CRIT: 100},
                     "implicit": [trg.AT_MAX, trg.TOTAL], "levels": {trg.GEN_STAT: {"1": 0, "2": 50}},
                     "hidden_supports": ["meta_support"]},
            "meta_support": {"support": True, "cast_ms": 0, "types": [], "implicit": [],
                             "constants": {trg.DAMAGE_STAT: -20, trg.COST_STAT: 10}, "levels": {}},
            "boundless": {"support": True, "cast_ms": 0, "types": [], "implicit": [], "constants": {trg.GEN_STAT: 35}, "levels": {}},
            "retention": {"support": True, "cast_ms": 0, "types": [], "implicit": [],
                          "constants": {trg.REFUND_STAT: 35}, "levels": {}},
            "odd": {"support": True, "cast_ms": 0, "types": [], "implicit": [], "constants": {"skill_maximum_energy_+%": 80},
                    "levels": {}},
            "ball": spell,
            "channel": {**spell, "types": ["Spell", "Channel"]},
        }}


# ---------------------------------------------------------------- the client projection

def test_monster_power_is_parsed_from_the_client_text():
    assert ts.monster_power(POWER_TEXT) == {"Normal": 1, "Magic": 2, "Rare": 5, "Unique": 20, "average": 1}
    with pytest.raises(ValueError):
        ts.monster_power("Monster Power is a number.")


CSD = """description
\t1 cast_on_crit_gain_X_centienergy_per_monster_power_on_crit
\t2
\t\t# table_only "table@{0}" divide_by_one_hundred_2dp_if_required 1
\t\t# "Gains {0} [Energy] per [Power]" divide_by_one_hundred_2dp_if_required 1
\tlang "German"
\t2
\t\t# "x"
description
\t1 cast_on_melee_kill_gain_X_centienergy_per_monster_power_on_melee_kill
\t2
\t\t# "Gains {0} [Energy] when you kill"
"""


def test_the_text_line_and_unit_divisor_come_from_the_format_string():
    assert ts.event_text(CSD, CRIT) == ("Gains {0} [Energy] per [Power]", 100)
    assert ts.event_text(CSD, "cast_on_melee_kill_gain_X_centienergy_per_monster_power_on_melee_kill") == (
        "Gains {0} [Energy] when you kill", 1)
    assert ts.event_text(CSD, "nope") is None


def tables():
    names = [CRIT, trg.GEN_STAT, trg.COST_STAT, "a"]
    return {"Stats": [{"Id": n} for n in names],
            "ActiveSkillType": [{"Id": "Meta"}, {"Id": "Spell"}],
            "ActiveSkills": [{"ActiveSkillTypes": [0]}, {"ActiveSkillTypes": [1]}],
            "GrantedEffectStatSets": [{"ImplicitStats": [], "ConstantStats": [0, 3], "ConstantStatsValues": [100, 7]},
                                      {"ImplicitStats": [], "ConstantStats": [2], "ConstantStatsValues": [10]},
                                      {"ImplicitStats": [], "ConstantStats": [], "ConstantStatsValues": []}],
            "GrantedEffectStatSetsPerLevel": [{"StatSet": 0, "GemLevel": 2, "AdditionalStats": [1], "AdditionalStatsValues": [3]}],
            "GrantedEffectsPerLevel": [{"GrantedEffect": 1, "Level": 1, "Cooldown": 500, "StoredUses": 1}],
            "GemEffects": [{"GrantedEffect": 0, "AdditionalGrantedEffects": [2]}, {"GrantedEffect": 1, "AdditionalGrantedEffects": []}],
            "GrantedEffects": [{"Id": "M", "IsSupport": False, "StatSet": 0, "ActiveSkill": 0, "CastTime": 0},
                               {"Id": "S", "IsSupport": False, "StatSet": 2, "ActiveSkill": 1, "CastTime": 800},
                               {"Id": "H", "IsSupport": True, "StatSet": 1, "ActiveSkill": None, "CastTime": 0},
                               {"Id": "Monster", "IsSupport": False, "StatSet": 2, "ActiveSkill": 1, "CastTime": 500}]}


def test_projection_keeps_energy_stats_gem_spells_hidden_supports_and_cooldowns():
    effects, texts = ts.project(tables(), CSD)
    assert set(effects) == {"M", "S", "H"}  # the monster spell is not a gem effect; unrelated stat "a" is dropped
    assert effects["M"]["constants"] == {CRIT: 100} and effects["M"]["levels"] == {trg.GEN_STAT: {"2": 3}}
    assert effects["M"]["hidden_supports"] == ["H"] and effects["H"]["constants"] == {trg.COST_STAT: 10}
    assert effects["S"]["cast_ms"] == 800 and effects["S"]["cooldown"] == {"1": [500, 1]}
    assert texts[CRIT]["divisor"] == 100


# ---------------------------------------------------------------- the rules

def test_plan_reads_the_cost_modifier_and_damage_from_the_snapshot():
    p = trg.plan(snapshot(), "meta", 2, [("ball", 1)], [("boundless", 1)])
    assert (p.event, p.melee_only, p.per_power, p.ms_per_energy) == ("crit", False, 1, 10)
    assert p.generated_pct == 85 and p.damage_more_pct == -20 and p.max_energy == 100 and p.costs == (F(100),)


@pytest.mark.parametrize("kw,why", [
    (dict(meta="ball"), "not a meta gem"),
    (dict(spells=[]), "socketed spell"),
    (dict(spells=[("channel", 1)]), "Channelled"),
    (dict(spells=[("meta", 1)]), "not a spell"),
    (dict(supports=[("odd", 1)]), "not modelled"),
    (dict(supports=[("meta", 1)]), "not an Energy support"),
])
def test_plan_refuses_what_it_does_not_model(kw, why):
    args = dict(meta="meta", spells=[("ball", 1)], supports=[])
    args.update(kw)
    with pytest.raises(ValueError, match=why):
        trg.plan(snapshot(), args["meta"], 1, args["spells"], args["supports"])


def test_a_unit_divisor_other_than_100_is_refused():
    with pytest.raises(ValueError, match="divisor"):
        trg.plan(snapshot(divisor=1), "meta", 1, [("ball", 1)])


def test_power_is_fixed_for_unique_and_a_coefficient_otherwise():
    s = snapshot()
    assert [trg.power(s, r) for r in ("Normal", "Magic", "Rare", "Unique")] == [1, 2, 5, 20]
    assert trg.power(s, "Rare", 3) == 15
    with pytest.raises(ValueError):
        trg.power(s, "Unique", 3)
    with pytest.raises(ValueError):
        trg.power(s, "Boss")


def test_energy_per_event_is_capped_at_power_then_modified_and_cut_to_a_centienergy():
    p = trg.plan(snapshot(), "meta", 2, [("ball", 1)])  # +50 percent
    assert trg.energy_per_event(p, F(20), F(1000), 10 ** 6) == 30  # capped at 20, times 1.5
    assert trg.energy_per_event(p, F(20), F(1000), 333) == F(999, 100)
    assert trg.energy_per_event(p, F(20), F(1000), 100, -98) == F(6, 100)
    with pytest.raises(ValueError):
        trg.energy_per_event(p, F(20), 0, 1)


def test_events_per_trigger_discards_the_excess_and_refunds_half_the_cost_with_the_chance():
    p = trg.plan(snapshot(), "meta", 1, [("ball", 1)])
    assert trg.events_per_trigger(p, F(30)) == 4  # ceil(100 / 30)
    assert trg.events_per_trigger(p, 0) is None
    r = trg.plan(snapshot(), "meta", 1, [("ball", 1)], [("retention", 1)])
    # 35 percent: pay 50 (ceil 2 events at 30) else pay 100 (ceil 4)
    assert trg.events_per_trigger(r, F(30)) == F(35, 100) * 2 + F(65, 100) * 4


def test_the_trigger_rate_is_events_over_events_per_trigger_held_by_the_cooldown():
    p = trg.plan(snapshot(cooldown=[2000, 1]), "meta", 1, [("ball", 1)])
    rate, per = trg.trigger_rate(p, F(50), F(3))
    assert (rate, per) == (F(3, 2), 2)
    assert trg.spell_rate(p.spells[0], rate) == F(10 ** 6, p.spells[0].cooldown_us) and p.spells[0].cooldown_us == 2013000
    assert trg.trigger_rate(p, 0, F(3)) == (0, None)
    with pytest.raises(ValueError, match="stored uses"):
        trg.plan(snapshot(cooldown=[2000, 2]), "meta", 1, [("ball", 1)])


# ---------------------------------------------------------------- the scored build

def test_the_build_is_scored_at_the_trigger_rate_and_the_plain_score_is_untouched():
    scorer = tcs.scorer()
    enemy = tcs.bare()
    source = tcs.build()
    spell = tcs.build(skill_level=1)
    snap = snapshot()
    snap["effects"]["fire"] = {**snap["effects"]["ball"]}
    before = scorer.score(source, enemy)
    out = tr.score_trigger(scorer, snap, "meta", source, (spell,), enemy, tr.TriggerScenario("Rare", 10), meta_level=1)
    assert out.triggered_dps is not None, out.reasons
    assert out.community.digest == before.digest and scorer.score(source, enemy).digest == before.digest
    only = out.spells[0]
    assert out.total_dps == out.community.dps + out.triggered_dps and only.dps == only.damage * only.rate
    assert only.rate == out.trigger_rate


def test_no_energy_gives_no_triggered_damage_and_a_reason():
    p = trg.plan(snapshot(), "meta", 1, [("ball", 1)])
    assert trg.energy_per_event(p, F(1), F(10 ** 9), 1) == 0
    assert trg.events_per_trigger(p, F(0)) is None


def test_the_hidden_supports_increased_damage_shares_the_pool_of_the_spells_own_increases():
    scorer = tcs.scorer()
    enemy = tcs.bare()
    snap = snapshot()
    snap["effects"]["fire"] = {**snap["effects"]["ball"]}
    snap["effects"]["meta_support"]["levels"] = {trg.INCREASED: {"1": 400}}
    plain = scorer.score(tcs.build(), enemy).damage
    own = scorer.score(tcs.build(extra_increased=((100, None),)), enemy).damage
    assert own == plain * 2  # 100 percent increased
    out = tr.score_trigger(scorer, snap, "meta", tcs.build(), (tcs.build(extra_increased=((100, None),)),), enemy,
                           tr.TriggerScenario("Rare", 10), meta_level=1)
    got = out.spells[0].damage
    # 100 + 400 percent increased in one pool is x6, then the final -20 percent: x4.8 (not x10 x 0.8)
    assert abs(got / plain - F(48, 10)) < F(1, 100), (got, plain)
    alone = tr.score_trigger(scorer, snap, "meta", tcs.build(), (tcs.build(),), enemy, tr.TriggerScenario("Rare", 10), meta_level=1)
    assert abs(alone.spells[0].damage / plain - F(4)) < F(1, 100)  # (1 + 4) x 0.8
