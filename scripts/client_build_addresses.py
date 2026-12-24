"""Writes the table that gives the address in the new client build for each address of the old build the repository names.

    python scripts/client_build_addresses.py <pairs.sqlite> [--cited] [--check]

Two inputs. The pairs come from `scripts/client_build_functions.py`, which proves for most functions that only registers, offsets, table numbers
and stat numbers moved. What it calls changed was read by hand: `READ` holds the verdict and the reason, and the new address where no function
can be paired (constants, the end of a function). A changed function without a verdict stops the script.

The addresses are those the table and `READ` already hold. --cited adds the ones specs, evidence, code and tests name now; an address that a file
about the new build (`NEW_BUILD`) names is left out. --check writes nothing and says which rows differ.
"""
import argparse
import bisect
import csv
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "docs/evidence/CLIENT-DIFF-388"
TABLE, READ = FOLDER / "addresses-27491293-27615557.csv", FOLDER / "read-27491293-27615557.csv"
HEX = re.compile(r"(?<![0-9a-zA-Z_#])(?:FUN_|DAT_|0x)([0-9a-fA-F]{4,10})\b")
WHERE = ("docs/specs/**/*.md", "docs/evidence/**/*.md", "pob2-optimizer/pob2opt/**/*.py", "scripts/*.py", "tests/**/*.py")
NEW_BUILD = re.compile(r"client-build-rules\.md$|stat_status_\w+\.py$|client_build\w*\.py$|coins\.py$")
PROVEN = ("identical", "moved", "layout", "registers")  # classes of `client_build_functions` that leave the rule as it was
SAME, CHANGED, UNREAD, INLINED = "same", "changed", "not read in full", "inlined in its caller"
VERDICTS = (SAME, CHANGED, UNREAD, INLINED, "constant", "end of a function", "rule")
INSIDE = " (inside this function; no exact counterpart)"


def cited():
    """Every address-like number of the repository's text and code, without those the files about the new build name."""
    out, other = set(), set()
    for f in (f for glob in WHERE for f in ROOT.glob(glob)):
        for m in HEX.finditer(f.read_text(encoding="utf-8", errors="replace")):
            v = int(m[1], 16)
            (other if NEW_BUILD.search(f.as_posix()) else out).add(v - 0x140000000 if v >= 0x140000000 else v)
    return out - other


def rows_of(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def read(path):
    """{old address: (new address or "", verdict)} of the hand verdicts."""
    out = {}
    for r in rows_of(path):
        if r["verdict"] not in VERDICTS or not r["reason"]:
            raise ValueError(f"{r['old']}: a verdict of {VERDICTS} and a reason are needed")
        out[int(r["old"], 16)] = r["new"], r["verdict"]
    return out


def table(addresses, db, by_hand, strict=True):
    """[(old, new, rule)] as the file holds them. strict: an address in no function and without a verdict is an error, not left out."""
    pairs = {old: (new, size, kind) for old, new, size, kind in db.execute("select old, new, old_size, class from pair")}
    frags = db.execute("select start, stop, func from frag order by start").fetchall()
    starts, out, missing = [f[0] for f in frags], [], []
    for a in sorted(addresses):
        i = bisect.bisect_right(starts, a) - 1
        f = frags[i][2] if i >= 0 and a < frags[i][1] else None
        if f is None:
            if a in by_hand and by_hand[a][0]:
                out.append((hex(a), *by_hand[a]))
            elif strict:
                missing.append(hex(a))
            continue
        new, size, kind = pairs[f]
        if not strict and a < 0x10000 and (a != f or size <= 16):
            continue  # a small number, not an address
        if f not in by_hand and kind not in PROVEN:
            missing.append(hex(f))
            continue
        rule = by_hand[f][1] if f in by_hand else SAME
        if new is None and f in by_hand and by_hand[f][0]:
            new = int(by_hand[f][0], 16)  # paired by hand
        if new is None:
            out.append((hex(a), "", rule))
        elif a == f or kind in ("identical", "moved"):
            out.append((hex(a), hex(new + a - f), rule))
        else:
            out.append((hex(a), hex(new), rule + INSIDE))
    if missing:
        raise ValueError(f"no verdict in {READ.name}: {', '.join(dict.fromkeys(missing))}")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pairs", type=Path), ap.add_argument("--cited", action="store_true"), ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if not a.pairs.is_file():
        ap.error(f"{a.pairs} is not a file")
    by_hand, db = read(READ), sqlite3.connect(a.pairs)
    had = {r["old"]: (r["old"], r["new"], r["rule"]) for r in rows_of(TABLE)} if TABLE.exists() else {}
    got = {r[0]: r for r in table({int(o, 16) for o in had} | by_hand.keys(), db, by_hand)}
    if a.cited:
        got = {**{r[0]: r for r in table(cited(), db, by_hand, strict=False)}, **got}
    got = sorted(got.values(), key=lambda r: int(r[0], 16))
    moved = [r for r in got if had.get(r[0]) != r]
    for r in moved:
        print(*had.get(r[0], (r[0], "new row")), "->", *r[1:])
    print(f"{len(got)} rows, {len(moved)} differ from the file")
    if a.check:
        return 1 if moved else 0
    TABLE.write_text("old,new,rule\n" + "".join(",".join(r) + "\n" for r in got), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
