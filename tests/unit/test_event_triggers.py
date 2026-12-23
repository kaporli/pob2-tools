"""Heralds, Surges, a companion's storms and explosions fed by an amount (#329): the rules, the projection and the scored build.
Synthetic snapshots only; the client run and the oracle rows are in docs/evidence/TRIGGERED/README.md."""
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_ailments  # noqa: E402
import test_client_score as tcs  # noqa: E402
from test_triggered_skills import effect, one, part, scorer, snapshot, tables  # noqa: E402

from pob2opt.catalog import event_effects as ee, triggered_effects as te  # noqa: E402
from pob2opt.combat import event_rules as ev, triggered as trd, triggered_claims as claims, uptime as up  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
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
    assert "'overkilled' is not known: declare it" in ash({"overkill": 20}, states={}).reasons[0]
    assert "not possible in the game" in ash({"overkill": 19, "monster_life": 100}).reasons[0]
    assert ash({"overkill": 20, "monster_life": 100}).triggered_dps == ash({"overkill": 20}).triggered_dps > 0
    assert ash({"overkill": 20}, states={"overkilled": 0.5}).skills[0].rate == F(1, 2)


KNOWN = (("Sup", 1),)


def with_ailments(sc):
    sc.ailments = test_ailments.snap()
    return sc


def ash(amounts, states=(("overkilled", 1),), percent=50, stats=(), delivery=None, kills=1, **spec):
    e = effect({ev.ASH: 20, ev.IGNITES: percent}, [ev.ALWAYS_IGNITE], types=HERALD, quality={ev.IGNITES: 250})
    sce = replace(scenario(kills, amounts, states, stats=stats), delivery=delivery)
    sc = with_ailments(scorer("boom", types=("Herald",)))
    if spec.get("supports") == KNOWN:  # the synthetic catalog holds no support
        sc.replay.check_supports, sc.replay.support_stats = lambda *a: None, lambda sid, level: ("more_damage",)
    return one(snapshot(boom=e), scenario=sce, sc=sc, **spec)


def test_the_ignite_of_ash_is_its_percent_of_the_overkill_whatever_the_builds_damage_and_ignite_chance():
    base = ash({"overkill": 1000}).triggered_dps
    assert ash({"overkill": 1000}, percent=100).triggered_dps == 2 * base == ash({"overkill": 2000}).triggered_dps
    assert ash({"overkill": 1000}, quality=20).triggered_dps == base * F(55, 50)  # 250 permille a percent
    for stat, value in (("damage_+%", 100), ("fire_damage_+%", 100), ("ignite_chance_+%", -90)):
        assert ash({"overkill": 1000}, stats=((stat, value, "item"),)).triggered_dps == base, stat
    assert ash({"overkill": 1000}, kills=0.01, hits=5).triggered_dps == ash({"overkill": 1000}, kills=0.01).triggered_dps < base
    out = ash({"overkill": 1000}, delivery="two targets", hits=5).skills[0]
    assert out.notes[0].startswith("Ignites as 500 fire damage")
    assert out.all_targets_dps == out.ailment_dps == base and out.declared
    assert any("other targets" in n for n in out.notes) and any("add nothing" in n for n in out.notes)


def test_supports_are_refused_or_named_where_the_damage_does_not_pass_the_hit_model():
    assert "unresolved support" in ash({"overkill": 1000}, supports=(("NoSuchSupport", 1),)).reasons[0]
    assert "unresolved support" in ash({"overkill": 1000}, states={"overkilled": 0}, supports=(("NoSuchSupport", 1),)).reasons[0]
    assert "not covered yet: Sup on this skill (more_damage)" in ash({"overkill": 1000}, supports=KNOWN).skills[0].notes


def test_thunder_counts_landed_hits_and_its_quality():
    def got(quality=0, evasion=0):
        e = effect({ev.THUNDER: 3}, types=HERALD, quality={ev.THUNDER: 100})
        return ts.score_triggered(scorer("boom", types=("Herald",)), snapshot(boom=e), tcs.build(), (ts.TriggeredSkill("boom", 1, quality=quality, part=1),),
                                  replace(tcs.bare(), enemy=Enemy(evasion=evasion)), scenario(5, states={"shocked": 1})).skills[0].rate
    uses = scorer().score(tcs.build(), tcs.bare()).rate
    assert got() == ev.next_hits(F(5), 3, uses) and got(quality=20) == ev.next_hits(F(5), 5, uses)
    pct = scorer()._score(tcs.build(), replace(tcs.bare(), enemy=Enemy(evasion=500))).hit_pct
    assert pct < 100 and got(evasion=500) == ev.next_hits(F(5), 3, uses * F(pct) / 100)


