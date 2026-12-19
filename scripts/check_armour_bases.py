"""Compare client armour base defences with PoB's Data/Bases (0.26.0, 2e216b1). See docs/specs/armour-bases.md.

Every `itemBases[<id>]` of src/Data/Bases/*.lua with an `armour = { ... }` block is matched by base id to the client
snapshot (catalog.armour_bases). Armour, Evasion, EnergyShield and Ward (absent in PoB means 0), the name and the
item class (client ItemClasses.Id against PoB `type`) must be equal. Prints the counts: comparable, mismatched,
PoB only, client only. A mismatch or a PoB-only base fails the run; client-only bases are reported.

    python scripts/check_armour_bases.py --install $game --tools $tools --armour-hash H --pob-src <PoB>/src
"""
import argparse
import re
from pathlib import Path

from pob2opt.catalog import armour_bases
from pob2opt.domain.identity import content_hash

_BASE = re.compile(r'^itemBases\["([^"]+)"\] = \{', re.M)
_FIELDS = {"Armour": "armour", "Evasion": "evasion", "EnergyShield": "energy_shield", "Ward": "ward"}
# Client classes PoB files under one `type`.
_CLASSES = {"Shield": ("Shield", "TowerShield", "Targe", "CrestShield", "Buckler")}  # PoB folds the client shield subclasses


def parse_pob(src):
    """{base id: {name, type, armour, evasion, energy_shield, ward}} for every base with an armour block."""
    out = {}
    for path in sorted((Path(src) / "Data/Bases").glob("*.lua")):
        text = path.read_text(encoding="utf-8-sig")
        starts = [(m.start(), m[1]) for m in _BASE.finditer(text)] + [(len(text), None)]
        for (a, base_id), (b, _) in zip(starts, starts[1:]):
            block = text[a:b]
            arm = re.search(r"^\tarmour = \{ ?(.*?) ?\},$", block, re.M)
            if not arm:
                continue
            name, kind = re.search(r'\tname = "([^"]+)"', block), re.search(r'\ttype = "([^"]+)"', block)
            if not (name and kind) or base_id in out:
                raise ValueError(f"{path.name}: cannot read base {base_id}")
            values = dict(re.findall(r"(\w+) = ([\d.]+)", arm[1]))
            row = {k: int(values.get(f, 0)) for f, k in _FIELDS.items()}
            out[base_id] = {"name": name[1], "type": kind[1], **row}
    if not out:
        raise ValueError("no armour bases found under Data/Bases")
    return out


def compare(index, pob):
    """(comparable, mismatches, pob_only, client_only)."""
    bad, comparable = [], 0
    for base_id in sorted(set(index) & set(pob)):
        c, p = index[base_id], pob[base_id]
        comparable += 1
        diff = [f"{k}: client {c[k]} PoB {p[k]}" for k in armour_bases.DEFENCES if c[k] != p[k]]
        if c["name"] != p["name"]:
            diff.append(f"name: client {c['name']!r} PoB {p['name']!r}")
        if c["item_class"] not in _CLASSES.get(p["type"], (p["type"],)):
            diff.append(f"class: client {c['item_class']} PoB {p['type']}")
        if diff:
            bad.append((base_id, diff))
    return comparable, bad, sorted(set(pob) - set(index)), sorted(set(index) - set(pob))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--armour-hash", required=True)
    ap.add_argument("--pob-src", type=Path, required=True)
    args = ap.parse_args(argv)
    snapshot = armour_bases.capture(args.install.resolve(), args.tools.resolve())
    index = armour_bases.load(snapshot, args.armour_hash)
    print("steam build", snapshot["sources"]["steam_build"])
    comparable, bad, pob_only, client_only = compare(index, parse_pob(args.pob_src))
    for base_id, diff in bad:
        print(f"mismatch {base_id}: " + "; ".join(diff))
    print({"comparable": comparable, "mismatched": len(bad), "pob_only": len(pob_only),
           "client_only": len(client_only)})
    for label, ids in (("pob only", pob_only), ("client only", client_only)):
        if ids:
            print(label + ":", ", ".join(ids))
    print("records", content_hash([comparable, bad, pob_only, client_only]))
    if bad or pob_only:
        raise SystemExit("armour base audit failed")


if __name__ == "__main__":
    main()
