"""Compare the decompiled text of paired functions of two builds after normalising addresses, stat numbers and variable names.

    python scripts/new_build_formulas.py <old functions.sqlite> <new leaf.jsonl> <pairs.sqlite> <old exe> <new exe> <old Stats.jsonl> <new Stats.jsonl> <out.json> [--show RVA ...]

A cached read of a computed stat becomes STAT(id), a call the old address of its target, a read-only constant its value, a variable its
number of first use. What still differs is a real difference of the function or of how the compiler laid it out: read those by hand. The
output holds decompiled lines, so it stays outside the repository; --show prints the differing lines of one function. `facts` lists what only one side reads,
calls or compares with.
"""
import argparse
import difflib
import json
import re
import sqlite3
import struct
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exe_stat_index as esi  # noqa: E402

CAST = r"\*\((?:u?int|float|undefined4|uint|byte|char|undefined1|ushort|undefined8|longlong|ulonglong)\s*\*\)"
WORD = rf"{CAST}\((\w+)\[1\](?: \+ \w+)?\)|{CAST}(\w+)\[1\]"


class Text:
    def __init__(self, exe, stats, getter, rename):
        self.image, self.ids = esi.Image(Path(exe).read_bytes()), ["row 0"] + [r["Id"] for r in esi.load_stats(stats)]
        self.getter, self.rename = getter, rename

    def data(self, m):
        rva = int(m[2], 16) - 0x140000000
        s = self.image.section(rva)
        if s and s[0] in (".rdata", "_RDATA"):
            b = self.image.read(rva, 8)
            f = struct.unpack("<f", b[:4])[0]
            g = struct.unpack("<d", b)[0]
            if m[1] == "PTR" or b[4:] == b"\x01\0\0\0"[:0] + struct.pack("<Q", 0x140000000)[4:]:
                return "PTRDATA"
            return f"K<{f:.7g}|{g:.7g}>" if abs(f) > 1e-20 and abs(f) < 1e20 or f == 0 and abs(g) < 1e200 else f"K<{b[:4].hex()}>"
        return "GLOBAL"

    def stat(self, v):
        return self.ids[v] if 0 < v < len(self.ids) else str(v)

    def bit(self, m):
        """`*(uint *)(cache + N) & M` as the number of the stat it asks for."""
        off, mask = int(m[3], 0), int(m[4], 0)
        return f"READBIT {self.stat(off * 8 + mask.bit_length() - 1)}" if mask and mask & (mask - 1) == 0 and off >= 0x40 else m[0]

    def norm(self, c):
        c = re.sub(r"/\*.*?\*/", "", c, flags=re.S)
        body = c[c.index("{"):] if "{" in c else c
        body = re.sub(r"\n  [\w ]+[ \*]+\w+(?: ?\[\d+\])*;(?=\n)", "", body)       # declarations
        g = rf"(?:FUN_|func_0x0*){0x140000000 + self.getter:x}"
        body = re.sub(rf"{g}\(([^,()]+(?:\([^()]*\))?[^,()]*),(0x[0-9a-f]+|\d+)\)", lambda m: f"GET({self.stat(int(m[2], 0))})", body)
        body = re.sub(r"\(\*\((?:u?int|byte|char|ushort|undefined4) \*\)\((\w+)\[1\](?: \+ \w+)?\) & \w+\) == 0", "NOTREAD", body)
        body = re.sub(r"\(\*\((?:u?int|byte|char|ushort|undefined4) \*\)\((\w+)\[1\](?: \+ \w+)?\) & \w+\) != 0", "READ", body)
        body = re.sub(r"-1 < \*\((?:int|char|short) \*\)\((\w+)\[1\](?: \+ \w+)?\)", "NOTREAD", body)
        body = re.sub(r"\*\((?:int|char|short) \*\)\((\w+)\[1\](?: \+ \w+)?\) < 0", "READ", body)
        body = re.sub(r"\*\((\w+) \*\)\((\w+|\*\([\w ]+\*\*?\)\(\w+ \+ 8\)) \+ (0x[0-9a-f]+|\d+)\) & (0x[0-9a-f]+|\d+)", self.bit, body)
        body = re.sub(r"\b(p([bcuis])Var\d+)\[(0x[0-9a-f]+|\d+)\] & (0x[0-9a-f]+|\d+)", lambda m: self.bit((m[0], "", m[1], str(int(m[3], 0) * {"b": 1, "c": 1, "s": 2}.get(m[2], 4)), m[4])), body)
        body = re.sub(r"\b\*(p([bcuis])Var\d+) & (0x[0-9a-f]+|\d+)", lambda m: self.bit((m[0], "", m[1], "0", m[3])), body)
        body = re.sub(r"\*\((int|char|short) \*\)\((\w+) \+ (0x[0-9a-f]+|\d+)\) < 0", lambda m: self.bit((m[0], "", m[2], m[3], str(1 << {"int": 31, "char": 7, "short": 15}[m[1]]))), body)
        body = re.sub(r"-1 < \*\((int|char|short) \*\)\((\w+) \+ (0x[0-9a-f]+|\d+)\)", lambda m: self.bit((m[0], "", m[2], m[3], str(1 << {"int": 31, "char": 7, "short": 15}[m[1]]))), body)
        store = r"\*\([\w ]+\*\)\(\w+\[1\](?: \+ \w+)?\) =[^;]*;\s*"
        put = r"\*\([\w ]+\*\)\(\*\w+ \+ \w+\) = [^;]*;\s*"
        get = r"\*\([\w ]+\*\)\(\*\w+ \+ \w+\)"
        for _ in range(3):
            body = re.sub(rf"if \(NOTREAD\) \{{\s*(\w+) = (?:\(\w+\))?GET\(([^()]*(?:\([^()]*\))?[^()]*)\);\s*(?:{put}|{store}){{0,3}}\}}\s*else \{{\s*\1 = {get};\s*\}}", r"\1 = STAT(\2);", body)
            body = re.sub(rf"if \(READ\) \{{\s*(\w+) = {get};\s*\}}\s*else \{{\s*\1 = (?:\(\w+\))?GET\(([^()]*(?:\([^()]*\))?[^()]*)\);\s*(?:{put}|{store}){{0,3}}\}}", r"\1 = STAT(\2);", body)
        body = re.sub(r"(?:FUN_|func_0x0*|LAB_|thunk_FUN_)([0-9a-f]{9})\b", lambda m: self.rename(int(m[1], 16) - 0x140000000), body)
        body = re.sub(r"_?(DAT|PTR|s|u|UNK|fRam0*|_)_?(?:\w*?_)?(14[0-9a-f]{7})\b", self.data, body)
        body = re.sub(r"\b(\w+)\[1\] \+ (0x[0-9a-f]+|\d+)", "BITS", body)
        body = re.sub(r"\(\*(\w+) \+ (0x[0-9a-f]+|\d+)\)", lambda m: f"CACHE({self.stat(int(m[2], 0) // 4)})", body)
        body = re.sub(r"((?:0x[0-9a-f]{3,}|\b[1-9]\d{3,}))\b", lambda m: self.big(m[1]), body)
        names = {}
        body = re.sub(r"\b(?:[a-z]{1,3}[A-Z]\w*?\d+|local_\w+|param_\d+|[a-z]+Stack\w*|in_\w+|extraout_\w+|unaff_\w+|auStack\w*)\b", lambda m: names.setdefault(m[0], f"v{len(names)}"), body)
        lines = [re.sub(r"\s+", " ", x).strip() for x in body.splitlines() if x.strip(" {}\n;")]
        # what the cache of computed stats keeps for itself, and jumps the decompiler had to spell out
        noise = re.compile(r"^(\*\([\w ]+\*\)\(?BITS\)? = .*|\*\([\w ]+\*\)v\d+\[1\] = .*|\*\([\w ]+\*\)CACHE\(.*\) = v\d+;|v\d+ = (\(\w+ \*\))?\*?v\d+;|v\d+ = \([\w ]+\*?\)v\d+(\[\d\])?;|v\d+ = v\d+\[1\];|\} else|else|do|goto \w+;|\w+:|v\d+ = 0(\.0)?;)$")
        return [x for x in lines if not noise.match(x) and not re.search(r'\b(READBIT|READ|NOTREAD)\b', x)]

    def big(self, t):
        v = int(t, 0)
        return "#" + self.ids[v] if 1018 < v < len(self.ids) and v % 500 and v & (v - 1) else t


