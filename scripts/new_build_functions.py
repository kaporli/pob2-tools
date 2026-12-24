"""Pair the functions of two builds of the game executable by content, and say which changed. Static: both files are only read.

    python scripts/new_build_functions.py decode <exe> <out.pickle> [--starts functions.sqlite] [--jobs 6]
    python scripts/new_build_functions.py match <old.pickle> <new.pickle> <old Stats.jsonl> <new Stats.jsonl> <out.sqlite>

Decode turns every function into a skeleton (mnemonics, registers, operand sizes, jumps inside the function) and the numbers left out of it:
immediates, displacements, call targets and data addresses. Match pairs the functions that calculate the same stat (--index), then those with the same skeleton, first those that occur once, then
by order between two pairs, then by the call sites of paired functions, then by likeness for what is left. The numbers of a pair decide:

  identical  same address, same numbers
  moved      the same after normalising: a call goes to the paired function, a data address holds the same constant, an immediate is the
             same or is the number of the same stat (row + 1 in Stats) in the new build
  layout     the same but for displacements of memory operands that follow one shift of a struct found elsewhere in the executable
  registers  as moved or layout, but the compiler chose other registers for the same steps
  changed    anything else; `why` names the first differences

`Stats` rows are matched by id. The output is addresses and classes, no code. Keep it outside the repository.
"""
import argparse
import bisect
import hashlib
import json
import pickle
import re
import sqlite3
import struct
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from difflib import SequenceMatcher
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import exe_stat_index as esi  # noqa: E402

NUM = re.compile(r"(?<![\w])(0x[0-9a-f]+|\d+)(?![\w])")
_W = {}


BIT = {"test", "or", "bts", "bt"}
SIZE = {"byte": 8, "word": 16, "dword": 32, "qword": 64}
MEM = re.compile(r"(byte|word|dword|qword) ptr \[(\w+)(?: \+ (0x[0-9a-f]+|\d+))?\], (0x[0-9a-f]+|\d+)$")
SIGN = re.compile(r"(byte|word|dword) ptr \[(\w+)(?: \+ (0x[0-9a-f]+|\d+))?\], [a-z]\w+$")
REG = re.compile(r"(\w+), (0x[0-9a-f]+|\d+|\w+)$")
FLIP = {"jl": "jne", "js": "jne", "jge": "je", "jns": "je", "jb": "jne", "jae": "je"}


def bits(code):
    """The computed stats of a thing sit in an array with a bit per stat for "is computed", so the number of a stat also shows as an offset
    and a mask, and the compiler picks test, or, bts, bt or a sign check by the mask. All become one spelling with the bit number as value."""
    out, i = [], 0
    while i < len(code):
        a, s, m, o = code[i]
        nxt = code[i + 1] if i + 1 < len(code) else (0, 0, "", "")
        hit = None
        if m in BIT or m == "cmp":
            g = MEM.match(o)
            if g and g[2] not in ("rsp", "rbp", "rip"):
                v, base = int(g[4], 0), int(g[3] or "0", 0) * 8
                if m in ("bt", "bts"):
                    hit = (base + v, g[2])
                elif m == "cmp":
                    if v == 0 and nxt[2] in ("jl", "jge", "js", "jns"):
                        hit = (base + SIZE[g[1]] - 1, g[2])
                elif v and v & (v - 1) == 0:
                    hit = (base + v.bit_length() - 1, g[2])
                if hit:
                    out.append((a, s, "BITSET" if m in ("or", "bts") else "BITTEST", hit))
            elif m == "cmp" and nxt[2] in ("jl", "jge") and SIGN.match(o):  # against a register that holds 0
                g = SIGN.match(o)
                if g[2] not in ("rsp", "rbp", "rip"):
                    hit = (int(g[3] or "0", 0) * 8 + SIZE[g[1]] - 1, g[2])
                    out.append((a, s, "BITTEST", hit))
            elif m != "cmp":
                g = REG.match(o)
                r = g and esi._REGS.get(g[1])
                if r and g[2][0].isdigit():
                    v = int(g[2], 0)
                    high = 8 if g[1] in ("ah", "bh", "ch", "dh") else 0
                    if m in ("bt", "bts"):
                        hit = (v, r[0])
                    elif v and v & (v - 1) == 0:
                        hit = (v.bit_length() - 1 + high, r[0])
                    if hit:
                        out.append((a, s, "BITSET" if m in ("or", "bts") else "BITTEST", hit))
                elif r and m == "test" and g[1] == g[2] and nxt[2] in ("js", "jns"):
                    hit = (r[1] * 8 - 1, r[0])
                    out.append((a, s, "BITTEST", hit))
        if not hit:
            out.append(code[i])
        elif out[-1][2] == "BITTEST" and nxt[2] in FLIP:
            out.append((nxt[0], nxt[1], FLIP[nxt[2]], nxt[3]))
            i += 1
        i += 1
    return out