def test_unscalable_damage_takes_quality_and_the_targets_armour_and_reaches_the_layout():
    haemo, moon, blood = ev.UNSCALED
    entry = effect({haemo: 10, moon: 10}, quality={haemo: 500})
    sc, spec, sce = scorer("boom"), ts.TriggeredSkill("boom", 1), scenario(amounts={"bleed_left": 10000})
    raw, notes = event_score.unscaled(sc, entry, spec, 1, sce, tcs.bare())
    assert raw == 1000 + 100 and len(notes) == 2  # percent, and permille for the Blood Moon crystals
    assert event_score.unscaled(sc, entry, replace(spec, quality=20), 1, sce, tcs.bare())[0] == 2000 + 100
    assert event_score.unscaled(sc, entry, spec, 1, sce, replace(tcs.bare(), enemy=Enemy(armour=1000)))[0] < raw
    sc = scorer("boom", types=("Herald",))
    sc.score_delivery = lambda *a: SimpleNamespace(status="scored", hits={"total": 3, "primary": 1})
    sce = replace(scenario(amounts={"blood_loss": 1000}), delivery="three targets")
    got = one(snapshot(boom=effect({ev.BLOOD: 1, blood: 20, "additional_base_critical_strike_chance": 5}, types=HERALD)), scenario=sce, sc=sc, part=1).skills[0]
    assert got.all_targets_dps == 3 * got.dps > 3 * 200 and got.declared and any("base chance of a Critical Hit" in n for n in got.notes)


def test_the_royal_queen_deals_only_the_unscalable_part_of_its_second_stat_set():
    name, blood = "UniqueAtziriHeraldPlayer", list(ev.UNSCALED)[2]
    e = effect({ev.BLOOD: 1}, types=HERALD, parts=[part({blood: 25})])
    got = one(snapshot(**{name: e}), name, scenario=replace(scenario(amounts={"blood_loss": 1000}), delivery="two targets"), sc=scorer(name, types=("Herald",))).skills[0]
    assert got.dps == got.all_targets_dps == 250 and got.parts == ((2, 1),) and any("other targets" in n for n in got.notes)
    assert {ev.PARTS[n] for n in ev.PARTS} == {("part", 2)}


def test_a_herald_is_no_triggered_skill_for_recently():
    crit = effect({"triggered_on_critical_strike_%": 100})
    assert herald(ev.ICE, part=1, sc=scenario(states={"frozen": 1})).recent_uptime == 0 < one(snapshot(boom=crit), scenario=scenario()).recent_uptime


# ---------------------------------------------------------------- Surges

def test_surges_are_held_to_what_fills_them_and_to_the_uses():
    assert ev.surge_rate(F(1), 0, F(2), 1) == 1 and ev.surge_rate(F(9), 0, F(2), 1) == 2
    assert ev.surge_rate(F(1), 50, F(9), 1) == 2 and ev.surge_rate(F(1), 100, F(9), 1) == 9 and ev.surge_rate(F(0), 100, F(9), 1) == 0
    assert ev.surge_rate(F(1), 0, F(2), 2) == F(1, 2)  # one of the two lands, and carries the Surge half of the time
    assert ev.surge_rate(F(99), 0, F(2), 5) == 2 and ev.surge_rate(F(99), 0, F(2), 5, 1) == ev.surge_rate(F(1), 100, F(2), 5, 1) == F(2, 5)
    assert ev.surge_rate(F(1), 100, F(2), 5) == 2


def test_the_supply_of_a_surge_counts_the_builds_stats_and_a_reload_alternates():
    cold, fire = ev.SURGE_SETS["GeminiSurgePlayer"]
    assert ev.surge_supply("GeminiSurgePlayer", [("i", cold, 4), ("i", fire, 2)], F(1)) == {1: 2, 2: 1}
    first, *_ = ev.SURGE_SETS["AmazonTriggerElementalSurgePlayer"]
    assert ev.surge_supply("AmazonTriggerElementalSurgePlayer", [("n", first, 1), ("i", first, -1)], F(1)) == {}
    assert ev.surge_supply("AmazonTriggerElementalSurgePlayer", [("n", first, 2)], F(3)) == {1: 6}


def surge(events, amounts=(("projectiles", 1),), stats=None, name="ChaosSpearTriggerChaosSurgePlayer", trigger="chance_to_be_triggered_by_chaos_spear_%", **own):
    snap = snapshot(**{name: effect({trigger: 100, **own}, parts=[part(), part()])})
    fill, sc = next(iter(ev.SURGE_SETS[name])), with_types(scorer(name), "Projectile")
    score = sc._score
    sc._score = lambda build, enemy, probe=None: score(replace(build, part=1), enemy, probe)  # the synthetic skill has one stat set
    return one(snap, name, sc=sc, scenario=scenario(amounts=amounts, events=events, stats=((fill, 2, "item"),) if stats is None else stats))


def test_a_surge_takes_the_declared_charges_and_names_what_is_missing():
    few, both = surge({"charge_spent": 0.1}), surge({"power_charge_spent": 0.05, "frenzy_charge_spent": 0.05})
    assert few.status == "scored" and few.skills[0].rate == F(1, 5) == both.skills[0].rate, few.reasons
    assert surge({"charge_spent": 50}).skills[0].rate == few.community.rate
    assert "declare it" in surge({}).reasons[0]
    assert surge({"charge_spent": 1}, stats=()).triggered_dps == 0


