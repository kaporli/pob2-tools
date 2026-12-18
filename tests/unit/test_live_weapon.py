import pytest
from decimal import Decimal
from fractions import Fraction

from pob2opt.chayula import live_weapon as lw

AMB = "Ambushing Hits with this Weapon inflict Corrupted Blood on Hit equal to {}% of Damage dealt"
CHN = "Projectiles from Dagger Skills can Chain from any number of Bleeding targets"
REG = "Regenerate {} Life per second per 10 Corrupted Blood removed by your Hits Recently"


def tb(*specs):
    return {"Stats": [{"Id": s} for s, _, _ in specs],
            "Mods": [{"Stat1": i, "Stat1Value": [lo, hi]} for i, (_, lo, hi) in enumerate(specs)]}


def test_ambush_exact_line():
    assert lw.weapon([AMB.format(30)], tb((lw.AMBUSH_ID, 20, 30))) == {"ambush_pct": Fraction(30)}


def test_ambush_wrapped_and_spaced_line():
    lines = ["Ambushing Hits with this  Weapon inflict Corrupted Blood on", "Hit equal to 25% of Damage dealt"]
    assert lw.weapon(lines, tb((lw.AMBUSH_ID, 20, 30))) == {"ambush_pct": Fraction(25)}


def test_mods_as_dict_is_accepted():
    t = tb((lw.AMBUSH_ID, 20, 30))
    t["Mods"] = {"a": t["Mods"][0]}
    assert lw.weapon([AMB.format(20)], t) == {"ambush_pct": Fraction(20)}


@pytest.mark.parametrize("shown,lo,hi", [(31, 20, 30), (19, 20, 30), ("30.5", 20, 31)])
def test_unsupported_ambush_roll_has_no_entry(shown, lo, hi):
    assert lw.weapon([AMB.format(shown)], tb((lw.AMBUSH_ID, lo, hi))) == {}


def test_duplicate_or_foreign_lines_have_no_entry():
    t = tb((lw.AMBUSH_ID, 20, 30))
    assert lw.weapon([AMB.format(30), AMB.format(30)], t) == {}
    assert lw.weapon([AMB.format(30) + "."], t) == {}
    assert lw.weapon([AMB.format(30)], tb((lw.CHAIN_ID, 1, 1))) == {}


def test_chain_line_and_fixed_range():
    assert lw.weapon([CHN], tb((lw.CHAIN_ID, 1, 1))) == {"chain": True}
    assert lw.weapon([CHN], tb((lw.CHAIN_ID, 0, 1))) == {}
    assert lw.weapon([CHN + "."], tb((lw.CHAIN_ID, 1, 1))) == {}


def test_regen_exact_line_and_value():
    out = lw.weapon([REG.format("1.25")], tb((lw.REGEN_ID, 60, 90)))
    assert out == {"regen_per_ten": {"display": Decimal("1.25"), "per_minute": 75,
                                     "per_second": Fraction(5, 4)}}


@pytest.mark.parametrize("shown", ["1.26", "1.21", "0.50", "2.00"])
def test_unsupported_regen_roll_has_no_entry(shown):
    assert lw.weapon([REG.format(shown)], tb((lw.REGEN_ID, 60, 90))) == {}


@pytest.mark.parametrize("fk", [5, -1, True, "0", None])
def test_broken_fk_has_no_entry(fk):
    t = {"Stats": [{"Id": lw.CHAIN_ID}], "Mods": [{"Stat1": fk, "Stat1Value": [1, 1]}]}
    assert lw.weapon([CHN], t) == {}


def test_missing_tables_and_malformed_rows_have_no_entry():
    assert lw.weapon([CHN], {}) == {}
    assert lw.weapon([CHN], {"Stats": [{}], "Mods": [{"Stat1": 0, "Stat1Value": [1, 1]}]}) == {}
    assert lw.weapon([CHN], {"Stats": [{"Id": lw.CHAIN_ID}], "Mods": [{"Stat1": 0, "Stat1Value": [1]}]}) == {}


def test_conditional_potential():
    mods = {"ambush_pct": Fraction(30), "regen_per_ten": {"per_second": Fraction(5, 4)}}
    assert lw.conditional(mods, 100, 25) == {"corrupted_blood_magnitude": Fraction(30),
                                             "life_regen_per_second": Fraction(5, 2)}
    assert lw.conditional(mods, 12.5, 9) == {"corrupted_blood_magnitude": Fraction(15, 4),
                                             "life_regen_per_second": Fraction(0)}


def test_conditional_without_mods_is_zero():
    assert lw.conditional({}, 100, 50) == {"corrupted_blood_magnitude": Fraction(0),
                                           "life_regen_per_second": Fraction(0)}


@pytest.mark.parametrize("dmg,removed", [(100, -1), (100, True), (100, 1.5), (-1, 10)])
def test_conditional_rejects_invalid_amounts(dmg, removed):
    with pytest.raises(ValueError):
        lw.conditional({}, dmg, removed)
