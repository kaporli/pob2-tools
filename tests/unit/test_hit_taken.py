"""Hits counted by state and kind of hit, and Thorns (#316): `combat.hit_taken`, `combat.thorns`, `ClientScorer.score_hit_taken`. Synthetic
snapshots, hand-calculated numbers."""
import dataclasses
import math
import random
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as TS  # noqa: E402
import test_socketables as S  # noqa: E402
from test_incoming import RULES  # noqa: E402

from pob2opt.combat import ascendancy as A, hit_taken as H, incoming, modifiers, thorns as T  # noqa: E402
from pob2opt.combat.ascendancy import PoolOrder  # noqa: E402
from pob2opt.combat.incoming import Defences, Hit, sourced  # noqa: E402
from pob2opt.combat.mitigation import Enemy  # noqa: E402
from pob2opt.evaluation import client_score as cs, hit_taken_score as HS  # noqa: E402


def rows(*pairs):
    return [("passive:9", s, v) for s, v in pairs]


def taken(d, hit, *pairs, state=H.State(), source="", conditions=frozenset(), totals=None):
    return H.per_hit(d, hit, H.read(rows(*pairs), source, conditions), state, rules=RULES, totals=totals)


def one(kind, amount, **kw):
    return Hit(((kind, amount),), 1000, **kw)


# ---------------------------------------------------------------- one hit

def test_armour_share_per_type():
    # share 60% + 60% of 1000 armour is 1200 (no maximum on the share): 1200 / (1200 + 10 x 100) = 54.5, rounded 55
    d = Defences(1000, armour=1000)
    both = [("armour_%_applies_to_fire_cold_lightning_damage", 60), ("base_armour_%_applies_to_fire_damage", 60)]
    assert taken(d, one("fire", 100.0), *both)["fire"] == pytest.approx(45)
    assert taken(d, one("cold", 100.0), *both)["cold"] == pytest.approx(62)  # 600 / 1600 = 37.5, rounded 38
    assert taken(d, one("chaos", 100.0), *both)["chaos"] == 100
    assert taken(d, one("chaos", 100.0), ("base_armour_applies_to_chaos_damage", 1))["chaos"] == pytest.approx(50)
    full = ("armour_%_also_applies_to_chaos_damage_while_at_full_es", 100)
    assert taken(d, one("chaos", 100.0), full)["chaos"] == 100
    assert taken(d, one("chaos", 100.0), full, state=H.State(full_es=True))["chaos"] == pytest.approx(50)


def test_flat_and_increased_and_more():
    d = Defences(1000)
    strike = one("physical", 100.0)
    # -12 from attack hits, then 20% reduced: (100 - 12) x 0.8
    pairs = [("physical_attack_damage_taken_+", -12), ("base_damage_taken_+%", -20)]
    assert taken(d, strike, *pairs, source="strike")["physical"] == pytest.approx(70.4)
    assert taken(d, strike, *pairs, source="spell")["physical"] == pytest.approx(80)
    assert taken(d, one("physical", 10.0), pairs[0], source="strike")["physical"] == 0
    assert taken(d, one("fire", 10.0), pairs[0], source="strike") == {"fire": 10}
    low = ("hand_wraps_damage_taken_+%_final_on_low_life", -20)
    assert taken(d, strike, low)["physical"] == 100 and taken(d, strike, low, state=H.State(low_life=True))["physical"] == pytest.approx(80)
    fresh = ("damage_taken_+%_if_not_hit_recently_final", -40)
    assert taken(d, strike, fresh, state=H.State(fresh=0.25))["physical"] == pytest.approx(90)  # a quarter of the hits, 40 less


def test_critical_damage_taken():
    # 50% crit, bonus 100%: 150. 40% reduced bonus: 100 x (1 + 0.5 x 0.6)
    hit = one("physical", 100.0, crit_chance=50, crit_bonus=100)
    assert taken(Defences(1000), hit)["physical"] == pytest.approx(150)
    assert taken(Defences(1000), hit, (H.CRIT, 40))["physical"] == pytest.approx(130)
    assert taken(Defences(1000), hit, (H.CRIT, 140))["physical"] == pytest.approx(100)


