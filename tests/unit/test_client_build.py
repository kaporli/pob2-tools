"""Rules the client changed in build 27615557 (`combat.client_build`) and the coin stats it added (`combat.coins`): each on both builds. Synthetic data."""
import copy
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_charges_economy as TC  # noqa: E402
import test_client_score as TS  # noqa: E402
import test_damage_matrix as TM  # noqa: E402
import test_deployables as TD  # noqa: E402
import test_held_buffs as TH  # noqa: E402
import test_minion_score as TMI  # noqa: E402
import test_movement as TMO  # noqa: E402
import test_timed_replay as TT  # noqa: E402
import test_spirit_reservation as TSP  # noqa: E402
from test_deployables import snap  # noqa: E402, F401
from test_action_timing import client_scorer  # noqa: E402

from pob2opt.catalog import damage_conversion as dc  # noqa: E402
from pob2opt.combat import action_timing, client_build, coins, conversion_states, damage_matrix as dm, deployables as dep, minions, rage, spirit  # noqa: E402
from pob2opt.combat import skill_timing_mods as tm  # noqa: E402
from pob2opt.combat.conditions import Facts  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402
from pob2opt.evaluation import minion_score as ms  # noqa: E402

OLD, NEW = {"steam_build": "27491293"}, {"steam_build": "27615557"}
FIRE, COST = dc.FIRE_PER_MANA, coins.MANA_COST
AS_PHYSICAL = "non_skill_base_all_damage_%_to_gain_as_physical"
HULKING = (("coin", dc.HULKING_FORM, 1),)


def test_a_snapshot_without_a_build_counts_as_the_old_client():
    assert [client_build.is_new(s) for s in (None, {}, {"steam_build": None}, {"steam_build": "stale"}, {"steam_build": 1}, OLD, NEW,
                                             {"steam_build": 27615558})] == [False] * 6 + [True] * 2


# ---------------------------------------------------------------- stored uses

def test_the_stored_uses_stop_at_one_in_the_old_client_and_the_skill_is_not_usable_at_none_in_the_new():
    take = action_timing.Rules(added=-1)
    one, two = {"cooldown_us": 4_000_000, "stored_uses": 1}, {"cooldown_us": 4_000_000, "stored_uses": 2}
    assert take.row(one) == take.row(one, False) == one and take.row(two, True) == take.row(two) == one
    with pytest.raises(ValueError, match="no stored use"):
        take.row(one, True)
    free = {"cooldown_us": 0, "stored_uses": 0}  # no cooldown: nothing to store
    assert take.row(free, True) == take.row(free) == free
    assert action_timing.Rules(added=-1, add_ms=1000, multiply=3).row({"cooldown_us": 0, "stored_uses": 0}, False)["stored_uses"] == 1


def test_a_scored_skill_without_a_use_is_refused_on_the_new_build_only():
    s, b = client_scorer(), TS.build()
    lost = action_timing.Scenario(stats=(("declared", "base_added_cooldown_count", -1),))
    assert s.score_timing(b, TS.bare(), lost).status == "scored"
    s.replay._timed._new = True
    out = s.score_timing(b, TS.bare(), lost)
    assert out.status == "refused" and "no stored use" in out.reasons[0]
    assert s.score_timing(b, TS.bare(), action_timing.Scenario()).status == "scored"


def test_the_replay_takes_the_build_from_its_timing_snapshot():
    def use(build, uses):
        costs, _, timing, _, *profiles = TT.build(tamper=lambda t: t["levels"][0].update(cooldown_us=4_000_000, stored_uses=uses))
        costs["sources"] = timing["sources"] = profiles[0]["sources"] = {"steam_build": build}
        timing["cost_snapshot_sha256"] = content_hash(costs)
        request = TT.TimedRequest(TT.act(), 1, "cast", action_timing=action_timing.Rules(added=-1))
        return TT.go((costs, content_hash(costs), timing, content_hash(timing), profiles[0], content_hash(profiles[0])), [request])
    assert use("27491293", 1).status == use("27615557", 2).status == "modeled"
    out = use("27615557", 1)
    assert out.status != "modeled" and "no stored use" in out.gaps[0]


