"""One-off ascendancy and keystone rules (#381, opt-in). Synthetic snapshots and stats; expected values are stated in each test."""
import math
import sys
from fractions import Fraction as F
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import client_constants_fixture as cc  # noqa: E402
import test_client_score as tcs  # noqa: E402
from hit4_fixtures import NODES, wear  # noqa: E402

from pob2opt.catalog import ascendancy_rules as R  # noqa: E402
from pob2opt.combat import ascendancy as A, client_rules, defences, incoming as I, modifiers  # noqa: E402
from pob2opt.domain.identity import content_hash  # noqa: E402

RULES = cc.RULES
NUMBERS = {"tailwind": {"movement_speed": 1, "skill_speed": 2, "evasion": 10, "deflect": 1, "maximum": 10},
           "arcane_surge": {"cast_speed": 15, "mana_regeneration": 20}, "jade": {"reduction": 1, "maximum": 10},
           "pain_attunement": {"damage": 20, "enemy_crit_bonus": 50}, "adaptations": 3, "inevitable_less_per_roll": 50, "wildsurge_damage": 50}
SNAP = {"schema": R.SCHEMA, "small_passives": [101], "support_colours": {"r1": "red", "r2": "red", "g1": "green"}, "idols": ["idol"],
        "monster_damage_spread_pct": 20, "numbers": NUMBERS, "sources": {}}


def plan(monkeypatch, stats, items=(), supports=(), counts=None, tags=("Attack",), conditions=frozenset(), distance=None, armour=None, rows=()):
    """A Plan over client stats {stat: value} of node 1, or [(source, stat, value)]."""
    raw = [("passive:1", s, v) for s, v in stats.items()] if isinstance(stats, dict) else list(stats)
    monkeypatch.setattr(modifiers, "collect", lambda *a, **k: modifiers.Collected(list(rows), {}))
    build = NS(nodes=(1,), items=tuple(items), jewels=(), class_name="Monk", ascendancy=None, supports=tuple(supports), skill="s", distance=distance)
    scorer = NS(ascendancy=SNAP, raw_stats=lambda b: raw, passives={}, gear={}, weapons=(), armour=armour, rules=RULES,
                replay=NS(jewel_index=None, skill_tags=lambda s: set(tags)))
    return A.Plan(scorer, build, conditions, counts or {})


def hit(crit=0, bonus=0, rate=1.0, accuracy=1000, **damage):
    return I.Hit(tuple((k, damage[k]) for k in I.TYPES if k in damage), accuracy, crit, bonus, hit_rate=rate)


BODY = {"slot": "Body Armour", "base_id": "b", "mods": []}


# ---------------------------------------------------------------- closed forms

def test_mean_tailwind_stacks():
    # 2 uses a second, a hit every 2 s: stack n from n / 2 s to 2 s, (1.5 + 1 + 0.5 + 0) / 2
    assert A.tailwind_stacks(2, 0.5, 10) == pytest.approx(1.5)
    assert A.tailwind_stacks(2, 0, 10) == 10


def test_concentration_factor_is_the_mean_of_the_hits_that_kill():
    assert A.concentration_factor(40, 30) == 1  # one hit: nothing is missing yet
    # two hits, 30% of the life as Concentration: x + x (1 + 0.4 min(x / 0.3, 1)) = 1 with x > 0.3 gives x = 1 / 2.4
    assert A.concentration_factor(40, 30, 100, 2) == pytest.approx(1.2)
    # as much Concentration as life: x + x (1 + 0.4 x) = 1
    x = (-2 + math.sqrt(4 + 1.6)) / 0.8
    assert A.concentration_factor(40, 100, 100, 2) == pytest.approx(1 / (2 * x))
    assert A.concentration_factor(40, 100, 100, 5) < A.concentration_factor(40, 30, 100, 5) < 1.4