def test_taken_as_and_reduction():
    d = Defences(1000, resistances=(("fire", 75),))
    got = taken(d, one("physical", 100.0), ("physical_damage_taken_%_as_fire", 40), ("base_additional_physical_damage_reduction_%", 10))
    assert got["physical"] == pytest.approx(54) and got["fire"] == pytest.approx(10)
    got = taken(Defences(1000), one("chaos", 90.0), ("chaos_damage_from_hits_%_taken_as_random_element", 50))
    assert got == {k: pytest.approx(v) for k, v in {"chaos": 45, "fire": 15, "cold": 15, "lightning": 15}.items()}


def test_resistances():
    d, totals = Defences(1000, resistances=(("fire", 40), ("lightning", 75))), {"fire": (40, 75), "lightning": (90, 75), "cold": (0, 75)}
    hit = Hit((("fire", 100.0), ("lightning", 100.0)), 1000)
    low = ("fire_damage_resistance_%_when_on_low_life", 50)
    assert taken(d, hit, low, totals=totals)["fire"] == 60 and taken(d, hit, low, state=H.State(low_life=True), totals=totals)["fire"] == pytest.approx(25)
    assert taken(d, hit, ("your_elemental_resistances_do_not_exist", 1), totals=totals) == {"fire": 100, "lightning": 100}


# ---------------------------------------------------------------- the walk

def brute(d, hit, terms):
    """The same count one hit at a time."""
    pools, n, savage, fresh = (float(d.life), float(d.energy_shield), 0.0), 0, False, 1.0
    steady = H.fresh_share(incoming.evade_chance(d.evasion, hit.accuracy, rules=RULES), hit.hit_rate)
    while True:
        s = H.State(pools[0] <= d.life * 0.35, bool(d.energy_shield) and pools[1] >= d.energy_shield,
                    bool(d.energy_shield) and pools[1] < d.energy_shield / 2, savage, fresh)
        dmg = H.per_hit(d, hit, terms, s, rules=RULES)
        after, over = H.spend(pools, dmg, terms, s)
        if after[0] <= 1e-9:
            return n + 1 - over / sum(dmg.values())
        savage, fresh, pools, n = pools[0] - after[0] >= d.life * 0.15, steady, after, n + 1


@pytest.mark.parametrize("d", [Defences(1000), Defences(1000, 600), Defences(730, 311, 500, 900, (("fire", 60),)), Defences(90, 1000)])
@pytest.mark.parametrize("pairs", [(), (("hand_wraps_damage_taken_+%_final_on_low_life", -30),), (("damage_taken_+%_while_es_full", -50),),
                                   ((H.BYPASS, 30), (H.BYPASS_HALF, 50)), (("damage_taken_+%_if_you_have_taken_a_savage_hit_recently", -20),),
                                   (("damage_taken_+%_if_not_hit_recently_final", -40), (H.CHAOS_NORMAL_NOT_LOW, 1))])
def test_the_jumps_count_what_single_hits_count(d, pairs):
    terms = H.read(rows(*pairs))
    for hit in (Hit((("physical", 7.0), ("fire", 5.0)), 800, hit_rate=1.5), Hit((("chaos", 33.0), ("cold", 11.0)), 800, hit_rate=0.7),
                Hit((("physical", 171.0),), 800, hit_rate=0.2)):
        assert H.walk(d, hit, terms, rules=RULES).hits == pytest.approx(brute(d, hit, terms), abs=1e-6)


def test_without_stats_it_counts_every_hit():
    """Random pools, against the count one hit at a time. The community search takes hits in batches: it is up to 13% off (#388)."""
    rnd, off = random.Random(316), []
    for _ in range(600):
        d = Defences(rnd.randint(300, 4000), rnd.choice((0, rnd.randint(1, 6000))), rnd.randint(0, 20000), rnd.randint(0, 9000),
                     tuple((k, rnd.randint(-60, 75)) for k in ("fire", "cold", "lightning", "chaos")))
        kinds = rnd.sample(("physical", "fire", "cold", "lightning", "chaos"), rnd.randint(1, 4))
        hit = Hit(tuple((k, float(rnd.randint(10, 900))) for k in kinds), 800, hit_rate=rnd.choice((0.2, 0.7, 1.5)))
        got = H.walk(d, hit, H.Terms(), rules=RULES).hits
        assert got == pytest.approx(brute(d, hit, H.Terms()), abs=1e-6), (d, hit)
        off.append(abs(incoming.survival(d, hit, 10, rules=RULES).hits / got - 1))
    assert max(off) < 0.15