def test_a_blink_without_a_use_is_refused_on_the_new_build_only():
    lost = TMO.stats(("base_added_cooldown_count", -1))
    route = replace(TMO.ROUTE, leg_units=600, mode="blink", skill=("blink", 1), uptime=lost)
    old, new = (TMO.scorer({**TMO.SNAP, "sources": s}).score_movement(TMO.build(), TMO.profile(), route) for s in (OLD, NEW))
    assert old.status == "scored" and new.status == "refused" and "no stored use" in new.reasons[0]


# ---------------------------------------------------------------- traps

def trap(snapshot, sources, *stats, stored=4, cd=3_000_000):
    return dep.plan({**snapshot, "sources": sources}, "TrapThrowPlayer", 1, TD.timing(cd=cd, stored=stored), 556000, [("w", s, v) for s, v in stats])


def test_multi_trap_takes_a_stored_use_and_a_fifth_of_the_damage(snap):  # noqa: F811
    stats = (("base_number_of_additional_traps_to_attempt_to_throw", 2), ("base_added_cooldown_count", -1), ("support_multithrow_damage_+%_final", -20))
    for sources in (OLD, NEW):
        p = trap(snap, sources, *stats)
        assert (p.throws, p.stored_uses) == (3, 3)
        assert [(r["name"], r["kind"], r["value"]) for r in p.rows] == [("Damage", "MORE", -20)] and not p.unapplied
    assert trap(snap, OLD, *stats, stored=1).stored_uses == 1
    with pytest.raises(ValueError, match="no stored use"):
        trap(snap, NEW, *stats, stored=1)


REARM = (("trap_rearm_surpassing_%_chance", 100), ("trap_implicit_trap_rearm_time_override_ms", 1000))


def test_a_rearmed_trap_waits_for_no_other_trap_on_the_new_build(snap):  # noqa: F811
    many = (*REARM, ("number_of_additional_traps_allowed", 495))
    old, new = (dep.deployed(trap(snap, s, *many, cd=100_000)) for s in (OLD, NEW))
    # the throw takes 0.556 s: 1.8 traps per second, each going off twice
    assert old["rate"] == new["rate"] == 2 * F(10 ** 6, 556000)
    five = (*many, ("base_number_of_additional_traps_to_attempt_to_throw", 9))
    old, new = (dep.deployed(trap(snap, s, *five, cd=100_000)) for s in (OLD, NEW))
    assert old["rate"] == 5 and old["limited_by"] == "trap spacing"  # every trigger 6 ticks from the last one
    assert new["rate"] == 10 and new["thrown"] == 5 and new["limited_by"] == "trap spacing"  # the first triggers only
    # the tick before a rearmed trap goes off is gone too: 1.4 s a slot instead of 1.4333
    slots = (("trap_rearm_surpassing_%_chance", 9000), REARM[1])
    old, new = (dep.deployed(trap(snap, s, *slots)) for s in (OLD, NEW))
    used = F(1, 3) * F(2, 5)
    assert new["rate"] == F(1, 3) + (5 - used) / F(14, 10) and old["rate"] == F(1, 3) + (5 - used) / (F(14, 10) + F(1, 30))


@pytest.mark.parametrize("wait", [0, 2 * 10 ** 6, 10 ** 7])
def test_more_rearm_limit_or_recovery_never_lowers_the_rate_of_the_new_build(snap, wait):  # noqa: F811
    def rate(rearm=0, limit=0, recovery=0, extra=0):
        return dep.deployed(trap(snap, NEW, ("trap_rearm_surpassing_%_chance", rearm), REARM[1], ("number_of_additional_traps_allowed", limit),
                                 ("placing_traps_cooldown_recovery_+%", recovery), ("base_number_of_additional_traps_to_attempt_to_throw", extra)),
                            dep.Scenario(wait_us=wait))["rate"]
    for sweep in ({"rearm": range(0, 1000, 50)}, {"limit": range(0, 60, 3)}, {"recovery": range(0, 900, 50), "rearm": [150]}, {"extra": range(9), "limit": [80]}):
        (name, values), *held = sweep.items()
        rates = [rate(**{name: v}, **{k: x[0] for k, x in held}) for v in values]
        assert rates == sorted(rates), sweep


def test_a_pulse_still_spaces_the_traps_it_sets_off(snap):  # noqa: F811
    plans = [trap(snap, s, REARM[1], ("number_of_additional_traps_allowed", 95)) for s in (OLD, NEW)]
    assert [dep.pulsed(p, F(5, 2), 3) for p in plans] == [5, 5]


# ---------------------------------------------------------------- Rage

