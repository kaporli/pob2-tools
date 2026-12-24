"""The executable addresses the repository cites, and what became of the functions behind them in a new build.

    python scripts/new_build_cited.py <pairs.sqlite of new_build_functions.py> <old exe> <new exe> <out.json> [--calls depth]

Reads docs/specs, docs/evidence, engine code, scripts and tests for hexadecimal numbers that fall in the code or data of the old executable.
A number that is a function start or lies in a function named near it counts for that function; a data address is compared by its value.
"""
import argparse
import bisect
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import exe_stat_index as esi  # noqa: E402

HEX = re.compile(r"(?<![0-9a-zA-Z_#])(?:FUN_|DAT_|0x)([0-9a-fA-F]{4,10})\b")
WHERE = {"specs": "docs/specs/**/*.md", "evidence": "docs/evidence/**/*.md", "engine": "pob2-optimizer/pob2opt/**/*.py",
         "scripts": "scripts/*.py", "tests": "tests/**/*.py"}


def cited():
    out = defaultdict(lambda: defaultdict(set))
    for kind, glob in WHERE.items():
        for f in ROOT.glob(glob):
            if f.name.startswith("new_build_"):
                continue
            for n, line in enumerate(f.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                for m in HEX.finditer(line):
                    v = int(m[1], 16)
                    v -= 0x140000000 if v >= 0x140000000 else 0
                    out[v][kind].add(f"{f.relative_to(ROOT).as_posix()}:{n}")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("pairs"), ap.add_argument("old_exe"), ap.add_argument("new_exe"), ap.add_argument("out", type=Path)
    a = ap.parse_args()
    db = sqlite3.connect(a.pairs)
    pair = {r[0]: r for r in db.execute("select * from pair")}
    frag = db.execute("select start, stop, func from frag order by start").fetchall()
    starts = [f[0] for f in frag]
    old, new = (esi.Image(Path(p).read_bytes()) for p in (a.old_exe, a.new_exe))
    rows, skipped = [], Counter()
    for v, where in sorted(cited().items()):
        s = old.section(v)
        if s is None or v < 0x10000 and not (v in pair and pair[v][2] > 16):
            skipped["not an address of the image or a small number"] += 1
            continue
        if s[0] == ".text":
            i = bisect.bisect_right(starts, v) - 1
            f = frag[i] if i >= 0 and frag[i][0] <= v < frag[i][1] else None
            if f is None:
                skipped["between functions"] += 1
                rows.append({"cited": v, "kind": "gap", "where": {k: sorted(x) for k, x in where.items()}})
                continue
            p = pair[f[2]]
            rows.append({"cited": v, "kind": "function" if v == f[2] else "inside", "function": f[2], "new": p[1], "class": p[4], "how": p[5], "why": p[6],
                         "sizes": [p[2], p[3]], "where": {k: sorted(x) for k, x in where.items()}})
        else:
            rows.append({"cited": v, "kind": "data " + s[0], "value": (old.read(v, 8) or b"").hex(), "where": {k: sorted(x) for k, x in where.items()}})
    a.out.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    seen = {}
    for r in rows:
        if "function" in r:
            seen.setdefault(r["function"], r["class"])
    print(Counter(r["kind"] for r in rows), dict(skipped))
    print(len(seen), "functions:", Counter(seen.values()))


if __name__ == "__main__":
    main()