def test_low_life_by_hand():
    # 1000 Life, 100 per hit: 7 hits leave 300 (at most 350: Low Life), then 50 per hit: 6 more
    got = H.walk(Defences(1000), one("fire", 100.0, hit_rate=1.0), H.read(rows(("hand_wraps_damage_taken_+%_final_on_low_life", -50))), rules=RULES)
    assert got.hits == pytest.approx(13) and got.low_life_at == 7
    assert got.first == {"fire": 100} and got.last == {"fire": pytest.approx(50)}


def test_first_hit_with_full_energy_shield():
    # 200 Energy Shield, 100 Life, 100 per hit, half on the first: 50 of the shield, then 250 / 100
    got = H.walk(Defences(100, 200), one("fire", 100.0, hit_rate=1.0), H.read(rows(("damage_taken_+%_while_es_full", -50))), rules=RULES)
    assert got.hits == pytest.approx(3.5)


def test_bypass_by_hand():
    # 40% of each hit goes to Life: 100 Life is gone after 2.5 hits, long before the Energy Shield
    got = H.walk(Defences(100, 10_000), one("fire", 100.0, hit_rate=1.0), H.read(rows((H.BYPASS, 40))), rules=RULES)
    assert got.hits == pytest.approx(2.8)  # the third hit still spends its 60 on the shield: 80 of its 100 are taken
    no = H.walk(Defences(100, 10_000), one("fire", 100.0, hit_rate=1.0), H.read(rows((H.BYPASS, 40), (H.NO_BYPASS, 1))), rules=RULES)
    assert no.hits == pytest.approx(101)


def test_fresh_share():
    assert H.fresh_share(0, 1.0) == 0 and H.fresh_share(0, 0.2) == 1  # one hit every 5 seconds: never hit Recently
    assert H.fresh_share(50, 1.0) == pytest.approx(1 / 16)


@pytest.mark.parametrize("stat,sign", [("hand_wraps_damage_taken_+%_final_on_low_life", -1), ("base_damage_taken_+%", -1), (H.CRIT, 1),
                                       ("damage_taken_+%_while_es_full", -1), ("damage_taken_+%_if_not_hit_recently_final", -1),
                                       ("armour_%_applies_to_fire_cold_lightning_damage", 1), ("base_armour_%_applies_to_chaos_damage", 1),
                                       ("base_additional_physical_damage_reduction_%", 1), ("fire_damage_resistance_%_when_on_low_life", 1),
                                       ("physical_attack_damage_taken_+", -1)])
def test_more_of_a_helpful_stat_never_lowers_the_hits(stat, sign):
    d = Defences(1000, 300, 800, 500, (("fire", 30), ("lightning", 10)))
    hit = sourced(Hit((("physical", 60.0), ("fire", 40.0), ("lightning", 20.0), ("chaos", 15.0)), 900, 20, 50, hit_rate=1.0), "strike")
    totals = {k: (r, 75) for k, r in (("fire", 30), ("lightning", 10), ("cold", 0), ("chaos", 0))}
    got = [H.walk(d, hit, H.read(rows((stat, sign * v)), "strike"), rules=RULES, totals=totals).hits for v in range(0, 100, 4)]
    assert all(b >= a - 1e-9 for a, b in zip(got, got[1:])) and got[-1] > got[0]


# ---------------------------------------------------------------- rules of the other models, each once

def held(**fields):
    plain = {f.name for f in dataclasses.fields(Defences)}
    base = {"life": 1000, **{k: v for k, v in fields.items() if k in plain}}
    return incoming.mitigated(Defences(**base), **{k: v for k, v in fields.items() if k not in plain})


def test_the_pool_fields_count_as_in_the_community_count():
    hit = Hit(tuple((k, 90.0) for k in incoming.TYPES), 1500, 20, 50, hit_rate=1.0)
    fields = dict(armour=900, evasion=2000, resistances=(("fire", 30), ("chaos", 10)), armour_factor=2, physical_rating=300, elemental_rating=250,
                  armour_chaos=100, physical_cap=50, reduction=12, evade_cap=50, evade_rolls=-1, taken=(("cold", 0.8),))
    for names in [*([n] for n in fields), list(fields)]:
        d = held(armour=900, **{n: fields[n] for n in names if n != "armour"})
        want = incoming.taken_per_hit(d, hit, rules=RULES).taken
        assert H.per_hit(d, hit, H.Terms(), H.State(), rules=RULES) == pytest.approx(want), names