def test_inevitable_crits_are_the_reroll_series():
    p = F(1, 4)
    chance, multiplier = A.inevitable(F(25), F(2), 50)
    assert chance == 100 and float(multiplier) == pytest.approx(float(1 + sum(p * (1 - p) ** k * F(1, 2) ** k for k in range(60))))
    assert A.inevitable(F(0), F(2), 50) == (0, 2) and A.inevitable(F(100), F(2), 50) == (100, 2)


@pytest.mark.parametrize("time, share, spread", [(10, 0.3, False), (2, 0.3, False), (10, 0.25, True), (2, 0.25, True)])
def test_later_damage_matches_a_constant_rate(time, share, spread):
    t = A.later(time, share, 4, spread)
    late = (t * t / 8 if t < 4 else t - 2) if spread else max(t - 4, 0)
    assert (1 - share) * t + share * late == pytest.approx(time)


def test_excess_truncates_per_stat():
    assert [A.excess(v, 50) for v in (5, 1, -5, 8)] == [2, 0, -2, 4]


# ---------------------------------------------------------------- mitigation

def test_ruled_defences_without_rules_change_nothing():
    plain = I.Defences(1000, 200, 3000, 2000, (("fire", 40), ("chaos", 10)), 30)
    h = hit(5, 100, physical=300, fire=200, chaos=50)
    assert I.taken_per_hit(A._ruled(plain), h, rules=RULES) == I.taken_per_hit(plain, h, rules=RULES)


@pytest.mark.parametrize("field", ({"armour_factor": 2}, {"physical_rating": 1}, {"elemental_rating": 1}, {"armour_chaos": 100}, {"physical_cap": 50},
                                   {"order": A.PoolOrder(bypass=10)}))
def test_the_largest_hit_is_refused_with_a_rule_it_does_not_read(field):
    with pytest.raises(ValueError):
        I.max_hit(A._ruled(I.Defences(1000), **field), "physical", rules=RULES)


def test_ruled_armour_ratings_and_caps():
    plain = I.Defences(1000, 0, 1000, 5000)
    h = hit(physical=100, fire=100, chaos=100)

    def got(**f):
        return I.taken_per_hit(A._ruled(plain, **f), h, rules=RULES)
    assert got(armour_factor=2).taken == I.taken_per_hit(I.Defences(1000, 0, 2000, 5000), h, rules=RULES).taken
    assert got(physical_rating=500).taken["physical"] == I.taken_per_hit(I.Defences(1000, 0, 1500, 5000), h, rules=RULES).taken["physical"]
    # an elemental rating reduces fire as the same armour reduces a physical hit; all armour against chaos likewise
    same = I.taken_per_hit(plain, h, rules=RULES).taken["physical"]
    assert got(elemental_rating=1000).taken["fire"] == same and got(armour_chaos=100).taken["chaos"] == same
    assert got(physical_rating=10 ** 6, physical_cap=50).taken["physical"] == 50


def test_enemy_hit_rules(monkeypatch):
    h = hit(20, 100, physical=100)
    p = plan(monkeypatch, {A.UNLUCKY_DAMAGE: 1, A.UNLUCKY_CRIT: 1})
    assert p.enemy_hit(h).reduced_pct == pytest.approx(100 - 100 * (1 - 0.2 / 3)) and p.enemy_hit(h).crit_chance == 4
    assert plan(monkeypatch, {A.PAIN: 1}).enemy_hit(h).crit_bonus == 150
    assert plan(monkeypatch, {A.FALLOFF: 1}, distance=7).enemy_hit(h).accuracy == 550  # half of the way to -90%
    assert plan(monkeypatch, {A.FALLOFF: 1}).enemy_hit(h) == h
    red = {A.NO_CRIT_RED: 1}
    assert plan(monkeypatch, red, supports=(("r1", 1), ("g1", 1))).enemy_hit(h).crit_bonus == 0
    assert plan(monkeypatch, red, supports=(("r1", 1),), counts={"Green Support Gem Socketed": 2}).enemy_hit(h).crit_bonus == 100


