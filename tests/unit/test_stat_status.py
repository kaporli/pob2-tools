"""Stats classified as non_scoring or server_side (scripts/stat_status.py, #377)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import coverage_map as cm  # noqa: E402
import stat_status as ss  # noqa: E402

GOOD = {"status": "non_scoring", "reason": "sound", "evidence": [{"kind": "executable", "ref": ["0x1"]}]}


def unit(stat, status):
    return {"stat": stat, "status": status, "reader": "r", "reason": ""}


@pytest.mark.parametrize("change", [
    {"evidence": []}, {"evidence": None}, {"evidence": [{"kind": "name", "ref": ["x"]}]},
    {"evidence": [{"kind": "table", "ref": []}]}, {"reason": " "}, {"status": "modeled"},
])
def test_a_stat_cannot_be_classified_without_a_reason_and_evidence(tmp_path, change):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"stats": {"a": {**GOOD, **change}}}), encoding="utf-8")
    with pytest.raises(ValueError, match="stat_status"):
        ss.load(path)


def test_server_side_needs_all_three_searches():
    entry = {**GOOD, "status": "server_side"}
    assert ss.check({"a": entry})
    assert not ss.check({"a": {**entry, "searched": list(ss.KINDS)}})


@pytest.mark.parametrize("status", ss.READ)
def test_a_stat_a_scorer_reads_cannot_be_classified(status):
    with pytest.raises(ValueError, match="reads"):
        ss.apply([unit("a", "missing"), unit("a", status)], {"a": GOOD})


def test_a_claimed_stat_cannot_be_classified():
    with pytest.raises(ValueError, match="reads"):
        ss.apply([unit("a", "missing")], {"a": GOOD}, claimed={"a"})


def test_only_unread_units_of_a_classified_stat_change():
    units = ss.apply([unit("a", s) for s in ss.OPEN] + [unit("b", "missing")], {"a": GOOD})
    assert [u["status"] for u in units] == ["non_scoring"] * len(ss.OPEN) + ["missing"]


# Ids engine code names without reading a number from them.
NAMED_NOT_READ = {
    "impale_art_variation", "impale_visuals_are_ice",  # combat/impale.py lists them among the stats it does not need
    "local_item_found_rarity_+%_per_rune_or_soul_core",  # catalog/item_properties.py scales it into a rarity row nothing consumes
}


def test_every_committed_entry_has_evidence_and_no_engine_code_names_the_stat():
    stats = ss.load()
    assert stats
    # the engine reads a stat by its quoted id: none of the classified ids may appear in it
    source = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "pob2-optimizer" / "pob2opt").rglob("*.py"))
    assert not [s for s in set(stats) - NAMED_NOT_READ if f'"{s}"' in source or f"'{s}'" in source]


def test_a_table_is_evidence_only_when_it_maps_art_or_lays_out_the_panel():
    import stat_status_build as build
    allowed = set(build.VISUAL_TABLES + build.PANEL_TABLES)
    refs = [r for e in ss.load().values() for x in e["evidence"] if x["kind"] == "table" for r in x["ref"]]
    assert refs and not [r for r in refs if r.split(".")[0] not in allowed]


def test_no_coverage_claim_names_a_classified_stat():
    claims = [cm.skill_claims(), cm.gear_claims(), *cm.flask_claims(), *cm.stun_claims(), cm.elemental_claims(),
              *cm.timing_claims(), cm.spirit_claims(), *cm.leech_claims(), *cm.delivery_claims(), cm.trigger_claims(),
              *cm.minion_claims(), *cm.wrath_claims().values()]
    assert not set(ss.load()) & set().union(*claims)


def test_the_committed_record_counts_discovered_apart_from_modeled():
    record = json.loads((ROOT / "docs" / "evidence" / "COVERAGE-MAP" / "coverage-map.json").read_text(encoding="utf-8"))
    o = record["overall"]
    assert o["discovered_units"] == sum(o["by_status"][s] for s in ss.DISCOVERED)
    assert o["discovered_units"] > o["modeled"]
    record["overall"]["discovered_units"] += 1
    assert any("discovered" in p for p in cm.validate_record(record))