def test_evade_cap_and_rolls():
    d, hit = Defences(1000, evasion=100000), one("fire", 10.0)
    assert H.evade_chance(d, hit, RULES) > 90
    assert H.evade_chance(held(evasion=100000, evade_cap=50), hit, RULES) == 50
    assert H.evade_chance(held(evasion=100000, evade_cap=50, evade_rolls=-1), hit, RULES) == 25


def order(d, **fields):
    return held(life=d.life, energy_shield=d.energy_shield, order=PoolOrder(**fields))


def test_pool_order_by_hand():
    d, hit, t = Defences(1000, 300), one("fire", 100.0, hit_rate=1.0), H.Terms()
    count = lambda pools, terms=t: H.walk(pools, hit, terms, rules=RULES).hits  # noqa: E731
    assert count(d) == pytest.approx(13)
    assert count(order(d, mana=200, mana_first=50, mana_first_elemental=50)) == pytest.approx(15)  # 300 + 1000 + 200
    assert count(order(d, mana=5000, mana_first_elemental=50)) == pytest.approx(23)  # 3 + 1000 / 50
    assert count(order(d, mana=1500, mana_while_higher=True)) == pytest.approx(28)  # 300 + 1000 + 1500: both are empty at death
    assert count(order(d, mana=400, mana_while_higher=True)) == pytest.approx(17)  # 300 + 1000 + 400
    # Eternal Life: the third of three hits of 130 empties the shield, and what is left of it does not reach Life
    big = one("fire", 130.0, hit_rate=1.0)
    assert H.walk(order(d, eternal=True), big, t, rules=RULES).hits == pytest.approx(3 + 1000 / 130)
    # half bypasses: 6 hits empty the shield; that half finds a Life that cannot change
    half = H.read(rows((H.BYPASS, 50)))
    assert count(order(d, eternal=True), half) == pytest.approx(6 + 10)
    assert count(order(d, bypass=50), half) == count(d, half) == pytest.approx(13)  # the bypass is read once, from the stats


def test_what_the_defence_stats_put_in_the_pools_is_taken_out():
    raw = rows(("fire_damage_taken_+%", -20), ("physical_damage_taken_%_as_fire", 30), ("base_additional_physical_damage_reduction_%", 10))
    own = {"taken": (("fire", 0.8),), "taken_as": (("physical", (("fire", 30.0),)),), "reduction": 10}
    probe = {"pools": held(**{**own, "taken": (("fire", 0.8 * 0.5), ("cold", 0.9)), "reduction": 25}), "mitigation": own, "ascendancy": None,
             "defence_applied": [("passive:9", "DamageTaken", "INC", -20)]}
    pools, terms = HS._pools(probe, raw, H.read(raw))
    # the ascendancy factors and 15% reduction of a charm stay
    assert dict(pools.taken) == {"fire": pytest.approx(0.5), "cold": 0.9} and pools.taken_as == () and pools.reduction == 15
    aura = {**probe, "defence_applied": [("aura:x", "DamageTaken", "INC", -20)]}
    with pytest.raises(ValueError, match="aura:x"):
        HS._pools(aura, raw, H.read(raw))


class Grants:
    """The grants of an ascendancy plan."""

    def __init__(self, taken=0, **grants):
        self.taken, self.grants = taken, grants

    def elemental_taken(self, applied):
        return self.taken

    def grant(self, stat):
        return self.grants.get(stat, 0)


def test_grants_add_to_the_stat_they_grant():
    raw = rows(("physical_damage_taken_%_as_fire", 30), ("base_armour_%_applies_to_fire_damage", 20), (H.CRIT, 25))
    asc = Grants(**{A.GRANT_AS_FIRE: 10, A.GRANT_ELEMENTAL: 40, A.GRANT_CRIT: 50})
    probe = {"pools": held(armour_elemental=40, taken_as=(("physical", (("fire", 10),)),)), "mitigation": {}, "ascendancy": asc,
             "defence_applied": []}
    _, terms = HS._pools(probe, raw, H.read(raw))
    assert terms.shift == {"physical": {"fire": 40}} and terms.armour == {"fire": 60, "cold": 40, "lightning": 40}
    # 50% and 25% less critical damage bonus add: the hit has half of it, half of that is left
    assert terms.crit == pytest.approx(-50)


