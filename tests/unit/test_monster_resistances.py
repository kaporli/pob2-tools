"""The one reader of a MonsterResistances cell (#330, #388): the value of a rarity at a level."""
import pytest
from pob2opt.catalog import monster_resistances as mr

MAJOR = mr.cell([75, 60, 50, [30, 30, 50, 90], [0, 45, 64, 76]])
LOW = mr.cell([-30, -30, -30, -15, 0])


def test_the_first_three_values_do_not_depend_on_the_level():
    assert [[mr.percent([MAJOR], r, lv) for lv in (0, 60, 100)] for r in mr.RARITIES[:3]] == [[75] * 3, [60] * 3, [50] * 3]


def test_a_unique_value_goes_along_a_line_or_holds_until_the_next_level():
    levels = (0, 44, 45, 50, 64, 75, 76, 100)
    assert [mr.percent([MAJOR], "unique", x) for x in levels] == [30, 30, 30, 35, 50, 87, 90, 90]
    assert [mr.percent([MAJOR], "unique", x, "step") for x in levels] == [30, 30, 30, 30, 50, 50, 90, 90]


def test_rows_add_before_the_sum_is_rounded_half_away_from_zero():
    half = mr.cell([0, 0, 0, [0, 1], [0, 2]])
    down = mr.cell([0, 0, 0, [0, -1], [0, 2]])
    assert [mr.percent(row, "unique", 1) for row in ([half], [half, half], [down], [down, down], [half, down])] == [1, 1, -1, -1, 0]
    assert mr.percent([MAJOR, LOW], "normal", 80) == 45 and mr.percent([], "rare", 80) == 0


@pytest.mark.parametrize("columns", (
    [75, 60, 50, 30], [75, 60, 50, 30, 0, 0], [[75, 80], 60, 50, 30, 0], [75, 60, 50, [30, 50], 0], [75, 60, 50, [30, 50], [0, 0]],
    [75, 60, 50, [30, 50], [5, 45]], [75, 60, 50, [30, 50, 60], [0, 60, 45]], [75, 60, 50, [], []], [75.0, 60, 50, 30, 0], [True, 60, 50, 30, 0]))
def test_an_invalid_cell_is_refused(columns):
    with pytest.raises(ValueError):
        mr.cell(columns)


@pytest.mark.parametrize("args", (("epic", 80), (4, 80), ("unique", -1), ("unique", 80.0), ("unique", True), ("unique", 80, "middle")))
def test_an_unknown_rarity_level_or_reading_is_refused(args):
    with pytest.raises(ValueError):
        MAJOR.at(*args)


def test_a_snapshot_row_names_the_elements_and_a_cell_without_any_value_is_left_out():
    row = {"Id": "Major", **{f"{e}{n}": [0] for e in mr.ELEMENTS for n in range(1, 6)}, "Cold1": [75], "Cold4": [30, 90], "Cold5": [0, 76]}
    snap = mr.snapshot_row(row)
    assert snap == {"id": "Major", "fire": [0] * 5, "cold": [75, 0, 0, [30, 90], [0, 76]], "lightning": [0] * 5, "chaos": [0] * 5}
    assert [(e, len(c)) for e, c in mr.cells([snap, snap])] == [("fire", 0), ("cold", 2), ("lightning", 0), ("chaos", 0)]
