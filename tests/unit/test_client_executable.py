"""Constants read from the client executable (#339): their values, and that the engine reads them from there."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pob2-optimizer"))
from pob2opt.catalog import client_executable as ce  # noqa: E402
from pob2opt.catalog import engine_constants as ec  # noqa: E402
from pob2opt.combat import incoming  # noqa: E402


def test_values_and_addresses():
    assert (ce.BUILD, ce.IMAGE) == (27491293, "PathOfExileSteam.exe")
    assert {k: v[0] for k, v in ce.VALUES.items()} == {
        "armour_ratio": 10, "resistance_floor": -200, "maximum_resistance_cap": 90,
        "deflect_rating_scale": 0.12, "deflect_scale": 1.5, "deflect_cap": 0.95}
    assert all(isinstance(v[1], int) and v[1] > 0 and (v[2] is None or v[2] > 0) and v[3] for v in ce.VALUES.values())


def test_engine_constants_come_from_the_executable():
    assert (ec.ARMOUR_RATIO, ec.RESIST_FLOOR) == (10, -200)
    assert ec.MAX_RESIST_CAP == ce.value("maximum_resistance_cap")  # the client text and the code agree
    assert (ec.DEFLECT_RATING_SCALE, ec.DEFLECT_ACCURACY_SCALE, ec.DEFLECT_ACCURACY_OFFSET, ec.DEFLECT_CHANCE_CAP) == (0.12, 150, 50, 95)


def test_deflect_formula_matches_the_executable_form():
    # the executable: floor(100 * clamp(1.5 * (1 - a / (a + 0.12 r)), 0, 0.95)); the engine rounds instead of truncating.
    for accuracy in (500, 3000, 12000):
        for rating in (1, 400, 5000, 90000):
            x = accuracy / (accuracy + rating * 0.12)
            client = max(0.0, min(100 * 1.5 * (1 - x), 95.0))
            assert abs(incoming.deflect_chance(rating, accuracy) - client) <= 0.5 + 1e-9
    assert incoming.deflect_chance(0, 1000) == 0
    assert incoming.deflect_chance(10 ** 9, 1000) == 95


def test_armour_reduction_uses_the_ratio():
    assert incoming.armour_reduction(1000, 100) == 50  # 1000 / (1000 + 10 * 100)


def test_armour_reduction_composes_with_the_extra_reduction():
    # the executable: min(maximum, extra + armour / (armour + 10 * hit)), the extra being the modifier reduction; no penalty on the
    # character side. The engine adds `reduction` to the armour part under the same cap.
    from client_constants_fixture import RULES
    from pob2opt.combat.incoming import Hit, MitigatedDefences
    h = Hit((("physical", 100),), 1000, hit_rate=1)
    base = dict(life=1000, armour=1000)
    plain = incoming.taken_per_hit(MitigatedDefences(**base), h, rules=RULES)
    extra = incoming.taken_per_hit(MitigatedDefences(**base, reduction=20), h, rules=RULES)
    assert round(plain.physical_reduction) == 50 and round(extra.physical_reduction) == 70
    over = incoming.taken_per_hit(MitigatedDefences(**base, reduction=80), h, rules=RULES)
    assert round(over.physical_reduction) == RULES.player_physical_cap
