import shutil

import pytest

from pob2opt.chayula.p12_diff import revision_diff

FILES = [
    "src/Data/Uniques/a.lua", "src/Data/Global.lua", "src/Data/SkillStatMap.lua",
    "src/Data/Gems.lua", "src/GameVersions.lua", "src/Data/Skills/a.lua",
    "src/Data/Bases/a.lua", "src/Modules/a.lua", "src/Classes/a.lua",
    "src/Export/a.lua", "src/Data/ModX.lua", "src/TreeData/0_1/tree.lua",
]
DIRS = ["src/Data/Skills", "src/Data/Bases", "src/Modules", "src/Classes", "src/Export"]


def make(root, **over):
    root.mkdir(parents=True, exist_ok=True)
    for rel in FILES:
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(over.get(rel, b"return {}\n"))
    return root


@pytest.fixture
def pair(tmp_path):
    return make(tmp_path / "old"), make(tmp_path / "new")


def test_identical_trees(pair):
    assert revision_diff(*pair) == {}


def test_changed_file(pair):
    (pair[1] / "src/Modules/a.lua").write_bytes(b"return 1\n")
    d = revision_diff(*pair)
    assert list(d) == ["src/Modules/a.lua"]
    assert d["src/Modules/a.lua"]["old"] != d["src/Modules/a.lua"]["new"]


def test_added_and_removed(pair):
    old, new = pair
    (new / "src/Classes/extra.lua").write_bytes(b"x")
    (old / "src/Export/gone.lua").write_bytes(b"y")
    d = revision_diff(old, new)
    assert d["src/Classes/extra.lua"]["old"] is None and d["src/Classes/extra.lua"]["new"]
    assert d["src/Export/gone.lua"]["new"] is None and d["src/Export/gone.lua"]["old"]
    assert list(d) == sorted(d)


def test_text_normalization(tmp_path):
    rel = "src/Modules/a.lua"
    a = make(tmp_path / "a", **{rel: b"\xef\xbb\xbfa\r\nb\r\n"})
    b = make(tmp_path / "b", **{rel: b"a\nb\n"})
    assert revision_diff(a, b) == {}


def test_binary_not_normalized(tmp_path):
    rel = "src/Export/a.bin"
    a, b = make(tmp_path / "a"), make(tmp_path / "b")
    (a / rel).write_bytes(b"a\r\nb")
    (b / rel).write_bytes(b"a\nb")
    assert list(revision_diff(a, b)) == [rel]


@pytest.mark.parametrize("rel", FILES[1:5])
def test_missing_key_file(pair, rel):
    (pair[1] / rel).unlink()
    with pytest.raises(ValueError, match="missing key file"):
        revision_diff(*pair)


@pytest.mark.parametrize("rel", DIRS)
def test_missing_key_dir(pair, rel):
    shutil.rmtree(pair[0] / rel)
    with pytest.raises(ValueError, match="missing key directory"):
        revision_diff(*pair)


@pytest.mark.parametrize("rel", DIRS[:2] + DIRS[4:])
def test_empty_key_dir(pair, rel):
    for p in (pair[1] / rel).iterdir():
        p.unlink()
    with pytest.raises(ValueError, match="empty key directory"):
        revision_diff(*pair)


@pytest.mark.parametrize("rel", ["src/Data/ModX.lua", "src/TreeData/0_1/tree.lua"])
def test_glob_without_match(pair, rel):
    (pair[0] / rel).unlink()
    with pytest.raises(ValueError, match="no files match"):
        revision_diff(*pair)


def test_key_file_is_directory(pair):
    rel = pair[1] / "src/GameVersions.lua"
    rel.unlink()
    rel.mkdir()
    with pytest.raises(ValueError, match="not a regular file"):
        revision_diff(*pair)


def test_root_not_directory(pair, tmp_path):
    f = tmp_path / "file.txt"
    f.write_text("x")
    for bad in (f, tmp_path / "nope"):
        with pytest.raises(ValueError, match="not a plain directory"):
            revision_diff(bad, pair[1])
        with pytest.raises(ValueError, match="not a plain directory"):
            revision_diff(pair[0], bad)
