import hashlib
import os
from pathlib import Path

DIRS = ("src/Data/Uniques", "src/Data/Skills", "src/Data/Bases", "src/Modules", "src/Classes", "src/Export")
GLOBS = ("src/Data/Mod*.lua", "src/TreeData/*/tree.lua")
FILES = ("src/Data/Global.lua", "src/Data/SkillStatMap.lua", "src/Data/Gems.lua", "src/GameVersions.lua")


def _is_link(p: Path) -> bool:
    isj = getattr(os.path, "isjunction", None)
    return p.is_symlink() or bool(isj and isj(p))


def _chain_check(root: Path, p: Path) -> None:
    cur = root
    for part in p.relative_to(root).parts:
        cur = cur / part
        if _is_link(cur):
            raise ValueError(f"symlink not allowed: {cur}")


def _digest(p: Path) -> str:
    data = p.read_bytes()
    if p.suffix not in (".lua", ".txt"):
        return hashlib.sha256(data).hexdigest()
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _collect(root) -> dict:
    root = Path(root)
    if _is_link(root) or not root.is_dir():
        raise ValueError(f"not a plain directory: {root}")
    found = {}

    def add(p: Path) -> None:
        _chain_check(root, p)
        if not p.is_file():
            raise ValueError(f"not a regular file: {p}")
        found[p.relative_to(root).as_posix()] = _digest(p)

    for rel in FILES:
        p = root / rel
        if not p.exists() and not _is_link(p):
            raise ValueError(f"missing key file: {rel} in {root}")
        add(p)
    for rel in DIRS:
        d = root / rel
        _chain_check(root, d)
        if not d.is_dir():
            raise ValueError(f"missing key directory: {rel} in {root}")
        before = len(found)
        for cur, dirnames, filenames in os.walk(d, followlinks=False):
            for name in dirnames + filenames:
                _chain_check(root, Path(cur) / name)
            for name in filenames:
                add(Path(cur) / name)
        if len(found) == before:
            raise ValueError(f"empty key directory: {rel} in {root}")
    for pattern in GLOBS:
        matches = sorted(root.glob(pattern))
        if not matches:
            raise ValueError(f"no files match {pattern} in {root}")
        for p in matches:
            add(p)
    return found


def revision_diff(old, new) -> dict:
    a, b = _collect(old), _collect(new)
    out = {}
    for rel in sorted(set(a) | set(b)):
        o, n = a.get(rel), b.get(rel)
        if o != n:
            out[rel] = {"old": o, "new": n}
    return out
