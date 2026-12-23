"""The dps a build can pay for (#316): `combat.resource_pace` and `ClientScorer.score_mana`. Synthetic snapshots; hand-calculated numbers."""
import random
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as TS  # noqa: E402

from pob2opt.combat import resource_pace as P  # noqa: E402
from pob2opt.combat import incoming  # noqa: E402
from pob2opt.evaluation import client_score as cs, mana_score as M  # noqa: E402

CONVERT = "base_skill_cost_life_instead_of_mana_%"


# ---------------------------------------------------------------- the share

def test_share_by_hand():
    # 100 Mana, 10 per use, 2 uses per second, 4 back per second, 20 s: 180 can be spent of the 400 a full rate asks
    assert P.share(P.Resource(100, 10, passive=4), 2, 20) == pytest.approx(180 / 400)
    assert P.share(P.Resource(100, 10, passive=20), 2, 20) == 1.0  # recovery pays for all of it
    assert P.share(P.Resource(100, 0), 2, 20) == 1.0  # no cost
    assert P.share(P.Resource(9, 10, passive=100), 2, 20) == 0.0  # 0xe08a30: the pool never holds one use
    assert P.share(P.Resource(9, 10), 2, 20, free=True) == 1.0
    assert P.share(P.Resource(100, 0, drain=20.0), 2, 20) == pytest.approx(100 / 400)
    # recovery that comes from the uses lowers the net cost of a use: 100 / ((20 - 5) x 20)
    assert P.share(P.Resource(100, 10, gained=5), 2, 20) == pytest.approx(100 / 300)
    assert P.seconds_to_empty(P.Resource(100, 10, passive=4), 2) == pytest.approx(100 / 16)
    assert P.seconds_to_empty(P.Resource(100, 10, passive=20), 2) is None


def uses(pool, cost, rate, passive, window):
    """Whole uses in the window: each as early as the use time and the pool allow."""
    t, mana, n, step = 0.0, pool, 0, 1 / rate
    while True:
        wait = max(0.0, (cost - mana) / passive) if mana < cost else 0.0
        t += wait
        if t >= window - 1e-9:
            return n
        mana = min(pool, mana + wait * passive) - cost
        n += 1
        t += step
        mana = min(pool, mana + step * passive)


@pytest.mark.parametrize("pool,cost,rate,passive,window", [(100, 10, 2, 4, 60), (500, 33, 1.7, 21, 120), (80, 7, 5, 3, 30), (40, 40, 1, 5, 90)])
def test_the_share_is_within_two_uses_of_a_simulation(pool, cost, rate, passive, window):
    got = P.share(P.Resource(pool, cost, passive=passive), rate, window) * rate * window
    assert abs(got - uses(pool, cost, rate, passive, window)) <= 2


def test_more_pool_or_recovery_never_lowers_the_share():
    last = 0
    for pool in range(0, 400, 7):
        now = P.share(P.Resource(pool, 10, passive=pool * 0.04), 2, 20)
        assert now >= last
        last = now
    assert last == 1.0


def test_inputs_are_checked():
    for bad in ((-1, 1), (float("nan"), 1), (10, -1), (True, 1)):
        with pytest.raises(ValueError):
            P.Resource(*bad)
    with pytest.raises(ValueError):
        P.share(P.Resource(10, 1), 0, 10)


# ---------------------------------------------------------------- the score

def scored(monkeypatch, mana=30, flags=(), stats=(), life=None, window=10.0, tags=None, **kw):
    """`score_mana` of the synthetic attack: 3 Mana per use, 2 uses per second. mana, life: the pools; stats: extra raw stats."""
    engine, costs = TS.attack_engine()
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, **kw)
    real, rows = cs.defences, s.raw_stats

    def patched(*a, **k):
        out = {**real(*a, **k), "Mana": mana, "keystones": {"flags": list(flags), "immune": []}}
        return out if life is None else {**out, "Life": life}
    with monkeypatch.context() as m:
        m.setattr(cs, "defences", patched)
        m.setattr(s, "raw_stats", lambda b: rows(b) + [("passive:9", st, v) for st, v in stats])
        if tags:
            m.setattr(s.replay, "skill_tags", lambda k: tags)
        return s.score_mana(TS.build(nodes=(1,)), replace(TS.profile(), window_s=window))


def test_maximum_mana_changes_the_dps(monkeypatch):
    # 30 Mana recovers 30 x 4% = 1.2 per second; 42 of the 60 the full rate costs in 10 s: 70%
    got = scored(monkeypatch)
    assert got.status == "scored" and got.share == F(7, 10)
    assert got.dps == got.community.dps * F(7, 10) and got.rate == got.community.rate * F(7, 10)
    assert got.mana["cost_per_use"] == 3 and got.mana["cost_per_s"] == 6 and got.mana["recovery_per_s"] == 1.2
    assert got.mana["seconds_to_empty"] == pytest.approx(30 / 4.8)
    dps = [scored(monkeypatch, mana=m).dps for m in (0, 2, 3, 10, 20, 30, 40, 50, 200)]
    assert dps == sorted(dps) and dps[0] == dps[1] == 0 < dps[2] and dps[-1] == got.community.dps