def normal(start, parts, image, decode):
    """(skeleton lines, [(line, kind, value)]) of a function."""
    code = []
    for b, e in parts:
        code += [(a, s, m, o) for a, s, m, o in decode(b, image.read(b, e - b))]
    while code and code[-1][2] in ("int3", "nop"):
        code.pop()
    code = bits(code)
    at = {c[0]: i for i, c in enumerate(code)}
    lines, nums = [], []
    for i, (addr, size, mn, text) in enumerate(code):
        if mn in ("nop", "int3"):
            lines.append(mn)
            continue
        if mn[:3] == "BIT":
            lines.append(f"{mn} {text[1]}")
            nums.append((i, "bit", text[0]))
            continue
        if text[:2] == "0x" and (mn == "call" or mn[0] == "j" or mn.startswith("loop")):
            t = int(text, 16)
            if t in at and mn != "call":
                lines.append(f"{mn} >{at[t] - i}")
            else:
                lines.append(f"{mn} F")
                nums.append((i, "call", t))
            continue
        if "[rip" in text:
            m = re.search(r"\[rip ([+-]) (0x[0-9a-f]+|\d+)\]", text)
            if m:
                t = addr + size + int(m[2], 0) * (1 if m[1] == "+" else -1)
                nums.append((i, "data", (t, esi._PTR.get(text[:m.start()].split(",")[-1].split(" ptr")[0].strip(), 0) if " ptr" in text else 0)))
                text = text[:m.start()] + "[R]" + text[m.end():]
            # an immediate after the address stays below
        def put(m, i=i, text=text):
            v, left = int(m[1], 0), text[:m.start()]
            inside = left.count("[") > left.count("]")
            if inside and re.search(r"\*\s*$", left):
                return m[1]
            if inside:
                sign = -1 if re.search(r"-\s*$", left) else 1
                nums.append((i, "disp", (sign * v, "rsp" in text or "rbp" in text)))
                return "D"
            nums.append((i, "imm", -v if left.endswith("-") else v))
            return "I"
        lines.append(mn + " " + NUM.sub(put, text))
    return lines, nums


def _open(path):
    _W.update(image=esi.Image(Path(path).read_bytes()), decode=esi.decoder())


def _part(chunk):
    out = []
    for root, parts in chunk:
        lines, nums = normal(root, parts, _W["image"], _W["decode"])
        loose = hashlib.blake2b("\n".join(lines).encode(), digest_size=12).digest()
        out.append((root, sum(e - b for b, e in parts), len(lines), loose, nums, parts))
    return out


