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
SHOCK = "cast_on_shock_gain_X_centienergy_per_monster_power_on_shock"
FREEZE = "cast_on_freeze_gain_X_centienergy_per_monster_power_on_freeze"
IGNITE = "cast_on_ignite_gain_X_centienergy_per_monster_power_on_ignite"
CRIT_TEXT = ("Gains {0} [Energy] per [Power] of enemies you [Critical|Critically Hit] with Skills, modified by the percentage of the "
             "enemy's [AilmentThreshold|Ailment Threshold] the Critical Hit will deal")
SHOCK_TEXT = "Gains {0} [Energy] per [Power] of enemies you [Shock] with [Hit|Hits] from Skills"
FREEZE_TEXT = "Gains {0} [Energy] per [Power] of enemies you [Freeze] with [Hit|Hits] from Skills"
IGNITE_TEXT = ("Gains {0} [Energy] per [Power] of enemies you [Ignite] with [Hit|Hits] from Skills, modified by the percentage of the "
               "enemy's [AilmentThreshold|Ailment Threshold] the [Ignite] will deal")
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
        "stat_text": {CRIT: {"text": CRIT_TEXT, "divisor": divisor}, SHOCK: {"text": SHOCK_TEXT, "divisor": 100},
                      FREEZE: {"text": FREEZE_TEXT, "divisor": 100}, IGNITE: {"text": IGNITE_TEXT, "divisor": 100}},
        "effects": {
            "meta": {"support": False, "cast_ms": 0, "types": ["Meta", "TriggersOtherSkill"], "constants": {CRIT: 100},
                     "implicit": [trg.AT_MAX, trg.TOTAL], "levels": {trg.GEN_STAT: {"1": 0, "2": 50}},
                     "hidden_supports": ["meta_support"]},
            "meta_support": {"support": True, "cast_ms": 0, "types": [], "implicit": [trg.TRIGGERED_BY],
                             "constants": {trg.DAMAGE_STAT: -20, trg.COST_STAT: 10}, "levels": {}},
            "ailment": {"support": False, "cast_ms": 0, "types": ["Meta", "TriggersOtherSkill"],
                        "constants": {SHOCK: 100, FREEZE: 1000, IGNITE: 100}, "implicit": [trg.AT_MAX, trg.TOTAL],
                        "levels": {trg.GEN_STAT: {"1": 0}}, "hidden_supports": ["plain_support"]},
            "invocation": {"support": False, "cast_ms": 0, "types": ["Invocation", "Meta", "TriggersOtherSkill"],
                           "constants": {trg.MAX_STAT: 500, SHOCK: 100}, "implicit": [], "levels": {trg.GEN_STAT: {"1": 0}},
                           "hidden_supports": ["invocation_support"], "cooldown": {"1": [200, 1]}},
            "plain_support": {"support": True, "cast_ms": 0, "types": [], "implicit": [trg.TRIGGERED_BY],
                              "constants": {trg.COST_STAT: 10}, "levels": {}},
            "invocation_support": {"support": True, "cast_ms": 0, "types": [], "implicit": [trg.TRIGGERED_BY, trg.INVOCATION_FLAG],
                                   "constants": {trg.COST_STAT: 10}, "levels": {}},
            "capacitor": {"support": True, "cast_ms": 0, "types": [], "implicit": [], "constants": {trg.MAX_INC_STAT: 80},
                          "levels": {}},
            "boundless": {"support": True, "cast_ms": 0, "types": [], "implicit": [], "constants": {trg.GEN_STAT: 35}, "levels": {}},
            "retention": {"support": True, "cast_ms": 0, "types": [], "implicit": [],
                          "constants": {trg.REFUND_STAT: 35}, "levels": {}},
            "odd": {"support": True, "cast_ms": 0, "types": [], "implicit": [], "constants": {"odd_stat": 80},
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


# ---------------------------------------------------------------- more Energy rules (ailments, Invocations, the build's modifiers)

def test_an_ailment_meta_gem_reads_one_gain_per_stat_with_the_rule_its_text_states():
    p = trg.plan(snapshot(), "ailment", 1, [("ball", 1)])
    assert [(g.event, g.rule, g.per_power) for g in p.gains] == [("freeze", "power", 10), ("ignite", "threshold", 1),
                                                               ("shock", "power", 1)]
    shock = next(g for g in p.gains if g.event == "shock")
    assert trg.energy_per_event(p, F(5), F(1000), 10 ** 9, gain=shock) == 5  # per Power, the damage is not read
    ignite = next(g for g in p.gains if g.event == "ignite")
    assert trg.energy_per_event(p, F(5), F(1000), 100, gain=ignite) == F(1, 2)  # 1 x 5 x 100 / 1000
    assert trg.mixed(p, ((F(5), F(1)), (F(1), F(3)))) == (F(2), F(4))  # weighted by the event rates
    assert trg.mixed(p, ((F(5), 0),)) == (0, 0)


def test_a_text_that_does_not_state_the_rule_is_refused():
    s = snapshot()
    s["stat_text"][SHOCK]["text"] = IGNITE_TEXT
    with pytest.raises(ValueError, match="power rule"):
        trg.plan(s, "ailment", 1, [("ball", 1)])


def test_an_invocation_keeps_its_energy_and_is_held_to_what_one_use_pays_per_cooldown():
    p = trg.plan(snapshot(), "invocation", 1, [("ball", 1)])
    assert p.invocation and p.capacity == 500 and p.max_energy == 100 and p.invoke_cooldown_us == 231000
    assert p.conditions == trg.TRIGGERED_WORDS | trg.INVOCATED_WORDS
    assert trg.events_per_trigger(p, F(30)) == F(100, 30)  # no whole number of events: the excess is kept
    assert trg.invocation_cap(p) == F(5 * 10 ** 6, 231000)  # 500 // 100 triggers per use, one use per cooldown
    assert trg.trigger_rate(p, F(30), F(3)) == (F(9, 10), F(10, 3))
    assert trg.trigger_rate(p, F(100), F(100))[0] == trg.invocation_cap(p)
    with pytest.raises(ValueError, match="cannot store enough"):
        trg.plan(snapshot(cast_ms=6000), "invocation", 1, [("ball", 1)])
    big = trg.plan(snapshot(cast_ms=6000), "invocation", 1, [("ball", 1)], [("capacitor", 1)])
    assert big.capacity == 900


def test_increased_maximum_energy_of_a_meta_gem_whose_maximum_is_its_spells_is_refused():
    with pytest.raises(ValueError, match="maximum Energy"):
        trg.plan(snapshot(), "meta", 1, [("ball", 1)], [("capacitor", 1)])


def test_the_builds_energy_modifiers_are_read_and_invocation_only_ones_need_an_invocation():
    rows = (("node:1", trg.GEN_STAT, 20), ("node:2", "ascendancy_energy_generated_+%_final", 50),
            ("item:x", "energy_generation_is_doubled", 1), ("node:3", trg.REFUND_STAT, 10),
            ("node:4", "invocation_skill_maximum_energy_+%", 20), ("node:5", "invocation_spell_chance_to_cost_half_energy_%", 50),
            ("node:6", "unrelated_stat", 5))
    p = trg.plan(snapshot(), "meta", 2, [("ball", 1)], stats=rows)
    assert p.generated_pct == 70 and p.refund_pct == 10 and p.more == (F(3, 2), F(2)) and p.half_cost_pct == 0
    assert len(p.build) == 4  # the Invocation-only rows are not read for a meta gem
    # 1 Energy x 1.7 x 1.5 x 2, capped at Power first
    assert trg.energy_per_event(p, F(1), F(100), 10 ** 6) == F(51, 10)
    inv = trg.plan(snapshot(), "invocation", 1, [("ball", 1)], stats=rows)
    assert inv.capacity == 600 and inv.half_cost_pct == 50 and inv.refund_pct == 10
    # each spell pays (1 - 0.5 / 2) x (1 - 0.1 / 2) of its cost in the mean
    assert trg.mean_cost(inv) == 100 * F(3, 4) * F(19, 20)


def test_the_coverage_claims_split_numbers_declared_events_and_flags():
    m = trg.modeled(snapshot())
    assert m["skills"] == ["ailment", "invocation", "meta"]
    assert {"meta_support", "plain_support", "invocation_support", "boundless", "retention", "capacitor"} <= set(m["supports"])
    assert trg.AT_MAX in m["flags"] and trg.AT_MAX not in m["numbers"]
    kill = "melee_kill_invocation_gain_X_centienergy_per_monster_power_on_melee_kill"
    assert m["partial"][kill] == trg.KILL_WHY and kill not in m["numbers"]
    assert FREEZE in m["numbers"] and FREEZE not in m["partial"]  # the Freeze rate comes from the shared bar model (#344)
    assert m["partial"][trg.MAX_INC_STAT] == trg.CAPACITOR_WHY and trg.MAX_INC_STAT not in m["numbers"]
    assert CRIT in m["numbers"] and SHOCK in m["numbers"] and IGNITE in m["numbers"] and trg.MAX_STAT in m["numbers"]
    assert "ailment" not in m["partial_gems"]  # Shock and Ignite settle its numbers
    assert set(trg.claims()) == set(trg.GLOBAL) | set(trg.SPELL_STATS)


def test_the_triggered_spells_are_scored_with_the_trigger_wordings_holding():
    scorer = tcs.scorer()
    seen = []
    real = scorer._score

    def spy(build, enemy, probe=None):
        seen.append(build)
        return real(build, enemy, probe)
    scorer._score = spy
    snap = snapshot()
    snap["effects"]["fire"] = {**snap["effects"]["ball"]}
    out = tr.score_trigger(scorer, snap, "meta", tcs.build(), (tcs.build(),), tcs.bare(), tr.TriggerScenario("Rare", 10),
                           meta_level=1)
    assert out.triggered_dps is not None, out.reasons
    assert seen[-1].conditions >= trg.TRIGGERED_WORDS and not (seen[-1].conditions & trg.INVOCATED_WORDS)


def test_shock_events_need_the_elemental_snapshot():
    scorer = tcs.scorer()
    snap = snapshot()
    snap["effects"]["fire"] = {**snap["effects"]["ball"]}
    out = tr.score_trigger(scorer, snap, "invocation", tcs.build(), (tcs.build(),), tcs.bare(), tr.TriggerScenario("Rare", 10),
                           meta_level=1)
    assert out.triggered_dps is None and "elemental ailments snapshot" in out.reasons[0]


def test_a_gem_whose_every_event_is_partial_is_listed_apart():
    s = snapshot()
    kill = "melee_kill_invocation_gain_X_centienergy_per_monster_power_on_melee_kill"
    s["stat_text"][kill] = {"text": "Gains {0} [Energy] per [Power] of enemies you kill with [Melee] [Attack|Attacks]", "divisor": 100}
    s["effects"]["reaper"] = {**s["effects"]["invocation"], "constants": {trg.MAX_STAT: 500, kill: 3000}}
    s["effects"]["freezer"] = {**s["effects"]["ailment"], "constants": {FREEZE: 1000}}
    m = trg.modeled(s)
    assert "reaper" in m["skills"] and m["partial_gems"]["reaper"] == trg.KILL_WHY
    assert "invocation_support" not in m["partial_gems"]  # the Shock Invocation shares it here
    assert "freezer" in m["skills"] and "freezer" not in m["partial_gems"] and "plain_support" not in m["partial_gems"]
    assert trg.plan(s, "reaper", 1, [("ball", 1)]).melee_only


def test_stored_energy_and_spell_costs_follow_the_clients_rounding():
    assert trg.stored_energy(500, 0) == 500 and trg.stored_energy(500, 33) == 665
    assert trg.stored_energy(5, 10) == 6  # 5.5 rounds half away from zero
    assert trg.stored_energy(500, -200) == 0  # the factor is held at 0
    assert trg.plan(snapshot(cast_ms=1005), "meta", 1, [("ball", 1)]).costs == (F(100),)  # 1005 ms // 10 ms


BLOCK, DODGE = "cast_on_block_gain_X_centienergy_on_block", "cast_on_dodge_roll_gain_X_centienergy_per_unit_travelled_while_dodge_rolling"
CHANNEL = "cast_while_channelling_gain_X_energy_per_second_while_channelling"
SLING = "spellslinger_invocation_gain_X_centienergy_per_10ms_base_cast_time"
BARRIER = "barrier_invocation_gain_1_energy_per_X_energy_shield_damage_taken_when_hit"
MINION = "cast_on_minion_death_gain_1_energy_per_X_minion_relative_defensiveness_%"
FLAT_TEXT = {BLOCK: ("{0} when you [Block|Block]", 100), DODGE: ("{0} per metre travelled", 100),
             CHANNEL: ("{0} per second while you are Channelling", 1),
             SLING: ("{0} per 0.1 seconds of base\\ntime", 1),
             BARRIER: ("gain 1 [Energy] for each {0} lost", 1), MINION: ("Gains 50 base [Energy] for a death", 1)}


def flat(stat, value, meta="meta"):
    snap = snapshot()
    snap["stat_text"][stat] = dict(zip(("text", "divisor"), FLAT_TEXT[stat]))
    constants = snap["effects"][meta]["constants"]
    snap["effects"][meta]["constants"] = {**{k: v for k, v in constants.items() if k not in trg.EVENTS}, stat: value}
    snap["effects"]["fire"] = {**snap["effects"]["ball"]}
    return snap


@pytest.mark.parametrize("stat,value,per_unit", [(BLOCK, 2500, 25), (DODGE, 200, 2), (CHANNEL, 60, 60), (SLING, 20, F(1, 5)), (BARRIER, 10, F(1, 10)),
                                                  (MINION, 2, 50)])
def test_a_flat_gain_is_per_unit_of_its_event_whatever_the_enemy(stat, value, per_unit):
    p = trg.plan(flat(stat, value), "meta", 1, [("ball", 1)])
    assert p.per_power == per_unit
    assert trg.energy_per_event(p, 20, 100, F(3)) == trg.energy_per_event(p, 1, 100, F(3)) == 3 * per_unit


def test_a_gem_that_takes_only_curses_is_refused_and_not_claimed():
    snap = flat(BLOCK, 2500)
    snap["effects"]["MetaCastCurseOnBlockPlayer"] = snap["effects"].pop("meta")
    with pytest.raises(ValueError, match="only Skills that apply a Curse"):
        trg.plan(snap, "MetaCastCurseOnBlockPlayer", 1, [("ball", 1)])
    assert "MetaCastCurseOnBlockPlayer" not in trg.modeled(snap)["skills"]


def test_a_flat_gain_whose_text_changed_is_refused():
    snap = flat(BLOCK, 2500)
    snap["stat_text"][BLOCK]["divisor"] = 1
    with pytest.raises(ValueError, match="does not state the flat rule"):
        trg.plan(snap, "meta", 1, [("ball", 1)])


def test_a_steady_gain_loses_no_step_and_a_flat_one_does():
    steady = trg.plan(flat(DODGE, 3000), "meta", 1, [("ball", 1)])  # 30 Energy a metre, 100 a trigger
    assert trg.events_per_trigger(steady, F(30)) == F(100, 30)
    assert trg.events_per_trigger(trg.plan(flat(BLOCK, 3000), "meta", 1, [("ball", 1)]), F(30)) == 4


def test_declared_energy_events_must_be_declared_and_cast_and_channel_come_from_the_source():
    from pob2opt.combat import uptime as up
    scorer = tcs.scorer()
    go = lambda snap, meta="meta", events=None: tr.score_trigger(  # noqa: E731
        scorer, snap, meta, tcs.build(), (tcs.build(),), tcs.bare(), tr.TriggerScenario("Rare", 10, events=up.Scenario(1.0, events=events or {})), meta_level=1)
    assert "declare it" in go(flat(BLOCK, 2500)).reasons[0]
    assert go(flat(BLOCK, 2500), events={"block": 2}).trigger_rate == F(2, 4)  # 25 of 100 Energy a Block
    assert go(flat(DODGE, 200), events={"dodge_roll_metres": 5}).trigger_rate == F(10, 100)
    assert "declare it" in go(flat(MINION, 2)).reasons[0]
    died = [go(flat(MINION, value), events={"minion_deaths": rate}) for value, rate in ((2, 1), (2, 2), (4, 1))]
    assert [o.trigger_rate for o in died] == [F(1, 2), 1, F(1, 4)] and died[1].triggered_dps == 2 * died[0].triggered_dps == 4 * died[2].triggered_dps > 0
    assert "not a Spell" in go(flat(SLING, 20, "invocation"), "invocation").reasons[0]
    assert "not Channelled" in go(flat(CHANNEL, 60)).reasons[0]
    tags = scorer.replay.skill_tags
    scorer.replay.skill_tags = lambda skill: frozenset(tags(skill)) | {"Spell", "Channel"}
    assert go(flat(CHANNEL, 60)).trigger_rate == F(60, 100)
    out = go(flat(SLING, 20, "invocation"), "invocation")
    assert out.trigger_rate == out.community.rate * 20 / 100  # a second of cast time gives 20 Energy
    got = trg.modeled(flat(BLOCK, 2500))
    assert got["partial"][BLOCK] == trg.DECLARED_WHY and got["partial_gems"]["meta"] in trg.DECLARED_REASONS and SLING in got["numbers"]