def test_the_second_rage_final_multiplies_the_whole():
    assert rage.effective(30, 50) == rage.effective(30, 50, 0, 0) == 45
    assert rage.effective(30, 50, 0, -50) == 22  # 45 x 0.5, cut
    assert rage.effective(30, 100, -50, -50) == 22  # the first final is of the increase only
    assert rage.effective(30, 0, 0, -150) == 0
    stats = [("n", dep.RAGE_EFFECT, 50), ("i", rage.EFFECT_WHOLE, -50)]
    assert dep.damage_counts(stats, {"rage": 30})["rage"] == 22 and dep.damage_counts(stats[:1], {"rage": 30})["rage"] == 45
    assert rage.EFFECT_WHOLE in rage.EXTRA and rage.EFFECT_WHOLE in rage.claims()


def test_the_rage_state_reads_the_second_final():
    rows = TC.raw(("rage_effect_+%", 50), (rage.EFFECT_WHOLE, -50))
    assert [rage.state(r, TC.snap4(), 1.0, 0.0, True, True, False).effective(30) for r in (rows[:1], rows)] == [45, 22]


# ---------------------------------------------------------------- Spirit

def stolen(sources, extra=0, freed=True):
    body = copy.deepcopy(TSP.SNAP)
    body["sources"] = sources
    body["effects"]["AscendancyLeylinesPlayer"] = {**copy.deepcopy(body["effects"]["AuraPlayer"]), "stats": (
        {"additional_base_spirit_reservation": {"constant": extra}} if extra else {})}
    raw = [("node", spirit.STOLEN_FREE, 1)] if freed else []
    return [spirit.reserve_one(body, spirit.Reserve(e, 1), raw)[1] for e in ("AscendancyLeylinesPlayer", "AuraPlayer")]


def test_the_stolen_kalguuran_skill_loses_its_base_reservation():
    assert stolen(OLD) == stolen(NEW) == [0, 30]  # any other skill pays
    assert stolen(OLD, freed=False) == stolen(NEW, freed=False) == [30, 30]
    assert stolen(OLD, 10) == [0, 30] and stolen(NEW, 10) == [10, 30]


# ---------------------------------------------------------------- companions

@pytest.mark.parametrize("stat,old,new", [(None, 1, 1), ("can_have_2_companions", 2, 2), ("keystone_2_companions", 2, 2),
                                          ("can_have_unlimited_companions", 100, 100), ("you_have_packleader_buff", 1, 100)])
def test_the_companion_limit(stat, old, new):
    rows = [("i", stat, 1)] if stat else []
    assert [minions.companion_limit(rows, n) for n in (False, True)] == [old, new]


def test_the_minion_score_takes_the_companion_limit():
    beast = dict(count=2, variety="Metadata/Monsters/Wolves/Wolf1")
    assert "limit of 1 active minions" in TMI.refused("SummonBeastPlayer", **beast)
    for stat in ("can_have_2_companions", "keystone_2_companions"):
        out = TMI.SCORER.score_minions(TMI.build(), TMI.ENEMY, ms.Scenario("SummonBeastPlayer", 10, beast["variety"], count=2, stats=(("i", stat, 1),)))
        assert out.status == "scored" or "limit of" not in out.reasons[0]
        assert "limit of 2 active minions" in TMI.refused("SummonBeastPlayer", count=3, stats=(("i", stat, 1),))


def test_the_minion_score_takes_the_build_from_its_snapshot():
    old, new = TMI.make(), TMI.make()
    old.minion_model, new.minion_model = {**TMI.MODEL, "sources": OLD}, {**TMI.MODEL, "sources": NEW}
    leader = dict(variety="Metadata/Monsters/Wolves/Wolf1", count=3, stats=(("i", "you_have_packleader_buff", 1),))
    assert "limit of 1 active minions" in TMI.refused("SummonBeastPlayer", scorer=old, **leader)
    out = new.score_minions(TMI.build(), TMI.ENEMY, ms.Scenario("SummonBeastPlayer", 10, **leader))
    assert out.status == "scored" or "limit of" not in out.reasons[0]


@pytest.mark.parametrize("pack", sorted(ms.PACKS))
def test_the_companions_of_a_pack_do_not_count_one_by_one(pack):
    out = TMI.SCORER.score_minions(TMI.build(), TMI.ENEMY, ms.Scenario(pack, 10, TMI.WOLF, count=3))
    assert out.status == "scored" or "limit of" not in out.reasons[0]
    assert "Companion" in TMI.DATA.skill(pack).types


