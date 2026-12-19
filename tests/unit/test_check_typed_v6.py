"""The typed-hit/6 audit's independent tables."""
import sys
from pathlib import Path

import pytest

from pob2opt.catalog import passives
from pob2opt.combat import modifiers

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import check_typed_v4 as v4  # noqa: E402
import check_typed_v6 as audit  # noqa: E402

_TWIN = {"Damage": "damage_+%", "Speed": "attack_speed_+%", "CritMultiplier": "base_critical_strike_multiplier_+",
         "Accuracy": "accuracy_rating_+%"}


def test_weapon_stat_table_equals_the_hand_weapon_templates():
    assert set(audit.WEAPON_STATS) == set(passives._WEAPON_STATS)
    for stat, (twin, needs) in audit.WEAPON_STATS.items():
        (name, kind, _types, _tags, _keywords, weapons), = passives._WEAPON_STATS[stat]
        assert (twin, needs) == (_TWIN[name], set(weapons)), stat
        assert twin in v4.PINNED


def test_independent_flag_table_equals_the_engine_table():
    assert set(audit.CLASSES) <= set(modifiers.WEAPON_CLASS_FLAGS)
    for cls, (_, hands, _) in audit.CLASSES.items():
        assert audit.flags_of(cls) == modifiers.weapon_flags(cls, hands == 2), cls


def test_hands_are_checked_against_the_client():
    ok = {"requirements": [{"allowed": [{"class_id": "Bow", "two_slots": True}, {"class_id": "Dagger", "two_slots": False}]}]}
    audit.check_hands(ok)
    bad = {"requirements": [{"allowed": [{"class_id": "Dagger", "two_slots": True}]}]}
    with pytest.raises(ValueError, match="hands differ"):
        audit.check_hands(bad)


def test_detail_prints_every_target(capsys):
    cov = {"a": [("s1", "unapplied", "why"), ("s2", "applied", "")], "b": [("s1", "unapplied", "why")]}
    audit.detail(cov, {"a": "applied", "b": "unapplied", "c": "not run"}, {"a": {}, "b": {}, "c": {}})
    assert capsys.readouterr().out.splitlines() == ["target a: applied [s2]", "target b: unapplied (why) [s1]",
                                                    "target c: not run []"]
