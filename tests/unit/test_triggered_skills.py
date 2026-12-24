"""Triggered skills outside the Energy gems (#329): the client projection, the trigger rules and cooldown, and the scored build.
Synthetic snapshots only; the client run and the oracle rows are in docs/evidence/TRIGGERED/README.md."""
import copy
import random
import sys
import time
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path
from types import MappingProxyType

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402

from pob2opt.catalog import triggered_effects as te  # noqa: E402
from pob2opt.combat import triggered as trd, triggered_claims as claims, uptime as up  # noqa: E402
from pob2opt.evaluation import triggered_score as ts  # noqa: E402

CRIT = "triggered_on_critical_strike_%"
SCENARIO = ts.TriggeredScenario("rare", 50, assume_granted=True)


def part(constants=None, implicit=(), levels=None, name="set"):
    return {"set": name, "constants": dict(constants or {}), "implicit": list(implicit), "levels": dict(levels or {})}


def effect(constants=None, implicit=(), levels=None, *, types=("Attack", "Hit", "Triggered"), cooldown=None, quality=None, grants=(), parts=()):
    return {"types": list(types), "cast_ms": 0, "levels": [1, 2], "cooldown": {"1": cooldown, "2": cooldown} if cooldown else {},
            "quality": quality or {}, "grants": list(grants), "parts": [part(constants, implicit, levels), *parts]}


def snapshot(supports=None, **effects):
    return {"schema": te.SCHEMA, "trigger_stats": [], "text": {}, "supports": supports or {}, "effects": effects}


def scorer(*names, types=()):
    """The synthetic scorer with a copy of its only skill per name, of the client type Triggered."""
    s = tcs.scorer()
    for obj in (s.replay, s.replay._timed):
        for key, value in list(vars(obj).items()):
            if not hasattr(value, "keys"):
                continue
            new = dict(value)
            for k, v in value.items():
                for name in names:
                    if k == "fire":
                        new[name] = v | {"Triggered", *types} if isinstance(v, frozenset) else (False, v[1] | {"Triggered", *types})
                    elif isinstance(k, tuple) and k and k[0] == "fire":
                        new[(name, *k[1:])] = v
            if len(new) != len(value):
                setattr(obj, key, MappingProxyType(new) if isinstance(value, MappingProxyType) else new)
    s._drain = {**s._drain, **{(n, 1): False for n in names}}
    return s


def one(snap, name="boom", source=None, scenario=SCENARIO, sc=None, **spec):
    return ts.score_triggered(sc or scorer(name), snap, source or tcs.build(), (ts.TriggeredSkill(name, 1, **spec),), tcs.bare(), scenario)


def test_without_a_snapshot_the_score_reads_the_one_of_the_standard_mode():
    snap, sc = snapshot(boom=effect({"chance_to_trigger_on_melee_hit_%": 100})), scorer("boom")
    with pytest.raises(ValueError, match="standard mode"):
        one(None, sc=sc)
    given = one(snap, sc=sc)
    sc.triggered = snap
    assert one(None, sc=sc).as_dict() == given.as_dict()


# ---------------------------------------------------------------- the client projection

def tables():
    names = [CRIT, "flag", "spell_minimum_base_fire_damage", "support_trigger", "grant", "base_cooldown_speed_+%"]
    mod = {f"Stat{n}": None for n in range(1, 9)} | {f"Stat{n}Value": None for n in range(1, 9)}
    level = {"FloatStats": [], "BaseResolvedValues": [], "AdditionalStats": [], "AdditionalStatsValues": []}
    ge = {"IsSupport": False, "AdditionalStatSets": [], "CastTime": 0, "AllowedActiveSkillTypes": [], "ExcludedActiveSkillTypes": []}
    return {"Stats": [{"Id": n} for n in names], "TriggerStats": [{"Stat": 0}],
            "ActiveSkillType": [{"Id": "Triggered"}, {"Id": "Attack"}],
            "ActiveSkills": [{"Id": "a", "ActiveSkillTypes": [0, 1]}, {"Id": "b", "ActiveSkillTypes": [1]}],
            "GrantedEffects": [{**ge, "Id": "Item", "StatSet": 0, "AdditionalStatSets": [2], "ActiveSkill": 0},
                               {**ge, "Id": "Support", "IsSupport": True, "StatSet": 1, "ActiveSkill": None, "AllowedActiveSkillTypes": [1]},
                               {**ge, "Id": "BySupport", "StatSet": 3, "ActiveSkill": 0},
                               {**ge, "Id": "Plain", "StatSet": 3, "ActiveSkill": 1},
                               {**ge, "Id": "Monster", "StatSet": 3, "ActiveSkill": 0}],
            "GrantedEffectStatSets": [{"Id": "s0", "ImplicitStats": [1], "ConstantStats": [0], "ConstantStatsValues": [50]},
                                      {"Id": "s1", "ImplicitStats": [], "ConstantStats": [3], "ConstantStatsValues": [25]},
                                      {"Id": "s2", "ImplicitStats": [], "ConstantStats": [], "ConstantStatsValues": []},
                                      {"Id": "s3", "ImplicitStats": [], "ConstantStats": [], "ConstantStatsValues": []}],
            "GrantedEffectStatSetsPerLevel": [{**level, "StatSet": 0, "GemLevel": 1, "FloatStats": [2], "BaseResolvedValues": [9],
                                               "AdditionalStats": [1], "AdditionalStatsValues": [4]}],
            "GrantedEffectsPerLevel": [{"GrantedEffect": 0, "Level": 1, "Cooldown": 500, "StoredUses": 3}],
            "GrantedEffectQualityStats": [{"GrantedEffect": 0, "Stats": [5], "StatsValuesPermille": [500]}],
            "GemEffects": [{"Id": "g0", "GrantedEffect": 0, "AdditionalGrantedEffects": []},
                           {"Id": "g1", "GrantedEffect": 1, "AdditionalGrantedEffects": [2]},
                           {"Id": "g2", "GrantedEffect": 3, "AdditionalGrantedEffects": []}],
            "SkillGems": [{"GemEffects": [0]}],
            "ModGrantedSkills": [{"Mod": 0, "Skill": 0}],
            "Mods": [{**mod, "Id": "M", "Stat1": 4, "Stat1Value": [1, 2]}],
            "PassiveSkills": [{"Id": "p", "PassiveSkillGraphId": 77, "GrantedSkill": 0, "Stats": [4], "Stat1Value": 1, "Stat2Value": 0,
                               "Stat3Value": 0, "Stat4Value": 0}]}


