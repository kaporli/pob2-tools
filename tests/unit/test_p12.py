import sys

import pytest

from pob2opt.chayula import p12


def test_private_replay(tmp_path, monkeypatch):
    roots = [tmp_path / name for name in ("install", "tools", "pob", "upstream")]
    for root in roots:
        root.mkdir()
    flags = [arg for path in roots for arg in ("--" + path.name, str(path))]
    path = tmp_path / "report.json"
    monkeypatch.setattr(p12, "report", lambda *args: {"gem_links": [], "changed_files": {}, "samples": {}})

    def invoke(action, target=path):
        monkeypatch.setattr(sys, "argv", ["p12", action, *flags, "--out", str(target)])
        p12.main()

    for root in roots:
        with pytest.raises(SystemExit):
            invoke("refresh", root / "report.json")
        assert not list(root.iterdir())
    invoke("refresh")
    invoke("verify")
    with pytest.raises(FileExistsError):
        invoke("refresh")
    path.write_bytes(b"stale")
    with pytest.raises(SystemExit):
        invoke("verify")
    assert path.read_bytes() == b"stale"
