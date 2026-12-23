"""Projectile flight by the client's order (#361, opt-in): `combat.projectile_flight` and the flight path of `score_delivery`."""
import sys
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_delivery import SNAP, geo, line, rows, scorer  # noqa: E402
from test_client_score import build, profile  # noqa: E402

from pob2opt.catalog import action_stats  # noqa: E402
from pob2opt.combat import delivery  # noqa: E402
from pob2opt.combat import projectile_flight as pf  # noqa: E402

ORDER = ("a", "b", "c", "d")
ALL = {t: tuple(x for x in ORDER if x != t) for t in ORDER}


def fly(count=1, shotgun=False, order=ORDER, near=frozenset(), **kw):
    return pf.fly(order, near, ALL, pf.Budget(**kw), count, shotgun)


def run(g, *pairs, places=None, types=(), **kw):
    return pf.evaluate(SNAP, g, "fire", 1, 1, (), rows(*pairs), types, pf.Scenario(places or line(4, 20), **kw))


def test_projectiles_without_shotgun_share_a_hit_record():
    assert fly(1) == {"a": 1}
    assert fly(3) == {"a": 1, "b": 1, "c": 1}
    assert fly(9) == {t: 1 for t in ORDER}


def test_shotgun_projectiles_are_independent_and_carry_their_own_pierce():
    assert fly(3, True) == {"a": 3}
    assert fly(3, True, pierce=1) == {"a": 3, "b": 3}
    assert fly(3, True, chains=2) == {"a": 3, "b": 3, "c": 3}


def test_fork_comes_after_pierce_and_before_chain():
    # pierce a, fork on b into two: one hits c, one hits d
    assert fly(1, pierce=1, forks=1) == {"a": 1, "b": 1, "c": 1, "d": 1}
    # the halves of a shotgun skill copy the record, so both can hit the next target
    assert fly(1, True, forks=1) == {"a": 1, "b": 2}
    assert fly(1, True, forks=1, chains=1) == {"a": 1, "b": 2, "c": 2}


def test_the_extra_fork_projectile_is_rolled_at_each_fork():
    # two shotgun projectiles fork apart: each fork adds half a projectile
    assert fly(2, True, forks=1, fork_extra=F(1, 2)) == {"a": 2, "b": 5}
    # two forks in sequence: 2.5 halves, then 2.5 each
    assert fly(1, True, forks=2, fork_extra=F(1, 2)) == {"a": 1, "b": F(5, 2), "c": F(25, 4)}


def test_split_comes_first_and_happens_once():
    assert fly(1, split=2) == {"a": 1, "b": 1, "c": 1}
    assert fly(1, split=2, pierce=1) == {"a": 1, "b": 1, "c": 1, "d": 1}
    assert pf.fly(("a", "b"), frozenset(), {"a": (), "b": ()}, pf.Budget(split=3, pierce=5), 1, False) == {"a": 1}


def test_a_returning_projectile_skips_its_last_target_and_uses_the_rest_of_its_pierce():
    assert fly(1, returns=F(1)) == {"a": 1}
    # pierces a, ends on b, returns with no pierce left and hits a
    assert fly(1, pierce=1, returns=F(1)) == {"a": 2, "b": 1}
    # ends on c: the way back stops at b without pierce, crosses everything with the returning rule
    assert fly(1, pierce=2, returns=F(1)) == {"a": 1, "b": 2, "c": 1}
    assert fly(1, pierce=2, returns=F(1), return_always_pierce=True) == {"a": 2, "b": 2, "c": 1}
    # it passed every target: the last one is hit again as well
    assert fly(1, always=True, returns=F(1)) == {t: 2 for t in ORDER}
    assert fly(1, pierce=1, returns=F(1, 4)) == {"a": F(5, 4), "b": 1}


def test_return_after_a_number_of_pierced_targets():
    assert fly(1, pierce=2, after=2) == {"a": 1, "b": 2, "c": 1}
    assert fly(1, pierce=1, after=2) == {"a": 1, "b": 1}


