"""Heralds, Surges, a companion's storms and explosions fed by an amount (#329): the rules, the projection and the scored build.
Synthetic snapshots only; the client run and the oracle rows are in docs/evidence/TRIGGERED/README.md."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as tcs  # noqa: E402
from test_triggered_skills import effect, one, part, scorer, snapshot, tables  # noqa: E402

from pob2opt.catalog import event_effects as ee, triggered_effects as te  # noqa: E402
from pob2opt.combat import event_rules as ev, triggered as trd, triggered_claims as claims, uptime as up  # noqa: E402
from pob2opt.evaluation import event_score, triggered_score as ts  # noqa: E402

HERALD = ("Attack", "Hit", "Herald")


def scenario(kills=1, amounts=(), states=(), events=(), **kw):
    return ts.TriggeredScenario("rare", 50, assume_granted=True, amounts=dict(amounts), state_uptime=dict(states),
                                events=up.Scenario(kill_rate=kills, events=dict(events), **kw))


def with_types(sc, *types):
    """The scorer with more client types on the source skill."""
    for obj in (sc.replay, sc.replay._timed):
        for key, value in list(vars(obj).items()):
            if hasattr(value, "keys") and "fire" in value:
                v = value["fire"]
                new = dict(value)
                new["fire"] = v | set(types) if isinstance(v, frozenset) else (v[0], v[1] | set(types)) if isinstance(v, tuple) else v
                setattr(obj, key, new)
    return sc


def herald(stat, name="boom", value=1, sc=None, extra=None, **spec):
    snap = snapshot(**{name: effect({stat: value, **(extra or {})}, types=HERALD)})
    return one(snap, name, scenario=sc, sc=scorer(name, types=("Herald",)), **spec)


# ---------------------------------------------------------------- the client projection

def test_the_projection_takes_heralds_and_the_companions_of_a_released_skill():
    t = tables()
    t["ActiveSkillType"].append({"Id": "Herald"})
    t["ActiveSkills"].append({"Id": "h", "ActiveSkillTypes": [1, 2]})
    t["Stats"] += [{"Id": ee.BY_PRIMARY}, {"Id": "secondary_minimum_base_physical_damage"}]
    released = len(t["Stats"]) - 2
    ge = {**t["GrantedEffects"][3], "StatSet": 3}
    t["GrantedEffects"] += [{**ge, "Id": "Bright", "ActiveSkill": 2}, {**ge, "Id": "Storm", "StatSet": 4, "ActiveSkill": 0}, {**ge, "Id": "Caster"}]
    t["GrantedEffectStatSets"].append({"Id": "s4", "ImplicitStats": [released], "ConstantStats": [], "ConstantStatsValues": []})
    t["GrantedEffectStatSetsPerLevel"].append({"StatSet": 4, "GemLevel": 1, "FloatStats": [released + 1], "BaseResolvedValues": [7],
                                               "AdditionalStats": [], "AdditionalStatsValues": []})
    t["GemEffects"] += [{"Id": "g3", "GrantedEffect": 5, "AdditionalGrantedEffects": []},
                        {"Id": "g4", "GrantedEffect": 6, "AdditionalGrantedEffects": [7]}]
    effects, primary, secondary = ee.project(t)
    assert set(effects) == {"Bright", "Caster"} and primary == {"Storm": ["Caster"]}
    assert effects["Bright"]["grants"] == [{"kind": "gem", "id": "", "stats": {}}]
    assert secondary == {"Storm": {"secondary_minimum_base_physical_damage": {"1": 7}}}
    base = {"schema": te.SCHEMA, "effects": te.project(t)[0], "supports": {}}
    both = ee.joined(base, {"schema": ee.SCHEMA, "effects": effects, "primary": primary, "secondary": secondary})
    assert both["effects"]["Storm"]["primary"] == ["Caster"] and "primary" not in base["effects"]["Storm"]
    assert both["effects"]["Storm"]["parts"][0]["levels"] == {"secondary_minimum_base_physical_damage": {"1": 7}}
    with pytest.raises(ValueError, match="in both"):
        ee.joined(base, {"effects": base["effects"], "primary": {}, "secondary": {}})


# ---------------------------------------------------------------- heralds

def test_a_herald_explodes_once_per_kill_of_an_enemy_in_its_state():
    half, whole = (herald(ev.ICE, part=1, sc=scenario(2, states={"frozen": s})) for s in (0.5, 1))
    assert half.status == "scored" and half.skills[0].rate == 1 and whole.skills[0].rate == 2, half.reasons
    assert whole.triggered_dps == 2 * half.triggered_dps > 0 and whole.skills[0].declared


def test_a_herald_needs_an_attack_that_is_no_herald():
    snap = snapshot(boom=effect({ev.ICE: 1}, types=HERALD))
    out = one(snap, scenario=scenario(states={"frozen": 1}), sc=with_types(scorer("boom", types=("Herald",)), "Herald"), part=1)
    assert out.status == "refused" and "not triggered by Herald skills" in out.reasons[0]
    assert trd.RULES[ev.ICE].bars == trd.RULES[ev.THUNDER].bars == trd.RULES[ev.ASH].bars == ("Herald",) and not trd.RULES[ev.BLOOD].bars


def test_the_hits_after_a_kill_strike_once_each_and_never_more_often_than_the_source_hits():
    assert ev.next_hits(F(0), 3, F(2)) == ev.next_hits(F(1), 0, F(2)) == ev.next_hits(F(1), 3, F(0)) == 0
    rates = [ev.next_hits(F(k), 3, F(2)) for k in (F(1, 100), 1, 5, 1000)]
    assert rates == sorted(rates) and rates[-1] <= 2 and abs(float(rates[0]) - 0.03) < 5e-4  # few kills: three strikes each
    assert ev.next_hits(F(1), 4, F(2)) > ev.next_hits(F(1), 3, F(2)) and ev.next_hits(F(1), 3, F(3)) > ev.next_hits(F(1), 3, F(2))
    out = herald(ev.THUNDER, value=3, part=1, sc=scenario(5, states={"shocked": 1}))
    assert 0 < out.skills[0].rate <= out.community.rate


def test_blood_loss_adds_unscalable_damage_and_none_means_no_explosion():
    stat = "skill_herald_bleeding_enemies_explode_for_%_blood_loss_as_unscalable_physical_damage"

    def dps(amount, percent=20, **kw):
        return herald(ev.BLOOD, part=1, extra={stat: percent}, sc=scenario(amounts={"blood_loss": amount}, **kw))
    assert dps(2000).triggered_dps - dps(1000).triggered_dps == 200  # 20% of it, no crit and no modifier
    assert dps(1000, 40).triggered_dps - dps(1000).triggered_dps == 200
    assert dps(0).triggered_dps == 0 and "no Blood Loss" in dps(0).skills[0].basis
    assert dps(1000, states={"blood_loss": 0.5}).triggered_dps * 2 == dps(1000).triggered_dps


def test_ash_asks_for_enough_overkill():
    assert ev.ash_ready(F(20), F(100), 20) and not ev.ash_ready(F(19), F(100), 20) and not ev.ash_ready(F(5), F(0), 20)
    out = herald(ev.ASH, value=20, sc=scenario(amounts={"overkill": 10, "monster_life": 100}), part=1)
    assert out.status == "scored" and out.triggered_dps == 0 and "under 20%" in out.skills[0].basis
    assert "declare it" in herald(ev.ASH, value=20, sc=scenario(), part=1).reasons[0]


# ---------------------------------------------------------------- Surges

def test_surges_are_held_to_what_fills_them_and_to_the_uses():
    assert ev.surge_rate(F(1), 0, F(2), 1) == 1 and ev.surge_rate(F(9), 0, F(2), 1) == 2
    assert ev.surge_rate(F(1), 50, F(9), 1) == 2 and ev.surge_rate(F(1), 100, F(9), 1) == 9 and ev.surge_rate(F(0), 100, F(9), 1) == 0
    assert ev.surge_rate(F(1), 0, F(2), 2) == F(1, 2)  # each projectile takes one, one of them lands on the target


def test_the_supply_of_a_surge_counts_the_builds_stats_and_a_reload_alternates():
    cold, fire = ev.SURGE_SETS["GeminiSurgePlayer"]
    assert ev.surge_supply("GeminiSurgePlayer", [("i", cold, 4), ("i", fire, 2)], F(1)) == {1: 2, 2: 1}
    first, *_ = ev.SURGE_SETS["AmazonTriggerElementalSurgePlayer"]
    assert ev.surge_supply("AmazonTriggerElementalSurgePlayer", [("n", first, 1), ("i", first, -1)], F(1)) == {}
    assert ev.surge_supply("AmazonTriggerElementalSurgePlayer", [("n", first, 2)], F(3)) == {1: 6}


def surge(events, amounts=(("projectiles", 1),), stats=None):
    name = "ChaosSpearTriggerChaosSurgePlayer"
    snap = snapshot(**{name: effect({"chance_to_be_triggered_by_chaos_spear_%": 100})})
    fill = next(iter(ev.SURGE_SETS[name]))
    return one(snap, name, sc=with_types(scorer(name), "Projectile"), scenario=scenario(amounts=amounts, events=events, stats=((fill, 2, "item"),) if stats is None else stats))


def test_a_surge_takes_the_declared_charges_and_names_what_is_missing():
    few, both = surge({"charge_spent": 0.1}), surge({"power_charge_spent": 0.05, "frenzy_charge_spent": 0.05})
    assert few.status == "scored" and few.skills[0].rate == F(1, 5) == both.skills[0].rate, few.reasons
    assert surge({"charge_spent": 50}).skills[0].rate == few.community.rate
    assert "declare it" in surge({}).reasons[0]
    assert surge({"charge_spent": 1}, stats=()).triggered_dps == 0


# ---------------------------------------------------------------- storms and amounts

def test_a_companion_releases_its_storm_at_an_interval_recovery_shortens():
    snap = snapshot(storm=effect({ev.STORM_TICK: 200, trd.DURATION: 6000}, cooldown=None),
                    caster=effect({ev.PRIMARY_INTERVAL: 6000}, [ev.PRIMARY_RECOVERY], types=("Buff",)))
    with pytest.raises(ValueError, match="no trigger"):
        trd.plan(snap, "storm", 1)
    snap["effects"]["storm"]["primary"] = ["caster"]
    assert trd.plan(snap, "storm", 1).interval_us == 6000000 and trd.plan(snap, "storm", 1, recovery_increase=50).interval_us == 4000000
    assert trd.hits_per_trigger(snap["effects"]["storm"], 1)[0] == 30
    snap["effects"]["caster"]["parts"][0]["implicit"] = []
    assert trd.plan(snap, "storm", 1, recovery_increase=50).interval_us == 6000000


def test_a_share_of_a_declared_amount_is_the_base_damage():
    stat = "support_battershout_physical_damage_equal_to_%_of_broken_armour"
    levels = {"secondary_minimum_base_physical_damage": {"1": 10}, "secondary_maximum_base_physical_damage": {"1": 20}}
    e = effect({stat: 40}, levels=levels)
    assert trd.own_damage(e, 1, 1, {"armour_broken": F(100)}) == (("physical", 50, 60),)
    assert event_score.pools(e, 1, 1, scenario(amounts={"armour_broken": 100}), "x", {"Life": 1}) == {"Life": 1, "armour_broken": 100}
    for amounts, why in (({}, "declare it"), ({"armour_broken": -1}, "negative")):
        with pytest.raises(ValueError, match=why):
            event_score.pools(e, 1, 1, scenario(amounts=amounts), "x", {})


def test_a_trigger_needs_every_state_it_names():
    stat = "trigger_blood_moon_crystals_on_hitting_bleeding_frozen_enemy"
    snap = snapshot(boom=effect({stat: 1}))

    def rate(**states):
        return one(snap, scenario=scenario(states=states)).skills[0].rate
    assert rate(bleeding=1, frozen=0.5) == rate(bleeding=0.5, frozen=1) == rate(bleeding=1, frozen=1) / 2 > 0


def test_a_cloud_explodes_only_with_a_declared_detonator():
    name = "CorpsewadeCorpseCloudPlayer"
    snap = snapshot(**{name: effect({ev.PER_UNITS: 12})})

    def got(**states):
        return one(snap, name, scenario=scenario(states=states, events={"units_travelled": 24}), part=1)
    assert "'detonated'" in got().reasons[0] and got(detonated=0.5).skills[0].rate == 1
    assert any("not covered yet" in n for n in got(detonated=1).skills[0].notes)


# ---------------------------------------------------------------- results and claims

@pytest.mark.parametrize("kind", ["SummonsTotem", "UsedByTotem"])
def test_a_totem_is_no_source_of_events_yet(kind):
    out = one(snapshot(boom=effect({"triggered_on_critical_strike_%": 100})), sc=with_types(scorer("boom"), kind))
    assert out.status == "refused" and out.reasons == ("not covered yet: the hits and kills of a totem as events",) and out.community.status == "scored"


def test_a_skill_without_a_number_leaves_the_others_and_the_source():
    snap = snapshot(boom=effect({"triggered_on_critical_strike_%": 100}), other=effect({"triggered_on_drench": 1}))
    sc = scorer("boom", "other")
    out = ts.score_triggered(sc, snap, tcs.build(), (ts.TriggeredSkill("boom", 1), ts.TriggeredSkill("other", 1)), tcs.bare(), scenario())
    assert out.status == "scored" and [r.effect for r in out.skills] == ["boom"] and "drench" in out.reasons[0]
    alone = ts.score_triggered(sc, snap, tcs.build(), (ts.TriggeredSkill("boom", 1),), tcs.bare(), scenario())
    assert out.total_dps == alone.total_dps and not alone.reasons


def test_claims_of_declared_events_and_amounts(monkeypatch):
    assert claims.verdict(trd.RULES[ev.ICE])[0] == claims.verdict(trd.Rule("surge"))[0] == "modeled_declared"
    haemo = "support_haemocrystals_physical_damage_equal_to_%_of_remaining_bleed_damage"
    assert claims.verdict(trd.Rule("hit"), {haemo})[0] == "modeled_declared" and claims.verdict(trd.Rule("interval"))[0] == "modeled"
    monkeypatch.setattr(claims, "VERIFIED", frozenset({"HeraldOfAshPlayer"}))
    snap = snapshot(HeraldOfAshPlayer=effect({ev.ASH: 20}, types=HERALD, parts=[part({ev.IGNITES: 49}, [ev.ALWAYS_IGNITE, "is_area_damage"])]))
    got = claims.modeled(snap)["skills"]["HeraldOfAshPlayer"]
    assert got["stats"] == sorted([ev.ASH, ev.IGNITES, ev.ALWAYS_IGNITE])
    assert claims.skill_stat(got, "is_area_damage", {"is_area_damage": "area"}, {})[0] == "missing"  # it does not pass the hit model


def test_every_new_rule_names_a_known_event_and_state():
    for rule in ev.RULES.values():
        assert rule.event in (*trd.DERIVED, *trd.DECLARED) and set(rule.also) <= set(trd.STATES)
        assert rule.state is None or rule.state in trd.STATES
    assert set(ev.PARTS) <= set(trd.PARTS) and not set(ev.PARTS) & set(trd.REFUSED)