def test_projection_keeps_gem_and_support_granted_triggered_effects_with_their_grants():
    effects, supports, triggers = te.project(tables())
    assert set(effects) == {"Item", "BySupport"}  # not a plain skill, not one no gem carries
    item = effects["Item"]
    assert item["cooldown"] == {"1": [500, 3]} and item["quality"] == {"base_cooldown_speed_+%": 500}
    assert item["parts"][0]["constants"] == {CRIT: 50} and item["parts"][0]["levels"] == {"flag": {"1": 4}}  # spell damage is not copied
    assert item["grants"] == [{"kind": "mod", "id": "M", "stats": {"grant": [1, 2]}}, {"kind": "node", "id": 77, "stats": {"grant": 1}}]
    assert effects["BySupport"]["grants"] == [{"kind": "support", "id": "Support", "stats": {}}]
    assert supports["Support"]["constants"] == {"support_trigger": 25} and supports["Support"]["allowed"] == ["Attack"]
    assert triggers == [CRIT]


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_the_english_line_is_the_first_that_is_not_the_table_line(newline):
    text = ('description\n\t2 a b\n\t2\n\t\t1|100 # table_only "x" \n\t\t1|100 # "{0}% chance" \n\tlang "German"\n\t1\n\t\t# "nein"\n'
            'description\n\t1 c\n\t1\n\t\t# "C"\n').replace("\n", newline)
    assert te.english(text, {"a", "c"}) == {"a": "{0}% chance", "c": "C"}


# ---------------------------------------------------------------- cooldown and stored uses

def stream(trials, p):
    return trd.Stream(F(trials) * F(p), "", F(trials), F(p))


def test_one_use_waits_for_the_first_success_after_the_cooldown():
    assert trd.held(stream(4, 1), 0, 1) == 4
    assert trd.held(stream(2, F(1, 2)), 500000, 1) == 1  # the cooldown is over at the next trial: nothing is lost
    # 1 s cooldown at 4 trials a second: the 4th trial is the first that can trigger
    assert trd.held(stream(4, 1), 10 ** 6, 1) == 1
    assert trd.held(stream(4, F(1, 2)), 10 ** 6, 1) == F(4, 5)
    assert trd.held(stream(4, 1), 1100000, 1) == F(4, 5)  # not at 1.1 s but at the trial at 1.25 s


def test_stored_uses_lose_less_and_never_exceed_the_recharge():
    one_use, three = trd.held(stream(4, F(1, 2)), 500000, 1), trd.held(stream(4, F(1, 2)), 500000, 3)
    assert F(3, 2) > one_use and one_use < three < 2
    # rare events with uses to spare lose nothing, also when the cooldown is just over one trial
    assert abs(float(trd.held(stream(F(100, 51), F(1, 10)), 528000, 3)) - 10 / 51) < 1e-3
    assert trd.held(stream(8, 1), 500000, 5) == 2


def test_poisson_events_follow_the_loss_queue():
    assert abs(float(trd.held(trd.Stream(F(1), ""), 10 ** 6, 1)) - 0.5) < 1e-6  # rate / (1 + rate x cooldown)
    assert abs(float(trd.held(trd.Stream(F(2), ""), 10 ** 6, 3)) - 0.98760) < 1e-4  # checked by simulation


