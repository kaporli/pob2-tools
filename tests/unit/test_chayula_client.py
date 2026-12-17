"""Synthetic local-reader checks, no live game, private files or engine."""
import base64
import struct

import pytest

from pob2opt.chayula import client as C


def psg():
    header = struct.pack("<H11xIQI", 3, 1, 1, 1)
    group = struct.pack("<17xI", 2)
    return (header + group + struct.pack("<I8xII4x", 1, 1, 2)
            + struct.pack("<I8xI", 2, 0))


def test_graph_shapes():
    assert C.graph(psg()) == ({1}, {1, 2}, [(1, 2)])
    for raw in (psg()[:-1], psg() + b"x", b"\x04" + psg()[1:]):
        with pytest.raises(ValueError):
            C.graph(raw)


def test_wrong_install_and_missing_bundle(tmp_path):
    with pytest.raises(ValueError, match="PathOfExileSteam"):
        C.installation(tmp_path)
    (tmp_path / "PathOfExileSteam.exe").touch()
    with pytest.raises(ValueError, match="Bundles2"):
        C.installation(tmp_path)


def test_refresh_verify_and_tamper(tmp_path, monkeypatch):
    out = tmp_path / "analysis"
    args = ["--install", str(tmp_path / "game"), "--tools", str(tmp_path / "tools"),
            "--pob", str(tmp_path / "pob"), "--out", str(out)]
    def extract(*args):
        return {"manifest": dict(client="x", pob="y", accounted=1, patch_verified=False, diff="z"),
                "diff": {"gap": "patch"}}
    monkeypatch.setattr(C, "extract", extract)
    assert C.main(["refresh", *args]) == C.main(["verify", *args]) == 0
    (out / "diff.json").write_text("{}")
    with pytest.raises(SystemExit):
        C.main(["verify", *args])
    with pytest.raises(SystemExit):
        C.main(["refresh", *args])
    args[-1] = str(tmp_path / "game" / "bad")
    with pytest.raises(SystemExit):
        C.main(["refresh", *args])
    assert not (tmp_path / "game").exists()


def test_aliases_only_when_confirmed(tmp_path):
    data = tmp_path / "src/Data"
    data.mkdir(parents=True)
    (data / "Global.lua").write_text(
        "SkillType = {\nTriggers = 32,\nTriggersOtherSkill = 32,\n"
        "Trapped = 33,\nTriggeredByTrap = 38,\n}")
    assert C.aliases(tmp_path) == {"Triggers": "TriggersOtherSkill"}


def test_level_projection_and_one_sided_skills():
    db = {
        "PassiveSkills": [], "Mods": [],
        "ItemExperiencePerLevel": [{"ItemExperienceType": 1, "ItemCurrentLevel": 1, "Level": 31},
                                   {"ItemExperienceType": 1, "ItemCurrentLevel": 2, "Level": 36}],
        "SkillGems": [{"MinLevelReq": 1, "GemEffects": [0], "ItemExperienceType": 1}],
        "GemEffects": [{"GrantedEffect": 0}],
        "GrantedEffects": [{"Id": "active", "IsSupport": False, "CostTypes": [0]}],
        "GrantedEffectsPerLevel": [{"Level": n, "GrantedEffect": 0, "CostAmounts": [12]}
                                   for n in (1, 2, 3)],
        "CostTypes": [{"Id": "Mana", "Divisor": 1}]}
    t = C.client_rows({"tables": db, "psg": base64.b64encode(psg())})
    assert list(t["gem_levels"]) == ["active/1"]
    assert t["gem_levels"]["active/1"]["values"]["costs"] == [["Mana", 12]]
    raw = {"passive_nodes": [], "item_modifiers": [], "granted_skills": [
        {"id": "pob_only", "support": False, "costs": [], "levelCount": 2}]}
    peer = C.pob_rows(raw, {("pob_only", 2): 32}, {})
    assert list(peer["gem_levels"]) == ["pob_only/1"]


def test_untranslated_effect_is_a_gap():
    assert C.translated(["10% increased Attack Speed"]) == [["attack_speed_+%", 10]]
    assert C.translated(["10% increased Attack Speed", "unknown"]) is None
    assert C.translated(["+(3-8) to maximum Life"], True) == [["base_maximum_life", 3, 8]]


@pytest.fixture
def steam(tmp_path):
    root = tmp_path / "common" / "Game"
    (root / "Bundles2").mkdir(parents=True)
    (root / "Bundles2/_.index.bin").touch()
    (root / "PathOfExileSteam.exe").touch()
    manifest = tmp_path / "appmanifest_2694490.acf"
    manifest.write_text('"appid" "2694490" "installdir" "Game" "StateFlags" "4" "buildid" "123"')
    assert C.installation(root) == "123"
    return root, manifest


@pytest.mark.parametrize("old,new", [("2694490", "1"), ("Game", "Other"), ('"4"', '"6"'),
                                     ('"buildid"', '"other"')])
def test_steam_identity(steam, old, new):
    root, manifest = steam
    manifest.write_text(manifest.read_text().replace(old, new))
    with pytest.raises(ValueError, match="Steam"):
        C.installation(root)


@pytest.mark.parametrize("failure", ["expected node-win", "schema changed", "installation changed"])
def test_pin_and_snapshot_guards(tmp_path, steam, monkeypatch, failure):
    import json
    from subprocess import CompletedProcess

    root, manifest = steam
    for name, version in (("node-win-x64", "22.16.0"), ("ooz-wasm", "2.0.0"),
                          ("pathofexile-dat", "16.1.1"), ("pathofexile-dat-schema", "8.0.0")):
        path = tmp_path / "node_modules" / name
        path.mkdir(parents=True)
        if failure.startswith("expected") and name == "node-win-x64":
            version = "0"
        (path / "package.json").write_text(json.dumps({"version": version}))
    schema = tmp_path / "schema.json"
    schema.write_bytes(b"{}")

    def read(*args, **kwargs):
        digest = C.document_hash(schema.read_bytes())
        if failure == "schema changed":
            schema.write_bytes(b"[]")
        else:
            manifest.write_text(manifest.read_text().replace("123", "124"))
        return CompletedProcess([], 0, json.dumps({"schema_hash": digest}))

    monkeypatch.setattr(C.subprocess, "run", read)
    with pytest.raises(ValueError, match=failure):
        C.extract(root, tmp_path, tmp_path)


def test_dirty_runtime_rejected_and_closed(tmp_path, monkeypatch):
    from unittest.mock import Mock
    from pob2opt import evaluation
    from pob2opt.catalog import reader

    adapter = Mock()
    monkeypatch.setattr(evaluation, "EngineAdapter", adapter)
    monkeypatch.setattr(evaluation, "pob_worker_spec", Mock())
    catalog = Mock()
    catalog.return_value.describe.return_value = {"pob_dirty_hash": "dirty"}
    monkeypatch.setattr(reader, "EngineCatalogReader", catalog)
    with pytest.raises(ValueError, match="clean PoB"):
        C.capture(tmp_path)
    adapter.return_value.close.assert_called_once()
    catalog.return_value.rows.assert_not_called()
