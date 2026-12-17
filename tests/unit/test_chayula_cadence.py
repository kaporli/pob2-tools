import runpy
from pathlib import Path

import pytest

screen = runpy.run_path(Path(__file__).resolve().parents[2] / "scripts" / "chayula_cadence.py")["screen"]


def row(id, weapons="Bow", speed=0, level=1, **over):
    base = {"id": id, "weapons": weapons, "speed": speed, "level": level, "manual": True,
            "gem": True, "types": ["Attack", "Hit"], "cooldown": 0, "attackTime": 0}
    return {**base, **over}


@pytest.mark.parametrize("bad", [
    {"manual": False}, {"gem": False}, {"types": ["Attack"]}, {"types": None},
    {"weapons": ""}, {"cooldown": 1}, {"attackTime": 1}])
def test_filters_drop_row(bad):
    out = screen([row("ok"), row("bad", speed=500, **bad)])
    assert out[0]["skills"] == 1 and out[0]["top"][0]["id"] == "ok"


def test_no_qualifying_rows():
    with pytest.raises(ValueError, match="no qualifying"):
        screen([row("x", manual=False)])


def test_invalid_multiplier():
    with pytest.raises(ValueError, match="nonpositive"):
        screen([row("x", speed=-100)])


def test_ties_sorted_by_id():
    out = screen([row("b", speed=20), row("a", speed=20), row("c", speed=10)])[0]
    assert [t["id"] for t in out["top"]] == ["a", "b"]
    assert [t["id"] for t in out["runnerUp"]] == ["c"]


def test_reversal_two_hit_beats_top():
    out = screen([row("fast", speed=100), row("slow", speed=50)])[0]
    assert out["topRate"] == 2 and out["runnerUpRate"] == 1.5
    assert out["runnerUpTwoHitRate"] == 3 and out["twoHitRatioToTop"] == 1.5


def test_weapon_grouping():
    out = screen([row("a", "Staff", 10), row("b", "Bow", 30), row("c", "Bow", 30)])
    assert [g["weapons"] for g in out] == ["Bow", "Staff"]
    assert out[0]["skills"] == 2 and out[1]["runnerUp"] is None
    assert "runnerUpRate" not in out[1]


def test_same_id_in_other_group_is_separate():
    out = screen([row("a", "Bow", 10), row("a", "Staff", 20)])
    assert [g["skills"] for g in out] == [1, 1]


def test_repeated_level_keeps_best_then_lowest_level():
    out = screen([row("a", speed=10, level=5), row("a", speed=30, level=9),
                  row("a", speed=30, level=3)])[0]
    assert out["skills"] == 1
    assert out["top"] == [{"id": "a", "level": 3, "speed": 30}]


@pytest.mark.parametrize("key", ["speed", "cooldown", "attackTime"])
def test_missing_timing(key):
    with pytest.raises(ValueError, match="timing"):
        screen([row("bad", **{key: None})])
