"""Search for a client reader of every stat the two models of #316 claim: the stat index, the decompiled functions, the executable's bytes
and the client dump. Prints and writes only the stats without a reader in the index.

    python scripts/check_defence3_readers.py --analysis <pob2-exe-analysis/<build>> --exe <game executable> --dump <pob2-client-dump/<build>> --json FILE

Per stat: `index` (its number), `constants` (calls that pass the number to a function that is not a stat reader), `code` (decompiled functions
that hold the number as an argument of a call), `name_in_exe` (its id as text), `tables` (dump tables, beside Stats, whose rows name it).
"""
import argparse
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-optimizer"))
from pob2opt.combat import hit_taken, resource_pace, thorns  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("analysis", "exe", "dump"):
        ap.add_argument("--" + name, type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    index = sqlite3.connect(f"file:{(args.analysis / 'index/stat_index.sqlite').as_posix()}?mode=ro", uri=True)
    stats = {}
    for stat in sorted({**hit_taken.claims(), **thorns.claims(), **resource_pace.claims()}):
        row = index.execute("select idx, status, constants from stats where id = ?", (stat,)).fetchone()
        if row and row[1] == "no reference found":
            stats[stat] = row
    by_index = {f"{i:x}": s for s, (i, _, _) in stats.items()}
    code = defaultdict(set)
    # A number as a whole argument of a call. Structure offsets (`param + 0x359`) do not match.
    use = re.compile(r"[(,]\s*0x(" + "|".join(by_index) + r")\s*(?:/\*[^*]*\*/)?\s*[,)]")
    functions = sqlite3.connect(f"file:{(args.analysis / 'decompiled/functions.sqlite').as_posix()}?mode=ro", uri=True)
    scanned = 0
    for rva, text in functions.execute("select rva, c from fn where c is not null"):
        scanned += 1
        for m in use.finditer(text):
            code[by_index[m.group(1)]].add(rva)
    raw = args.exe.read_bytes()
    tables = defaultdict(Counter)
    quoted = re.compile('"(' + "|".join(re.escape(s) for s in stats) + ')"')
    for path in sorted((args.dump / "tables").glob("*.jsonl")):
        with open(path, encoding="utf-8") as f:
            for line in f:
                for s in set(quoted.findall(line)):
                    tables[s][path.stem] += 1
    out = {"functions_scanned": scanned, "stats": {s: {
        "index": i, "constants": n, "code": len(code[s]), "name_in_exe": s.encode() in raw or s.encode("utf-16-le") in raw,
        "tables": {t: c for t, c in sorted(tables[s].items()) if t != "Stats"}} for s, (i, _, n) in stats.items()}}
    for s, r in out["stats"].items():
        print(s, r, [hex(x) for x in sorted(code[s])][:6])
    if args.json:
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