def test_body_armour_grants_need_a_normal_body_armour(monkeypatch):
    stats = {A.GRANT_CRIT: 100, "body_armour_grants_x_maximum_life_+%": 15, A.GRANT_AS_FIRE: 25}
    h = hit(20, 100, physical=100)
    p = plan(monkeypatch, stats, items=(BODY,))
    assert p.enemy_hit(h).crit_bonus == 0
    assert [(r["name"], r["kind"], r["value"]) for r in p.defence_rows] == [("Life", "INC", 15)]
    out = p.pools(I.Defences(1000), {"applied": [], "Mana": 0}, h, ())
    assert out.taken_as == (("physical", (("fire", 25),)),)
    for body in ((), ({**BODY, "mods": [{"mod_id": "m", "values": [1]}]},), ({**BODY, "rarity": "Unique"},)):
        q = plan(monkeypatch, stats, items=body)
        assert q.enemy_hit(h) == h and q.defence_rows == [] and q.consumed == []
    assert plan(monkeypatch, {A.NORMAL_ONLY: 1}, items=({**BODY, "rarity": "Magic"},)).refused
    assert not plan(monkeypatch, {A.NORMAL_ONLY: 1}, items=(BODY,)).refused


# ---------------------------------------------------------------- pools

def pools(monkeypatch, stats, defences, h, mana=0, flags=()):
    p = plan(monkeypatch, stats)
    return p, p.pools(defences, {"applied": [], "Mana": mana}, h, flags)


def counted(monkeypatch, stats, defences, h, mana=0):
    """The pools the hits-to-die count uses; the pools other models see stay the real ones."""
    out = pools(monkeypatch, stats, defences, h, mana)[1]
    assert (out.life, out.energy_shield) == (defences.life, defences.energy_shield)
    return out.order.counted(I.Defences(*(getattr(defences, k) for k in ("life", "energy_shield"))), h, RULES)


def test_damage_taken_from_mana_before_life(monkeypatch):
    h = hit(physical=100, fire=100)
    d = I.Defences(1000)
    assert counted(monkeypatch, {A.MANA_FIRST: 20}, d, h, 2000).life == 1250  # 1000 / 0.8, Mana is not used up
    assert counted(monkeypatch, {A.MANA_FIRST: 20}, d, h, 100).life == 1100  # Mana is used up
    # all fire damage from Mana: half of this hit
    assert counted(monkeypatch, {A.MANA_FIRST_ELEMENTAL: 100}, d, h, 5000).life == 2000
    assert counted(monkeypatch, {A.MANA_WHILE_HIGHER: 1}, d, h, 700).life == 1700


def test_energy_shield_order_rules(monkeypatch):
    h = hit(physical=100)
    d = I.Defences(100, 1950)
    assert counted(monkeypatch, {A.ETERNAL: 1}, d, h).energy_shield == 2000  # the 20th hit's rest is lost
    # 10% bypasses: 100 Life lasts 1000 damage, 900 of it from Energy Shield
    assert counted(monkeypatch, {A.BYPASS: 10}, d, h).energy_shield == 900
    assert counted(monkeypatch, {A.BYPASS: 10}, I.Defences(1000, 500), h).energy_shield == 500
    assert counted(monkeypatch, {A.BYPASS: 10, A.ETERNAL: 1}, I.Defences(100, 1800), h).energy_shield == 2000


def test_energy_shield_counts_as_armour_at_its_mean(monkeypatch):
    _, out = pools(monkeypatch, {A.SHIELD_ARMOUR: 60}, I.Defences(1000, 1000), hit(physical=100))
    assert out.physical_rating == 150  # 60% of a mean of 500 over half of the pool


def test_adaptations_and_jade(monkeypatch):
    base = {A.ADAPT: -10, A.ADAPT_GAIN: 1, A.ADAPT_MAX: 3, A.ELEMENTAL_TAKEN: -10}
    h = hit(cold=200, fire=100)
    _, out = pools(monkeypatch, base, I.Defences(1000), h)
    assert dict(out.taken) == pytest.approx({"cold": 0.9 * 0.7, "fire": 0.9, "lightning": 0.9})
    _, out = pools(monkeypatch, {**base, A.ADAPT_DOUBLE: 1, A.ADAPT_TIME: 5000}, I.Defences(1000), hit(rate=0.45, cold=200))
    assert dict(out.taken)["cold"] == pytest.approx(0.9 * (1 - 0.2 * 2.25))  # 0.45 hits a second for 5 s, 20% each


