import math
import pytest
from pob2opt.chayula.combat_overlap import contacts


def test_empty_and_zero_count():
    assert contacts(4, 90, []) == ()
    assert contacts(0, 90, [(5, 0, 1), (0, 5, 1)]) == (0, 0)


def test_return_is_tuple_of_ints():
    out = contacts(3, 10, [(5, 0, 1)])
    assert isinstance(out, tuple) and all(type(v) is int for v in out)


def test_zero_spread_all_rays_straight_ahead():
    assert contacts(5, 0, [(5, 0, 1)]) == (5,)
    assert contacts(5, 0, [(5, 3, 1)]) == (0,)


def test_phase_picks_ray_direction():
    # count 2, spread 90: phase 0 -> -45, 0 deg; phase 0.5 -> -22.5, 22.5 deg.
    # Circle at distance 10, radius 1 spans about +-5.7 deg.
    t = [(10, 0, 1)]
    assert contacts(2, 90, t, phase=0.0) == (1,)
    assert contacts(2, 90, t, phase=0.5) == (0,)


def test_angular_half_width_matches_asin():
    # half-width asin(5/10) = 30 deg; 360 rays at half-degree midpoints
    # lie within |angle| < 30 for 60 rays, none exactly on the edge.
    assert contacts(360, 360, [(10, 0, 5)]) == (60,)
    assert contacts(12, 360, [(10, 0, 5)]) == (2,)


def test_tangent_hits_and_near_miss_does_not():
    assert contacts(1, 0, [(5, 1, 1)]) == (1,)
    assert contacts(1, 0, [(5, 1.01, 1)]) == (0,)


def test_target_behind_actor_is_missed():
    assert contacts(10, 90, [(-5, 0, 1)]) == (0,)
    assert contacts(1, 0, [(-5, 0, 1)]) == (0,)


def test_nearest_target_occludes_farther():
    assert contacts(5, 10, [(10, 0, 1), (5, 0, 1)]) == (0, 5)


def test_equal_distance_goes_to_lowest_index():
    assert contacts(3, 0, [(5, 0, 1), (5, 0, 1)]) == (3, 0)


def test_origin_inside_circle_hits_at_zero_and_beats_nearer_targets():
    assert contacts(4, 360, [(0, 0, 1)]) == (4,)
    assert contacts(4, 360, [(3, 0, 0.5), (0.2, 0, 1)]) == (0, 4)


def test_full_circle_rays_are_evenly_spread():
    # phase 0, 4 rays: -180, -90, 0, 90 degrees; one per axis target.
    t = [(10, 0, 1), (-10, 0, 1), (0, 10, 1), (0, -10, 1)]
    assert contacts(4, 360, t, phase=0.0) == (1, 1, 1, 1)
    # phase 0.5: diagonals only, all miss.
    assert contacts(4, 360, t) == (0, 0, 0, 0)


def test_spread_symmetric_about_plus_x():
    up, down = contacts(2, 40, [(10, 3, 1), (10, -3, 1)])
    assert up == down == 0
    # 20 deg fan, rays at -5 and +5 deg; centers at +-atan(3/10)=16.7 deg miss
    assert contacts(2, 40, [(10, 2, 1.5), (10, -2, 1.5)]) == (1, 1)


def test_generator_targets_and_int_float_mix():
    assert contacts(1, 0, ((x, 0, 1) for x in (5.0, 9))) == (1, 0)


def test_spread_bounds_accepted():
    assert contacts(1, 0, []) == ()
    assert contacts(1, 360, []) == ()


@pytest.mark.parametrize("bad", [
    (True, 90, []),
    (2.0, 90, []),
    ("2", 90, []),
    (None, 90, []),
])
def test_count_type_errors(bad):
    with pytest.raises(TypeError):
        contacts(*bad)


@pytest.mark.parametrize("bad", [
    (-1, 90, []),
    (3, -0.1, []),
    (3, 360.1, []),
    (3, float("nan"), []),
    (3, float("inf"), []),
    (3, 90, [], -0.1),
    (3, 90, [], 1.0),
    (3, 90, [], float("nan")),
    (3, 90, [(1, 1, 0)]),
    (3, 90, [(1, 1, -2)]),
    (3, 90, [(float("nan"), 1, 1)]),
    (3, 90, [(1, float("inf"), 1)]),
    (3, 90, [(1, 1)]),
    (3, 90, [(1, 1, 1, 1)]),
    (3, 90, [5]),
])
def test_value_errors(bad):
    with pytest.raises((ValueError, TypeError)):
        contacts(*bad)


@pytest.mark.parametrize("bad", [
    (3, True, []),
    (3, "90", []),
    (3, 90, 5),
    (3, 90, [(True, 1, 1)]),
    (3, 90, [(1, "1", 1)]),
    (3, 90, [(1, 1, None)]),
    (3, 90, [], True),
])
def test_type_errors(bad):
    with pytest.raises(TypeError):
        contacts(*bad)


def test_validation_runs_even_with_zero_count():
    with pytest.raises(ValueError):
        contacts(0, 90, [(1, 1, 0)])


def test_hit_counts_never_exceed_ray_count():
    t = [(2, 0, 1), (4, 1, 2), (-3, 0, 5)]
    for n in (1, 7, 50):
        assert sum(contacts(n, 360, t)) <= n
        assert math.isclose(sum(contacts(n, 360, [(0, 0, 1)])), n)
