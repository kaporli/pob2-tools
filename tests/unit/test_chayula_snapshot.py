import json
from pathlib import Path

import pytest

from pob2opt.chayula.snapshot import main, snapshot

TWIN = Path(__file__).resolve().parents[2] / "benchmarks" / "chayula" / "inputs" / "twin.xml"
HASH = "ab" * 20


def build(path, level="80", digest=HASH, root_tag=None):
    import xml.etree.ElementTree as ET
    root = ET.fromstring(TWIN.read_bytes())
    for old in root.findall("Import"):
        root.remove(old)
    b = root.find("Build")
    b.set("level", level)
    b.set("className", "Monk")
    b.set("ascendClassName", "Acolyte of Chayula")
    if digest is not None:
        ET.SubElement(root, "Import", lastCharacterHash=digest, lastRealm="PoE2")
    if root_tag:
        root.tag = root_tag
    path.write_bytes(ET.tostring(root))
    return path


@pytest.fixture
def pair(tmp_path):
    return build(tmp_path / "s.xml"), build(tmp_path / "r.xml", digest=HASH.upper())


def test_cli_success(pair, tmp_path, capsys):
    out = tmp_path / "out"
    assert main([str(pair[0]), str(pair[1]), str(out)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert {"level", "nodes", "items", "groups", "sha256", "created"} <= set(data)
    assert data["created"] is True and data["level"] == 80
    snap = out / data["sha256"]
    assert (snap / "source.xml").read_bytes() == pair[0].read_bytes()
    saved = json.loads((snap / "character.json").read_text(encoding="utf-8"))
    assert saved["schema"] == "chayula.snapshot/1" and saved["sha256"] == data["sha256"]


def test_cli_bad_input_is_generic(pair, tmp_path, capsys):
    bad = build(tmp_path / "bad.xml", digest="1" * 40)
    assert main([str(pair[0]), str(bad), str(tmp_path / "out")]) == 2
    err = capsys.readouterr().err
    assert str(tmp_path) not in err and HASH not in err


def test_hash_mismatch(pair, tmp_path):
    bad = build(tmp_path / "bad.xml", digest="1" * 40)
    with pytest.raises(ValueError):
        snapshot(pair[0], bad, tmp_path / "out")


@pytest.mark.parametrize("kwargs", [
    {"level": "0"}, {"level": "101"}, {"level": "x"}, {"digest": "zz" * 20},
    {"digest": "ab" * 19}, {"digest": None}, {"root_tag": "Other"}])
def test_invalid_data(pair, tmp_path, kwargs):
    bad = build(tmp_path / "bad.xml", **kwargs)
    with pytest.raises(ValueError):
        snapshot(bad, pair[1], tmp_path / "out")
    assert not (tmp_path / "out").exists() or not list((tmp_path / "out").iterdir())


def test_repeat_reimport(pair, tmp_path):
    first = snapshot(*pair, tmp_path / "out")
    again = snapshot(*pair, tmp_path / "out")
    assert first["created"] is True and again["created"] is False
    assert first["sha256"] == again["sha256"]


def test_changed_source_new_snapshot(pair, tmp_path):
    first = snapshot(*pair, tmp_path / "out")
    other = build(tmp_path / "s2.xml", level="81")
    second = snapshot(other, pair[1], tmp_path / "out")
    assert second["sha256"] != first["sha256"] and second["level"] == 81
    assert len(list((tmp_path / "out").iterdir())) == 2


@pytest.mark.parametrize("name", ["source.xml", "character.json"])
def test_tamper_detected(pair, tmp_path, name):
    first = snapshot(*pair, tmp_path / "out")
    target = tmp_path / "out" / first["sha256"] / name
    target.write_bytes(target.read_bytes() + b" ")
    tampered = target.read_bytes()
    with pytest.raises(ValueError):
        snapshot(*pair, tmp_path / "out")
    assert target.read_bytes() == tampered


@pytest.mark.parametrize("marker", ["dir", "file"])
def test_out_inside_git_worktree(pair, tmp_path, marker):
    repo = tmp_path / "repo"
    repo.mkdir()
    if marker == "dir":
        (repo / ".git").mkdir()
    else:
        (repo / ".git").write_text("gitdir: elsewhere")
    with pytest.raises(ValueError):
        snapshot(*pair, repo / "sub" / "out")
    assert not (repo / "sub").exists()


@pytest.mark.parametrize("old,new", [
    ('activeSpec="1"', 'activeSpec="0"'),
    ('activeItemSet="1"', 'activeItemSet="2"'),
    ('activeSkillSet="1"', 'activeSkillSet="9"'),
    ('<Import ', '<Import /><Import '),
    ('<Build ', '<Build /><Build '),
    ('<Slot ', '<Empty '),
    ('<Gem ', '<Empty '),
    ('PoE2', 'PC'),
    ('className="Monk"', 'className="Ranger"'),
])
def test_partial_or_ambiguous_source(pair, tmp_path, old, new):
    source, ref = pair
    data = source.read_bytes()
    assert old.encode() in data
    source.write_bytes(data.replace(old.encode(), new.encode()))
    with pytest.raises(ValueError):
        snapshot(source, ref, tmp_path / "out")


def test_rejects_doctype_in_reference(pair, tmp_path):
    pair[1].write_bytes(b"<!DOCTYPE PathOfBuilding2>" + pair[1].read_bytes())
    with pytest.raises(ValueError):
        snapshot(*pair, tmp_path / "out")


def test_self_reference_is_not_a_comparison(pair, tmp_path):
    with pytest.raises(ValueError):
        snapshot(pair[0], pair[0], tmp_path / "out")