def test_the_shaman_damage_taken_counts_once_beside_the_defence_stats(monkeypatch):
    p = plan(monkeypatch, {A.ELEMENTAL_TAKEN: -20})
    source = p.raw[A.ELEMENTAL_TAKEN][0][0]
    p.names[source, A.ELEMENTAL_TAKEN] = {"text:elemental_damage_taken"}
    before = I.mitigated(I.Defences(1000), taken=(("fire", 0.8),))
    read = {"applied": [(source, "text:elemental_damage_taken", "MORE", -20)], "Mana": 0}
    assert p.pools(before, read, hit(fire=100), ()).taken == before.taken
    assert dict(p.pools(I.Defences(1000), {"applied": [], "Mana": 0}, hit(fire=100), ()).taken)["fire"] == pytest.approx(0.8)


def test_jade_is_declared_or_assumed_at_its_maximum(monkeypatch):
    stats = {A.JADE: 1, A.JADE_MAX: 10}
    for counts, stacks in (({}, 10), ({"Jade": 4}, 4), ({"Jade": 0}, 0), ({"Jade": 50}, 10)):
        p = plan(monkeypatch, stats, counts=counts)
        out = p.pools(I.Defences(1000), {"applied": [], "Mana": 0}, hit(physical=100), ())
        assert out.reduction == stacks == p.report["jade_stacks"]
        assert ("jade" in p.report.get("assumptions", {})) == (not counts)


def test_delayed_damage_moves_the_time_to_death():
    h, d = hit(physical=100), I.Defences(1000)
    base = I.survival(d, h, 100, rules=RULES)
    t = base.time_to_death

    def got(d=d, window=100, **order):
        return A.PoolOrder(**order).survival(d, h, window, RULES)
    assert got() == base
    out = got(now=0.7, after=0.3)  # 30% later: the same total, 4 s x 30% more time
    assert out.time_to_death == pytest.approx(t + 1.2) and out.ehp == pytest.approx(base.ehp * (t + 1.2) / t)
    assert got(spread=0.25).time_to_death == pytest.approx(t + 0.5)
    assert not got(window=t + 0.4, spread=0.25).dies_before and got(window=t + 0.6, spread=0.25).dies_before
    # half of the pool is Energy Shield: only the loss of Life is spread
    both = I.Defences(1000, 1000)
    assert got(both, spread=0.25).time_to_death == pytest.approx(I.survival(both, h, 100, rules=RULES).time_to_death + 0.5)


def test_one_side_of_a_node_is_not_scored(monkeypatch):
    raw = [("passive:1", A.BYPASS, 10), ("passive:1", A.SIDED[A.BYPASS], 5), ("passive:2", A.BYPASS, 20)]
    p = plan(monkeypatch, raw)
    assert p.order({"Mana": 0}).bypass == 20 and p.consumed == [("passive:2", A.BYPASS, 20)]


def test_a_row_the_score_applies_is_not_added_again(monkeypatch):
    stat = "body_armour_grants_x_maximum_life_+%"

    def rows(requires, **kw):
        lex = [{"source": "passive:1", "stat": stat, "name": "Life", "kind": "INC", "value": 15, "requires": requires}]
        return [r["value"] for r in plan(monkeypatch, {stat: 15}, items=(BODY,), rows=lex, **kw).defence_rows]
    assert rows(("for Body Armour",)) == [15] and rows(("for Body Armour",), conditions=frozenset({"for Body Armour"})) == []
    assert rows(("per Thing",)) == [15] and rows(("per Thing",), counts={"per Thing": 1}) == []