def decode_all(args):
    t = time.time()
    image = esi.Image(Path(args.exe).read_bytes())
    functions = image.functions()
    starts = esi.known_starts(args.starts) if args.starts else None
    leaves = image.leaves(functions, esi.decoder(), *([starts] if starts else []))
    functions.update({b: [(b, e)] for b, e in leaves})
    items = sorted(functions.items())
    step = 1500
    with ProcessPoolExecutor(args.jobs, initializer=_open, initargs=(args.exe,)) as ex:
        out = [r for part in ex.map(_part, [items[i:i + step] for i in range(0, len(items), step)]) for r in part]
    with open(args.out, "wb") as f:
        pickle.dump(out, f, protocol=5)
    print(f"{len(out)} functions, {len(leaves)} of them leaves, {sum(r[2] for r in out)} instructions, {time.time() - t:.0f} s")


class Side:
    def __init__(self, path, exe):
        with open(path, "rb") as f:
            rows = pickle.load(f)
        self.f = {r[0]: r for r in rows}
        self.order = sorted(self.f)
        self.pos = {r: i for i, r in enumerate(self.order)}
        self.image = esi.Image(Path(exe).read_bytes())
        self.calls = {r: [v for _, k, v in self.f[r][4] if k == "call"] for r in self.f}

    def jump(self, rva):
        """Follow a bare `jmp` thunk."""
        for _ in range(4):
            r = self.f.get(rva)
            if r and r[2] == 1 and len(r[4]) == 1 and r[4][0][1] == "call":
                rva = r[4][0][2]
            else:
                break
        return rva


def by_stat(old_index, new_index, a, b):
    """{old function: new function} of the functions registered to calculate the same stat (by id) in both stat indexes."""
    calc = []
    for path in (old_index, new_index):
        db = sqlite3.connect(path)
        calc.append(dict(db.execute("select s.id, r.calc from registrations r join stats s on s.idx = r.stat where r.effective and r.calc != 0 order by r.init_order")))
    votes = defaultdict(Counter)
    for s, x in calc[0].items():
        if s in calc[1] and x in a.f and calc[1][s] in b.f:
            votes[x][calc[1][s]] += 1
    return {x: c.most_common(1)[0][0] for x, c in votes.items()}