def simulated(rate, uses, p=None, n=60000):
    """Triggers per second over n events, cooldown 1 s: a Poisson stream, or trials at `rate` with chance p."""
    rng, now, back, done = random.Random(3), 0.0, [], 0
    for _ in range(n):
        now += rng.expovariate(rate) if p is None else 1 / rate
        if p is not None and rng.random() >= p:
            continue
        back = [t for t in back if t > now + 1e-9]
        if len(back) < uses:
            back.append(max(back[-1] if back else 0.0, now) + 1)
            done += 1
    return done / now


@pytest.mark.parametrize("uses", [1, 2, 3, 6])
def test_poisson_events_stay_finite_and_rise_to_one_trigger_a_cooldown(uses):
    ratios = (F(1, 10 ** 6), F(1, 100), F(1, 10), F(1, 2), F(9, 10), F(1), F(11, 10), F(2), F(5), F(20), F(100), F(400), F(744), F(750), F(5000), F(10 ** 6))
    got = [trd.held(trd.Stream(r, ""), 10 ** 6, uses) for r in ratios]
    assert all(0 < g <= min(r, 1) for g, r in zip(got, ratios)) and got == sorted(got)
    assert float(got[-1]) == pytest.approx(1, abs=2e-6) and float(got[1]) == pytest.approx(0.01, rel=0.011 if uses == 1 else 1e-3)
    for r, g in zip(ratios, got):
        if F(1, 10) <= r <= 20:
            assert float(g) == pytest.approx(simulated(float(r), uses), rel=0.02)
    more = [trd.held(trd.Stream(F(1), ""), 10 ** 6, u) for u in range(1, 9)]
    assert more == sorted(more)


