import math

import pytest

from functools import partial

from client_constants_fixture import RULES
from pob2opt.combat import incoming
from pob2opt.combat.incoming import Defences, Hit, armour_reduction, monster_hit_chance, pob_round

evade_chance, max_hit, survival, taken_per_hit = (partial(f, rules=RULES) for f in (
    incoming.evade_chance, incoming.max_hit, incoming.survival, incoming.taken_per_hit))


def hit(**damage):
    return Hit(tuple(damage.items()), 1000, hit_rate=1)


def test_pob_round_is_half_up():
    assert [pob_round(x) for x in (2.5, 2.4, -2.5, 0.49)] == [3, 2, -2, 0]


def test_armour_reduction_formula():
    assert armour_reduction(1000, 100) == 50  # 1000 / (1000 + 10 * 100)
    assert armour_reduction(0, 0) == 0
    assert armour_reduction(1, 0) == 100
    assert armour_reduction(1000, 33) == 75  # 75.19 rounds down


def test_physical_cap_is_90_not_monster_75():
    inc = taken_per_hit(Defences(1000, armour=10**9), hit(physical=100))
    assert inc.physical_reduction == 90
    assert inc.taken["physical"] == pytest.approx(10)


def test_armour_only_applies_to_physical():
    inc = taken_per_hit(Defences(1000, armour=10**6), hit(physical=100, fire=100))
    assert inc.taken["fire"] == 100


def test_resistances_and_penetration():
    d = Defences(1000, resistances=(("fire", 75), ("cold", -50), ("lightning", 10)))
    h = Hit((("fire", 100), ("cold", 100), ("lightning", 100)), 1, penetration=(("fire", 15), ("cold", 15), ("lightning", 50)))
    taken = taken_per_hit(d, h).taken
    assert taken["fire"] == pytest.approx(40)  # 75 - 15 = 60
    assert taken["cold"] == 150  # negative resistance unaffected
    assert taken["lightning"] == 100  # cannot go below 0


def test_overwhelm_lowers_physical_reduction():
    d = Defences(1000, armour=1000)
    h = Hit((("physical", 100),), 1, overwhelm=20)
    assert taken_per_hit(d, h).physical_reduction == 30


def test_evasion_formula():
    assert monster_hit_chance(0, 100) == 100
    assert monster_hit_chance(10**9, 1) == 5  # floor
    assert evade_chance(10**9, 1) == 95  # cap
    assert evade_chance(0, 0) == 0
    # 1 - 0.95 * 1000 / (1000 + 4 * 500) = 0.6833 -> 68, evade 32
    assert evade_chance(1000, 500) == 32


def test_evasion_applies_to_every_hit_kind_and_scales_expected():
    inc = taken_per_hit(Defences(1000, evasion=1000), Hit((("physical", 100),), 500))
    assert inc.evade_chance == 32
    assert inc.expected == pytest.approx(100 * 0.68)


def test_crit_effect_uses_evade_complement():
    d = Defences(1000, evasion=1000)
    inc = taken_per_hit(d, Hit((("physical", 100),), 500, crit_chance=50, crit_bonus=100))
    assert inc.crit_effect == pytest.approx(1 + 0.5 * 0.68)
    assert inc.taken["physical"] == pytest.approx(100 * inc.crit_effect)


def test_max_hit_no_armour_and_chaos_es():
    d = Defences(1000, energy_shield=600, resistances=(("fire", 50), ("chaos", -50)))
    assert max_hit(d, "physical") == 1600
    assert max_hit(d, "fire") == 3200
    assert max_hit(d, "chaos") == pob_round((1000 + 300) / 1.5)
    assert max_hit(d, "fire", penetration=25) == pob_round(1600 / 0.75)


def test_max_hit_with_armour_lands_near_the_pool():
    # PoB solves the unrounded formula, so the rounded in-game reduction leaves a small gap
    d = Defences(1000, armour=2000)
    top = max_hit(d, "physical")
    assert top > 1000
    assert taken_per_hit(d, Hit((("physical", top),), 1)).taken["physical"] == pytest.approx(1000, rel=0.01)