def test_reserved_life(monkeypatch):
    assert plan(monkeypatch, {A.RESERVED_LIFE: 33}).usable_life(1000) == 670
    assert plan(monkeypatch, [("passive:1", A.RESERVED_LIFE, 66), ("passive:2", A.RESERVED_LIFE, 66)]).usable_life(1000) == 1


# ---------------------------------------------------------------- defence totals

def test_slot_rules(monkeypatch):
    p = plan(monkeypatch, {A.BODY_ARMOUR: 50, A.EVASION_DOUBLED: 1, A.EVASION_HALVED: 1, A.BODY_ES_LIFE: 100})
    assert p.slot("Armour", "Body Armour", 101) == 151.5 and p.slot("Armour", "Helmet", 100) == 100
    assert p.slot("Evasion", "Body Armour", 100) == 50 and p.slot("Evasion", "Gloves", 100) == 200
    p.slot("EnergyShield", "Body Armour", 300)
    assert p.focus_shield() == 0
    assert p.base_life() == 300


def test_resistance_rules(monkeypatch):
    fire = {"name": "FireResist", "kind": "BASE", "stat": "base_fire_damage_resistance_%", "value": 45}
    both = [{"name": n, "kind": "BASE", "stat": "fire_and_cold_damage_resistance_%", "value": 20} for n in ("FireResist", "ColdResist")]
    top = {"name": "FireResistMax", "kind": "BASE", "stat": "base_maximum_fire_damage_resistance_%", "value": 3}
    p = plan(monkeypatch, {A.FIRE_SHARE: 50, A.FIRE_MAX: 1})
    sums = {("ColdResist", "BASE"): 20}
    p.resistances(sums, [fire, *both, top])
    assert sums == {("ColdResist", "BASE"): 42, ("LightningResist", "BASE"): 22, ("ColdResistMax", "BASE"): 3, ("LightningResistMax", "BASE"): 3}
    assert plan(monkeypatch, {A.DOUBLE_CHAOS: 1}).resist_total("Chaos", 30) == 60
    p = plan(monkeypatch, {"maximum_fire_resistance_+1_per_X_corresponding_support": 3}, supports=(("r1", 1), ("r2", 1)),
             counts={"Red Support Gem Socketed": 7, "per Frenzy Charge": 2})
    sums = {}
    p.resistances(sums, [])
    assert sums == {("FireResistMax", "BASE"): 2} and p.counts == {"per Frenzy Charge": 2}


def test_per_augment_resistance_skips_idols(monkeypatch):
    p = plan(monkeypatch, {A.PER_AUGMENT: -4}, items=({**BODY, "soul_cores": ["rune", "idol", "core"]},))
    assert [(r["name"], r["value"]) for r in p.defence_rows] == [("ElementalResist", -8)]


def test_effect_multipliers_add_the_excess_of_each_row(monkeypatch):
    def r(source, name, value, kind="INC"):
        return {"source": source, "stat": name, "name": name, "kind": kind, "value": value}
    rows = [r("passive:101", "Life", 5), r("passive:7", "Life", 5), r("item:Ring 1:m", "Life", 40, "BASE"), r("jewel:1:m", "Armour", 7),
            r("item:Jewel 1:m", "Armour", 7), r("passive:101", "flag", 1, "FLAG")]
    p = plan(monkeypatch, {A.SMALL: 50, A.JEWELLERY: 25, A.PHYLACTERY: 100}, rows=rows)
    assert [(x["source"], x["value"]) for x in p.defence_rows] == [
        ("ascendancy:passive:101", 2), ("ascendancy:item:Ring 1:m", 10), ("ascendancy:jewel:1:m", 7), ("ascendancy:item:Jewel 1:m", 7)]
    raw = [("passive:1", A.SMALL, 50), ("passive:101", "maximum_life_+%", 5), ("passive:7", "maximum_life_+%", 5)]
    assert A.scaled_raw(SNAP, raw, (), None) == [("ascendancy:passive:101", "maximum_life_+%", 2)]
    assert A.scaled_raw(SNAP, raw[1:], (), None) == []


# ---------------------------------------------------------------- the whole score