def test_a_shared_record_also_shares_the_return_list():
    assert fly(2, always=True, returns=F(1)) == {t: 2 for t in ORDER}
    assert fly(2, True, always=True, returns=F(1)) == {t: 4 for t in ORDER}


def test_a_projectile_whose_targets_are_all_hit_flies_over_them_and_can_return():
    one = lambda n: pf.fly(("a",), frozenset(), {}, pf.Budget(pierce=1, returns=F(1, 2)), n, False)["a"]
    assert [one(n) for n in (1, 3, 8)] == [F(3, 2), 1 + 1 - F(1, 2) ** 3, 1 + 1 - F(1, 2) ** 8]  # one roll to return per projectile
    # the second projectile flies over a, ends on b and returns over a; the first ended on a, so the shared return list holds it
    assert fly(2, returns=F(1)) == {"a": 1, "b": 1}
    # with a pierce each: the first ends on b, the second flies over both, ends on d and returns over c
    assert fly(2, pierce=1, returns=F(1)) == {"a": 2, "b": 1, "c": 2, "d": 1}


def test_the_close_range_pierce_and_the_chance_not_to_pierce():
    b = pf.Budget(near=F(1, 2))
    assert pf.fly(ORDER, frozenset("a"), ALL, b, 1, False) == {"a": 1, "b": F(1, 2)}
    assert fly(1, always=True, not_pierce=F(1, 2)) == {"a": 1, "b": F(1, 2), "c": F(1, 4), "d": F(1, 8)}


def test_the_projectile_count_is_bounded():
    with pytest.raises(ValueError, match="more than"):
        fly(41)


# ---- stats and scenario ---------------------------------------------------------------------------------------------------------

def test_evaluate_reads_the_flight_stats():
    g = geo({})
    got = run(g, ("projectile_number_to_split", 2))
    assert got["hits"] == {"primary": 1, "total": 3} and got["expected"]["split"] == 2
    assert run(g, ("projectile_number_to_split", 2), ("projectiles_cannot_split", 1))["hits"]["total"] == 1
    back = run(g, ("projectile_base_number_of_targets_to_pierce", 1), ("projectile_return_%_chance", 50))
    assert back["hits"] == {"primary": F(3, 2), "total": F(5, 2)}
    assert run(g, ("projectile_base_number_of_targets_to_pierce", 1), ("projectiles_return", 1), ("projectiles_cannot_return", 1))["hits"]["primary"] == 1


def test_attack_only_return_stats_are_skipped_on_a_spell():
    g = geo({}, types=("Spell", "Projectile"))
    got = run(g, ("attack_projectiles_return", 1))
    assert got["skipped"] == (("declared", "attack_projectiles_return", 1, "attacks only"),)


def test_a_stat_that_changes_nothing_is_not_counted_read():
    got = run(geo({}), ("returning_projectiles_always_pierce", 1), ("projectile_chance_to_chain_1_extra_time_from_terrain_%", 40))
    assert not got["consumed"] and len(got["skipped"]) == 2


def test_missing_projectiles_chain_from_terrain():
    g = geo({"base_number_of_projectiles": 3})
    pair = ("projectile_chance_to_chain_1_extra_time_from_terrain_%", 50)
    assert run(g, pair, connecting=1)["hits"]["total"] == 1
    # two of the three miss, each connects half the time: 1 + 1 expected targets
    assert run(g, pair, connecting=1, misses_meet_terrain=True)["hits"]["total"] == 2
    assert run(g, connecting=0)["hits"]["total"] == 0


def test_it_agrees_with_the_ceiling_model_without_flight_stats():
    for pairs in ((), (("number_of_additional_projectiles", 2),), (("number_of_chains", 2),), (("projectile_base_number_of_targets_to_pierce", 3),),
                  (("projectile_chance_to_fork_%", 40),)):
        old = delivery.evaluate(SNAP, geo({}), "fire", 1, 1, (), rows(*pairs), (), delivery.Scenario(line(6)))
        assert run(geo({}), *pairs, places=line(6))["hits"] == {k: old["hits"][k] for k in ("primary", "total")}


