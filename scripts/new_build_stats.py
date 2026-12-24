"""The calculated stats of two builds side by side, by stat id: which got another calculating function, other inputs or are new.

    python scripts/new_build_stats.py <old stat_index.sqlite> <new stat_index.sqlite> <pairs.sqlite> <cited.json> <out.json> [--seeds FILE]

This also checks the pairing: the function that calculates a stat in the old build must be paired with the one that calculates the same stat in the
new build. --seeds writes the new addresses of every cited or calculating function that is not proven equal, for a decompile of just those.
"""
import argparse
import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path


def side(path):
    db = sqlite3.connect(path)
    ids = dict(db.execute("select idx, id from stats"))
    return db, ids


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for n in ("old", "new", "pairs", "cited", "out"):
        ap.add_argument(n)
    ap.add_argument("--seeds", type=Path)
    a = ap.parse_args()
    (o, io), (n, inn) = side(a.old), side(a.new)
    pair = {r[0]: r for r in sqlite3.connect(a.pairs).execute("select * from pair")}
    calc = [{ids[r[0]]: r[1] for r in db.execute("select stat, calc from registrations where effective and calc != 0 order by init_order")} for db, ids in ((o, io), (n, inn))]
    reads = []
    for db, ids in ((o, io), (n, inn)):
        m = defaultdict(set)
        for f, s in db.execute("select distinct func, stat from refs where role = 'read'"):
            m[f].add(ids.get(s, s))
        reads.append(m)
    out, tally = {"mispaired": [], "calculators": {}, "readers": {}}, Counter()
    for s in calc[0]:
        if s not in calc[1]:
            tally["gone"] += 1
            out["calculators"][s] = "gone"
            continue
        x, y = calc[0][s], calc[1][s]
        p = pair.get(x)
        if p is None or p[1] != y:
            out["mispaired"].append([s, x, y, p and p[1], p and p[4]])
            tally["paired otherwise"] += 1
        else:
            tally["pairing agrees"] += 1
    out["new_stats"] = sorted(s for s in calc[1] if s not in calc[0])
    for x, p in pair.items():
        if p[1] and reads[0].get(x, set()) != reads[1].get(p[1], set()):
            out["readers"][x] = [p[1], p[4], sorted(map(str, reads[0].get(x, set()) - reads[1].get(p[1], set()))), sorted(map(str, reads[1].get(p[1], set()) - reads[0].get(x, set())))]
    cited = {r["function"]: r for r in json.loads(Path(a.cited).read_text()) if "function" in r}
    want = {**{x: calc[1].get(s) for s, x in calc[0].items()}, **{x: r["new"] for x, r in cited.items()}}
    doubt = {x: (pair[x][1] if x in pair else None) or y for x, y in want.items() if x not in pair or pair[x][4] not in ("moved", "identical", "registers", "layout")}
    out["doubt"] = [[x, y] for x, y in sorted(doubt.items())]
    Path(a.out).write_text(json.dumps(out, indent=1), encoding="utf-8")
    if a.seeds:
        a.seeds.write_text("\n".join(str(y) for y in sorted({y for y in doubt.values() if y})) + "\n")
    print(dict(tally), "new calculated stats", len(out["new_stats"]), "functions whose stat reads differ", len(out["readers"]))
    print("to decompile:", len({y for y in doubt.values() if y}), "without a counterpart:", [hex(x) for x, y in doubt.items() if not y])
    print("calculators by class", Counter(pair[x][4] if x in pair else "?" for x in set(calc[0].values())))


if __name__ == "__main__":
    main()