def scored(monkeypatch, stats, on=True, window=10.0, **kw):
    monkeypatch.setattr(tcs, "NODES", (*NODES, (50, list(stats.items()))))
    s = tcs.scorer()
    if on:
        s.ascendancy = SNAP
    return s.score(tcs.build(nodes=(50,), **kw), tcs.profile(window=window))


def test_no_snapshot_changes_nothing_and_an_empty_plan_keeps_the_numbers(monkeypatch):
    off, on = (scored(monkeypatch, {"damage_+%": 10}, on=x) for x in (False, True))
    assert "ascendancy" not in off.survival and on.survival.pop("ascendancy") == {"stats": []}
    assert (off.dps, off.survival, off.coverage, off.applied) == (on.dps, on.survival, on.coverage, on.applied)


def test_a_consumed_stat_is_one_applied_unit(monkeypatch):
    stats = {A.UNLUCKY_DAMAGE: 1, "damage_+%": 10}
    off, on = (scored(monkeypatch, stats, on=x) for x in (False, True))
    assert (off.coverage, on.coverage) == (F(1, 2), 1)
    assert on.survival["ehp"] > off.survival["ehp"] and on.dps == off.dps
    assert not any(a[0].startswith(A.MARK) for a in on.applied)


def test_excess_hit_chance_adds_critical_chance(monkeypatch):
    # no enemy evasion: 125% to hit, 25 x 25% = 6.25 percent points on the bow's base
    s = {A.EXCESS_CRIT: 25}
    monkeypatch.setattr(tcs, "NODES", (*NODES, (50, list(s.items()))))
    sc = tcs.scorer()
    b = tcs.build(nodes=(50,))
    probe = [{}, {}]
    sc._score(b, tcs.bare(), probe[0])
    sc.ascendancy = SNAP
    sc._score(b, tcs.bare(), probe[1])
    assert probe[1]["crit_pct"] - probe[0]["crit_pct"] == pytest.approx(6.25)


def test_weapon_accuracy_becomes_flat_physical(monkeypatch):
    items = (wear("Weapon 1", "bow1", ("Acc", [20])),)
    off, on = (scored(monkeypatch, {A.WEAPON_ACCURACY: 25}, on=x, items=items) for x in (False, True))
    assert on.dps > off.dps and on.coverage > off.coverage


def test_inevitable_and_concentration_multiply_the_hit(monkeypatch):
    stats = {A.FOCUS_MORE: 40, A.FOCUS_LIFE: 30, A.FOCUS_DRAIN: 100}
    declared = {"counts": {"Hits to Kill": 4}}
    monkeypatch.setattr(tcs, "profile", lambda window=10.0, real=tcs.profile: tcs.cs.EnemyProfile("bare", tcs.Enemy(), real().hit, window))
    off, on, silent = (scored(monkeypatch, stats, on=x, **kw) for x, kw in ((False, declared), (True, declared), (True, {})))
    assert float(on.dps / off.dps) == pytest.approx(A.concentration_factor(40, 30, 100, 4), rel=1e-5)
    assert silent.dps == off.dps and silent.coverage == off.coverage < on.coverage  # not declared, not read
    off, on = (scored(monkeypatch, {A.INEVITABLE: -50}, on=x) for x in (False, True))
    assert on.dps > off.dps


def test_a_focus_effect_adds_to_the_increases_of_energy_shield(monkeypatch):
    # Focus of 92 Energy Shield, 200% increased Energy Shield, 50% effect: 92 x (1 + 2 + 0.5)
    p = plan(monkeypatch, {A.FOCUS: 50}, items=({"slot": "Weapon 2", "base_id": "f", "mods": []},))
    monkeypatch.setattr(p, "_is_focus", lambda: True)
    assert p.slot("EnergyShield", "Weapon 2", 92) == 92
    sums = {("EnergyShield", "INC"): 200}
    assert defences._pool(sums, ("EnergyShield",), 0, 0, 0, (92,), added=p.focus_shield()) == 322