def test_a_minion_that_scales_with_the_players_life_counts_hulking_form():
    plain, coin = (ms._facts(TMI.SCORER, TMI.build(extra_stats=x))[1]["max_life"] for x in ((), HULKING))
    assert abs(coin / plain - 1.07) < 0.005


# ---------------------------------------------------------------- damage gained as Physical and as Fire

def physical(hit, new, *stats, own=()):
    got = dm.read([("n", s, v) for s, v in stats], hit, [("skill:x", s, v) for s, v in own], new)
    return got.gain[dm.OTHER].get(("fire", "physical"), 0)


def test_an_attack_gains_one_percent_as_physical_on_the_new_build():
    assert physical(TM.HIT, False) == 0 and physical(TM.HIT, True) == client_build.UNSTATED_PHYSICAL == 1
    assert physical(TM.HIT, False, (AS_PHYSICAL, 12)) == 12 and physical(TM.HIT, True, (AS_PHYSICAL, 12)) == 13
    got = dm.read([], TM.HIT, (), True)
    assert TM.out(got, physical=100, fire=100) == {"physical": 102, "fire": 100}


def test_another_skill_gains_it_only_when_the_client_works_the_sum_out():
    spell = TM.SPELL
    assert physical(spell, True) == 0 and physical(spell, True, (AS_PHYSICAL, 5)) == 6 and physical(spell, False, (AS_PHYSICAL, 5)) == 5
    assert physical(spell, True, (f"{AS_PHYSICAL}_with_attacks", 5)) == 1  # the stat does not apply, but it is an input of the sum
    assert physical(replace(spell, conditions=frozenset(("for Spells which cost Life",))), True) == 1
    assert physical(replace(spell, counts={"per ten percent missing Mana": 3}), True) == 1
    assert physical(spell, True, ("active_skill_base_all_damage_%_to_gain_as_physical", 5)) == 0  # another sum


@pytest.mark.parametrize("new", [False, True])
def test_hulking_form_gains_ten_once(new):
    for hit in (TM.HIT, TM.SPELL):
        assert physical(hit, new, (dc.HULKING_FORM, 1)) == physical(hit, new, (dc.HULKING_FORM, 1), (dc.HULKING_FORM, 1)) == 10
        assert physical(hit, new, (dc.HULKING_FORM, 1), (AS_PHYSICAL, 5)) == 15


def test_fire_per_current_mana_needs_a_spell_that_is_not_channelled():
    def fire(hit, count=7):
        return dm.read([("c", FIRE, 2)], replace(hit, counts={"per 100 current Mana": count})).gain[dm.OTHER].get(("cold", "fire"), 0)
    assert fire(TM.SPELL) == 14 and fire(TM.SPELL, 0) == 0 and fire(TM.HIT) == 0
    assert fire(replace(TM.SPELL, tags=frozenset({"Spell", "Channel"}))) == 0
    assert dm.read([("c", FIRE, 2)], TM.SPELL).unapplied  # without the count it is named, not dropped


def test_current_mana_is_counted_in_whole_hundreds_of_the_pool():
    info = conversion_states.classify("per 100 current Mana")
    for mana, n in ((0, 0), (99, 0), (100, 1), (799.9, 7)):
        assert conversion_states.derive(info, Facts(pools={"Mana": mana}), {})[2]["count"] == n
    assert not conversion_states.needs_mana_model(info)


# ---------------------------------------------------------------- the coin stats from a Build

def test_a_coins_cost_is_a_rounded_percent_of_maximum_mana():
    rows = [("c", COST, 2)]
    assert [coins.mana_cost(rows, {"Spell"}, m) for m in (0, 24, 25, 1000, 1024, 1025)] == [0, 0, 1, 20, 20, 21]
    assert coins.mana_cost(rows, {"Attack"}, 1000) == coins.mana_cost(rows, {"Spell", "Channel"}, 1000) == coins.mana_cost([], {"Spell"}, 1000) == 0


