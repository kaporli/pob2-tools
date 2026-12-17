"""Independent geometry and timing cases for #156."""
from fractions import Fraction

import pytest

from pob2opt.chayula.contact import (
    ContactError, Params, Projectile, Pop, bounds, segment_contact, volley,
)


def test_two_projectiles_and_sharpened_bracket():
    # Same target, different declared spread. No extra projectile is spawned.
    geometry = {(flag, i): segment_contact((0, y), (10, y), (5, 0), 1, "1/4")
                for flag, lanes in [(False, (0, 1)), (True, (0, 2))]
                for i, y in enumerate(lanes)}
    assert geometry[False, 1] == (False, True)
    p = Projectile(0, "atk", "caster", "boss", 0, 1, None, 2)
    shots = volley(p, start_ms=100, interval_ms=100, count=2)
    params = Params(((1, 10),), 1, 500)
    for flag, expected in [(False, (1, 2)), (True, (1, 1))]:
        bracket = bounds(params, iter(shots), geometry, flag,
                         iter([Pop(600, "manual", "caster", "boss")]))
        assert (bracket.lo.hits, bracket.hi.hits) == expected
        assert bracket.hi.projectiles == 2
        # The first stack expires exactly at consumption.
        assert bracket.hi.consumed == (0 if flag else 10)
        assert [x.time for x in bracket.hi.steps] == [100, 200, 600, 600]
    with pytest.raises(ContactError):
        volley(p, start_ms=0, interval_ms=0, count=2)


def test_segment_clamps_endpoints_and_distance_is_exact():
    assert segment_contact((0, 0), (1, 0), (2, 0), 1) == (True, True)
    assert segment_contact((0, 0), (1, 0), (2, 0), Fraction(999, 1000)) == (False, False)
    assert segment_contact((0, 0), (0, 0), (3, 4), 5) == (True, True)
