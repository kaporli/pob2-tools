"""Mage's Legacy expansion (catalog.mages_legacy, gear.item_modifiers) on a synthetic snapshot. No client files."""
import pytest

from pob2opt.catalog import mages_legacy
from pob2opt.catalog.gear import GearIndex, item_modifiers

EFFECT = mages_legacy.EFFECT
LEGACY = {"index_stats": [f"local_unique_mages_legacy_{n}" for n in range(1, 5)], "effect_stat": EFFECT,
          "legacies": [{"name": "A", "stats": [["base_evasion_rating", 2000]]},
                       {"name": "B", "stats": [["skill_speed_+%", 30]]},
                       {"name": "C", "stats": [["skill_speed_+%", 7]]}]}


def _index(legacy):
    index = GearIndex({f"M{n}": {"id": f"M{n}", "level": 1, "granted": False,
                                 "stats": [[f"local_unique_mages_legacy_{n}", [1, 3]]]} for n in range(1, 5)})
    index["Eff"] = {"id": "Eff", "level": 1, "granted": False, "stats": [[EFFECT, [25, 50]]]}
    index.derived = {}
    index.legacy = legacy
    return index


def test_duplicates_scale_every_legacy_by_the_effect():
    out, refused = mages_legacy.expand(LEGACY, [("local_unique_mages_legacy_1", 1), ("local_unique_mages_legacy_2", 1),
                                                ("local_unique_mages_legacy_3", 2), (EFFECT, 40)])
    assert refused == []
    assert out["local_unique_mages_legacy_1"] == [("base_evasion_rating", 2800)]
    assert out["local_unique_mages_legacy_3"] == [("skill_speed_+%", 42)]


def test_no_duplicate_means_no_scaling():
    out, _ = mages_legacy.expand(LEGACY, [("local_unique_mages_legacy_1", 1), ("local_unique_mages_legacy_2", 2), (EFFECT, 40)])
    assert out["local_unique_mages_legacy_2"] == [("skill_speed_+%", 30)]


def test_a_fractional_result_is_refused_not_rounded():
    out, refused = mages_legacy.expand(LEGACY, [("local_unique_mages_legacy_1", 3), ("local_unique_mages_legacy_2", 3), (EFFECT, 25)])
    assert out["local_unique_mages_legacy_1"] == []
    assert "not whole" in refused[0]


def test_an_index_outside_the_table_raises():
    with pytest.raises(ValueError, match="outside 1..3"):
        mages_legacy.expand(LEGACY, [("local_unique_mages_legacy_1", 4)])


def test_without_the_snapshot_the_legacy_stats_are_refused_as_before():
    index = _index(None)
    item = {"slot": "Belt", "base_id": "Belt1", "mods": [{"mod_id": "M1", "values": [1]}]}
    out = item_modifiers([item], index, [])
    assert out["rows"] == [] and out["refusals"][0]["stat"] == "local_unique_mages_legacy_1"


def test_with_the_snapshot_the_effect_mod_gives_no_row_and_no_refusal():
    index = _index(LEGACY)
    item = {"slot": "Belt", "base_id": "Belt1", "mods": [{"mod_id": "Eff", "values": [40]}]}
    out = item_modifiers([item], index, [])
    assert out["rows"] == [] and out["refusals"] == []
