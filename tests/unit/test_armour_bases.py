"""Armour item base defences (#256): snapshot, local armour block, character totals, PoB parity."""
import sys
from pathlib import Path

import pytest

from pob2opt.catalog import armour_bases
from pob2opt.chayula import client
from pob2opt.combat import defences as D
from pob2opt.combat.defences import defences, item_defences
from pob2opt.domain.identity import content_hash

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import check_armour_bases  # noqa: E402
from test_defences import GEAR, PASSIVES, WEAPONS, index, wear  # noqa: E402

CLASSES = ["Helmet", "Body Armour", "Shield"]
BASES = [("Metadata/H1", "Hat", 0), ("Metadata/B1", "Cuirass", 1), ("Metadata/S1", "Targe", 2),
         ("Metadata/B2", "Cuirass", 1)]
DEF = {"Metadata/H1": (67, 0, 20, 0), "Metadata/B1": (115, 50, 0, 0), "Metadata/S1": (66, 60, 0, 0),
       "Metadata/B2": (10, 0, 0, 0)}


def tables():
    bt = [{"Id": i, "Name": n, "ItemClass": c} for i, n, c in BASES]
    at = [{"BaseItemType": k, "Armour": DEF[i][0], "Evasion": DEF[i][1], "EnergyShield": DEF[i][2],
           "Ward": DEF[i][3]} for k, (i, _, _) in enumerate(BASES)]
    return {"ArmourTypes": at, "BaseItemTypes": bt, "ItemClasses": [{"Id": c} for c in CLASSES]}


def snapshot():
    snap = {"schema": armour_bases.SCHEMA, "sources": {}, "bases": armour_bases.project_armour_bases(tables())}
    return snap, content_hash(snap)


def idx():
    return armour_bases.load(*snapshot())


def test_projection_and_load():
    rows = armour_bases.project_armour_bases(tables())
    assert rows[0] == {"id": "Metadata/B1", "name": "Cuirass", "item_class": "Body Armour", "armour": 115,
                       "evasion": 50, "energy_shield": 0, "ward": 0}
    assert [r["id"] for r in rows] == sorted(r["id"] for r in rows)
    snap, digest = snapshot()
    assert set(armour_bases.load(snap, digest)) == {i for i, _, _ in BASES}
    with pytest.raises(ValueError):
        armour_bases.load(snap, "0" * 64)
    other = {**snap, "schema": "x"}
    with pytest.raises(ValueError):
        armour_bases.load(other, content_hash(other))


@pytest.mark.parametrize("bad", [True, -1, 1.5, "7", None])
def test_projection_rejects_bad_defences(bad):
    t = tables()
    t["ArmourTypes"][0]["Armour"] = bad
    with pytest.raises(ValueError):
        armour_bases.project_armour_bases(t)


def test_projection_rejects_duplicates_and_bad_refs():
    t = tables()
    t["ArmourTypes"].append(dict(t["ArmourTypes"][0]))
    with pytest.raises(ValueError, match="duplicate"):
        armour_bases.project_armour_bases(t)
    t = tables()
    t["ArmourTypes"][0]["BaseItemType"] = 99
    with pytest.raises(ValueError):
        armour_bases.project_armour_bases(t)
    t = tables()
    del t["ArmourTypes"][0]["Ward"]
    with pytest.raises(ValueError, match="Ward"):
        armour_bases.project_armour_bases(t)


def test_find_by_id_then_unique_name_and_refuses_ambiguity():
    i = idx()
    assert armour_bases.find(i, "Metadata/H1")["name"] == "Hat"
    assert armour_bases.find(i, "Hat")["id"] == "Metadata/H1"
    assert armour_bases.find(i, "Nothing") is None
    with pytest.raises(ValueError, match="ambiguous"):
        armour_bases.find(i, "Cuirass")
    with pytest.raises(ValueError):
        armour_bases.find(i, 3)


def row(name, kind, value, slot="Helmet"):
    return {"source": f"item:{slot}:m", "name": name, "kind": kind, "value": value}


def test_item_defences_follow_calc_local():
    base = idx()["Metadata/H1"]
    assert item_defences(base, []) == {"Armour": 67, "Evasion": 0, "EnergyShield": 20}
    rows = [row("Armour", "BASE", 36), row("Armour", "INC", 24), row("EnergyShield", "BASE", 5),
            row("EnergyShield", "INC", 15), row("Evasion", "BASE", 3)]
    # round(103 * 1.24) = 128 (127.72), round(25 * 1.15) = 29 (28.75), round(3 * 1) = 3.
    assert item_defences(base, rows) == {"Armour": 128, "Evasion": 3, "EnergyShield": 29}
    # ArmourAndEvasion feeds both: (67 + 10) * 1.1 = 84.7, 10 * 1.1 = 11.
    both = [row("ArmourAndEvasion", "BASE", 10), row("ArmourAndEvasion", "INC", 10)]
    assert item_defences(base, both) == {"Armour": 85, "Evasion": 11, "EnergyShield": 20}
    # Half rounds up.
    assert item_defences({**base, "armour": 5}, [row("Armour", "INC", 10)])["Armour"] == 6