def facts(lines):
    """What a function reads and compares, without order or layout: stat ids, called functions, float constants, whole numbers that are no offset."""
    t = "\n".join(lines)
    return {"stats": {*re.findall(r"(?:STAT|GET|CACHE)\(([^()]+)\)", t), *re.findall(r"#([^\s,()\[\]]+)(?=\)|,)", t)}, "calls": set(re.findall(r"\bF_[0-9a-f]+\b", t)),
            "floats": {x for x in re.findall(r"K<([^|>]+)\|", t) if "#" not in x}, "literals": set(re.findall(r"(?<![\w.])\d+\.\d+\b", t)),
            "tests": {f"{m[1]} {int(m[2], 0)}" for m in re.finditer(r"(==|!=|<=|<|>=|>|\*|/|&) (0x[0-9a-f]+|\d+)\b(?!\.)", t)}
            | {f"{int(m[1], 0)} {m[2]}" for m in re.finditer(r"(?<![\w.])(0x[0-9a-f]+|\d+) (<=|<|\*)", t)}}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for n in ("old_db", "new_text", "pairs", "old_exe", "new_exe", "old_stats", "new_stats", "out"):
        ap.add_argument(n)
    ap.add_argument("--show", nargs="*", default=[])
    ap.add_argument("--getter", type=lambda x: int(x, 16), default=0x2B74A70, help="old address of the stat getter")
    a = ap.parse_args()
    db = sqlite3.connect(a.pairs)
    pair = {o: n for o, n in db.execute("select old, new from pair where new is not null")}
    back = {n: o for o, n in pair.items()}
    old = Text(a.old_exe, a.old_stats, a.getter, lambda r: f"F_{r:x}" if r in pair else "F_unpaired")
    new = Text(a.new_exe, a.new_stats, pair[a.getter], lambda r: f"F_{back[r]:x}" if r in back else "F_unpaired")
    source = sqlite3.connect(a.old_db)
    rows, tally = {}, Counter()
    show = {int(x, 16) for x in a.show}
    for line in open(a.new_text, encoding="utf-8"):
        if not line.strip():
            continue
        o = json.loads(line)
        x = back.get(o["rva"])
        if x is None or show and x not in show:
            continue
        r = source.execute("select c from fn where rva = ?", (x,)).fetchone()
        if not r or not r[0] or not o.get("c"):
            tally["no text"] += 1
            rows[hex(x)] = {"new": hex(o["rva"]), "same": None}
            continue
        p, q = old.norm(r[0]), new.norm(o["c"])
        d = [z for z in difflib.unified_diff(p, q, lineterm="", n=0) if z[:3] not in ("---", "+++") and z[:2] != "@@"]
        flat = lambda t: Counter(" ".join(sorted(re.findall(r"[^\s()]+", re.sub(r"\((?:u?int|longlong|ulonglong|undefined\d|float)\)", "", re.sub(r"\bv\d+\b", "v", z))))) for z in t)
        bag = [list(((flat(p) - flat(q))).elements()), list((flat(q) - flat(p)).elements())]
        kind = "same" if not d else "same lines, other order or names" if not bag[0] and not bag[1] else "differs"
        tally[kind] += 1
        x_facts, y = facts(p), facts(q)
        rows[hex(x)] = {"new": hex(o["rva"]), "same": kind, "diff": bag if kind == "differs" else [],
                        "facts": {k: [sorted(v - y[k]), sorted(y[k] - v)] for k, v in x_facts.items() if v != y[k]} if kind == "differs" else {}}
        if show:
            print(f"== {x:#x} -> {o['rva']:#x} {kind}\n" + "\n".join(d))
    if not show:
        Path(a.out).write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print(dict(tally))


if __name__ == "__main__":
    main()
