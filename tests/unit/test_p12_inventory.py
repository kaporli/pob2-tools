import hashlib

import pytest

from pob2opt.chayula import p12_inventory as inv


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def game(tmp_path):
    root = tmp_path / "game"
    (root / "Bundles2" / "sub").mkdir(parents=True)
    files = {
        "PathOfExileSteam.exe": b"exe",
        "Bundles2/_.index.bin": b"index",
        "Bundles2/a.bundle.bin": b"alpha",
        "Bundles2/sub/b.bundle.bin": b"beta" * 10,
    }
    for rel, data in files.items():
        (root / rel).write_bytes(data)
    return root, files


def test_inventory_sorted_with_sizes_and_digests(game):
    root, files = game
    hashes = {"a.bundle.bin": _sha(files["Bundles2/a.bundle.bin"]).upper()}
    out = inv.inventory(root, hashes)
    assert [e["path"] for e in out] == sorted(e["path"] for e in out)
    by = {e["path"]: e for e in out}
    assert "PathOfExile_x64Steam.exe" not in by
    assert by["Bundles2/a.bundle.bin"]["sha256"] == _sha(b"alpha")
    assert by["Bundles2/a.bundle.bin"]["size"] == 5
    assert by["PathOfExileSteam.exe"]["sha256"] == _sha(b"exe")


def test_optional_exe_included_when_present(game):
    root, _ = game
    (root / "PathOfExile_x64Steam.exe").write_bytes(b"x64")
    paths = [e["path"] for e in inv.inventory(root, {})]
    assert "PathOfExile_x64Steam.exe" in paths


def test_backslash_names_normalized(game):
    root, files = game
    digest = _sha(files["Bundles2/sub/b.bundle.bin"])
    out = inv.inventory(root, {"sub\\b.bundle.bin": digest})
    assert any(e["path"] == "Bundles2/sub/b.bundle.bin" for e in out)


@pytest.mark.parametrize("name", ["../x", "a/../../x", "/abs", "C:/x", "a//b", "", "a\0b", ".", 5, None])
def test_invalid_bundle_names_rejected(game, name):
    root, _ = game
    with pytest.raises(ValueError):
        inv.inventory(root, {name: "0" * 64})


@pytest.mark.parametrize("digest", ["abc", "g" * 64, "0" * 63, "0" * 65, None, 12])
def test_invalid_digests_rejected(game, digest):
    root, _ = game
    with pytest.raises(ValueError):
        inv.inventory(root, {"a.bundle.bin": digest})


def test_conflicting_digests_rejected(game):
    root, files = game
    good = _sha(files["Bundles2/a.bundle.bin"])
    with pytest.raises(ValueError, match="conflicting"):
        inv.inventory(root, {"sub/a.bundle.bin": good, "sub\\a.bundle.bin": "1" * 64})


def test_stale_digest_rejected(game):
    root, _ = game
    with pytest.raises(RuntimeError, match="stale"):
        inv.inventory(root, {"a.bundle.bin": "0" * 64})


def test_missing_required_file(game):
    root, _ = game
    (root / "PathOfExileSteam.exe").unlink()
    with pytest.raises(FileNotFoundError, match="missing"):
        inv.inventory(root, {})


def test_missing_bundle(game):
    root, _ = game
    with pytest.raises(FileNotFoundError):
        inv.inventory(root, {"nope.bin": "0" * 64})


def test_root_errors(tmp_path):
    with pytest.raises(FileNotFoundError):
        inv.inventory(tmp_path / "absent", {})
    f = tmp_path / "file"
    f.write_bytes(b"")
    with pytest.raises(NotADirectoryError):
        inv.inventory(f, {})


def test_directory_in_place_of_file(game):
    root, _ = game
    (root / "Bundles2" / "dir.bin").mkdir()
    with pytest.raises(ValueError, match="regular file"):
        inv.inventory(root, {"dir.bin": "0" * 64})


def test_unstable_file_raises(game, monkeypatch):
    root, _ = game
    monkeypatch.setattr(inv, "_TRIES", 2)
    real = inv.Path.stat
    calls = {"n": 0}

    def fake(self, *a, **k):
        r = real(self, *a, **k)
        if self.name == "a.bundle.bin":
            calls["n"] += 1
            if calls["n"] % 2 == 0:
                class S:
                    st_mode = r.st_mode
                    st_size = r.st_size + 1
                    st_mtime_ns = r.st_mtime_ns
                return S()
        return r

    monkeypatch.setattr(inv.Path, "stat", fake)
    with pytest.raises(RuntimeError, match="unstable"):
        inv.inventory(root, {"a.bundle.bin": "0" * 64})