def test_a_surge_reads_the_chance_to_keep_it_the_limit_and_the_share_of_each_type():
    fill = next(iter(ev.SURGE_SETS["ChaosSpearTriggerChaosSurgePlayer"]))
    few = surge({"charge_spent": 0.1}).skills[0].rate
    assert surge({"charge_spent": 0.1}, stats=((fill, 2, "item"), (ev.KEEP_SURGE, 50, "item"))).skills[0].rate == 2 * few
    five = {"events": {"charge_spent": 500}, "amounts": {"projectiles": 5}}
    assert surge(**five).skills[0].rate == 5 * surge(**five, **{ev.ONE_PROJECTILE: 1}).skills[0].rate
    name = "AmazonTriggerElementalSurgePlayer"
    cold, fire, _ = ev.SURGE_SETS[name]
    out = surge({"charge_spent": 0.1}, stats=((cold, 3, "a"), (fire, 1, "b")), name=name, trigger="chance_to_be_triggered_by_amazon_infusion_%")
    assert out.skills[0].parts == ((1, F(3, 4)), (2, F(1, 4)))


# ---------------------------------------------------------------- storms and amounts

def test_a_companion_releases_its_storm_at_an_interval_recovery_shortens():
    snap = snapshot(storm=effect({ev.STORM_TICK: 200, trd.DURATION: 6000}, cooldown=None),
                    caster=effect({ev.PRIMARY_INTERVAL: 6000}, [ev.PRIMARY_RECOVERY], types=("Buff",)))
    with pytest.raises(ValueError, match="no trigger"):
        trd.plan(snap, "storm", 1)
    snap["effects"]["storm"]["primary"] = ["caster"]
    assert trd.plan(snap, "storm", 1).interval_us == 6000000 and trd.plan(snap, "storm", 1, recovery_increase=50).interval_us == 4000000
    assert trd.hits_per_trigger(snap["effects"]["storm"], 1)[0] == 29  # it ends before the thirtieth
    assert trd.hits_per_trigger(effect({ev.STORM_TICK: 200, trd.DURATION: 6100}), 1)[0] == 30 and trd.hits_per_trigger(effect({ev.STORM_TICK: 200, trd.DURATION: 100}), 1)[0] == 0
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


def test_a_result_that_rests_on_a_declared_amount_says_so_and_a_chase_is_named():
    moon = list(ev.UNSCALED)[1]
    crit = {"triggered_on_critical_strike_%": 100}
    plain, fed = (one(snapshot(boom=effect({**crit, **own})), scenario=scenario(amounts={"bleed_left": 9})).skills[0] for own in ({}, {moon: 80, ev.CHASE: 1000}))
    assert fed.declared and not plain.declared and any("first 1 s only" in n for n in fed.notes)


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


def test_two_weapons_or_a_charge_method_leave_the_sources_own_score():
    sc, plain = scorer("boom"), scorer("boom").score(tcs.build(), tcs.bare())
    sc.score = sc._score = lambda build, enemy, probe=None: plain
    for kw in ({"hands": ("Weapon 1", "Weapon 2")}, {"charges": "declared"}):
        out = one(snapshot(boom=effect({"triggered_on_critical_strike_%": 100})), source=tcs.build(**kw), sc=sc)
        assert out.status == "refused" and out.reasons[0].startswith("not covered yet: a source with") and out.community is plain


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
    assert got["stats"] == sorted([ev.IGNITES, ev.ALWAYS_IGNITE]) and claims.skill_stat(got, ev.ASH, {}, {})[0] == "partial"  # it only checks the mean
    assert claims.skill_stat(got, "is_area_damage", {"is_area_damage": "area"}, {})[0] == "missing"  # it does not pass the hit model


def test_a_radius_no_hit_depends_on_is_not_claimed(monkeypatch):
    monkeypatch.setattr(claims, "VERIFIED", frozenset({"ByrnabasTornadoColdPlayer"}))
    first, second = ("active_skill_base_area_of_effect_radius", "active_skill_base_secondary_area_of_effect_radius")
    snap = snapshot(ByrnabasTornadoColdPlayer=effect({ev.PRIMARY_INTERVAL: 6000, first: 25, second: 80, ev.CHASE: 1000}))
    got = claims.modeled(snap)["skills"]["ByrnabasTornadoColdPlayer"]
    read = {first: "geometry", second: "geometry"}
    assert claims.skill_stat(got, first, read, {})[0] == "modeled" and claims.skill_stat(got, second, read, {})[::2] == ("missing", claims.CHASE_WHY)


def test_every_new_rule_names_a_known_event_and_state():
    for rule in ev.RULES.values():
        assert rule.event in (*trd.DERIVED, *trd.DECLARED) and set(rule.also) <= set(trd.STATES)
        assert rule.state is None or rule.state in trd.STATES
    assert set(ev.PARTS) <= set(trd.PARTS) and not set(ev.PARTS) & set(trd.REFUSED)
