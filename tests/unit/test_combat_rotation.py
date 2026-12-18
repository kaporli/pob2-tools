import pytest
from fractions import Fraction as F

from pob2opt.chayula.combat_rotation import schedule

# Spec checked here: after the last use, mana regens to the horizon (capped at
# max) and wait_ms counts all idle time, including the tail up to duration_ms.


def run(skills, cycle, mana, regen, dur):
    return schedule(skills, cycle, mana, regen, dur)


def test_zero_duration_nothing_happens():
    r = run({"a": {"rate": 1, "cost": 0}}, ("a",), 100, 0, 0)
    assert r["events"] == [] and r["wait_ms"] == 0
    assert r["mana_end"] == 100 and not r["blocked"]


def test_free_skill_exact_event_times_no_tail():
    r = run({"a": {"rate": 2, "cost": 0}}, ("a",), 10, 0, 1000)
    assert r["events"] == [(500, "a"), (1000, "a")]
    assert r["wait_ms"] == 0 and r["mana_end"] == 10


def test_lock_rounds_up_and_tail_counts_as_wait():
    r = run({"a": {"rate": 3, "cost": 0}}, ("a",), 10, 0, 1000)
    assert r["events"] == [(334, "a"), (668, "a")]
    assert r["wait_ms"] == 332


def test_no_partial_use_horizon_is_all_wait():
    r = run({"a": {"rate": 1, "cost": 10}}, ("a",), 100, 0, 999)
    assert r["events"] == [] and not r["blocked"]
    assert r["wait_ms"] == 999 and r["mana_end"] == 100


def test_use_ending_exactly_at_horizon_is_kept():
    r = run({"a": {"rate": 1, "cost": 0}}, ("a",), 1, 0, 1000)
    assert r["events"] == [(1000, "a")] and r["wait_ms"] == 0


def test_cycle_alternates_skills():
    sk = {"a": {"rate": 1, "cost": 0}, "b": {"rate": 2, "cost": 0}}
    r = run(sk, ("a", "b"), 0, 0, 3000)
    assert r["events"] == [(1000, "a"), (1500, "b"), (2500, "a"), (3000, "b")]


def test_string_inputs_are_exact():
    r = run({"a": {"rate": "0.5", "cost": "2.5"}}, ("a",), "10", "1.25", 4000)
    # lock 2000ms: 10-2.5+2.5=10, then 10-2.5+2.5=10
    assert r["events"] == [(2000, "a"), (4000, "a")]
    assert r["mana_end"] == F(10)


def test_mana_regens_to_horizon_after_last_use():
    r = run({"a": {"rate": 1, "cost": 40}}, ("a",), 100, 10, 2500)
    # 100-40+10=70, 70-40+10=40, then 500ms idle adds 5
    assert r["events"] == [(1000, "a"), (2000, "a")]
    assert r["mana_end"] == F(45) and r["wait_ms"] == 500


def test_no_regen_spends_down_and_tail_is_wait():
    r = run({"a": {"rate": 1, "cost": 10}}, ("a",), 100, 0, 3500)
    assert len(r["events"]) == 3 and r["mana_end"] == 70
    assert r["wait_ms"] == 500 and not r["blocked"]


def test_waits_for_mana_and_accumulates():
    r = run({"a": {"rate": 1, "cost": 10}}, ("a",), 10, 5, 5000)
    # use1 ends 1000 (mana 5); each later use waits 1000ms
    assert r["events"] == [(1000, "a"), (3000, "a"), (5000, "a")]
    assert r["wait_ms"] == 2000 and r["mana_end"] == 5


def test_wait_rounds_up_to_whole_ms():
    r = run({"a": {"rate": 1, "cost": 10}}, ("a",), 10, 3, 4334)
    # need 7 mana at 3/s: 2333.33ms rounds up to 2334
    assert r["events"] == [(1000, "a"), (4334, "a")]
    assert r["wait_ms"] == 2334 and r["mana_end"] == 3


def test_cannot_afford_use_inside_horizon_still_regens_to_cap():
    r = run({"a": {"rate": 1, "cost": 100}}, ("a",), 100, 50, 2900)
    # use1 ends 1000 at 50 mana; use2 would end 3000 > 2900; tail 1900ms
    assert r["events"] == [(1000, "a")]
    assert r["mana_end"] == 100 and r["wait_ms"] == 1900


def test_defense_leech_high_regen_ends_full():
    r = run({"a": {"rate": 1, "cost": 50}}, ("a",), 100, 100, 5000)
    assert len(r["events"]) == 5 and r["mana_end"] == 100
    assert r["wait_ms"] == 0


def test_blocked_when_cost_exceeds_max_mana():
    r = run({"a": {"rate": 1, "cost": 6}}, ("a",), 5, 100, 5000)
    assert r["blocked"] and r["events"] == []


def test_blocked_when_no_regen_and_mana_short():
    r = run({"a": {"rate": 1, "cost": 10}}, ("a",), 10, 0, 5000)
    assert r["blocked"] and r["events"] == [(1000, "a")]


def test_cost_equal_to_max_is_affordable():
    r = run({"a": {"rate": 1, "cost": 10}}, ("a",), 10, 10, 1000)
    assert not r["blocked"] and r["events"] == [(1000, "a")]
    assert r["mana_end"] == 10


@pytest.mark.parametrize("skills, cycle, mana, regen, dur", [
    ({}, ("a",), 1, 0, 10),
    ({"a": {"rate": 1, "cost": 0}}, (), 1, 0, 10),
    ({"a": {"rate": 1, "cost": 0}}, ["a"], 1, 0, 10),
    ({"a": {"rate": 1, "cost": 0}}, ("b",), 1, 0, 10),
    ({"a": {"rate": 0, "cost": 0}}, ("a",), 1, 0, 10),
    ({"a": {"rate": 1, "cost": -1}}, ("a",), 1, 0, 10),
    ({"a": {"rate": 1}}, ("a",), 1, 0, 10),
    ({"a": {"rate": 1, "cost": 0}}, ("a",), -1, 0, 10),
    ({"a": {"rate": 1, "cost": 0}}, ("a",), 1, "abc", 10),
    ({"a": {"rate": 1, "cost": 0}}, ("a",), True, 0, 10),
    ({"a": {"rate": 1, "cost": 0}}, ("a",), 1, 0, -5),
    ({"a": {"rate": 1, "cost": 0}}, ("a",), 1, 0, 1.5),
    ({"a": {"rate": 1, "cost": 0}}, ("a",), 1, 0, True),
])
def test_invalid_inputs_raise(skills, cycle, mana, regen, dur):
    with pytest.raises((ValueError, TypeError)):
        run(skills, cycle, mana, regen, dur)