def pair_up(a, b, log, sure=None):
    pairs, how = {}, {}
    back = {}

    def add(x, y, why):
        if x in pairs or y in back:
            return False
        pairs[x], back[y], how[x] = y, x, why
        return True
    for x, y in (sure or {}).items():
        add(x, y, "stat")
    log(f"by the stat they calculate: {len(pairs)}")
    ha, hb = defaultdict(list), defaultdict(list)
    for side, h in ((a, ha), (b, hb)):
        for r in side.order:
            h[side.f[r][3]].append(r)
    for k, xs in ha.items():
        ys = hb.get(k, ())
        if len(xs) == len(ys) == 1 and a.f[xs[0]][2] >= 6:
            add(xs[0], ys[0], "unique")
    log(f"unique skeleton: {len(pairs)}")

    def by_order():
        """Between two neighbours paired in the same order, pair the rest by equal skeletons in sequence."""
        n0 = len(pairs)
        anchors = [(a.pos[x], b.pos[y]) for x, y in sorted(pairs.items())]
        # longest increasing run of partner positions: pairs that kept their order
        tails, idx, prev = [], [], [0] * len(anchors)
        for i, (_, q) in enumerate(anchors):
            j = bisect.bisect_left(tails, q)
            if j == len(tails):
                tails.append(q)
                idx.append(i)
            else:
                tails[j], idx[j] = q, i
            prev[i] = idx[j - 1] if j else -1
        chain, i = [], idx[-1] if idx else -1
        while i >= 0:
            chain.append(anchors[i])
            i = prev[i]
        chain = [(-1, -1)] + chain[::-1] + [(len(a.order), len(b.order))]
        for (p0, q0), (p1, q1) in zip(chain, chain[1:]):
            xs = [r for r in a.order[p0 + 1:p1] if r not in pairs]
            ys = [r for r in b.order[q0 + 1:q1] if r not in back]
            if not xs or not ys or len(xs) * len(ys) > 4_000_000:
                continue
            sm = SequenceMatcher(None, [a.f[r][3] for r in xs], [b.f[r][3] for r in ys], autojunk=False)
            for op, i1, i2, j1, j2 in sm.get_opcodes():
                if op == "equal":
                    for k in range(i2 - i1):
                        add(xs[i1 + k], ys[j1 + k], "order")
                elif op == "replace" and i2 - i1 == j2 - j1:
                    for k in range(i2 - i1):
                        x, y = xs[i1 + k], ys[j1 + k]
                        n, m = a.f[x][2], b.f[y][2]
                        if min(n, m) >= 0.6 * max(n, m) and min(n, m) >= 5:
                            add(x, y, "place")
        return len(pairs) - n0

    def by_calls():
        n0 = len(pairs)
        votes = defaultdict(Counter)
        for x, y in list(pairs.items()):
            if a.f[x][3] == b.f[y][3]:
                for s, t in zip(a.calls[x], b.calls[y]):
                    if s not in pairs and t not in back and s in a.f and t in b.f:
                        votes[s][t] += 1
        for s, c in votes.items():
            (t, n), *rest = c.most_common(2)
            if not rest or n > 2 * rest[0][1]:
                add(s, t, "calls")
        return len(pairs) - n0

    def by_data():
        """Functions whose address is loaded at the same place of paired functions."""
        n0 = len(pairs)
        for x, y in list(pairs.items()):
            if a.f[x][3] == b.f[y][3]:
                for (_, k, u), (_, _, v) in zip(a.f[x][4], b.f[y][4]):
                    if k == "data" and u[0] in a.f and v[0] in b.f and a.f[u[0]][2] and b.f[v[0]][2]:
                        add(u[0], v[0], "address")
        return len(pairs) - n0
    for r in range(8):
        o, d, c = by_calls(), by_data(), by_order()
        log(f"round {r}: calls +{o}, addresses +{d}, order +{c}")
        if not o + c + d:
            break
    return pairs, how


def flow(lines, code, md):
    """`lines` with every register named by the instruction that wrote it last (in address order), so a different choice of registers
    gives the same text. Two functions with the same text do the same steps on the same values."""
    last, out = {}, []
    ins = {i.address: i for b, raw in code for i in md.disasm(raw, b)}
    order = sorted(ins)
    # `lines` follows the fragments in address order, one line per instruction
    if len(order) < len(lines):
        return None
    fam = lambda r: _FAMILY.get(md.reg_name(r), md.reg_name(r))
    for k, (line, at) in enumerate(zip(lines, order)):
        try:
            reads, writes = ins[at].regs_access()
        except Exception:
            reads, writes = (), ()
        reads, writes = {fam(r) for r in reads}, {fam(r) for r in writes}
        rename = lambda m: f"v{last[_FAMILY[m[0]]]}" if _FAMILY.get(m[0]) in last and _FAMILY[m[0]] in reads else ("new" if _FAMILY.get(m[0]) in writes else m[0]) if m[0] in _FAMILY else m[0]
        out.append(re.sub(r"(?<![\w>])[a-z][a-z0-9]+(?!\w)", rename, line.split(" ", 1)[1]) if " " in line and line[:3] != "BIT" else line.split(" ")[0])
        out[-1] = line.split(" ")[0] + " " + out[-1]
        for r in writes:
            if r not in ("rsp", "rflags", "rip", "eflags"):
                last[r] = k
    return out


_FAMILY = {n: f"r{i}" for n, (i, _) in esi._REGS.items() if i != 4}
_FAMILY.update({f"{p}mm{i}": f"x{i}" for p in "xy" for i in range(16)})


