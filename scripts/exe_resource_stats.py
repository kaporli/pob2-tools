"""How the game executable refers to the resource stats, from the stat index (#375).

    python scripts/exe_resource_stats.py --index <stat_index.sqlite> --json out.json

The index (`scripts/exe_stat_index.py`, #374) holds every reference to a `Stats` row in the executable. This lists the player stats whose id
names Glory, Combo, Infusion, Remnant, Darkness or Eclipse, and the vocabulary of `combat.resources`, with their status, and the functions
that read the vocabulary. "no reference found" means the client has no code for the stat by name: it can still be applied by the server, or read
through data. The database is opened read only.
"""
import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / "pob2-optimizer")]

NAMES = re.compile(r"glory|combo(?!_index)|infusion|remnant|darkness|eclipse|banner_expiry", re.I)
SKIP = re.compile(r"^(map_|delve|monster_)|statset_index|animation|_combo_attack")


def main(argv=None):
    from pob2opt.combat.resources import VOCAB
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--index", type=Path, required=True)
    ap.add_argument("--json", type=Path, required=True)
    args = ap.parse_args(argv)
    db = sqlite3.connect(f"file:{args.index.resolve().as_posix()}?mode=ro", uri=True)
    calc = dict(db.execute("select idx, calc from derived"))
    readers = {}
    for stat, func in db.execute("select distinct stat, func from refs order by stat, func"):
        readers.setdefault(stat, []).append(hex(func) if func else None)
    rows = [{"stat": s, "index": i, "status": status, "calc": hex(calc[i]) if calc.get(i) else None, "functions": readers.get(i, [])[:12],
             "read_by_the_model": s in VOCAB}
            for i, s, status in db.execute("select idx, id, status from stats order by id") if s in VOCAB or (NAMES.search(s) and not SKIP.search(s))]
    by_status = {}
    for r in rows:
        by_status.setdefault(r["status"], []).append(r["stat"])
    args.json.write_text(json.dumps({"stats": len(rows), "by_status": {k: len(v) for k, v in sorted(by_status.items())},
                                     "no_reference": by_status.get("no reference found", []), "rows": [r for r in rows if r["read_by_the_model"]]}, indent=1) + "\n",
                         encoding="utf-8", newline="\n")
    print({k: len(v) for k, v in by_status.items()})


if __name__ == "__main__":
    main()