def test_the_evade_cap_beside_doubled_armour_applies_once_with_the_opt_in():
    def got():
        return modifiers.Collected([{"source": "passive:1", "stat": s, "name": s, "kind": "FLAG", "value": 1, "requires": ()}
                                    for s in (client_rules.EVADE_50, client_rules.DOUBLE_ARMOUR)], {})
    assert client_rules.rolls(got(), frozenset(), frozenset())[0] == {}
    g = got()
    assert client_rules.rolls(g, frozenset(), frozenset(), doubled_armour_read=True)[0] == {"evade_cap": 50}
    assert client_rules.EVADE_50 not in A._KNOWN and [x["name"] for x in g.rows] == [client_rules.DOUBLE_ARMOUR]


def test_the_assumptions_are_in_the_score(monkeypatch):
    got = scored(monkeypatch, {A.JADE: 1, A.JADE_MAX: 10, A.UNLUCKY_DAMAGE: 1}).survival["ascendancy"]
    assert set(got["assumptions"]) == {"jade", "unlucky_damage"} and got["jade_stacks"] == 10
    got = scored(monkeypatch, {A.JADE: 1, A.JADE_MAX: 10}, counts={"Jade": 3}).survival["ascendancy"]
    assert "assumptions" not in got and got["jade_stacks"] == 3


@pytest.mark.parametrize("stats", ({A.BYPASS: 90}, {A.MANA_FIRST: 20}, {A.BYPASS: 90, A.MANA_FIRST: 20}))
def test_with_the_damage_over_time_opt_in_no_pool_counts_twice(monkeypatch, stats):
    """The hits-to-die count reads the order of the pools; the timeline of #392 runs on the real pools and reads the stats itself."""
    import test_dot_taken as td
    source, b = td.m.Scenario(sources=(td.m.Source("caustic_ground", 100),)), td.build(nodes=(19, 21, 60))
    sc = td.scorer(monkeypatch, nodes=(*td.NODES, (60, list(stats.items()))))
    off, plain = sc.score_dot_taken(b, td.bare(), source), sc.score(b, td.bare())
    sc.ascendancy = SNAP
    on, alone = sc.score_dot_taken(b, td.bare(), source), sc.score(b, td.bare())
    assert (on.without_hits, on.survival, on.net) == (off.without_hits, off.survival, off.net)
    assert on.community.digest == alone.digest and set(alone.survival["ascendancy"]["stats"]) == set(stats)
    assert all(alone.survival[k] == plain.survival[k] for k in ("life", "energy_shield"))
    assert alone.survival["ehp"] != plain.survival["ehp"]


# ---------------------------------------------------------------- claims and snapshot

def test_claims_are_disjoint_and_known():
    m, d, p = set(A.claims()), set(A.declared_claims()), set(A.partial_claims())
    assert not m & d and not (m | d) & p and (m | d | p) - {A.GATE} == set(A.VOCAB) == A._KNOWN
    assert A.GATE in p and A.GATE not in A._KNOWN  # read by `modifiers.collect`, not by a plan


def test_the_phylactery_scales_a_folded_jewel_once():
    rows = [("passive:7", A.PHYLACTERY, 50), ("passive:7", "damage_+%", 10), ("passive:8", "damage_+%", 10)]
    assert A.scaled_raw({"small_passives": []}, rows, (), None) == [(A.MARK + "passive:7", "damage_+%", 5)]
    rows[1] = ("jewel:7:x", "damage_+%", 10)
    assert A.scaled_raw({"small_passives": []}, rows, (), None) == [(A.MARK + "jewel:7:x", "damage_+%", 5)]
    own = [("passive:7", s, 1000) for s in A.PHYLACTERY_OWN]
    assert A.scaled_raw({"small_passives": []}, rows[:1] + own, (), None) == []