def test_many_trials_in_a_recharge_are_quick_and_match_a_simulation():
    start = time.perf_counter()
    assert float(trd.held(stream(1000, F(1, 1000)), 10 ** 6, 3)) == pytest.approx(simulated(1000, 3, 0.001, 4 * 10 ** 6 // 8), rel=0.05)
    assert trd.held(stream(10 ** 5, F(1, 2)), 10 ** 6, 6) == pytest.approx(1, abs=1e-6)
    for uses in (2, 4):  # where the Poisson form takes over a faster source never triggers less
        near = [trd.held(stream(t, F(3, 100)), 10 ** 6, uses) for t in (60, 64, F(129, 2), 66, 90)]
        assert near == sorted(near) and float(near[2]) == pytest.approx(float(near[1]), rel=0.01)
    assert time.perf_counter() - start < 60


# ---------------------------------------------------------------- the plan

def test_the_plan_reads_chance_cooldown_uses_and_recovery():
    s = snapshot(boom=effect({CRIT: 40}, cooldown=[500, 3], quality={trd.RECOVERY_QUALITY: 1000}))
    p = trd.plan(s, "boom", 1)
    assert (p.stat, p.rule.event, p.chance, p.uses) == (CRIT, "crit", F(2, 5), 3) and p.cooldown_us == 528000  # held to the 33 ms tick
    faster = trd.plan(s, "boom", 1, quality=20, recovery_increase=5, uses_added=1)
    assert faster.cooldown_us == 429000 and faster.uses == 4  # 500 / 1.25
    assert trd.plan(snapshot(boom=effect({CRIT: 250})), "boom", 1).chance == 1


def test_what_the_plan_refuses():
    for snap, kw, why in ((snapshot(boom=effect()), {}, "no trigger"),
                          (snapshot(boom=effect({CRIT: 1, "cast_when_hit_%": 1})), {}, "several triggers"),
                          (snapshot(TriggeredCausticCloudPlayer=effect({CRIT: 1})), {}, "not covered yet"),
                          (snapshot(ElementalStormPlayer=effect(implicit=["is_triggered_elemental_storm"])), {}, "the build has no"),
                          (snapshot(boom=effect({CRIT: 1})), {"level": 9}, "no gem level"),
                          (snapshot(boom=effect({CRIT: 1})), {"recovery_increase": -100}, "recovery")):
        name = next(iter(snap["effects"]))
        with pytest.raises(ValueError, match=why):
            trd.plan(snap, name, **{"level": 1, **kw})


def test_the_granting_modifier_and_the_support_give_the_trigger():
    shower = "local_%_chance_to_trigger_molten_shower_on_hit_with_this_weapon_per_25_strength"
    s = snapshot(boom=effect(grants=[{"kind": "mod", "id": "M", "stats": {shower: [5, 5]}}]))
    assert trd.plan(s, "boom", 1, stats=[("item", shower, 5)], strength=112).chance == F(20, 100)
    with pytest.raises(ValueError, match="no trigger"):
        trd.plan(s, "boom", 1)
    hit, least = "support_trigger_buried_blade_on_hit_%", "support_trigger_buried_blade_on_hit_base_minimum_interval_ms"
    s = snapshot({"Sup": {**part({hit: 25, least: 1000}), "allowed": [], "excluded": []}},
                 boom=effect(grants=[{"kind": "support", "id": "Sup", "stats": {}}]))
    p = trd.plan(s, "boom", 1, support="Sup")
    assert (p.origin, p.chance, p.cooldown_us, p.uses) == ("Sup", F(1, 4), 10 ** 6, 1)
    # recovery shortens it, to the nearest millisecond: 1000 / 1.15 = 869.6
    assert trd.plan(s, "boom", 1, support="Sup", recovery_increase=15).cooldown_us == 870000
    gale, scales = "support_lundaras_gale_base_repeat_interval_ms", "support_lundaras_gale_cooldown_recovery_modifiers_also_apply_to_repeat_interval"
    s = snapshot({"Sup": {**part({gale: 1000}, [scales]), "allowed": [], "excluded": []}},
                 boom=effect(grants=[{"kind": "support", "id": "Sup", "stats": {}}]))
    assert trd.plan(s, "boom", 1, support="Sup", recovery_increase=25).interval_us == 800000


def test_hits_per_trigger_come_from_the_interval_the_duration_and_the_limit():
    e = effect({"tornado_base_damage_interval_ms": 250, trd.DURATION: 5000, "number_of_tornados_allowed": 10})
    assert trd.hits_per_trigger(e, 1)[:2] == (20, 2)
    longer = lambda v: [("passive", "skill_effect_duration_+%", v)]  # noqa: E731
    assert trd.hits_per_trigger(e, 1, rows=longer(10))[0] == 22
    # the client's duration calculator, which has no terms of curses
    tribute = [("passive", "skill_effect_duration_+%_per_10_tribute", 1), ("passive", "base_curse_duration_+%", 90), ("passive", "curses_never_expire", 1)]
    assert trd.hits_per_trigger(e, 1, rows=tribute, counts={"tribute": 200})[0] == 24
    assert trd.hits_per_trigger(e, 1, rows=longer(-500))[0] == 0
    per_s = [min(F(50), limit or 50) * n for v in range(0, 60, 3) for n, limit, _ in [trd.hits_per_trigger(e, 1, rows=longer(v))]]
    assert per_s == sorted(per_s) and per_s[-1] == 40  # ten at once, four hits a second each
    e = effect({"active_skill_damage_tick_interval_ms": 500})
    assert trd.hits_per_trigger(e, 1, pin_s=F(3))[0] == 6
    with pytest.raises(ValueError):
        trd.hits_per_trigger(e, 1)
    assert trd.hits_per_trigger(effect(), 1)[:2] == (1, None)


# ---------------------------------------------------------------- the scored build

def test_a_hit_trigger_adds_the_skills_hit_at_the_trigger_rate():
    stat = "support_trigger_blood_nova_on_attack_hit"
    snap = snapshot({"Sup": {**part({stat: 1}), "allowed": ["Attack"], "excluded": []}},
                    boom=effect(grants=[{"kind": "support", "id": "Sup", "stats": {}}], cooldown=[4000, 1]))
    out = one(snap, by=("Sup", 1))
    assert out.status == "scored", out.reasons
    got = out.skills[0]
    # 2 hits a second, 100% to hit: the first hit at or after the 4.026 s cooldown is the 9th
    assert got.rate == F(2, 9) and got.dps == got.damage * F(2, 9) and got.damage == out.community.damage
    assert out.total_dps == out.community.dps + got.dps and out.triggered_dps == got.dps and not got.declared


def test_each_trigger_number_changes_the_dps():
    def dps(**kw):
        base = dict(constants={"triggered_on_spell_cast_%": 50}, cooldown=[250, 1])
        out = one(snapshot(boom=effect(**{**base, **kw})), source=tcs.build(), sc=scorer("boom"))
        return out
    refused = dps()
    assert refused.status == "refused" and "Spell skills only" in refused.reasons[0]
    kinds = {"cast_when_hit_%": 100}
    full, half = dps(constants=kinds), dps(constants={"cast_when_hit_%": 50})
    assert full.status == "scored", full.reasons
    assert full.triggered_dps > half.triggered_dps > 0
    assert dps(constants=kinds, cooldown=[2000, 1]).triggered_dps < dps(constants=kinds, cooldown=[2000, 3]).triggered_dps < full.triggered_dps
    ticks = dps(constants={**kinds, "tornado_base_damage_interval_ms": 250, trd.DURATION: 1000})
    assert ticks.triggered_dps == full.triggered_dps * 4
    capped = dps(constants={**kinds, "tornado_base_damage_interval_ms": 250, trd.DURATION: 100000, "number_of_tornados_allowed": 1})
    assert capped.triggered_dps == capped.skills[0].damage * 400 / 100
    vs_unique = {**kinds, trd.FINAL_VS_UNIQUE: 100}
    assert dps(constants=vs_unique).triggered_dps == full.triggered_dps  # a Rare enemy
    unique = one(snapshot(boom=effect(vs_unique, cooldown=[250, 1])), scenario=ts.TriggeredScenario("unique", 50, assume_granted=True))
    assert unique.triggered_dps == full.triggered_dps * 2


def test_declared_events_are_marked_and_must_be_declared():
    snap = snapshot(boom=effect(implicit=["triggered_on_using_life_flask"], cooldown=[4000, 1]))
    out = one(snap)
    assert out.status == "refused" and "life_flask" in out.reasons[0]
    out = one(snap, scenario=ts.TriggeredScenario("rare", 50, events=up.Scenario(events={"life_flask": 0.1}), assume_granted=True))
    assert out.status == "scored" and out.skills[0].declared
    assert abs(float(out.skills[0].rate) - 0.1 / (1 + 0.1 * 4.026)) < 1e-6


def test_a_trigger_while_moving_needs_the_moving_share():
    stat = "unique_kaoms_roots_trigger_mountains_wake_every_X_ms_while_moving"
    snap = snapshot(boom=effect(grants=[{"kind": "mod", "id": "M", "stats": {stat: 200}}]))
    events = up.Scenario(stats=((stat, 200, "item"),))
    out = one(snap, scenario=ts.TriggeredScenario("rare", 50, events=events, assume_granted=True))
    assert out.status == "refused" and "moving_share" in out.reasons[0]
    out = one(snap, scenario=ts.TriggeredScenario("rare", 50, events=events, moving_share=0.4, assume_granted=True))
    assert out.skills[0].rate == 2 and out.skills[0].declared


def test_a_skill_no_source_of_the_build_grants_is_refused():
    snap = snapshot(boom=effect({"cast_when_hit_%": 100}, grants=[{"kind": "node", "id": 77, "stats": {}}]))
    out = one(snap, scenario=ts.TriggeredScenario("rare", 50))
    assert out.status == "refused" and "grants it" in out.reasons[0]


def test_models_a_trigger_needs_are_named():
    for stat, why in (("trigger_on_heavy_stun_%", "stun snapshot"), ("triggered_on_poison", "ailments snapshot"),
                      ("trigger_on_hit_vs_frozen_enemy_%", "elemental ailments snapshot")):
        out = one(snapshot(boom=effect({stat: 100})))
        assert out.status == "refused" and why in out.reasons[0], out.reasons


def test_a_trigger_against_a_frozen_enemy_takes_the_frozen_share():
    """One use per landed hit times the share of time frozen of the shared Freeze bar (#344)."""
    import test_marks_player_curses as tm
    from pob2opt.combat import elemental
    cold = tcs.build(extra_gain=(("DamageGainAsCold", 100),), extra_more=((900, None),), enemy_level=1)
    sc = scorer("boom")
    sc.elemental = tm.ELEMENTAL
    scenario = ts.TriggeredScenario("rare", 1, assume_granted=True)
    froze = sc.score_elemental(cold, tcs.bare(), elemental.Scenario(enemy_level=1, rarity="rare")).ailments["freeze"]
    snap = snapshot(boom=effect({"trigger_on_hit_vs_frozen_enemy_%": 100}))
    always, share = (one(snap, source=cold, scenario=x, sc=sc) for x in (replace(scenario, state_uptime={"frozen": 1}), scenario))
    assert share.status == always.status == "scored", (share.reasons, always.reasons)
    assert 0 < froze["downtime"] < 1
    assert share.skills[0].rate == pytest.approx(float(always.skills[0].rate * froze["downtime"]), rel=1e-9)


def test_a_support_with_two_versions_triggers_the_matching_one():
    stat = "support_trigger_mana_flare_on_crit"
    grant = [{"kind": "support", "id": "Sup", "stats": {}}]
    snap = snapshot({"Sup": {**part({stat: 1}), "allowed": [], "excluded": []}}, boom=effect(grants=grant),
                    bang=effect(grants=grant, types=("Spell", "Hit", "Triggered")))
    assert "matches the supported skill" in one(snap, "bang", by=("Sup", 1)).reasons[0]
    snap["supports"]["Sup"]["allowed"] = ["Spell"]
    assert "cannot support" in one(snap, by=("Sup", 1)).reasons[0]


def test_an_attack_without_a_weapon_uses_the_range_of_its_stat_set():
    low, high = "main_hand_weapon_minimum_physical_damage", "main_hand_weapon_maximum_physical_damage"
    trigger = {"cast_when_hit_%": 100, trd.ALWAYS_HIT: 1}
    snap = snapshot(boom=effect(trigger, levels={low: {"1": 10}, high: {"1": 30}}, types=("Attack", "Hit", "NonWeaponAttack", "Triggered")))
    sc = scorer("boom", types=("NonWeaponAttack",))
    sc.replay._crits = {**sc.replay._crits, ("boom", 1, 1): {"effect_id": "boom", "level": 1, "part": 1, "attack_raw": 0, "spell_raw": 0,
                                                             "crit_raw": 0}}
    out = one(snap, sc=sc)
    assert out.status == "scored", out.reasons
    mult = F(sc.replay._levels["boom", 1]["multiplier_bp"], 10000)
    assert out.skills[0].damage == 20 * mult
    snap["effects"]["boom"]["parts"][0]["levels"] = {}
    assert "base damage" in one(snap, sc=sc).reasons[0]


def test_the_trigger_period_is_only_for_triggered_skills_and_the_default_still_refuses_them():
    sc = scorer("boom")
    assert sc.score(tcs.build(skill="boom"), tcs.bare()).status == "refused"
    assert sc.score(tcs.build(skill="boom", triggered_us=500000), tcs.bare()).rate == 2
    assert "Triggered" in " ".join(sc.score(tcs.build(triggered_us=500000), tcs.bare()).reasons)
    assert sc.score(tcs.build(), tcs.bare()) == tcs.scorer().score(tcs.build(), tcs.bare())


def test_every_rule_names_a_known_event_and_state():
    for stat, rule in trd.RULES.items():
        assert rule.event in trd.DERIVED + trd.DECLARED, stat
        assert rule.state in (None, *trd.STATES), stat


def test_the_result_is_deterministic():
    snap = snapshot(boom=effect({"cast_when_hit_%": 100}))
    assert one(snap).as_dict() == one(copy.deepcopy(snap)).as_dict()


# ---------------------------------------------------------------- what the supports and the modifiers switch on

def supported(stats, implicit=(), allowed=("Attack",), **kw):
    """A snapshot with one support that grants `boom`."""
    return snapshot({"Sup": {**part(stats, implicit), "allowed": list(allowed), "excluded": []}},
                    boom=effect(grants=[{"kind": "support", "id": "Sup", "stats": {}}], **kw))


def test_a_switch_and_a_linked_modifier_have_to_be_on_the_build():
    snap = snapshot(ElementalStormPlayer=effect(implicit=["is_triggered_elemental_storm"]))
    assert trd.plan(snap, "ElementalStormPlayer", 1, stats=[("node", "trigger_elemental_storm_on_crit", 1)]).rule.event == "crit"
    land = "unique_trigger_thunderous_impact_on_landing"
    snap = snapshot(TriggeredThunderousImpactPlayer=effect(grants=[{"kind": "mod", "id": "M", "stats": {"dummy": [1, 1]}}]))
    assert trd.plan(snap, "TriggeredThunderousImpactPlayer", 1, stats=[("item", land, 1)]).rule.event == "leap"
    with pytest.raises(ValueError, match="no trigger"):
        trd.plan(snap, "TriggeredThunderousImpactPlayer", 1)


def test_stages_hold_the_rate_to_what_is_gained():
    own = "dangerous_resolve_explosion_cooldown_ms"
    gain, most = trd.STAGES[own]
    snap = supported({own: 300, gain: 1000, most: 3})
    p = trd.plan(snap, "boom", 1, support="Sup")
    assert (p.cooldown_us, p.uses, p.stage) == (300000, 1, (1000, 3))
    fast, slow = trd.Stream(F(50), ""), trd.Stream(F(1, 100), "")
    assert abs(float(trd.triggers(fast, p)) - 1) < 1e-3  # one stage a second, not one trigger per 0.3 s
    assert abs(float(trd.triggers(slow, p)) - 0.01) < 1e-3


def test_later_uses_trigger_once_each_and_not_more_often_than_the_source_is_used():
    stat = "support_on_frenzy_charge_gain_next_X_attacks_trigger_empowered_moonbeam_on_use"

    def rate(n, gains):
        sc = ts.TriggeredScenario("rare", 50, events=up.Scenario(events={"frenzy_charge_gained": gains}), assume_granted=True)
        out = one(supported({stat: n}), by=("Sup", 1), scenario=sc)
        assert out.status == "scored", out.reasons
        return out.skills[0].rate, out.community.rate
    assert rate(2, 0.25)[0] == F(1, 2)
    got, uses = rate(2, 50)
    assert got == uses


def test_a_support_of_another_skill_needs_a_declared_event_and_that_skill():
    snap = supported({}, ["trigger_doom_blast_when_curse_is_removed"], allowed=["Curse"])
    sc = ts.TriggeredScenario("rare", 50, events=up.Scenario(events={"curse_removed": 0.5}), assume_granted=True)
    assert "cannot support" in one(snap, by=("Sup", 1), scenario=sc).reasons[0]
    engine = scorer("boom", "hex", types=("Curse",))
    out = one(snap, by=("Sup", 1), on="hex", scenario=sc, sc=engine)
    assert out.status == "scored" and out.skills[0].declared and out.skills[0].rate == F(1, 2), out.reasons
    assert "event of the source" in one(snapshot(boom=effect({"cast_when_hit_%": 100})), on="hex", sc=engine).reasons[0]


def test_a_declared_target_state_replaces_the_derived_one():
    snap = supported({"support_volcanic_eruption_%_chance_to_trigger_vs_ignited_enemies": 100})

    def rate(share):
        out = one(snap, by=("Sup", 1), scenario=ts.TriggeredScenario("rare", 50, assume_granted=True, state_uptime={"ignited": share}))
        assert out.status == "scored" and out.skills[0].declared, out.reasons
        return out.skills[0].rate
    assert rate(0.5) * 2 == rate(1) > 0
    assert "ailments snapshot" in one(snap, by=("Sup", 1)).reasons[0]


def test_a_percent_of_a_pool_is_the_base_damage():
    stat = "support_blood_nova_%_of_current_life_consumed"
    e = effect({stat: 25})
    assert trd.own_damage(e, 1, 1, {"Life": 1001, "Mana": 10}) == (("physical", 250, 250),)
    assert trd.own_damage(effect({"support_mana_flare_%_of_current_mana_consumed": 10}), 1, 1, {"Life": 1, "Mana": 100}) == (("fire", 10, 10),)


def test_the_highest_element_and_the_attributes_pick_the_stat_set():
    class Events:
        probe = {"totals": {"Str": 30, "Dex": 10, "Int": 0},
                 "breakdown": type("B", (), {"ranges": (("fire", 1, 3), ("lightning", 1, 9), ("physical", 90, 90))})}
    spec = ts.TriggeredSkill("ElementalStormPlayer", 1)
    e = effect(parts=[part(), part(), part()])
    assert ts._parts(e, spec, Events, 1)[0] == ((3, 1),)
    assert ts._parts(e, ts.TriggeredSkill("ElementalExpressionTriggeredPlayer", 1), Events, 1)[0] == ((2, F(3, 4)), (4, F(1, 4)))
    with pytest.raises(ValueError, match="no stat set 9"):
        ts._parts(e, ts.TriggeredSkill("x", 1, part=9), Events, 1)


def test_a_skill_shorter_than_its_first_hit_deals_nothing():
    out = one(snapshot(boom=effect({"cast_when_hit_%": 100, "tornado_base_damage_interval_ms": 500, trd.DURATION: 100})))
    assert out.status == "scored" and out.triggered_dps == 0


# ---------------------------------------------------------------- coverage claims

def test_claims_follow_what_the_rate_rests_on():
    assert claims.verdict(trd.Rule("crit"))[0] == "modeled"
    assert claims.verdict(trd.Rule("life_flask"))[0] == claims.verdict(trd.Rule("hit", other=True))[0] == "modeled_declared"
    assert claims.verdict(trd.Rule("hit", state="frozen"))[0] == "modeled"  # the shared Freeze bar (#344)


def test_only_a_verified_skill_is_claimed_and_only_the_stats_read(monkeypatch):
    stat = "tornado_base_damage_interval_ms"
    snap = snapshot(boom=effect({CRIT: 100, stat: 250, trd.DURATION: 5000, "number_of_tornados_allowed": 50}, ["display_flag"], cooldown=[3000, 1]))
    assert claims.modeled(snap)["skills"] == {}
    monkeypatch.setattr(claims, "VERIFIED", frozenset({"boom"}))
    got = claims.modeled(snap)["skills"]["boom"]
    # the limit is out of reach of the cooldown (50 x 3 s against 5 s), so it is not claimed
    assert got["status"] == "modeled" and got["stats"] == sorted([CRIT, stat, trd.DURATION])
    hit = {"is_area_damage": "area", "active_skill_base_area_of_effect_radius": "radius", "skill_no_cost_or_reservation": "spirit"}
    assert claims.skill_stat(got, CRIT, hit, {})[0] == claims.skill_stat(got, "is_area_damage", hit, {})[0] == "modeled"
    assert claims.skill_stat(got, "display_flag", hit, {})[0] == "missing"
    assert claims.skill_stat(got, "skill_no_cost_or_reservation", hit, {})[0] == "missing"  # another model's stat
    radius = "active_skill_base_area_of_effect_radius"
    assert claims.skill_stat(got, radius, hit, {})[0] == "modeled"
    assert claims.skill_stat({**got, "geometry": False}, radius, hit, {})[0] == "missing"


def test_a_declared_support_trigger_is_claimed_as_declared(monkeypatch):
    monkeypatch.setattr(claims, "VERIFIED", frozenset({"boom"}))
    dismember = "support_%_chance_trigger_flesh_chunks_on_slice"
    got = claims.modeled(supported({dismember: 50}))
    assert got["supports"]["Sup"][dismember][0] == "modeled_declared" == got["skills"]["boom"]["status"]


def test_a_stat_that_only_names_the_event_or_switches_the_trigger_is_a_flag(monkeypatch):
    monkeypatch.setattr(claims, "VERIFIED", frozenset({"boom", "AnchorDropPlayer"}))
    got = claims.modeled(supported({}, ["support_armour_explosion"]))
    assert got["supports"]["Sup"]["support_armour_explosion"] == ["missing", claims.FLAG_WHY]
    own = claims.modeled(snapshot(boom=effect(implicit=["triggered_on_pin"])))["skills"]["boom"]
    assert own["stats"] == [] and claims.skill_stat(own, "triggered_on_pin", {}, {}) == ("missing", "", claims.FLAG_WHY)
    mods = claims.modeled(snapshot(AnchorDropPlayer=effect({"trigger_anchor_drop_%": 50})))["mods"]
    assert mods == {trd.SWITCHES["AnchorDropPlayer"]: ["missing", claims.FLAG_WHY]}
    assert len(claims.FLAGS) == len(trd.ON_OFF) + len(trd.SWITCHES)  # the linked modifier is a trigger stat too
    assert not trd.ON_OFF & {s for s, r in trd.RULES.items() if r.percent}


@pytest.mark.parametrize("refused,why", [("TriggeredFanTheFlamesSpellPlayer", trd.SPELL_MULTIPLIER), ("TriggeredDeadlyCurrentAttackPlayer", trd.NO_BASE),
                                         ("TriggeredExplosiveGrowthAttackPlayer", trd.NO_BASE), ("TriggeredCatalysingDischargeAttackPlayer", trd.SURFACE)])
def test_a_support_stat_whose_sibling_skill_is_refused_is_partial(monkeypatch, refused, why):
    monkeypatch.setattr(claims, "VERIFIED", frozenset({"boom"}))
    stat = "support_volcanic_eruption_%_chance_to_trigger_vs_ignited_enemies"
    snap = supported({stat: 50})
    assert claims.modeled(snap)["supports"]["Sup"][stat][0] == "modeled"
    snap["effects"][refused] = effect(grants=[{"kind": "support", "id": "Sup", "stats": {}}])
    got = claims.modeled(snap)
    assert got["supports"]["Sup"][stat][0] == "partial" and refused in got["supports"]["Sup"][stat][1] and why in got["supports"]["Sup"][stat][1]
    snap["effects"]["TriggeredTitanicArrowsPlayer"] = snap["effects"].pop(refused)  # the client never uses this one
    assert claims.modeled(snap)["supports"]["Sup"][stat][0] == "modeled"


def test_a_modifier_stat_takes_the_worst_of_the_skills_it_triggers(monkeypatch):
    monkeypatch.setattr(claims, "VERIFIED", frozenset({"boom", "bang"}))
    shower = "local_%_chance_to_trigger_molten_shower_on_hit_with_this_weapon_per_25_strength"
    grant = {"grants": [{"kind": "mod", "id": "M", "stats": {shower: [5, 5]}}]}
    mana = effect({"support_mana_flare_%_of_current_mana_consumed": 10}, **grant)
    for names in (("boom", "bang"), ("bang", "boom")):
        got = claims.modeled(snapshot(**dict(zip(names, (effect(**grant), mana)))))
        assert got["mods"][shower] == ["partial", claims.MANA_WHY]


# ---------------------------------------------------------------- what counts once

def test_a_skill_listed_twice_is_refused():
    snap = snapshot(boom=effect({"triggered_on_spell_cast_%": 50}))
    twice = ts.score_triggered(scorer("boom"), snap, tcs.build(), (ts.TriggeredSkill("boom", 1), ts.TriggeredSkill("boom", 2)), tcs.bare(), SCENARIO)
    assert twice.status == "refused" and "boom" in twice.reasons[0] and "more than once" in twice.reasons[0]


def test_of_an_ailment_only_the_strongest_counts():
    rows = (("ignite", F(5), 1), ("ignite", F(9), 1), ("poison", F(2), None), ("poison", F(3), None), ("bleed", F(4), 2))
    assert ts.strongest(rows) == (("bleed", F(4), 2), ("ignite", F(9), 1), ("poison", F(5), None))


def test_the_ailments_of_two_triggered_skills_do_not_add_up():
    from types import SimpleNamespace as NS
    snap = snapshot(boom=effect({"cast_when_hit_%": 100}), bang=effect({"cast_when_hit_%": 50}))
    s, sc = scorer("boom", "bang"), ts.TriggeredScenario("rare", 50, assume_granted=True, with_ailments=True)
    per = {"boom": {"ignite": {"dps": F(7), "max_stacks": 1}, "bleed": {"dps": F(1), "max_stacks": 1}}, "bang": {"ignite": {"dps": F(4), "max_stacks": 1}}}
    s.score_ailments = lambda build, enemy, scenario: NS(status="scored", ailments=per[build.skill])
    out = ts.score_triggered(s, snap, tcs.build(), (ts.TriggeredSkill("boom", 1), ts.TriggeredSkill("bang", 1)), tcs.bare(), sc)
    assert out.status == "scored", out.reasons
    assert [x.ailment_dps for x in out.skills] == [8, 4] and out.triggered_dps == sum(x.dps for x in out.skills) + 8


def test_no_skill_is_both_verified_and_refused():
    assert not claims.VERIFIED & set(trd.REFUSED) and claims.NO_GEOMETRY <= claims.VERIFIED