@pytest.mark.parametrize("quality", [1, 20, True, 0.0, "0"])
def test_item_defences_refuses_quality(quality):
    with pytest.raises(ValueError, match="quality"):
        item_defences(idx()["Metadata/H1"], [], quality)


def test_item_defences_refuses_unsupported_kind():
    with pytest.raises(ValueError):
        item_defences(idx()["Metadata/H1"], [row("Armour", "MORE", 5)])


def run(items, armour="default", nodes=(), gear=GEAR):
    return defences(index(), "Witch", 50, nodes, tuple(items), PASSIVES, gear, weapons=WEAPONS,
                    armour=idx() if armour == "default" else armour)


def test_bare_base_adds_its_defences_with_no_refusal():
    got = run([wear("Helmet", "Metadata/H1")])
    assert (got["Armour"], got["Evasion"], got["EnergyShield"]) == (67, 7, 20) and got["refused"] == []
    # A shield in Weapon 2, by name.
    got = run([wear("Body Armour", "Metadata/B1"), wear("Weapon 2", "Targe")])
    assert (got["Armour"], got["Evasion"]) == (181, 7 + 50 + 60)


def test_local_defence_mods_scale_the_base_and_global_ones_scale_the_total():
    mods = {**GEAR, "Eva1": {"id": "Eva1", "level": 1, "granted": False, "stats": [
        ["base_evasion_rating", [1, 99]], ["evasion_rating_+%", [1, 99]]]},
        "Arm1": {"id": "Arm1", "level": 1, "granted": False, "stats": [
            ["base_physical_damage_reduction_rating", [1, 99]]]}}
    items = [wear("Body Armour", "Metadata/B1", ("Eva1", [30, 40])), wear("Ring 1", "R", ("Arm1", [20]))]
    # Item evasion round((50 + 30) * 1.4) = 112, plus the class 7. Armour: (115 + 20) * 1.3 (node 10: 30% Armour).
    got = run(items, nodes=(10,), gear=mods)
    assert got["Evasion"] == 112 + 7 and got["Armour"] == int((115 + 20) * 1.3 + 0.5)
    assert got["refused"] == [] and ("item:Body Armour:Eva1", "Evasion", "INC", 40) in got["applied"]


def test_global_increases_multiply_each_slot_unrounded_then_round_once():
    # Node 12: 5% increased Armour, Evasion and Energy Shield. (67 + 115 + 66) * 1.05 = 260.4.
    got = run([wear("Helmet", "Metadata/H1"), wear("Body Armour", "Metadata/B1"),
               wear("Weapon 2", "Metadata/S1")], nodes=(12,))
    assert got["Armour"] == 260 and got["EnergyShield"] == int(20 * 1.05 + 0.5)


def test_unknown_base_class_mismatch_and_ambiguity_are_refused():
    got = run([wear("Helmet", "Metadata/Nope")])
    assert got["Armour"] == 0 and ("item:Helmet", "Metadata/Nope", D.UNKNOWN_BASE) in got["refused"]
    with pytest.raises(ValueError, match="not valid in"):
        run([wear("Helmet", "Metadata/B1")])
    with pytest.raises(ValueError, match="ambiguous"):
        run([wear("Body Armour", "Cuirass")])


def test_without_the_snapshot_armour_stays_refused_and_quality_is_refused_with_it():
    got = run([wear("Helmet", "Metadata/H1")], armour=None)
    assert got["Armour"] == 0 and ("item:Helmet", "Metadata/H1", D.BASE_DEFENCES) in got["refused"]
    with pytest.raises(ValueError, match="quality"):
        run([{**wear("Helmet", "Metadata/H1"), "quality": 10}])
    assert run([{**wear("Helmet", "Metadata/H1"), "quality": 0}])["Armour"] == 67


def test_capture_reads_armour_tables(monkeypatch):
    seen = {}

    def fake(root, tools, **kw):
        seen.update(kw)
        return 1, {"tool": "1"}, "d", {"files": [], "bundles": [], "tables": tables()}

    monkeypatch.setattr(armour_bases, "read_tables", fake)
    snap = armour_bases.capture(Path("g"), Path("t"))
    assert seen == {"armour": True} and snap["schema"] == armour_bases.SCHEMA and len(snap["bases"]) == 4