def test_scenario_and_flag_refusals():
    for kw in ({"mode": "area"}, {"chain_range_units": 5}, {"connecting": -1}):
        with pytest.raises(ValueError):
            pf.Scenario(line(1), **kw)
    with pytest.raises(ValueError, match="needs a projectile skill"):
        run(geo({}, types=("Attack",)))
    with pytest.raises(ValueError, match="splitting instead"):
        run(geo({}), ("modifiers_to_number_of_projectiles_instead_apply_to_splitting", 1))


def test_a_plain_delivery_scenario_becomes_a_flight_for_a_contact_use_of_a_projectile_skill():
    plain = delivery.Scenario(line(2), stats=(("declared", "projectiles_return", 1),))
    got = pf.of(plain, {"Projectile"})
    assert isinstance(got, pf.Scenario) and (got.places, got.stats, got.connecting) == (plain.places, plain.stats, None)
    assert pf.of(plain, {"Spell"}) is None and pf.of(delivery.Scenario(line(2), mode="area"), {"Projectile"}) is None
    assert pf.of(delivery.Scenario(line(2), chain_range_units=60), {"Projectile"}) is None


def test_a_use_of_one_projectile_leaves_the_others_out():
    more = rows(("number_of_additional_projectiles", 2))
    got = [pf.evaluate(SNAP, geo({}), "fire", 1, 1, (), more, (), pf.Scenario(line(6)), single=one) for one in (False, True)]
    assert [g["expected"]["projectiles"] for g in got] == [3, 1] and [g["hits"]["total"] for g in got] == [3, 1]


# ---- the scorer ----------------------------------------------------------------------------------------------------------------

def actions(skill=None, support=None):
    e = {}
    if skill:
        e["fire"] = {"support": False, "parts": {"1": {"constants": skill, "levels": {}}}}
    return {"schema": action_stats.SCHEMA, "effects": e, "rules": {}, "stats": []}


def test_score_delivery_with_a_flight_scenario_names_its_rule_and_reads_skill_stats():
    s = scorer()
    plain = s.score_delivery(build(), profile(), delivery.Scenario(line(3, 20)))
    with pytest.raises(ValueError, match="action stats"):
        s.score_delivery(build(), profile(), pf.Scenario(line(3, 20)))
    s.actions = actions({"projectile_number_to_split": 2})
    got = s.score_delivery(build(), profile(), pf.Scenario(line(3, 20)))
    assert got.status == "scored", got.reasons
    assert got.rule == plain.rule + "+flight" and got.hits["total"] == 3 and got.total_dps == 3 * got.community.dps
    assert ("skill:fire", "projectile_number_to_split", 2) in got.consumed
    assert s.score_delivery(build(), profile(), delivery.Scenario(line(3, 20))) == plain


def test_action_stat_rows_merge_the_primary_part_and_the_supports():
    snap = {"effects": {"x": {"parts": {"1": {"constants": {"a": 1, "b": 2}, "levels": {"3": {"b": 5}}}, "2": {"constants": {"a": 9}, "levels": {}}}},
                        "sup": {"parts": {"1": {"constants": {"c": 7}, "levels": {}}}}}}
    assert action_stats.rows(snap, "x", 3, 1) == [("skill:x", "a", 1), ("skill:x", "b", 5)]
    assert action_stats.rows(snap, "x", 1, 2, (("sup", 1),)) == [("skill:x", "a", 9), ("skill:x", "b", 2), ("support:sup", "c", 7)]


def test_the_flight_claims_are_partial_and_do_not_shadow_the_delivery_claims():
    claims = pf.partial_claims()
    assert set(claims) == set(pf.STATS) and all(pf.REASON == why for _, why in claims.values())
    assert set(pf.STATS) <= set(action_stats.STATS) | {pf.NEAR, pf.TERRAIN}
    assert not set(claims) & set(delivery.partial_claims())