@pytest.mark.parametrize("cost_pct,plain,coin", [(100, 3, 29), (150, 4, 43)])  # 3 Mana and 10% of 260: (3 + 26) x 1.5, cut
def test_every_reader_of_a_cost_takes_the_coins_part_of_it(cost_pct, plain, coin):
    s, client = TH.spell_scorer(), TH.spell_scorer()
    client.actions = client_scorer().actions
    given = tm.Scenario(), action_timing.Scenario()
    for rows, want in (((), plain), ((("coin", COST, 10),), coin)):
        b = TH.spell(extra_stats=rows, cost_pct=cost_pct)
        got = [s.score_mana(b, TS.bare()).mana["cost_per_use"], client.score_mana(b, TS.bare()).mana["cost_per_use"]]
        for scorer, scenario in zip((s, client), given):
            report = scorer.score_timing(b, TS.bare(), scenario).timing["cost"]
            got += [report["mana"], report["paid"]]
        probe = {}
        assert s._score(b, TS.bare(), probe).status == "scored" and probe["totals"]["Mana"] == 260
        assert {*got, probe["bound"].amount} == {want}
        # Archmage adds 6.1% of maximum Mana (16) to the same base, before the supports' multiplier
        held = TH.held(s, replace(b, buffs=TH.spell("ArchmagePlayer").buffs)).mana
        assert held["extra_base_cost"] == 16 and held["cost_per_use"] == (3 + 16 + (26 if rows else 0)) * cost_pct // 100
        if rows:  # declared for the timing scenario instead of worn
            bare = replace(b, extra_stats=())
            for scorer, scenario in ((s, tm.Scenario(rows)), (client, action_timing.Scenario(stats=rows))):
                report = scorer.score_timing(bare, TS.bare(), scenario).timing["cost"]
                assert (report["mana"], report["paid"]) == (want, want)


def test_a_base_cost_is_added_before_eldritch_battery_doubles_it_and_never_to_a_triggered_use():
    from pob2opt.combat.timed_replay import TimedBinding
    bound = TimedBinding("fire", 1, 7, 6, None, price=(3, 2, 100, None))
    assert bound.plus_base(26).amount == bound.plus_base(26, True).amount == 58 and bound.plus_base(0) is bound
    free = TimedBinding("fire", 1, 7, 0, None, price=(0, 1, 100, None))
    assert free.plus_base(26).amount == 26 and free.plus_base(26, True).amount == 52
    assert TimedBinding("fire", 1, 7, 0, None).plus_base(26).amount == 0
    assert bound.plus_base(26).plus_base(16).amount == 90


def coin_scorer(sources=None):
    s = TS.scorer()
    s.replay.enable_conversion(dc.Snapshot({}, {}, {}, sources or {}))
    return s


@pytest.mark.parametrize("sources,plain,hulking", [(OLD, F(100), F(110)), (NEW, F(101), F(110))])
def test_a_build_with_hulking_form(sources, plain, hulking):
    s, b = coin_scorer(sources), TS.build()
    bare = TS.scorer().score(b, TS.bare())
    got, coin = s.score(b, TS.bare()), s.score(replace(b, extra_stats=HULKING), TS.bare())
    assert {x.status for x in (bare, got, coin)} == {"scored"}
    assert abs(got.damage / bare.damage * 100 - plain) < F(1, 2) and abs(coin.damage / bare.damage * 100 - hulking) < F(1, 2)
    probes = [{}, {}]
    s._score(b, TS.bare(), probes[0]), s._score(replace(b, extra_stats=HULKING), TS.bare(), probes[1])
    life = [p["totals"]["Life"] for p in probes]
    assert abs(life[1] / life[0] - 1.07) < 0.005
    area = [r for r in probes[1]["breakdown"].unapplied if r[1] == "AreaOfEffect"]
    assert [(r[2], r[3]) for r in area] == [("INC", 10)]


def test_only_the_coin_stats_of_extra_stats_reach_the_hit():
    s, b = coin_scorer(NEW), TS.build()
    given = replace(b, extra_stats=(("support", AS_PHYSICAL, 50),))  # another model's row: read there, not twice
    assert s.score(given, TS.bare()).damage == s.score(b, TS.bare()).damage


def test_the_loaded_snapshot_keeps_its_build():
    data = {"schema": dc.SCHEMA, "sources": NEW, "skills": [], "supports": [], "families": {}}
    assert client_build.is_new(dc.load(data, content_hash(data)).sources)
    assert not client_build.is_new(TM.snap().sources) and not TS.scorer().replay._timed._new


def test_a_skill_without_a_stored_use_is_impossible_not_uncovered():
    from pob2opt.evaluation import refusals
    assert refusals.kind("plan: " + client_build.NO_USE_LEFT) == refusals.NOT_POSSIBLE