def test_the_community_score_is_the_default_score(monkeypatch):
    got = scored(monkeypatch, mana=200)
    engine, costs = TS.attack_engine()
    assert got.rule == cs.RULE + "+mana-pace" and got.community.rule == cs.RULE
    assert got.as_dict()["community_digest"] == got.community.digest and got.digest


def test_cost_stats_change_the_dps(monkeypatch):
    base = scored(monkeypatch)
    # efficiency 50%: 3 x 100 / 150 = 2 per use, 42 of 40: all of it
    assert scored(monkeypatch, stats=[("base_mana_cost_efficiency_+%", 50)]).share == 1
    assert scored(monkeypatch, stats=[("base_mana_cost_-%", 40)]).share == 1  # 3 - trunc(1.2) = 2
    assert scored(monkeypatch, stats=[("attacks_do_not_cost_mana", 1)]).share == 1
    assert scored(monkeypatch, stats=[("no_mana_cost", 1)]).share == 1
    assert scored(monkeypatch, stats=[("melee_attacks_usable_without_mana_cost", 1)]).share == base.share  # a ranged attack
    assert ("passive:9", "base_mana_cost_-%", 40) in scored(monkeypatch, stats=[("base_mana_cost_-%", 40)]).consumed


def test_cost_paid_as_life_is_paced_by_life_and_taken_from_the_survival(monkeypatch):
    # all of the cost as Life: 3 per use, 6 per second. 31 Life: 30 can be spent, half of the 60
    got = scored(monkeypatch, stats=[(CONVERT, 100)], life=31)
    assert got.mana["cost_per_use"] == 0 and got.life["cost_per_use"] == 3 and got.share == F(1, 2)
    assert got.survival["life_spent_per_s"] == 3
    # with plenty of Life the dps is whole, the survival still pays: 6 Life per second for 10 s
    rich = scored(monkeypatch, stats=[(CONVERT, 100)], life=100_000)
    free = scored(monkeypatch, mana=200, life=100_000)
    assert rich.share == 1 and "life_spent_per_s" not in free.survival and rich.survival["survives"]
    half = scored(monkeypatch, stats=[(CONVERT, 50)], life=100_000)
    assert half.mana["cost_per_use"] == 1 and half.life["cost_per_use"] == 2  # trunc(50% of 3), and 1.5 rounded away from zero


def pools_of(monkeypatch, life, shield=0):
    real = cs.defences
    monkeypatch.setattr(cs, "defences", lambda *a, **k: {**real(*a, **k), "Life": life, "EnergyShield": shield, "Armour": 0, "Evasion": 0})


def foe(damage, hit_rate, window_s):
    return replace(TS.profile(), hit=incoming.Hit((("physical", damage),), 800, hit_rate=hit_rate), window_s=window_s)


def survives(s, build, enemy, spend):
    probe = {}
    assert s._score(build, enemy, probe).status == "scored"
    return probe["survival"]["survives"], M._survival(s, build, enemy, probe["survival"], spend, 1)["survives"]


def test_life_spent_by_hand(monkeypatch):
    # 100 Life, 30 per hit, 0.3 hits per second: 3.33 hits, 11.1 s. 10 s of 1 Life per second leave 90: 3 hits, 10 s. 1.1 leaves 89: 9.9 s
    engine, costs = TS.attack_engine()
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    with monkeypatch.context() as m:
        pools_of(m, 100)
        got = {spend: survives(s, TS.build(), foe(30.0, 0.3, 10.0), spend) for spend in (0, 1e-9, 1.0, 1.1, 50.0)}
    assert got == {0: (True, True), 1e-9: (True, True), 1.0: (True, True), 1.1: (True, False), 50.0: (True, False)}


@pytest.mark.parametrize("kind", ["plain", "leech", "recoup and guard", "delayed damage"])
def test_a_spend_that_goes_to_0_gives_the_community_survival(monkeypatch, kind):
    from test_leech import SNAP as LEECH
    import test_sustain as TSU
    if kind == "recoup and guard":
        s = TSU.scorer(monkeypatch, (("damage_taken_goes_to_life_over_4_seconds_%", 40), ("base_life_regeneration_rate_per_minute", 600)))
        build, real = TSU.build(enemy_level=30), TSU.sustain.survives
        monkeypatch.setattr(TSU.sustain, "survives", lambda p, h, r, w, plan, met=None: real(p, h, r, w, replace(plan, guard=((0.25, 60.0, 4.0),), guard_max=1e9), met))
    else:
        engine, costs = TS.attack_engine()
        s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, **({"leech": LEECH} if kind == "leech" else {}))
        build = TS.build(enemy_level=30) if kind == "leech" else TS.build()
    if kind == "delayed damage":  # the ascendancy pool order: 40% of each hit 4 s later
        from pob2opt.combat.ascendancy import PoolOrder
        real_survival, order = incoming.survival, PoolOrder(now=0.6, after=0.4)
        monkeypatch.setattr(cs.incoming, "survival", lambda p, h, w, rules: order.delayed(real_survival(p, h, w, rules=rules), 1.0, w))
    rnd, seen = random.Random(416), set()
    for _ in range(60):
        life, shield, damage = rnd.randint(60, 900), rnd.choice((0, 0, 150)), float(rnd.randint(15, 200))
        enemy = foe(damage, rnd.choice((0.3, 0.7, 1.5)), rnd.uniform(2, 20))
        with monkeypatch.context() as m:
            pools_of(m, life, shield)
            community, paid = survives(s, build, enemy, 1e-9)
            assert community == paid, (life, shield, enemy.hit, enemy.window_s)
            seen.add(community)
            more = [survives(s, build, enemy, x)[1] for x in (1.0, 10.0, 100.0)]
        assert more == sorted(more, reverse=True) and (community or not any(more))
    assert seen == {True, False}