def test_a_more_stat_the_ascendancy_rules_put_in_the_pools_is_not_read_again():
    raw = rows((H.SHAMAN, -20), ("hand_wraps_damage_taken_+%_final_while_cursed", -10))
    for taken, own, left in ((-20, {}, [-10]), (0, {"taken": tuple((e, 0.8) for e in A.ELEMENTS)}, [-20, -10])):
        probe = {"pools": held(taken=tuple((e, 0.8) for e in A.ELEMENTS)), "mitigation": own, "ascendancy": Grants(taken), "defence_applied": []}
        pools, terms = HS._pools(probe, raw, H.read(raw, "", {"while Cursed"}))
        assert [v for _, v, _ in terms.more] == left
        got = H.per_hit(pools, one("fire", 100.0), terms, H.State(), rules=RULES)
        assert got["fire"] == pytest.approx(72)  # 0.8 x 0.9, whoever reads the first


def test_the_critical_grant_adds_on_plain_pools_too():
    raw = rows((H.CRIT, 25))
    probe = {"pools": Defences(1000), "mitigation": {}, "ascendancy": Grants(**{A.GRANT_CRIT: 50}), "defence_applied": []}
    pools, terms = HS._pools(probe, raw, H.read(raw))
    assert pools == Defences(1000) and terms.crit == pytest.approx(-50)


def test_the_recovery_answer_stands_unless_the_build_takes_fewer_hits(monkeypatch):
    real = cs.ClientScorer._score

    def lasting(self, build, enemy, probe=None):
        got = real(self, build, enemy, probe)
        probe["survival"] = {**probe["survival"], "survives": True}  # as a recovery timeline says
        return got
    with monkeypatch.context() as m:
        m.setattr(cs.ClientScorer, "_score", lasting)
        for es in (0, 137, 300, 3000):
            assert score(monkeypatch, es=es, hit_rate=5.0).survival["survives"] is True
            assert score(monkeypatch, ("base_damage_taken_+%", -10), es=es, hit_rate=5.0).survival["survives"] is True
            assert score(monkeypatch, ("base_damage_taken_+%", 10), es=es, hit_rate=5.0).survival["survives"] is False
    assert score(monkeypatch, hit_rate=5.0).survival["survives"] is False


def test_declared_counts():
    d, strike = Defences(1000), one("physical", 100.0)
    row = ("damage_taken_+%_per_frenzy_charge", 5)
    assert taken(d, strike, row)["physical"] == 100
    assert H.per_hit(d, strike, H.read(rows(row), counts={"per Frenzy Charge": 3}), H.State(), rules=RULES)["physical"] == pytest.approx(115)


def test_no_damage_is_no_death_and_bad_sources_are_refused():
    assert H.walk(Defences(10), one("physical", 5.0, hit_rate=1.0), H.read(rows(("base_damage_taken_+%", -100))), rules=RULES).hits == math.inf
    with pytest.raises(ValueError):
        H.read([], "punch")


# ---------------------------------------------------------------- Thorns

def thorns(*pairs, life=1000, mana=500, conditions=frozenset(), **kw):
    return T.read(rows(*pairs), life=life, mana=mana, crit_bonus=100, conditions=conditions, **kw)


SPIKES = (("thorns_minimum_base_physical_damage", 20), ("thorns_maximum_base_physical_damage", 40))


def test_thorns_damage_by_hand():
    # (20 to 40 + 2% of 1000 Life) x 1.5; cold: 4% of 500 Mana, thorns increases only
    got = thorns(*SPIKES, ("gain_minimum_physical_thorns_damage_equal_to_x%_of_maximum_life", 2),
                 ("gain_maximum_physical_thorns_damage_equal_to_x%_of_maximum_life", 2), ("thorns_damage_+%", 30), ("physical_damage_+%", 20),
                 ("added_thorns_cold_base_damage_%_of_maximum_mana", 4))
    assert got.damage == {"physical": (60, 90), "cold": (26, 26)}
    assert T.per_hit(got, Enemy(resistances=(("cold", 50),)), RULES) == 75 + 13


def test_thorns_critical_strikes_and_armour():
    # 5% base x 1.6 = 8% critical; bonus 100% x 1.25: 30 x (1 + 0.08 x 1.25) = 33
    got = thorns(*SPIKES, (T.CRIT_BASE, 500), ("thorns_critical_strike_chance_+%", 60), ("base_thorns_critical_strike_multiplier_+", 25))
    assert got.crit == 8 and got.bonus == 125 and T.per_hit(got, Enemy(), RULES) == 33
    half = thorns(*SPIKES, (T.IGNORE_ARMOUR, 50))
    met = T.per_hit(thorns(*SPIKES), Enemy(armour=300), RULES)
    assert met < 30 and T.per_hit(half, Enemy(armour=300), RULES) == (met + 30) / 2


