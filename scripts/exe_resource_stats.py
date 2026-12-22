"""How the game executable refers to the resource stats, from the stat index (#375).

    python scripts/exe_resource_stats.py --index <stat_index.sqlite> --json out.json

The index (`scripts/exe_stat_index.py`, #374) holds every reference to a `Stats` row in the executable. This lists the player stats whose id
names Glory, Combo, Infusion, Remnant, Darkness or Eclipse, and the vocabulary of `combat.resources`, by status, and names the stats of the
vocabulary without a reference. The functions of one stat: `scripts/exe_stat_index.py stat <id>`. "no reference found" means the client has no code for the stat by name: it can still be applied by the server, or read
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
    rows = [(s, status) for s, status in db.execute("select id, status from stats order by id")
            if s in VOCAB or (NAMES.search(s) and not SKIP.search(s))]

    def count(rows):
        return {k: sum(status == k for _, status in rows) for k in sorted({status for _, status in rows})}
    model = [r for r in rows if r[0] in VOCAB]
    out = {"stats": len(rows), "by_status": count(rows), "read_by_the_model": {"stats": len(model), "by_status": count(model),
           "no_reference": [s for s, status in model if status == "no reference found"]}}
    args.json.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(out["by_status"], out["read_by_the_model"]["by_status"])


if __name__ == "__main__":
    main()
