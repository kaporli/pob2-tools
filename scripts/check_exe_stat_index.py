"""Check of the executable stat index (#374) against the decompile, a second reading of the same code by another tool.

    python scripts/check_exe_stat_index.py [--json out.json]

1. Wrappers. A function whose decompiled text hands one of its parameters on, unchanged, to a known getter or wrapper in the place of the
   stat index must be a known wrapper itself. So must one that hands it to a virtual getter, when it is given a literal id from 1024 up.
   Repeated until nothing is added, so a missed wrapper brings its own callers in.
2. Literal ids. Every literal stat index in the text that goes to one of those functions, found in step 1 or known before, or to a
   virtual getter must be in the index. The decompiler copies the target of a tail jump into the caller, so a load also counts when a
   function reached by tail jumps holds it. It also runs on past a call that does not return and through misread jump tables: an id
   that is not in the machine code of the function is listed apart, as text of other code.

Not seen: a parameter that goes through a local variable or a structure, an id computed or read from memory, and a call the decompiler
has no text for. So a clean result covers the literal ids and direct wrappers in the text, not every read of a stat.
Needs capstone. Read only: the output is counts, ids and RVAs. The exit code is 1 when a wrapper or a literal id is missing.
"""
import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exe_stat_index as X  # noqa: E402

CALL = re.compile(r"(?:FUN_14|func_0x00014)([0-9a-f]{7})\(")
VIRTUAL = re.compile(r"\(\*\*\(code \*\*\)(?=[(*])")
SLOT = re.compile(r"\(\*.* \+ (0x[0-9a-f]+|\d+)\)", re.S)
CAST = re.compile(r"^\((?:u?int|u?longlong|u?long|undefined[48]?|dword)\)")
ARGS = {name: n for n, name in enumerate(X.ARG_NAMES)}


def arguments(text, at, most=6):
    """The first `most` arguments of the call whose opening bracket ends at `at`, without casts."""
    out, depth, start = [], 0, at
    for k in range(at, min(len(text), at + 2000)):
        c = text[k]
        if c in "([":
            depth += 1
        elif c in ")]" and depth:
            depth -= 1
        elif c == ")" or c == "," and not depth:
            out.append(text[start:k].strip())
            start = k + 1
            if c == ")" or len(out) == most:
                break
    for n, a in enumerate(out):
        while CAST.match(a):
            a = CAST.sub("", a)
        out[n] = a.removesuffix(" & 0xffffffff").strip("()") if a.startswith("(") else a
    return out


def called(text, at):
    """(vtable offset or None, end of the opening bracket of its arguments) of a call through a pointer that is read at `at`."""
    depth = 1
    for k in range(at, min(len(text), at + 400)):
        depth += (text[k] == "(") - (text[k] == ")")
        if not depth:
            what, rest = text[at:k], re.compile(r"\s*\(").match(text, k + 1)
            m = SLOT.fullmatch(what)
            slot = int(m[1], 0) if m else 0 if what[0] == "*" else None
            return (slot, rest.end()) if rest else (None, 0)
    return None, 0


def read_text(text):
    """(forwards {(callee, position, parameter)}, literals [(callee, position, value)]). A virtual callee is ("V", vtable offset)."""
    forwards, literals = set(), []
    calls = [(int(m[1], 16), m.end()) for m in CALL.finditer(text)]
    for m in VIRTUAL.finditer(text):
        slot, at = called(text, m.end())
        if slot is not None:
            calls.append((("V", slot), at))
    for callee, at in calls:
        for n, a in enumerate(arguments(text, at)):
            if a.startswith("param_") and a[6:].isdigit():
                forwards.add((callee, n, int(a[6:]) - 1))
            elif re.fullmatch(r"0x[0-9a-f]+|\d+", a):
                literals.append((callee, n, int(a, 0)))
    return forwards, literals


def close(known, forwards):
    """`known` {(function, position)} with every function that hands a parameter on to a member. `forwards` {member: {(function, position)}}."""
    out, todo = set(known), list(known)
    while todo:
        for u in forwards.get(todo.pop(), ()):
            if u not in out:
                out.add(u)
                todo.append(u)
    return out


def main(argv=None):
    import sqlite3

    import capstone
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", type=Path, default=X.DEFAULT_DB)
    ap.add_argument("--exe", type=Path, default=X.DEFAULT_EXE)
    ap.add_argument("--decompiled", type=Path, default=X.DEFAULT_DECOMPILED)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    db, image = X.connect(args.db), X.Image(args.exe.read_bytes())
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    known = {(r[0], ARGS[r[1]]) for r in db.execute("select func, arg from stat_parameters where role!='register'")}
    meta = dict(tuple(r) for r in db.execute("select key, value from meta"))
    slots = [int(x, 16) for x in meta.get("virtual_getters", "0x0").split()]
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

    forwards, literals = defaultdict(set), []
    decompiled = sqlite3.connect(f"{args.decompiled.as_uri()}?mode=ro", uri=True)
    functions = 0
    for rva, text in decompiled.execute("select rva, c from fn where c is not null"):
        functions += 1
        passed, ids = read_text(text)
        for callee, n, own in passed:
            if callee != rva:
                forwards[(callee, n)].add((rva, own))
        literals += [(rva, callee, n, v) for callee, n, v in ids if 0 < v <= top]
    decompiled.close()
    given = {(callee, n) for _, callee, n, v in literals if v >= X.LOW_ID}
    relays = {u for k in slots for u in forwards[(("V", k), 1)] if given & close({u}, forwards)}
    closed = close(known | relays, forwards)
    calls = {"direct": 0, "virtual": 0}
    missing = {"direct": set(), "virtual": set(), "text of other code": set()}

    def holds(func, stat):
        return any(stat.to_bytes(4, "little") in image.read(b, e - b)
                   for b, e in db.execute("select start, end from fragments where func=?", (func,)))
    for rva, callee, n, stat in literals:
        virtual = isinstance(callee, tuple)
        if (callee[1] in slots and n == 1 and stat >= X.LOW_ID) if virtual else (callee, n) in closed:
            kind = "virtual" if virtual else "direct"
            calls[kind] += 1
            func = X.containing(db, rva) or rva
            if (stat, func) not in have and not found(stat, func):
                missing[kind if holds(func, stat) else "text of other code"].add((stat, func))
    anywhere = {s for s, _ in have}
    out = {"build": meta["build"], "functions_with_text": functions,
           "wrappers": {"known": len(known), "missing": [[hex(f), X.ARG_NAMES[n]] for f, n in sorted(closed - known)]}, "calls": calls,
           "missing": {k: [[X.label(db, s), hex(f)] for s, f in sorted(v)] for k, v in missing.items()},
           "stats_not_in_the_index_at_all": sorted({X.label(db, s) for v in missing.values() for s, _ in v if s not in anywhere})}
    print(json.dumps(out, indent=1))
    if args.json:
        args.json.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 1 if closed - known or missing["direct"] or missing["virtual"] or out["stats_not_in_the_index_at_all"] else 0


if __name__ == "__main__":
    sys.exit(main())