def test_the_claim_of_a_unit():
    own, other = ("modeled", A.READER, ""), ("modeled", "another reader", "")
    assert A.unit_claim(*own, "item:x", (A.BYPASS,)) == own
    assert A.unit_claim(*own, "soulcore:x")[0] == "partial" and A.unit_claim(*other, "soulcore:x") == other
    assert all(A.unit_claim(*own, m + "x")[0] == "missing" for m in A.REFUSED_MODS)
    assert A.unit_claim(*own, "", (A.BYPASS, A.SIDED[A.BYPASS]))[0] == "missing"


def popups():
    text = {
        "Tailwind": "x 1% increased movement speed, 2% increased [SkillSpeed|Skill Speed], 10% increased [Evasion] Rating and prevents 1% of "
                    "Damage from x per stack. Maximum 10 stacks. x Lose all Tailwind stacks when [Hit]",
        "ArcaneSurge": "x grants 15% increased Cast Speed and 20% more Mana Regeneration Rate.",
        "Jade": "x grants 1% additional Physical Damage Reduction per stack. Maximum of 10 Jade stacks.",
        "PainAttunement": "Deal 20% more Damage for 8 seconds when you are x Hits against you have 50% more [CriticalDamageBonus|x]",
        "Adaptation": "x you can have 3 Adaptations at a time, and Adaptations do not have a duration.",
        "InevitableCriticalHits": "x 50% less [CriticalDamageBonus|Critical Damage Bonus] for each time x",
        "KeystoneWildsurgeIncantation": "[Storm|Storm] and [Plant|Plant] [Spell|Spells] deal 50% more damage",
        "Lucky": "x rolled twice and the better result used", "Unlucky": "x rolled twice and the worse result used"}
    return [{"Id": k, "Definition": v} for k, v in text.items()]


def tables():
    def node(g, **kw):
        return {"PassiveSkillGraphId": g, "Stats": [0], "IsKeystone": False, "IsNotable": False, "IsJustIcon": False, "IsJewelSocket": False,
                "Ascendancy": None, "IsAttribute": False, **kw}

    def gem(colour, effect, s=0, d=0, i=0):
        return {"GemColour": colour, "GemEffects": [effect], "StrengthRequirementPercent": s, "DexterityRequirementPercent": d,
                "IntelligenceRequirementPercent": i}
    return {"Stats": [{"Id": s} for s in A.VOCAB], "KeywordPopups": popups(),
            "PassiveSkills": [node(1), node(2, IsNotable=True), node(3, IsAttribute=True), node(4, Ascendancy=0), node(5, IsKeystone=True), node(6, Stats=[])],
            "SkillGems": [gem(1, 0, s=100), gem(3, 1, i=100), gem(4, 2), gem(1, 3, s=100)],
            "GemEffects": [{"GrantedEffect": n} for n in range(4)],
            "GrantedEffects": [{"Id": x, "IsSupport": x != "active"} for x in ("a", "b", "c", "active")],
            "SoulCores": [{"BaseItemType": 0, "Type": 0}, {"BaseItemType": 1, "Type": 1}], "SoulCoreTypes": [{"Id": "Rune"}, {"Id": "Idol"}],
            "BaseItemTypes": [{"Id": "rune"}, {"Id": "idol"}], "MonsterTypes": [{"DamageSpread": x} for x in (20, 20, 0)]}


def test_snapshot_projection_and_load():
    snap = R.build(tables(), A.VOCAB)
    assert (snap["small_passives"], snap["support_colours"], snap["idols"]) == ([1], {"a": "red", "b": "blue"}, ["idol"])
    assert snap["monster_damage_spread_pct"] == 20 and snap["numbers"] == NUMBERS
    assert R.load(snap, content_hash(snap)) is snap
    with pytest.raises(ValueError):
        R.load(snap, "0" * 64)
    with pytest.raises(ValueError):
        R.build(tables(), ("not_a_stat",))
    bad = tables()
    bad["SkillGems"][0]["StrengthRequirementPercent"], bad["SkillGems"][0]["DexterityRequirementPercent"] = 0, 100
    with pytest.raises(ValueError):
        R.build(bad)
    bad = tables()
    bad["KeywordPopups"][2]["Definition"] = "Jade is green."
    with pytest.raises(ValueError):
        R.build(bad)
