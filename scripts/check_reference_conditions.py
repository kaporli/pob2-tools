"""The conditional passive rows of the P09 reference candidate (#305): the wording the client gives each row and whether it applies when
the caller declares that wording. Reads the client (--install, --tools). Writes the rows as JSON (--json). Exit 1 when a row does not
apply with its wording declared, or applies without it."""
import argparse
import json
import sys
from pathlib import Path

from pob2opt.catalog import passives
from pob2opt.combat import modifiers
from pob2opt.domain.identity import content_hash

NODES = (28835, 56847, 28044, 56453, 3336, 30615, 36231, 17548)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    snap = passives.capture(args.install.resolve(), args.tools.resolve())
    index = passives.load(snap, content_hash(snap))
    rows = [r for r in passives.node_modifiers(index, NODES)["rows"] if r["requires"]]
    out, bad = [], 0
    for r in rows:
        want = frozenset(r["requires"])
        without = modifiers.bucket([r], {"Attack", "Hit"}, True)
        with_ = modifiers.bucket([r], {"Attack", "Hit"}, True, conditions=want)
        ok = not without.applied and len(with_.applied) == 1
        bad += not ok
        out.append({"source": r["source"], "name": r["name"], "kind": r["kind"], "value": r["value"],
                    "tags_required": list(r["tags_required"]), "declare": list(r["requires"]),
                    "applies_when_declared": len(with_.applied) == 1, "applies_undeclared": bool(without.applied)})
        print(r["source"], r["name"], r["value"], r["requires"], "ok" if ok else "FAIL")
    if args.json:
        args.json.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