def renamed(job):
    """Whether the functions of a pair are the same but for the registers the compiler chose: (old, True or the first difference)."""
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    md.detail = True
    md.skipdata = False
    out = []
    for x, px, y, py in job:
        got = []
        for image, start, parts in ((_W["a"], x, px), (_W["b"], y, py)):
            lines, nums = normal(start, parts, image, _W["decode"])
            got.append((flow(lines, [(b, image.read(b, e - b)) for b, e in parts], md), nums))
        (la, na), (lb, nb) = got
        same = la is not None and la == lb and [n[:2] for n in na] == [n[:2] for n in nb]
        first = "" if same or not la or not lb else next((f"line {i}: {p} | {q}" for i, (p, q) in enumerate(zip(la, lb)) if p != q), f"{len(la)} to {len(lb)} lines")
        out.append((x, same, first, na if same else None, nb if same else None))
    return out


def _open_two(p, q):
    _W.update(a=esi.Image(Path(p).read_bytes()), b=esi.Image(Path(q).read_bytes()), decode=esi.decoder())


def likeness(a, b, pairs, how, seqs, log):
    """What is left: compare instruction lines with the free functions near the place the neighbours point to."""
    back = {y: x for x, y in pairs.items()}
    left = [x for x in a.order if x not in pairs and a.f[x][2] >= 5]
    n = 0
    for x in left:
        i = a.pos[x]
        lo = next((pairs[a.order[j]] for j in range(i - 1, max(-1, i - 40), -1) if a.order[j] in pairs), None)
        hi = next((pairs[a.order[j]] for j in range(i + 1, min(len(a.order), i + 40)) if a.order[j] in pairs), None)
        near = set()
        for m in (lo, hi):
            if m is not None:
                k = b.pos[m]
                near |= {y for y in b.order[max(0, k - 25):k + 26] if y not in back}
        best = []
        sx = Counter(seqs(0, x))
        for y in near:
            ny = b.f[y][2]
            if min(ny, a.f[x][2]) < 0.4 * max(ny, a.f[x][2]):
                continue
            sy = Counter(seqs(1, y))
            best.append((2 * sum((sx & sy).values()) / (sum(sx.values()) + sum(sy.values())), y))
        best.sort(reverse=True)
        if best and best[0][0] >= 0.55 and (len(best) == 1 or best[0][0] - best[1][0] > 0.03):
            pairs[x], how[x] = best[0][1], "like"
            back[best[0][1]] = x
            n += 1
    log(f"likeness: +{n}")


def inside(side, rva):
    """(function, offset) an address falls in."""
    i = bisect.bisect_right(side.order, rva) - 1
    return (side.order[i], rva - side.order[i]) if i >= 0 else (None, rva)


def same_words(m, n, stat, image_size):
    """Whether two constants are the same but for addresses and stat numbers, word by word."""
    if len(m) % 4 or len(m) != len(n):
        return False
    if len(m) % 8 == 0:
        q = list(zip(struct.unpack(f"<{len(m) // 8}Q", m), struct.unpack(f"<{len(n) // 8}Q", n)))
        address = lambda v: 0x140001000 <= v < 0x140000000 + image_size or 0x100000 <= v < image_size
        if all(u == v or address(u) and address(v) for u, v in q):
            return True
    return all(u == v or stat.get(u) == v for u, v in zip(struct.unpack(f"<{len(m) // 4}I", m), struct.unpack(f"<{len(n) // 4}I", n)))


def data_value(image, rva, size):
    if not image.constant(rva):
        return None
    return image.read(rva, size or 16)


def text_at(image, rva):
    raw = image.read(rva, 64)
    if raw is None:
        return None
    m = re.match(rb"[\x20-\x7e]{4,}", raw)
    if m:
        return m[0]
    m = re.match(rb"(?:[\x20-\x7e]\0){4,}", raw)
    return m[0] if m else None


