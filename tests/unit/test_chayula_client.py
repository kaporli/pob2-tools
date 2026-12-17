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
