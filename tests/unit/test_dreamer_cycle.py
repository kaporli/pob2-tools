"""Dreamer's Wrath diagnostic cycle: hand-computed timelines."""

from __future__ import annotations

import json

import pytest

from pob2opt.combat.dreamer import simulate

BASE = dict(attack_rate=2.0, hit_chance=1.0, contacts=1.0, decay_per_hit=10.0,
            damage_per_decay=3.0, mana=100.0, regen=0.0, attack_cost=0.0,
            pop_seconds=1.0, pop_cost=0.0, attacks_per_pop=2, seconds=4.0)


def run(**over):
    return simulate(**{**BASE, **over})


def test_pop_consumes_all_decay_and_horizon_is_exclusive():
    # Attacks land at 0.5 and 1.0, pop lands at 2.0 (20 Decay -> 60).
    # Attacks at 2.5 and 3.0; the second pop lands at 4.0 == horizon: not counted.
    r = run()
    assert r["attacks"] == 4
    assert r["pops"] == 1
    assert r["damage"] == pytest.approx(60.0)
    assert r["dps"] == pytest.approx(15.0)
    assert r["remaining_decay"] == pytest.approx(20.0)
    assert r["wait_seconds"] == 0.0


def test_pop_inside_horizon_counts():
    r = run(seconds=4.000001)
    assert r["pops"] == 2
    assert r["damage"] == pytest.approx(120.0)
    assert r["remaining_decay"] == 0.0


def test_attrition_ramps_at_impact_and_stops_at_cap():
    # Impacts at 2, 4 and 6 seconds.
    r = run(seconds=6.01, attrition_cap=2)
    assert r["damage"] == pytest.approx(60 * (1.01 + 1.02 + 1.02))


def test_manual_curse_consumes_time_mana_and_preserves_stacks():
    curse = {"ManaCost": 60, "Time": 0.5, "Duration": 3.5}
    r = run(seconds=9, curse=curse, trace=True)
    assert [e["t"] for e in r["trace"] if e["event"] == "curse"] == [1.5]
    assert [e["t"] for e in r["trace"] if e["event"] == "pop"] == [2.5, 4.5]
    assert r["remaining_decay"] == 20
    assert r["damage"] == 120
    with pytest.raises(ValueError):
        run(curse={**curse, "Duration": 1})


def test_hit_chance_and_contacts_scale_decay():
    r = run(hit_chance=0.5, contacts=3.0, decay_per_hit=2.0, damage_per_decay=1.0)
    assert r["damage"] == pytest.approx(6.0)  # 2 attacks x 3 expected Decay
    assert r["remaining_decay"] == pytest.approx(6.0)


def test_waits_for_regen():
    # Attack at 0 empties mana, lands 0.5; pop 0.5 -> 1.0 with 4 mana.
    # Next attack needs 10: waits 1.5 s to 2.5, lands at 3.0 == horizon.
    r = run(mana=10.0, regen=4.0, attack_cost=10.0, pop_seconds=0.5, attacks_per_pop=1,
            damage_per_decay=5.0, decay_per_hit=1.0, seconds=3.0, trace=True)
    assert r["wait_seconds"] == pytest.approx(1.5)
    assert (r["attacks"], r["pops"]) == (1, 1)
    assert r["damage"] == pytest.approx(5.0)
    starts = [e["t"] for e in r["trace"] if e["event"] == "start" and e["action"] == "attack"]
    assert starts == pytest.approx([0.0, 2.5])


def test_zero_regen_runs_dry_without_error():
    # Attacks at 0 and 1.0 leave 5 mana; at 2.0 the attack is never affordable.
    r = run(mana=25.0, attack_cost=10.0, pop_seconds=0.5, attacks_per_pop=1, seconds=5.0)
    assert (r["attacks"], r["pops"]) == (2, 2)
    assert r["wait_seconds"] == pytest.approx(3.0)


def test_cost_above_pool_starves_from_start():
    r = run(mana=5.0, regen=10.0, attack_cost=6.0)
    assert r["attacks"] == 0 and r["damage"] == 0.0
    assert r["wait_seconds"] == pytest.approx(4.0)


def test_pop_cost_is_paid():
    # Pop costs the whole pool with no regen: pop 1.0 -> 2.0, free attacks
    # land at 2.5 and 3.0, the second pop is starved from 3.0.
    r = run(mana=10.0, pop_cost=10.0)
    assert (r["attacks"], r["pops"]) == (4, 1)
    assert r["wait_seconds"] == pytest.approx(1.0)


@pytest.mark.parametrize("over", [
    {"hit_chance": 1.5}, {"hit_chance": -0.1}, {"attack_rate": 0}, {"seconds": 0},
    {"contacts": float("nan")}, {"regen": float("inf")}, {"mana": -1},
    {"attacks_per_pop": 0}, {"attacks_per_pop": 2.0}, {"pop_seconds": 0},
    {"attack_rate": 1e7}, {"pop_seconds": 1e-9}, {"decay_per_hit": True},
])
def test_invalid_inputs_raise(over):
    with pytest.raises(ValueError):
        run(**over)


def test_json_safe_and_deterministic():
    a = run(trace=True, regen=3.0, attack_cost=20.0, mana=30.0, seconds=10.0)
    b = run(trace=True, regen=3.0, attack_cost=20.0, mana=30.0, seconds=10.0)
    assert a == b
    assert json.loads(json.dumps(a)) == a
    assert a["trace"]
    assert set(a) == {"damage", "dps", "attacks", "pops", "wait_seconds",
                      "remaining_decay", "trace"}
    assert run()["trace"] == []


def test_unrepresentable_horizon_and_overflow_rejected():
    with pytest.raises(ValueError):
        run(seconds=1e-10)
    with pytest.raises(ValueError):
        run(decay_per_hit=1e300, contacts=1e300)


def test_one_finite_flask_then_starvation():
    from pob2opt.combat.values import FlaskValues

    flask = FlaskValues("Flask 2", "test", 10, 0, 1, 5, 5, 0)
    out = run(seconds=5, mana=10, attack_cost=10, attacks_per_pop=1, flask=flask, trace=True)
    assert out["attacks"] == 2
    assert out["pops"] == 2
    assert sum(e["event"] == "flask" for e in out["trace"]) == 1
    assert out["trace"][-1]["event"] == "starved"
