"""What the client executable does with each stat of the support effects vocabulary (#379), from the stat index of #374 (read only, static).

    python scripts/check_support_stats_exe.py --index stat_index.sqlite --json FILE

For each stat: the index's status and the derived stats it is an input of. "no reference found" means no load, registration or list by that
index; it does not prove the stat does nothing. The JSON holds client addresses: write it outside the repository.
"""
import argparse
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

from pob2opt.catalog.support_effects import VOCAB


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--index", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    db = sqlite3.connect(f"file:{args.index.resolve().as_posix()}?mode=ro", uri=True)
    out = {}
    for stat, (channel, _, _) in sorted(VOCAB.items()):
        idx, status = db.execute("select idx, status from stats where id=?", (stat,)).fetchone()
        feeds = db.execute("select distinct s.id, g.calc from inputs i join registrations g on g.id=i.reg join stats s on s.idx=g.stat "
                           "where i.stat=? and g.effective order by 1", (idx,)).fetchall()
        out[stat] = {"channel": channel, "status": status, "input_of": {s: hex(c or 0) for s, c in feeds}}
    count = Counter(v["status"] for v in out.values())
    print(dict(count))
    if args.json:
        args.json.write_text(json.dumps({"counts": dict(sorted(count.items())), "stats": out}, indent=1, sort_keys=True) + "\n",
                             encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
