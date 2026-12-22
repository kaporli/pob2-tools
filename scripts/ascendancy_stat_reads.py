"""Where the client reads each stat of the ascendancy rules (#381): the executable's stat index and the client dump.

    python scripts/ascendancy_stat_reads.py --index <stat_index.sqlite of scripts/exe_stat_index.py> --dump <client dump dir> --json FILE

Per stat of `combat.ascendancy.VOCAB`: its index, the status of the stat index, and the RVAs of the functions that read it. For a stat without
a reference in the executable, also the files of the dump that hold its id. Read only, ids and RVAs only.
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

from pob2opt.combat import ascendancy

NONE = "no reference found"


def reads(db):
    out = {}
    for stat in ascendancy.VOCAB:
        row = db.execute("select idx, status from stats where id=?", (stat,)).fetchone()
        if row is None:
            raise ValueError("stat not in the index: " + stat)
        found = db.execute("select distinct func from refs where stat=? and func is not null order by func", (row[0],))
        out[stat] = {"index": row[0], "status": row[1], "functions": [hex(f) for f, in found]}
    return out


def dump_files(root, stats):
    out = {s: [] for s in stats}
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        data = path.read_bytes()
        for s in stats:
            if s.encode() in data or s.encode("utf-16-le") in data:
                out[s].append(path.relative_to(root).as_posix())
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--index", type=Path, required=True)
    ap.add_argument("--dump", type=Path, required=True)
    ap.add_argument("--json", type=Path, required=True)
    args = ap.parse_args(argv)
    db = sqlite3.connect(f"file:{args.index.as_posix()}?mode=ro", uri=True)
    rows = reads(db)
    for stat, files in dump_files(args.dump, [s for s, r in rows.items() if r["status"] == NONE]).items():
        rows[stat]["dump_files"] = files
    args.json.write_text(json.dumps({"schema": "ascendancy-stat-reads/2", "steam_build": args.dump.name, "stats": rows}, indent=1, sort_keys=True) + "\n",
                         encoding="utf-8", newline="\n")
    print(len(rows), "stats,", sum(r["status"] == NONE for r in rows.values()), "without a reference in the executable")
    return 0


if __name__ == "__main__":
    sys.exit(main())
