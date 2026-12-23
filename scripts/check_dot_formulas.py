"""Where the client's own code reads the stats of `catalog.dot_rules` (#315).

    python scripts/check_dot_formulas.py --index <stat_index.sqlite> [--formulas dot-formulas.json] [--json out.json]

The table of functions stays on this machine (`dot-formulas.json` in the local analysis folder; the repository holds no list of stat ids with
addresses). docs/specs/dot-rules.md cites the functions a rule rests on. The index holds every reference of the executable to a `Stats` row (#374, built by static analysis; opened read only). Each function
below computes one term of an ailment or damage over time formula; the check is that it reads the listed stats. The status of every
vocabulary stat is listed too. "no reference found" means no code names the stat: a weapon stat (`local_*`) is read through its main or off
hand alias, and for the others the rule rests on the description text and the index does not say where it is evaluated. Exit code 1 when a function does not read a stat the table names.
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-optimizer"))

from pob2opt.catalog.dot_rules import STATS  # noqa: E402

DEFAULT = Path(os.environ.get("LOCALAPPDATA", "")) / "pob2-exe-analysis" / "27491293" / "dot-formulas.json"


def load(path):
    """{term: (RVA of the function, the stats it loads)} from the local table {term: {"rva": hex, "stats": [...]}}."""
    return {t: (int(f["rva"], 16), tuple(f["stats"])) for t, f in json.loads(Path(path).read_text(encoding="utf-8")).items()}


def check(db, table):
    """{"formulas": {term: {"rva", "read": [stats], "missing": [stats]}}, "status": {index status: [vocabulary stats]}}."""
    known = {name: (idx, status) for idx, name, status in db.execute("select idx, id, status from stats")}
    absent = [s for s in STATS if s not in known]
    if absent:
        raise ValueError("not in the index: " + ", ".join(absent))
    formulas = {}
    for term, (rva, stats) in table.items():
        read = {x for x, in db.execute("select stat from refs where func = ?", (rva,))}
        formulas[term] = {"rva": hex(rva), "read": [s for s in stats if known[s][0] in read], "missing": [s for s in stats if known[s][0] not in read]}
    status = {}
    for s in STATS:
        status.setdefault(known[s][1], []).append(s)
    return {"formulas": formulas, "status": status}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--index", type=Path, required=True)
    ap.add_argument("--formulas", type=Path, default=DEFAULT)
    ap.add_argument("--json", type=Path, help="local only: it lists stat ids with addresses")
    args = ap.parse_args(argv)
    with sqlite3.connect(args.index.resolve().as_uri() + "?mode=ro", uri=True) as db:
        out = check(db, load(args.formulas))
    missing = [(t, f["rva"], s) for t, f in out["formulas"].items() for s in f["missing"]]
    for row in missing:
        print("not read by", *row)
    print(len(out["formulas"]), "functions,", sum(len(f["read"]) for f in out["formulas"].values()), "reads found,", len(missing), "missing")
    for status, stats in sorted(out["status"].items()):
        print(f"{status}: {len(stats)}" + ("" if status in ("derived", "read in code") else ": " + ", ".join(stats)))
    if args.json:
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