def test_reader_flag_is_passed_only_for_armour(monkeypatch, tmp_path):
    cmds = []

    class Done:
        returncode, stdout, stderr = 0, b'{"schema_hash": "x"}', b""

    monkeypatch.setattr(client, "installation", lambda root: 1)
    monkeypatch.setattr(client.subprocess, "run", lambda cmd, **kw: cmds.append(cmd[4:]) or Done)
    monkeypatch.setattr(client, "document_hash", lambda b: "x")
    for pkg, ver in {"node-win-x64": "22.16.0", "ooz-wasm": "2.0.0", "pathofexile-dat": "16.1.1",
                     "pathofexile-dat-schema": "8.0.0"}.items():
        (tmp_path / "node_modules" / pkg).mkdir(parents=True)
        (tmp_path / "node_modules" / pkg / "package.json").write_text(f'{{"version": "{ver}"}}')
    (tmp_path / "schema.json").write_text("{}")
    client.read_tables(tmp_path, tmp_path, armour=True)
    client.read_tables(tmp_path, tmp_path, base=True)
    client.read_tables(tmp_path, tmp_path)
    assert cmds == [["--armour"], ["--base"], []]


LUA = """itemBases["Metadata/H1"] = {
	name = "Hat",
	type = "Helmet",
	armour = { Armour = 67, EnergyShield = 20, MovementPenalty = 0.05, },
	req = { },
}
itemBases["Metadata/Ring"] = {
	name = "Ring",
	type = "Ring",
	req = { },
}
itemBases["Metadata/S1"] = {
	name = "Targe",
	type = "Shield",
	armour = { BlockChance = 25, Armour = 66, Evasion = 61, },
	req = { },
}
itemBases["Metadata/Gone"] = {
	name = "Gone",
	type = "Boots",
	armour = { Ward = 9, },
}
"""


def test_check_armour_bases_counts_and_reports(tmp_path):
    (tmp_path / "Data/Bases").mkdir(parents=True)
    (tmp_path / "Data/Bases/x.lua").write_text(LUA, encoding="utf-8")
    pob = check_armour_bases.parse_pob(tmp_path)
    assert pob["Metadata/H1"] == {"name": "Hat", "type": "Helmet", "armour": 67, "evasion": 0,
                                  "energy_shield": 20, "ward": 0}
    assert sorted(pob) == ["Metadata/Gone", "Metadata/H1", "Metadata/S1"]
    comparable, bad, pob_only, client_only = check_armour_bases.compare(idx(), pob)
    assert comparable == 2 and pob_only == ["Metadata/Gone"] and client_only == ["Metadata/B1", "Metadata/B2"]
    assert bad == [("Metadata/S1", ["evasion: client 60 PoB 61"])]
    with pytest.raises(ValueError):
        check_armour_bases.parse_pob(tmp_path / "missing")


def test_local_armour_stats_become_local_rows_only_on_armour_slots():
    from pob2opt.catalog import gear
    stats = {"L1": [["local_base_physical_damage_reduction_rating", [1, 99]], ["local_energy_shield", [1, 99]]],
             "L2": [["local_armour_and_energy_shield_+%", [1, 99]]],
             "L3": [["local_armour_and_evasion_and_energy_shield_+%", [1, 99]]]}
    mods = {k: {"id": k, "level": 1, "granted": False, "stats": v} for k, v in stats.items()}
    got = gear.item_modifiers([wear("Body Armour", "x", ("L1", [5, 6]), ("L2", [7]), ("L3", [8]))], mods, WEAPONS)
    assert [(r["name"], r["kind"], r["value"]) for r in got["rows"]] == [
        ("Armour", "BASE", 5), ("EnergyShield", "BASE", 6), ("ArmourAndEnergyShield", "INC", 7),
        ("Armour", "INC", 8), ("Evasion", "INC", 8), ("EnergyShield", "INC", 8)]
    assert gear.classify("local_energy_shield_+%") == "" and gear.classify("local_energy_shield_+%", "hit") != ""
    assert gear.item_modifiers([wear("Weapon 2", "Targe", ("L2", [7]))], mods, WEAPONS)["rows"]
    for slot, base in (("Ring 1", "R"), ("Weapon 2", "Bow1")):
        with pytest.raises(ValueError, match="non-armour"):
            gear.item_modifiers([wear(slot, base, ("L2", [7]))], mods, WEAPONS)


def test_hybrid_local_names_share_the_right_defences():
    base = {"armour": 100, "evasion": 100, "energy_shield": 100}
    rows = [row("ArmourAndEnergyShield", "INC", 10), row("EvasionAndEnergyShield", "BASE", 10)]
    assert item_defences(base, rows) == {"Armour": 110, "Evasion": 110, "EnergyShield": round(110 * 1.1)}


def test_scenario_rolls_follow_client_stat_order():
    import check_defences
    entry = {"id": "m", "stats": [["pct", [21, 26]], ["flat", [30, 41]]]}
    mod = {"values": [[36], [24]], "template": ["+(30-41) to Armour", "(21-26)% increased Armour"]}
    assert check_defences.in_stat_order(entry, mod) == [[24], [36]]
    assert check_defences.in_stat_order(entry, {**mod, "template": []}) == [[36], [24]]
