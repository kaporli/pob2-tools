"""Machine code comparison of paired functions of two builds, for the ones whose decompiled text differs.

    python scripts/new_build_steps.py facts|steps|asm <paths.json> [RVA ...]      (facts without an RVA: every pair that differs in "formulas")
    python scripts/new_build_steps.py constants <paths.json>

paths.json: {"old_exe", "new_exe", "old_stats", "new_stats", "pairs", "formulas", "cited"}. `facts`: the calls (by old address), float constants and
whole numbers only one side has. `steps`: the instruction diff with registers, offsets and addresses masked; an indirect call stays visible.
`asm`: the plain disassembly diff. `constants`: the cited data addresses paired through the instructions that read them, with both values,
and the cited end addresses. facts misses an indirect call and a changed branch, so steps settles a function that facts calls equal.
Prints machine code, so its output stays outside the repository.
"""
import bisect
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

RIP = re.compile(r"\[rip ([+-]) (0x[0-9a-f]+|\d+)\]")


class Pair:
    def __init__(self, paths):
        p = self.paths = json.loads(Path(paths).read_text(encoding="utf-8"))
        self.images = [esi.Image(Path(p[k]).read_bytes()) for k in ("old_exe", "new_exe")]
        self.functions = [i.functions() for i in self.images]
        self.ids = [["row 0"] + [r["Id"] for r in esi.load_stats(p[k])] for k in ("old_stats", "new_stats")]
        self.new = dict(sqlite3.connect(p["pairs"]).execute("select old, new from pair where new is not null"))
        self.old = {n: o for o, n in self.new.items()}
        self.decode = esi.decoder()

    def code(self, side, rva):
        for b, e in self.functions[side].get(rva, ()):
            yield from self.decode(b, self.images[side].read(b, e - b))

    def target(self, side, t):
        return hex(t) if side == 0 else hex(self.old.get(t, -1))

    def facts(self, side, rva):
        image, ids, (calls, floats, numbers) = self.images[side], self.ids[side], (Counter(), Counter(), Counter())
        for a, size, m, o in self.code(side, rva):
            if m in ("call", "jmp") and o.startswith("0x") and (m == "call" or int(o, 16) in self.functions[side]):
                calls[self.target(side, int(o, 16))] += 1
            q = RIP.search(o)
            if q and m.endswith(("ss", "sd", "ps", "pd")) and image.constant(t := a + size + int(q[1] + q[2], 0)):
                raw = image.read(t, 8)
                floats[f"{struct.unpack('<d', raw)[0]:.7g}d" if m.endswith(("sd", "pd")) else f"{struct.unpack('<f', raw[:4])[0]:.7g}"] += 1
            q = re.search(r", (-?0x[0-9a-f]+|-?\d+)$", o)
            if q and m in ("cmp", "imul", "mov", "add", "sub") and "[" not in o.split(",")[0]:
                v = int(q[1], 0)
                if m == "cmp" or v <= 0xffff and not (m in ("add", "sub") and "rsp" in o):
                    numbers[f"{m} {ids[v] if 1018 < v < len(ids) else v}"] += 1
                elif 0x38000000 <= v <= 0x46000000:
                    floats[f"{struct.unpack('<f', struct.pack('<I', v))[0]:.7g}"] += 1
        return calls, floats, numbers

    def differing(self, rva):
        a, b = self.facts(0, rva), self.facts(1, self.new[rva])
        return {k: [dict(u - v), dict(v - u)] for k, u, v in zip(("calls", "floats", "numbers"), a, b) if u != v}

    def steps(self, side, rva):
        out = []
        for a, size, m, o in self.code(side, rva):
            if m.startswith("nop") or m == "int3":
                continue
            if m == "call" and o.startswith("0x"):
                o = self.target(side, int(o, 16))
            elif m.startswith("j"):
                o = ""
            else:
                o = re.sub(r"\b(r[a-z0-9]+|e[a-d]x|e[sd]i|ebp|[a-d][lhx]|[sd]il?|bpl?|xmm\d+)\b", "R", RIP.sub("[G]", o))
                o = re.sub(r"\[R(?: \+ R(?:\*\d)?)?(?: [+-] \w+)?\]", "[M]", re.sub(r"0x[0-9a-f]{3,}", "N", o))
            out.append(f"{m} {o}")
        last = max((i for i, x in enumerate(out) if x.strip() == "ret"), default=len(out))
        return out[:last + 1]  # what follows the last return is a jump table

    def sites(self, wanted):
        """{address: old functions that hold a rip relative reference to it}, from a scan of the 4 byte displacements."""
        import numpy as np
        _, va, _, raw, size = self.images[0].by_name[".text"]
        b, order, out = np.frombuffer(self.images[0].data[raw:raw + size], dtype=np.uint8), sorted(self.functions[0]), {}
        for k in range(4):
            d = b[k:len(b) - (len(b) - k) % 4].view("<i4").astype(np.int64)
            pos = np.arange(len(d)) * 4 + k + va
            for extra in (4, 5, 8):
                t = d + pos + extra
                for w in wanted:
                    for i in np.nonzero(t == w)[0][:400]:
                        out.setdefault(w, set()).add(order[bisect.bisect_right(order, int(pos[i])) - 1])
        return out

    def refs(self, side, rva):
        return [a + s + int(q[1] + q[2], 0) for a, s, _, o in self.code(side, rva) if (q := RIP.search(o))]

    def constants(self, cited):
        wanted, out = {y["cited"] for y in cited if y["kind"].startswith("data")}, {}
        for w, functions in sorted(self.sites(wanted).items()):
            c = Counter()
            for x in sorted(functions)[:40]:
                if x in self.new:
                    a, b = self.refs(0, x), self.refs(1, self.new[x])
                    if len(a) == len(b):
                        c.update({q for p, q in zip(a, b) if p == w})
            n = c.most_common(1)[0][0] if c else None
            out[w] = n, *((i.read(t, 8) or b"").hex() if t else "" for i, t in zip(self.images, (w, n)))
        order = sorted(self.functions[0])
        for y in cited:
            if y["kind"] == "gap":
                s = order[bisect.bisect_right(order, y["cited"]) - 1]
                ends = [max(e for _, e in f[r]) for f, r in zip(self.functions, (s, self.new[s]))] if s in self.new else None
                out[y["cited"]] = (ends[1] + y["cited"] - ends[0] if ends else None), "end of a function", "end of a function"
        return out


def main():
    mode, paths, todo = sys.argv[1], sys.argv[2], [int(x, 16) for x in sys.argv[3:]]
    p = Pair(paths)
    if mode == "constants":
        for old, (new, x, y) in p.constants(json.loads(Path(p.paths["cited"]).read_text(encoding="utf-8"))).items():
            print(hex(old), "->", hex(new) if new else None, x, y)
        return
    if not todo:
        todo = [int(x, 16) for x, v in json.loads(Path(p.paths["formulas"]).read_text(encoding="utf-8")).items() if v["same"] == "differs"]
    for x in todo:
        print(hex(x), hex(p.new[x]), end=" ")
        if mode == "facts":
            print(p.differing(x) or "same calls, constants and numbers")
        else:
            a, b = ([f"{m} {o}" for _, _, m, o in p.code(s, r)] if mode == "asm" else p.steps(s, r) for s, r in ((0, x), (1, p.new[x])))
            print(len(a), len(b), *(z for z in difflib.unified_diff(a, b, n=2 * (mode == "asm"), lineterm="") if z[:3] not in ("---", "+++")), sep="\n  ")


if __name__ == "__main__":
    main()