def test_life_spent_stops_at_1(monkeypatch):
    # the Energy Shield takes every hit and recharges nothing: 40 Life pay 1 per second for 39 s, and nobody dies of it
    from pob2opt.combat import flasks, leech
    d, hit = incoming.Defences(40, 10_000), incoming.Hit((("physical", 1.0),), 800, hit_rate=1.0)
    rates = {"life": -1.0, "mana": 0.0, "energy_shield": 0.0}
    paid = leech.survives(d, hit, TS.cc.RULES, 60, rates, life_floor=1.0)
    assert paid["survives"] and paid["life_left"] == 1
    assert flasks.survives(d, hit, TS.cc.RULES, 60, -1.0, life_floor=1.0)["life_left"] == 1


def test_a_charge_method_is_paced_by_its_uses(monkeypatch):
    import test_charge_skills as TC
    real = TC.damage_fixtures.make
    monkeypatch.setattr(TC.damage_fixtures, "make", lambda tags=("Attack",), *a, **k: real(TC.TAGS if tags == ("Attack",) else tags, *a, **k))
    s, real_d = TC.scorer(TC.snapshot()), cs.defences
    monkeypatch.setattr(cs, "defences", lambda *a, **k: {**real_d(*a, **k), "Mana": 12})
    build, enemy = TS.build(charges=TC.ch.ChargeMethod(TC.LABEL, 5)), replace(TS.bare(), window_s=100.0)
    got = s.score_mana(build, enemy)
    # 12 Mana and 12 x 4% per second for 100 s pay 60 of the 3 x rate x 100 the full rate costs, whatever the strikes of a use
    assert got.community.charges["strikes"] == 11 and got.mana["cost_per_use"] == 3
    assert got.status == "scored" and float(got.share) == pytest.approx(60 / (3 * float(got.community.rate) * 100))
    assert got.dps == got.community.dps * got.share


def test_blood_magic_pays_life_and_mana_does_not_matter(monkeypatch):
    got = scored(monkeypatch, mana=0, flags=("no_mana",), life=1000)
    assert got.share == 1 and got.life["cost_per_use"] == 3


def test_a_refused_score_refuses(monkeypatch):
    engine, costs = TS.attack_engine()
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    got = s.score_mana(TS.build(items=()), TS.profile())
    assert got.status == "refused" and got.dps is None and "community score refused" in got.reasons


@pytest.mark.parametrize("stat", sorted(set(P.kinds()) - {"base_maximum_mana", "maximum_mana_+%"}))
def test_every_claimed_stat_changes_the_dps_or_the_survival(monkeypatch, stat):
    seen = False
    for tags in (("Attack", "Melee"), ("Attack", "Movement"), ("Spell",), ("Spell", "Channel"), ("Attack", "Channel")):
        for base in ((), ((CONVERT, 50),)):
            for value in (60, -60):
                def go(*extra):
                    got = scored(monkeypatch, mana=30, life=31, stats=[*base, *extra], tags=tags)
                    return got.dps, got.survival["survives"], got.survival.get("life_spent_per_s")
                seen = seen or go() != go((stat, value))
    assert seen, stat


def test_the_claims_count_the_skills_the_score_takes():
    skills = {"a": ["Attack"], "b": ["Attack", "Movement"], "c": ["Spell"], "d": ["Spell", "Persistent"]}
    got = P.claims(skills, {"a", "c"})
    assert got["base_maximum_mana"] == ("partial", P.READER, "scored for 2 of 3 skills that cost something and are not persistent")
    assert got["attack_mana_cost_+%"][2] == "scored for 1 of 2 Attack skills" and got["movement_skills_cost_no_mana"][2] == "scored for 0 of 1 Movement skills"
    assert got["base_spell_mana_cost_efficiency_+%"] == ("modeled", P.READER, "")
    assert P.claims({}, set())["base_maximum_mana"][0] == "partial"
    # A skill the open skills snapshot adds is a second opt-in, which stays partial; one that costs nothing is in no count.
    got = P.claims(skills, {"a", "c"}, opened={"b"})["attack_mana_cost_+%"]
    assert got[0] == "partial" and got[2] == "scored for 2 of 2 Attack skills, 1 of them only with the open skills snapshot (open_skills)"
    assert P.claims(skills, {"a", "c"}, left={"b"})["attack_mana_cost_+%"][0] == "modeled"