def match(args):
    t0 = time.time()

    def log(*x):
        print(f"[{time.time() - t0:.0f} s]", *x, flush=True)
    a, b = Side(args.old, args.old_exe), Side(args.new, args.new_exe)
    decode = esi.decoder()
    ids = [[r["Id"] for r in esi.load_stats(p)] for p in (args.old_stats, args.new_stats)]
    where = {s: i + 1 for i, s in enumerate(ids[1])}
    stat = {i + 1: where.get(s) for i, s in enumerate(ids[0])}
    totals = (len(ids[0]) + 1, len(ids[1]) + 1)
    log(f"{len(a.f)} and {len(b.f)} functions; stats {totals}, first moved row {next((i for i in stat if stat[i] != i), None)}")
    pairs, how = pair_up(a, b, log, by_stat(*args.index, a, b) if args.index else None)
    cache = {}

    def seqs(side, r):
        k = (side, r)
        if k not in cache:
            s = (a, b)[side]
            cache[k] = normal(r, s.f[r][5], s.image, decode)[0]
        return cache[k]
    likeness(a, b, pairs, how, seqs, log)
    for _ in range(2):
        # functions now paired by likeness open new call sites and neighbours
        more, how2 = {}, {}
        break
    dataseen = defaultdict(Counter)
    for x, y in pairs.items():
        if a.f[x][3] == b.f[y][3]:
            for (_, k, u), (_, _, v) in zip(a.f[x][4], b.f[y][4]):
                if k == "data":
                    dataseen[u[0]][v[0]] += 1
    # displacement shifts: how often an old displacement became another one, over all pairs
    disp = Counter()
    for x, y in pairs.items():
        if a.f[x][3] == b.f[y][3]:
            for (_, k, u), (_, _, v) in zip(a.f[x][4], b.f[y][4]):
                if k == "disp" and u[0] != v[0] and not u[1]:
                    disp[(u[0], v[0])] += 1
    log("displacement changes", disp.most_common(12))
    todo = [(x, a.f[x][5], y, b.f[y][5]) for x, y in pairs.items() if a.f[x][3] != b.f[y][3] and max(a.f[x][2], b.f[y][2]) < 6000]
    todo.sort(key=lambda j: -a.f[j[0]][2])
    reg = {}
    with ProcessPoolExecutor(5, initializer=_open_two, initargs=(args.old_exe, args.new_exe)) as ex:
        for part in ex.map(renamed, [todo[i::60] for i in range(60)]):
            reg.update({r[0]: r[1:] for r in part})
    log(f"{len(todo)} pairs with other code, {sum(r[0] for r in reg.values())} of them only in the registers")
    out = []
    odd = Counter()
    for x in a.order:
        y = pairs.get(x)
        if y is None:
            out.append((x, None, a.f[x][1], None, "unmatched", "", "", 0))
            continue
        fa, fb = a.f[x], b.f[y]
        other = fa[3] != fb[3]
        if other:
            same, first, na, nb = reg.get(x, (False, "long function", None, None))
            if not same:
                out.append((x, y, fa[1], fb[1], "changed", how[x], f"code: {fa[2]} to {fb[2]} instructions; {first}", 0))
                continue
            fa, fb = fa[:4] + (na,), fb[:4] + (nb,)
        why, layout, moved_stats = [], 0, 0
        for (_, k, u), (_, _, v) in zip(fa[4], fb[4]):
            if k == "call":
                s, t = a.jump(u), b.jump(v)
                if pairs.get(s) != t and pairs.get(u) != v:
                    if s in a.f and t in b.f and a.f[s][3] == b.f[t][3] and (s not in pairs or len(a.f[s][4]) < 3):
                        continue  # one of several copies of a small function
                    (f0, o0), (f1, o1) = inside(a, s), inside(b, t)
                    if o0 and o1 and pairs.get(f0) == f1:
                        continue
                    why.append(f"call {u:#x} -> {v:#x}")
            elif k == "imm":
                if u != v:
                    if u >= 1 and stat.get(u) == v:
                        moved_stats += 1
                    elif (u, v) == totals:
                        moved_stats += 1
                    elif min(u, v) > 0x140000000:
                        pass
                    else:
                        why.append(f"imm {u} -> {v}")
                elif 256 < u <= totals[0] and stat.get(u) != u and stat.get(u) is not None:
                    odd[u] += 1
            elif k == "bit":
                if u != v and stat.get(u) != v:
                    why.append(f"bit {u} -> {v}")
                elif u != v:
                    moved_stats += 1
            elif k == "disp":
                if u != v and u[0] % 4 == 0 and stat.get(u[0] // 4) == v[0] / 4:
                    moved_stats += 1
                elif u != v:
                    if min(u[0], v[0]) > 0x1000000:
                        continue  # a table of the image, reached from its base
                    if u[1] or not disp[(u[0], v[0])] >= 3:
                        why.append(f"disp {u[0]:#x} -> {v[0]:#x}")
                    else:
                        layout += 1
            else:
                p, q = u[0], v[0]
                if p in a.f or q in b.f:
                    if pairs.get(p) != q and pairs.get(a.jump(p)) != b.jump(q):
                        why.append(f"function address {p:#x} -> {q:#x}")
                    continue
                m, n = data_value(a.image, p, u[1]), data_value(b.image, q, v[1])
                if m == n or m and n and same_words(m, n, stat, a.image.size):
                    continue
                if u[1] in (4, 8, 16) and m is not None and n is not None and u[1] == v[1]:
                    if u[1] == 8 and struct.unpack("<Q", m)[0] > 0x140000000 and struct.unpack("<Q", n)[0] > 0x140000000:
                        continue
                    why.append(f"constant {m.hex()} -> {n.hex()}")
                elif (m is None) != (n is None):
                    why.append("data section differs")
                elif text_at(a.image, p) != text_at(b.image, q) and (text_at(a.image, p) or text_at(b.image, q)):
                    why.append(f"text at {p:#x} differs: {str(text_at(a.image, p))[:40]} -> {str(text_at(b.image, q))[:40]}")
                elif dataseen[p].most_common(1)[0][0] != q:
                    why.append(f"data {p:#x} -> {q:#x}, elsewhere {dataseen[p].most_common(1)[0][0]:#x}")
        cls = "changed" if why else "registers" if other else "layout" if layout else "identical" if x == y and not moved_stats and fa[4] == fb[4] else "moved"
        out.append((x, y, fa[1], fb[1], cls, how[x], "; ".join(why[:12]), moved_stats))
    db = sqlite3.connect(args.out)
    db.executescript("drop table if exists pair; drop table if exists frag; create table pair(old int primary key, new int, old_size int, new_size int, class text, how text, why text, stats int);"
                     "create table frag(start int primary key, stop int, func int);")
    db.executemany("insert into pair values(?,?,?,?,?,?,?,?)", out)
    db.executemany("insert or ignore into frag values(?,?,?)", ((p, e, r) for r in a.f for p, e in a.f[r][5]))
    db.commit()
    log(Counter(r[4] for r in out), "by", Counter(r[5] for r in out))
    log("new functions without a partner:", len(b.f) - len({r[1] for r in out if r[1]}))
    log("immediates equal to a moved stat number that did not move (values that are no stats):", len(odd), odd.most_common(8))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="mode", required=True)
    d = sub.add_parser("decode")
    d.add_argument("exe"), d.add_argument("out"), d.add_argument("--starts", type=Path), d.add_argument("--jobs", type=int, default=6)
    m = sub.add_parser("match")
    for n in ("old", "new", "old_exe", "new_exe", "old_stats", "new_stats", "out"):
        m.add_argument(n)
    m.add_argument("--index", nargs=2, metavar=("OLD", "NEW"), help="stat indexes of exe_stat_index.py: calculating functions are paired by stat first")
    args = ap.parse_args()
    (decode_all if args.mode == "decode" else match)(args)


if __name__ == "__main__":
    main()
