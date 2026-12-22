"""Recall of the executable stat index (#374) against the decompile, a second reading of the same code by another tool.

    python scripts/check_exe_stat_index.py [--json out.json]

Every getter call with a literal index in the decompiled text (`functions.sqlite` in the analysis folder) must be in the index. The
decompiler copies the target of a tail jump into the caller, so a load also counts when a function reached by tail jumps holds it.
Needs capstone. Read only: the output is counts, ids and RVAs.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exe_stat_index as X  # noqa: E402

ARG = r"(?:[^(),]|\((?:[^()]|\([^()]*\))*\))*"
DIRECT = re.compile(r"FUN_14([0-9a-f]{7})\(" + ARG + r",(0x[0-9a-f]+|\d+)[,)]")
VIRTUAL = re.compile(r"\(\*\*\(code \*\*\)\*[^;]{0,60}?\)\s*\(" + ARG + r",(0x[0-9a-f]+|\d+)\)")


def main(argv=None):
    import sqlite3

    import capstone
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", type=Path, default=X.DEFAULT_DB)
    ap.add_argument("--exe", type=Path, default=X.DEFAULT_EXE)
    ap.add_argument("--decompiled", type=Path, default=X.ROOT / "decompiled" / "functions.sqlite")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    db, image = X.connect(args.db), X.Image(args.exe.read_bytes())
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    known = {r[0] for r in db.execute("select func from stat_parameters where arg='edx' and role!='register'")}
    have = {tuple(r) for r in db.execute("select stat, func from refs")}
    top = db.execute("select max(idx) from stats").fetchone()[0]
    tails = {}

    def tail_targets(f):
        if f not in tails:
            parts = [tuple(r) for r in db.execute("select start, end from fragments where func=?", (f,))]
            to = {int(t, 16) for b, e in parts for _, _, m, t in md.disasm_lite(image.read(b, e - b), b) if m[0] == "j" and t[:2] == "0x"}
            tails[f] = {X.containing(db, t) for t in to if not any(b <= t < e for b, e in parts)} - {None}
        return tails[f]

    def found(stat, func):
        seen, todo = {func}, [func]
        while todo:
            f = todo.pop()
            if (stat, f) in have:
                return True
            new = tail_targets(f) - seen
            seen |= new
            todo += new
        return False

    calls = {"direct": 0, "virtual": 0}
    missing = {"direct": set(), "virtual": set()}
    decompiled = sqlite3.connect(f"{args.decompiled.as_uri()}?mode=ro", uri=True)
    for rva, text in decompiled.execute("select rva, c from fn where c is not null"):
        hits = [("direct", int(v, 0)) for f, v in DIRECT.findall(text) if int(f, 16) in known]
        hits += [("virtual", int(v, 0)) for v in VIRTUAL.findall(text) if int(v, 0) >= X.LOW_ID]
        for kind, stat in hits:
            if 0 < stat <= top:
                calls[kind] += 1
                func = X.containing(db, rva) or rva
                if (stat, func) not in have and not found(stat, func):
                    missing[kind].add((stat, func))
    anywhere = {s for s, _ in have}
    out = {"calls": calls, "missing": {k: [[X.label(db, s), hex(f)] for s, f in sorted(v)] for k, v in missing.items()},
           "stats_not_in_the_index_at_all": sorted({X.label(db, s) for v in missing.values() for s, _ in v if s not in anywhere})}
    print(json.dumps(out, indent=1))
    if args.json:
        args.json.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 1 if out["stats_not_in_the_index_at_all"] else 0


if __name__ == "__main__":
    sys.exit(main())