def test_thorns_rates():
    kw = dict(hits_taken=2, melee_attack=True, hits_dealt=4, crit_pct=25)
    base = thorns(*SPIKES)
    assert T.rates(base, source="strike", **kw) == {"retaliate": 2, "on_hit": 0, "returned": 2}
    assert T.rates(base, source="spell", **kw)["retaliate"] == 0 == T.rates(base, source="", **kw)["returned"]
    assert T.rates(thorns(*SPIKES, (T.ANY_HIT, 1)), source="spell", **kw)["retaliate"] == 2
    proc = thorns(*SPIKES, ("melee_attack_deal_thorns_damage_chance_%_on_hit", 20))
    assert T.rates(proc, source="", **kw)["on_hit"] == F(4, 5) and T.rates(proc, source="", **{**kw, "melee_attack": False})["on_hit"] == 0
    both = thorns(*SPIKES, ("melee_attack_deal_thorns_damage_chance_%_on_hit", 20), (T.ON_MELEE_CRIT, 1))
    assert T.rates(both, source="", **kw)["on_hit"] == F(4) * (F(1, 4) + F(3, 4) * F(1, 5))


def test_returned_damage_is_not_scaled():
    got = thorns(("physical_damage_to_return_to_melee_attacker", 25), ("minimum_lightning_damage_to_return_to_melee_attacker", 1),
                 ("maximum_lightning_damage_to_return_to_melee_attacker", 19), ("damage_+%", 100))
    assert not got.deals and T.returned_per_hit(got, Enemy(resistances=(("lightning", 50),)), RULES) == 25 + 5
    assert ("passive:9", "damage_+%", 100) not in got.consumed


# ---------------------------------------------------------------- the score

def score(monkeypatch, *pairs, source="", conditions=frozenset(), counts=(), life=900, es=300, melee=False, evasion=None, **hit):
    engine, costs = TS.attack_engine()
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    real, read = cs.defences, s.raw_stats
    res = {k: {"total": r, "max": 75, "capped": r, "overcap": 0} for k, r in (("Fire", 10), ("Cold", 20), ("Lightning", 30), ("Chaos", 5))}

    def patched(*a, **k):
        return {**real(*a, **k), "Life": life, "EnergyShield": es, "Armour": 700, "Mana": 200, "resistances": res,
                **({} if evasion is None else {"Evasion": evasion})}
    enemy = TS.profile()
    kw = {"crit_chance": 20, "crit_bonus": 50, "hit_rate": 0.2, **hit}
    dealt = Hit(tuple((k, 60.0) for k in incoming.TYPES), 400, **kw)
    with monkeypatch.context() as m:
        m.setattr(cs, "defences", patched)
        m.setattr(s, "raw_stats", lambda b: read(b) + rows(*pairs))
        if melee:
            tags = s.replay.skill_tags
            m.setattr(s.replay, "skill_tags", lambda k: tuple(set(tags(k)) - {"Projectile", "RangedAttack"} | {"Attack", "Melee"}))
        return s.score_hit_taken(replace(TS.build(nodes=(1,)), conditions=conditions, counts=counts), replace(enemy, hit=sourced(dealt, source) if source else dealt))


def numbers(s):
    return s.dps, s.survival["hits"], s.survival["ehp"], s.survival["time_to_death"]


def test_score_without_stats_is_the_community_score(monkeypatch):
    got = score(monkeypatch)
    assert got.status == "scored" and got.dps == got.community.dps and got.community.rule == cs.RULE and got.rule == cs.RULE + "+hit-taken"
    # every hit counted; the community search counts in batches and never more
    assert 1 - 1e-9 <= got.survival["hits"] / got.community.survival["hits"] < 1.15


def test_retaliation_adds_to_the_dps(monkeypatch):
    got = score(monkeypatch, *SPIKES, source="strike", hit_rate=1.0)
    landed = got.survival["hits"] / got.survival["total_hits"]
    assert float(got.dps - got.community.dps) == pytest.approx(float(got.thorns["per_hit"]) * landed)
    assert score(monkeypatch, *SPIKES, source="spell").dps == got.community.dps


