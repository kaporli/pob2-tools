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


def test_several_legacy_lines_expand_and_a_refusal_is_listed_once_per_item():
    index = _index(LEGACY)
    index.derived = {"skill_speed_+%": {"templates": [{"name": "Speed", "kind": "INC", "tags": [], "damage_types": None,
                                                       "open": False, "requires": [], "keywords_required": [], "scale": "",
                                                       "signed": False, "sign": 1}], "reason": ""}}
    item = {"slot": "Belt", "base_id": "Belt1", "mods": [
        {"mod_id": "M1", "values": [3]}, {"mod_id": "M2", "values": [3]}, {"mod_id": "M3", "values": [2]}, {"mod_id": "Eff", "values": [25]}]}
    out = item_modifiers([item], index, [])
    fractional = [r for r in out["refusals"] if "not whole" in r["reason"]]
    assert len(fractional) == 3  # C twice (7 * 1.25) and B (30 * 1.25): each reason once, all on the first legacy line
    assert {r["source"] for r in fractional} == {"item:Belt:M1"}


def test_the_real_snapshot_reads_the_client_table():
    import os
    from pathlib import Path
    install = Path(os.environ.get("POB2_CLIENT_INSTALL") or "C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2")
    tools = Path(os.environ.get("LOCALAPPDATA", "")) / "pob2-chayula-audit" / "client-v1"
    if not (install.is_dir() and tools.is_dir()):
        pytest.skip("no client install")
    from pob2opt.domain.identity import content_hash
    snap = mages_legacy.capture(install, tools)
    assert mages_legacy.load(snap, content_hash(snap)) is snap
    names = [r["name"] for r in snap["legacies"]]
    assert len(names) == 14 and names[10] == "Silver" and names[6] == "Jade"
    assert snap["legacies"][10]["stats"][0][0] == "skill_speed_+%"
