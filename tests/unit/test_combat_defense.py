import math
import pytest
from pob2opt.chayula.combat_defense import replay


def run(events, life=1000, es=0, res=None, regen=0, rech=0, delay=0, **kw):
    return replay(life, es, res or {}, regen, rech, delay, events, **kw)


def test_no_events_is_untouched():
    r = run([], es=300)
    assert r == {"death_ms": None, "life_end": 1000, "shield_end": 300, "life_min": 1000}


def test_resist_scales_damage():
    assert run([(0, "fire", 400)], res={"fire": 50})["life_end"] == pytest.approx(800)
    assert run([(0, "fire", 200)], res={"fire": -50})["life_end"] == pytest.approx(700)
    assert run([(0, "cold", 300)], res={"fire": 90})["life_end"] == pytest.approx(700)


def test_resist_is_capped_at_100():
    r = run([(0, "fire", 999)], res={"fire": 250})
    assert r["life_end"] == 1000 and r["life_min"] == 1000


def test_energy_shield_absorbs_first():
    r = run([(0, "physical", 800)], es=500)
    assert r["shield_end"] == 0
    assert r["life_end"] == pytest.approx(700)
    r = run([(0, "physical", 300)], es=500)
    assert r["shield_end"] == pytest.approx(200) and r["life_end"] == 1000


def test_death_and_exact_lethal():
    r = run([(10, "physical", 1500)])
    assert r["death_ms"] == 10 and r["life_end"] == 0 and r["life_min"] == pytest.approx(-500)
    assert run([(7, "physical", 1000)])["death_ms"] == 7
    assert run([(7, "physical", 999)])["death_ms"] is None


def test_regen_over_time_and_cap():
    r = run([(0, "physical", 500), (1000, "physical", 1)], regen=100)
    assert r["life_end"] == pytest.approx(599)
    r = run([(0, "physical", 100), (10000, "physical", 1)], regen=1000)
    assert r["life_end"] == pytest.approx(999)


def test_recharge_waits_for_delay():
    ev = [(0, "physical", 600), (3000, "gain", 0)]
    r = run(ev, es=1000, rech=100, delay=2000)
    assert r["shield_end"] == pytest.approx(500)
    ev = [(0, "physical", 200), (1000, "physical", 200), (4000, "gain", 0)]
    r = run(ev, es=1000, rech=100, delay=2000)
    assert r["shield_end"] == pytest.approx(700)


def test_recharge_caps_at_max_shield():
    r = run([(0, "physical", 100), (60000, "gain", 0)], es=500, rech=100, delay=1000)
    assert r["shield_end"] == pytest.approx(500)


def test_leech_spreads_over_duration_and_ends_full():
    ev = [(0, "physical", 500), (0, "leech", 200), (500, "gain", 0)]
    assert run(ev)["life_end"] == pytest.approx(600)
    ev = [(0, "physical", 100), (0, "leech", 100), (5000, "gain", 0)]
    assert run(ev)["life_end"] == pytest.approx(1000)


def test_leeches_stack_and_zero_length_is_instant():
    ev = [(0, "physical", 600), (0, "leech", 100), (0, "leech", 100), (2000, "gain", 0)]
    assert run(ev)["life_end"] == pytest.approx(600)
    ev = [(0, "physical", 500), (0, "leech", 300)]
    assert run(ev, leech_ms=0)["life_end"] == pytest.approx(800)


def test_damage_precedes_gain_at_equal_time():
    ev = [(0, "physical", 900), (5, "gain", 500), (5, "physical", 550)]
    assert run(ev)["death_ms"] == 5


def test_unsorted_events_match_sorted():
    ev = [(0, "physical", 500), (1000, "physical", 100), (2000, "gain", 50)]
    assert run(ev[::-1], regen=10) == run(ev, regen=10)


def test_life_min_tracks_lowest_point():
    ev = [(0, "physical", 700), (5000, "gain", 700), (6000, "physical", 10)]
    r = run(ev)
    assert r["life_min"] == pytest.approx(300) and r["life_end"] == pytest.approx(990)


@pytest.mark.parametrize("kw", [
    {"life": 0},
    {"life": float("nan")},
    {"regen": -1},
    {"es": float("inf")},
    {"events": [(0, "physical", -5)]},
    {"events": [(0, "physical", float("nan"))]},
    {"events": [(0, 5, 10)]},
    {"events": [(0, "physical")]},
    {"events": [("x", "physical", 1)]},
])
def test_invalid_inputs_raise(kw):
    args = {"events": []}
    args.update(kw)
    with pytest.raises(ValueError):
        run(**args)


def test_leech_stops_at_full_before_next_hit():
    result = run([(0, "physical", 20), (0, "leech", 200), (200, "physical", 100), (999, "gain", 0)])
    assert result["life_end"] == 900