def test_one_hit_kill_and_exact_hits():
    d = Defences(100)
    assert survival(d, hit(physical=100), 1).hits == pytest.approx(1)
    s = survival(d, hit(physical=10), 1)
    assert s.hits == pytest.approx(10)
    assert s.ehp == pytest.approx(100)


def test_energy_shield_is_taken_first_and_chaos_doubles():
    assert survival(Defences(100, energy_shield=100), hit(physical=50), 1).hits == pytest.approx(4)
    assert survival(Defences(100, energy_shield=100), hit(chaos=50), 1).hits == pytest.approx(3)


def test_overkill_is_not_counted():
    assert survival(Defences(100), hit(physical=60), 1).hits == pytest.approx(100 / 60)


def test_resist_raises_ehp_measured_against_raw_damage():
    d = Defences(100, resistances=(("fire", 50),))
    assert survival(d, hit(fire=10), 1).ehp == pytest.approx(200)


def test_evasion_stretches_total_hits():
    s = survival(Defences(100, evasion=1000), Hit((("physical", 10),), 500, hit_rate=2), 1)
    assert s.hits == pytest.approx(10)
    assert s.total_hits == pytest.approx(10 / 0.68)
    assert s.time_to_death == pytest.approx(10 / 0.68 / 2)


def test_dies_before_is_strict():
    h = Hit((("physical", 10),), 1, hit_rate=2)
    assert survival(Defences(100), h, 5.01).dies_before
    assert not survival(Defences(100), h, 5).dies_before
    assert not survival(Defences(100), h, 4).dies_before


def test_no_damage_never_dies():
    s = survival(Defences(100), Hit((), 1, hit_rate=1), 10**6)
    assert s.hits == math.inf and s.time_to_death == math.inf and not s.dies_before and s.ehp == math.inf


def test_huge_life_does_not_hang_and_large_counts_use_batching():
    s = survival(Defences(10**6), hit(physical=1), 1e9)
    assert s.hits == pytest.approx(10**6, rel=0.01)


def test_survival_needs_hit_rate_and_positive_duration():
    with pytest.raises(ValueError):
        survival(Defences(10), Hit((("physical", 1),), 1), 1)
    with pytest.raises(ValueError):
        survival(Defences(10), Hit((("physical", 1),), 1, hit_rate=1), 0)


@pytest.mark.parametrize("make", [
    lambda: Defences(True),
    lambda: Defences(10, armour=True),
    lambda: Defences(10, energy_shield=1.5),
    lambda: Defences(0),
    lambda: Defences(10, evasion=-1),
    lambda: Defences(10, resistances=(("fire", 91),)),
    lambda: Defences(10, resistances=(("physical", 0),)),
    lambda: Defences(10, resistances=(("fire", 1), ("fire", 2))),
    lambda: Defences(10, resistances=[("fire", 1)]),
    lambda: Hit((("physical", True),), 1),
    lambda: Hit((("physical", -1),), 1),
    lambda: Hit((("physical", math.nan),), 1),
    lambda: Hit((("light", 1),), 1),
    lambda: Hit((), True),
    lambda: Hit((), 1, crit_chance=101),
    lambda: Hit((), 1, hit_rate=0),
    lambda: Hit((), 1, penetration=(("physical", 1),)),
    lambda: max_hit(Defences(10), "fire", -1),
    lambda: max_hit(Defences(10), "fire", True),
    lambda: max_hit(Defences(10), "fire", 101),
    lambda: max_hit(Defences(10), "fire", 1.5),
    lambda: max_hit(Defences(10), "physical", 5),
    lambda: max_hit(Defences(10, armour=5), "physical", overwhelm=-100),
    lambda: max_hit(Defences(10, armour=5), "physical", overwhelm=101),
    lambda: max_hit(Defences(10), "physical", overwhelm=True),
    lambda: max_hit(Defences(10), "light"),
    lambda: max_hit({}, "fire"),
])
def test_invalid_inputs_are_refused(make):
    with pytest.raises((TypeError, ValueError)):
        make()


def test_wrong_argument_types_are_refused():
    with pytest.raises(TypeError):
        taken_per_hit({}, hit(physical=1))
    with pytest.raises(TypeError):
        survival(Defences(10), {}, 1)