def test_more_evasion_survives_longer_and_retaliates_less(monkeypatch):
    # An evaded hit causes no Thorns: the only defence that lowers this dps. Hits survived never go down.
    got = [score(monkeypatch, *SPIKES, source="strike", hit_rate=1.0, evasion=e) for e in (0, 200, 1000, 5000)]
    assert all(b.survival["total_hits"] >= a.survival["total_hits"] for a, b in zip(got, got[1:]))
    assert all(b.dps <= a.dps for a, b in zip(got, got[1:])) and got[-1].dps < got[0].dps
    for s in got:
        landed = s.survival["hits"] / s.survival["total_hits"]
        assert float(s.dps - s.community.dps) == pytest.approx(float(s.thorns["per_hit"]) * landed)
    # without Thorns, evasion does not touch the dps; armour and life never do
    assert score(monkeypatch, source="strike", evasion=5000).dps == score(monkeypatch, source="strike", evasion=0).dps
    assert score(monkeypatch, *SPIKES, source="strike", hit_rate=1.0, evasion=0, life=2000).dps == got[0].dps


@pytest.mark.parametrize("stat", sorted((set(H.claims()) | set(T.claims())) - {"body_armour_grants_thorns_damage_+%"}))
def test_every_claimed_stat_changes_a_score_number(monkeypatch, stat):
    value = -35 if "damage_taken_+" in stat else 35
    wording = {**H.WORDING, **T.CONDITION}.get(stat)
    counted = wording is not None and modifiers.is_counted(wording)
    conditions, counts = frozenset([wording] if wording and not counted else []), ((wording, 2),) if counted else ()
    # what the stat needs beside it: Thorns to scale, armour or a source to act on
    base = []
    if stat in T.claims() and stat not in T.RETURN:
        base = [*SPIKES, (T.CRIT_BASE, 1000)]
    if stat == H.NO_BYPASS:
        base = [(H.BYPASS, 40)]
    if stat == "base_fire_hit_damage_taken_%_as_physical_value_negated":
        base = [("base_fire_hit_damage_taken_%_as_physical", 40)]
    seen = False
    for source in ("strike", "projectile", "spell"):
        if stat == T.ANY_HIT and source == "strike":
            continue
        kw = dict(source=source, conditions=conditions, counts=counts, melee=stat in (*T.ON_HIT, T.ON_MELEE_CRIT))
        for es, per_s in ((300, 0.2), (300, 1.0), (3000, 1.0)):
            kw = {**kw, "es": es, "hit_rate": per_s}
            seen = seen or numbers(score(monkeypatch, *base, **kw)) != numbers(score(monkeypatch, *base, (stat, value), **kw))
    assert seen, stat


def test_body_armour_grants_thorns_damage():
    row = ("body_armour_grants_thorns_damage_+%", 50)
    assert thorns(*SPIKES, row).damage == {"physical": (30, 60)}
    assert thorns(*SPIKES, row, body_armour=False).damage == {"physical": (20, 40)}


def test_condition_stats_need_the_condition(monkeypatch):
    stat = "x%_of_armour_applies_to_elemental_damage_while_shapeshifted"
    got = score(monkeypatch, (stat, 50))
    assert numbers(got) == numbers(score(monkeypatch)) and any(s[1] == stat for s in got.skipped)


def test_the_score_reads_a_socketed_core(monkeypatch):
    engine, costs = TS.attack_engine()
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    real = cs.defences
    monkeypatch.setattr(cs, "defences", lambda *a, **k: {**real(*a, **k), "Life": 900, "Armour": 7000})
    enemy = replace(TS.profile(), hit=Hit((("chaos", 100.0),), 400, hit_rate=0.2))
    build = TS.build(nodes=(1,))
    worn = replace(build, items=(*build.items, S.worn("Body Armour", S.BODY, ["IdolPanther"])))
    before = s.score_hit_taken(worn, enemy)
    monkeypatch.setattr(s.gear, "socketables", S.SOC, raising=False)
    after = s.score_hit_taken(worn, enemy)
    # 10% of 7000 armour against 100 chaos: 700 / (700 + 1000) = 41%
    assert before.status == after.status == "scored", (before.reasons, after.reasons)
    assert (before.taken["first"]["chaos"], after.taken["first"]["chaos"]) == (100, 59) and after.survival["hits"] > before.survival["hits"]
