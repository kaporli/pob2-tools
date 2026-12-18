"""Offline snapshot of a Chayula (Monk/Acolyte) PoB2 export into a content-addressed folder."""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from .inputs import InputError, parse_xml

SCHEMA = "chayula.snapshot/1"
_HASH = re.compile(r"[0-9a-fA-F]{40}")


def _bad():
    raise ValueError("invalid input")


def _load(path, *, check_sets=False):
    path = Path(path)
    if not path.is_file():
        _bad()
    data = path.read_bytes()
    try:
        char = parse_xml(data)
        root = ET.fromstring(data)
    except (InputError, ET.ParseError, TypeError, LookupError):
        _bad()
    if root.tag != "PathOfBuilding2" or char.get("class") != "Monk" \
            or char.get("ascendancy") != "Acolyte of Chayula":
        _bad()
    imports = root.findall("Import")
    digest = imports[0].get("lastCharacterHash") if len(imports) == 1 else None
    if not digest or not _HASH.fullmatch(digest) or imports[0].get("lastRealm") != "PoE2":
        _bad()
    if check_sets:
        # parse_xml tolerates missing selectors for historical exports. Never
        # silently substitute another set when refreshing a character.
        for tag in ("Build", "Tree", "Items", "Skills"):
            if len(root.findall(tag)) != 1:
                _bad()
        tree = root.find("Tree")
        if not 1 <= int(tree.get("activeSpec", "1")) <= len(tree.findall("Spec")):
            _bad()
        for tag, child in (("Items", "ItemSet"), ("Skills", "SkillSet")):
            box = root.find(tag)
            selected = box.get("active" + child)
            sets = box.findall(child)
            if not selected or sum(s.get("id") == selected for s in sets) != 1:
                _bad()
    return data, char, digest.lower()


def _in_worktree(path):
    return any((p / ".git").exists() for p in (path, *path.parents))


def _files(data, sha, char):
    doc = {"schema": SCHEMA, "sha256": sha, "character": char}
    text = json.dumps(doc, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    return {"source.xml": data, "character.json": text.encode("utf-8")}


def _verify(dest, files):
    if dest.is_symlink() or not dest.is_dir():
        _bad()
    for name, expected in files.items():
        p = dest / name
        if p.is_symlink() or not p.is_file() or p.read_bytes() != expected:
            _bad()


def snapshot(source, reference, out):
    """Preserve a selected export. Hash continuity cannot prove freshness."""
    if Path(source).samefile(reference):
        _bad()
    data, char, src_hash = _load(source, check_sets=True)
    _, _, ref_hash = _load(reference)
    if src_hash != ref_hash:
        _bad()
    level = char.get("level")
    if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= 100:
        _bad()
    nodes, items, links = char.get("allocations"), char.get("items"), char.get("gem_links")
    if not char.get("tree_version") or not nodes or not items or not links:
        _bad()
    if not any(i.get("slot") not in ("unplaced", "socket") and i["lines"]
               for i in items.values()):
        _bad()
    groups = [g for g in links if g.get("gems")]
    if not groups or any(not gem["name"] for g in groups for gem in g["gems"]):
        _bad()
    sha = hashlib.sha256(data).hexdigest()
    out = Path(out)
    if out.is_symlink() or _in_worktree(out.absolute()) or _in_worktree(out.resolve()):
        _bad()
    files = _files(data, sha, char)
    dest = out / sha
    created = False
    if dest.is_symlink() or dest.resolve() != out.resolve() / sha:
        _bad()
    if dest.exists():
        _verify(dest, files)
    else:
        out.mkdir(mode=0o700, parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=".tmp-", dir=out))
        try:
            for name, content in files.items():
                with open(tmp / name, "xb") as fh:
                    fh.write(content)
                    fh.flush()
                    os.fsync(fh.fileno())
            try:
                os.rename(tmp, dest)
                created = True
            except OSError:
                _verify(dest, files)
        finally:
            if tmp.exists():
                shutil.rmtree(tmp, ignore_errors=True)
    return {"level": level, "nodes": len(nodes), "items": len(items),
            "groups": len(groups), "sha256": sha, "created": created}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pob2opt-chayula-snapshot")
    for name in ("source", "reference", "out"):
        ap.add_argument(name)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code in (0, None) else 2
    try:
        result = snapshot(Path(args.source), Path(args.reference), Path(args.out))
    except (ValueError, OSError):
        print("error: invalid input", file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
