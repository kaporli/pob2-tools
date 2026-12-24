"""Index every reference to a `Stats` row in the game executable (#374, method of docs/specs/client-executable.md).

    python scripts/exe_stat_index.py build            scan the executable, write stat_index.sqlite
    python scripts/exe_stat_index.py batches          split the calculating functions into batches.json
    python scripts/exe_stat_index.py validate         recall against the readers already recorded in the repo
    python scripts/exe_stat_index.py stat ID [...]    everything known about a stat (id, index or part of an id)
    python scripts/exe_stat_index.py func RVA [...]   what the function at (or containing) an RVA reads and registers
    python scripts/exe_stat_index.py calc RVA [...]   the stats a calculating function produces, with their inputs
    python scripts/exe_stat_index.py column TABLE COLUMN [...]   functions that use the offsets of a list column of a data table

The build decodes every function in `.pdata` (chained fragments merged) and every leaf function in the gaps, and follows constants
through registers, conditional moves, joins and stack slots up to each call. A constant counts as a stat only when it reaches a
parameter that is a stat index: the parameters of the primitives (see `find_seeds`), and of any function that hands its own
parameter on to one. Read only: the file is opened for reading, nothing is run or patched, and the output is indices and RVAs.

The build needs `capstone`. Queries and the tests of the analysis need the standard library only. With the decompile at hand
(`functions.sqlite`) its function starts are used too; without it the build says so, and leaf functions are split by the code alone.

After a game update: export the dump, put the new executable in `<analysis folder>/<build>/bin` and run `build`. The build id must
agree between the dump, the folder and the Steam manifest, and the build fails, without replacing the index, when the executable no
longer has the shape this method rests on (`find_seeds`, `shape_problems`).
"""
import argparse
import bisect
import hashlib
import json
import os
import pickle
import re
import sqlite3
import struct
import sys
import time
from collections import defaultdict
from pathlib import Path

LOCAL = Path(os.environ.get("LOCALAPPDATA", "."))
ANALYSIS = LOCAL / "pob2-exe-analysis"


def newest_build(folder=ANALYSIS):
    """The highest build id with an executable in the analysis folder, or "none"."""
    builds = [int(p.name) for p in folder.glob("*") if p.name.isdigit() and (p / "bin" / "PathOfExileSteam.exe").is_file()]
    return str(max(builds)) if builds else "none"


def default_paths(build):
    """{option: path} of a build's executable, stats table, index and decompile."""
    root = ANALYSIS / build
    return {"exe": root / "bin" / "PathOfExileSteam.exe", "stats": LOCAL / "pob2-client-dump" / build / "tables" / "Stats.jsonl",
            "db": root / "index" / "stat_index.sqlite", "decompiled": root / "decompiled" / "functions.sqlite"}


BUILD = newest_build()
ROOT = ANALYSIS / BUILD
DEFAULT_EXE, DEFAULT_STATS, DEFAULT_DB, DEFAULT_DECOMPILED = default_paths(BUILD).values()
STEAM = Path(r"C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2")

MASK32, MASK64 = 0xFFFFFFFF, 0xFFFFFFFFFFFFFFFF
MAX_SET = 256
LOW_ID = 1024          # smaller constants are too common to report without a stat parameter behind them


# ---------------------------------------------------------------- PE file

class Image:
    """Sections, `.pdata` functions and static data of a PE32+ file. Addresses are RVAs."""

    def __init__(self, data):
        self.data = data
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe:pe + 4] != b"PE\0\0":
            raise ValueError("not a PE file")
        count, opt = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
        self.base = struct.unpack_from("<Q", data, pe + 24 + 24)[0]
        self.size = struct.unpack_from("<I", data, pe + 24 + 56)[0]
        self.sections = []
        for i in range(count):
            off = pe + 24 + opt + 40 * i
            vsize, va, rsize, raw = struct.unpack_from("<IIII", data, off + 8)
            self.sections.append((data[off:off + 8].rstrip(b"\0").decode("latin-1"), va, vsize, raw, rsize))
        self.by_name = {s[0]: s for s in self.sections}
        self.text = self.by_name[".text"]

    def section(self, rva):
        for s in self.sections:
            if s[1] <= rva < s[1] + max(s[2], s[4]):
                return s
        return None

    def read(self, rva, size):
        """`size` bytes at `rva`, or None when they are not all backed by the file."""
        s = self.section(rva)
        if s is None or rva + size > s[1] + min(s[2], s[4]):
            return None
        off = s[3] + rva - s[1]
        return self.data[off:off + size]

    def u32(self, rva):
        b = self.read(rva, 4)
        return None if b is None else struct.unpack("<I", b)[0]

    def constant(self, rva):
        """Whether `rva` is in a section the program cannot write."""
        s = self.section(rva)
        return s is not None and s[0] in (".rdata", ".text", "_RDATA")

    def functions(self):
        """{root start: sorted [(start, end)]} from `.pdata`, chained fragments under the function they continue."""
        _, va, vsize, raw, rsize = self.by_name[".pdata"]
        entries = {}
        for b, e, u in struct.iter_unpack("<III", self.data[raw:raw + min(vsize, rsize) // 12 * 12]):
            if b:
                entries[b] = (e, u)
        out = defaultdict(list)
        for b, (e, u) in entries.items():
            root, seen = b, {b}
            while True:
                parent = self._chained_to(u)
                if parent is None or parent[0] in seen:
                    break
                root, u = parent[0], parent[2]
                seen.add(root)
            out[root].append((b, e))
        return {r: sorted(p) for r, p in out.items()}

    def _chained_to(self, unwind):
        head = self.read(unwind & ~1, 4)
        if head is None or not (head[0] >> 3) & 4:
            return None
        body = self.read((unwind & ~1) + 4 + 2 * ((head[2] + 1) & ~1), 12)
        return None if body is None else struct.unpack("<III", body)

    def leaves(self, functions, decode=None, starts=()):
        """[(start, end)] of the code in `.text` that no `.pdata` entry covers: leaf functions.

        The gaps are cut at int3 padding and at `starts` (function starts known from elsewhere). `decode(rva, bytes)` gives the
        instructions of a piece; with it a piece is also cut where the code of one function ends, see `split_code`.
        """
        _, va, vsize, raw, rsize = self.text
        end = va + min(vsize, rsize)
        pos, blocks = va, []
        starts = sorted(starts)
        for b, e in sorted(p for parts in functions.values() for p in parts) + [(end, end)]:
            if b > pos:
                cuts = starts[bisect.bisect_right(starts, pos):bisect.bisect_left(starts, b)]
                for x, y in zip([pos, *cuts], [*cuts, b]):
                    for m in re.finditer(rb"[^\xcc](?:.*?)(?=\xcc\xcc|\xcc?\Z)", self.read(x, y - x), re.S):
                        blocks.append((x + m.start(), x + m.end()))
            pos = max(pos, e)
        if decode is None:
            return blocks
        hints = self.targets(blocks)
        return [f for b, e in blocks for f in split_code(list(decode(b, self.read(b, e - b))), hints)]

    def targets(self, blocks):
        """Addresses inside `blocks` that a direct call or an 8 byte pointer in the data names. Read from the raw bytes, so some are chance."""
        begins = [b for b, _ in blocks]

        def inside(t):
            k = bisect.bisect_right(begins, t) - 1
            return k >= 0 and t < blocks[k][1]
        _, va, vsize, raw, rsize = self.text
        text, out = self.data[raw:raw + min(vsize, rsize)], set()
        for m in re.finditer(rb"\xe8(?=(...[\x00-\x03\xfc-\xff]))", text, re.S):
            t = va + m.start() + 5 + struct.unpack("<i", m[1])[0]
            if inside(t):
                out.add(t)
        for name in (".rdata", ".data"):
            _, _, vsize, raw, rsize = self.by_name[name]
            for (v,) in struct.iter_unpack("<Q", self.data[raw:raw + min(vsize, rsize) // 8 * 8]):
                if inside(v - self.base):
                    out.add(v - self.base)
        return out


_PAD = {"int3", "nop"}


def split_code(code, hints=()):
    """[(start, end)] of the functions in a run of leaf code [(address, size, mnemonic, operand string)].

    A function ends at a `ret`, a `jmp` out or a trap that no earlier jump of the same function passes over. One of `hints` that follows
    such an instruction starts a function even when a jump passes over it: the jump leaves the function. The cases of a jump table
    (`add` then `jmp` of a register) stay with their function.
    """
    out, start, far, table = [], None, 0, False
    ended = True
    for k, (addr, size, mn, text) in enumerate(code):
        after_end = ended or k and code[k - 1][2] in ("ret", "jmp", "int3", "ud2")
        if start is not None and (ended and mn not in _PAD or after_end and addr in hints):
            out.append((start, stop))
            start = None
        if start is None:
            if mn in _PAD and not (mn == "nop" and not ended):
                continue
            start, far, table = addr, 0, False
        if mn not in _PAD:
            stop = addr + size
        if mn[0] == "j" and text[:2] == "0x" and addr < int(text, 16) <= code[-1][0]:
            far = max(far, int(text, 16))
        if mn == "jmp" and text in _REGS and any(c[2] == "add" and c[3].startswith(text + ",") for c in code[max(0, k - 3):k]):
            table = True
        ended = mn in ("ret", "jmp", "int3", "ud2") and far <= addr and not table
    if start is not None:
        out.append((start, stop))
    return out


def load_stats(path):
    """Rows of a client dump `Stats.jsonl` as dicts, in order. The executable index of a row is its position + 1."""
    with open(path, encoding="utf-8") as f:
        names = [c["name"] for c in json.loads(f.readline())["columns"]]
        return [dict(zip(names, json.loads(line))) for line in f]


# ---------------------------------------------------------------- operands

_REGS = {}
for _i, _n in enumerate("ax cx dx bx sp bp si di".split()):
    _REGS["r" + _n], _REGS["e" + _n], _REGS[_n] = (_i, 8), (_i, 4), (_i, 2)
    _REGS[_n[0] + "l" if _i < 4 else _n + "l"] = (_i, 1)
    if _i < 4:
        _REGS[_n[0] + "h"] = (_i, 1)
for _i in range(8, 16):
    for _s, _z in (("", 8), ("d", 4), ("w", 2), ("b", 1)):
        _REGS[f"r{_i}{_s}"] = (_i, _z)
RAX, RCX, RDX, RBX, RSP, RBP, RSI, RDI, R8, R9 = range(10)
RIP = 16
VOLATILE = (RAX, RCX, RDX, R8, R9, 10, 11)
SAVED = (RBX, RSP, RBP, RSI, RDI, 12, 13, 14, 15)
ARGS = (RCX, RDX, R8, R9)
_PTR = {"byte": 1, "word": 2, "dword": 4, "qword": 8, "xmmword": 16, "ymmword": 32}
_OPS = {}


def _operand(s):
    if s in _REGS:
        return ("r",) + _REGS[s]
    if "[" in s:
        size, base, index, scale, disp = _PTR.get(s.split(" ", 1)[0], 0), None, None, 1, 0
        if re.search(r"\b[fg]s:", s):
            return ("m", None, None, 1, None, size)
        for sign, term in re.findall(r"([+-]?)\s*([^+\-\s]+)", s[s.index("[") + 1:s.index("]")]):
            reg, _, k = term.partition("*")
            if reg in ("riz", "eiz"):
                continue
            if reg in ("rip", "eip"):
                base = RIP
            elif reg in _REGS:
                if k or base is not None:
                    index, scale = _REGS[reg][0], int(k or 1)
                else:
                    base = _REGS[reg][0]
            else:
                disp += int(term, 0) * (-1 if sign == "-" else 1)
        return ("m", base, index, scale, disp, size)
    if s[:3] in ("xmm", "ymm"):
        return ("x", int(s[3:]))
    try:
        return ("i", int(s, 0))
    except ValueError:
        return ("?",)


def operands(text):
    """Parsed operands of a capstone Intel operand string."""
    ops = _OPS.get(text)
    if ops is None:
        if "{" in text:  # an AVX-512 mask
            text = re.sub(r"\s*\{[^}]*\}", "", text)
        if "*" in text:
            text_ = re.sub(r"\s*\*\s*", "*", text)
        else:
            text_ = text
        ops = tuple(_operand(p.strip()) for p in text_.split(",")) if text else ()
        if len(_OPS) >= 50000:
            _OPS.clear()
        _OPS[text] = ops
    return ops


# ---------------------------------------------------------------- constant tracking
#
# A register or stack slot holds None (unknown), an int, a frozenset of ints (one of these), or a tagged tuple:
#   ("S", off)    address in the frame, off from the entry stack pointer      ("SX", off)   the same, moved on in a loop
#   ("A", rva)    address in the image                                        ("AX", rva)   an element of an array there
#   ("L", rva, w, k)  w bytes from the static array at rva, step k if known   ("G", rva)    a writable global
#   ("P", n, d)   parameter n of the function plus d                          ("D", n, o)   read through parameter n, last at offset o
#   ("F", o)      8 bytes read at offset o of an unknown object: a virtual function when it is called
#   ("O", c)      c plus something unknown                                    ("R", rva)    result of a direct call
#   ("U", ids)    one of these on some paths, unknown on others
#   HI            upper half of the 8 byte value in the slot below

HI = ("HI",)
_NOWRITE = {"cmp", "test", "push", "jmp", "call", "ret", "nop", "int3", "bt", "ucomiss", "comiss", "ucomisd", "comisd", "ptest",
            "prefetchw", "prefetcht0", "prefetchnta", "mfence", "lfence", "sfence", "leave", "stosq", "vzeroupper"}
_JUMP_END = {"jmp", "ret", "int3", "ud2", "hlt", "int"}


def virtual_noise(x):
    """Whether a constant given to a virtual getter is as likely a destructor flag (1, 3) or an allocation size as a stat."""
    return x in (1, 3) or x < LOW_ID and x % 8 == 0


def ints(v):
    if type(v) is int:
        return (v,)
    return v if type(v) is frozenset else ()


def join(a, b):
    """Value after two paths meet."""
    if a == b:
        return a
    ia, ib = ints(a), ints(b)
    if ia and ib:
        s = frozenset(ia) | frozenset(ib)
        return s if len(s) <= MAX_SET else None
    if a is not None and b is not None and type(a) is tuple and type(b) is tuple and a[0] == b[0] == "D" and a[1] == b[1]:
        return ("D", a[1], None)
    known, partial = set(ia) | set(ib), bool(ia or ib)
    for v in (a, b):
        if type(v) is tuple and v[0] == "U":
            known |= v[1]
            partial = True
    return ("U", frozenset(known)) if partial and len(known) <= MAX_SET else None


def _map(v, f):
    if type(v) is int:
        return f(v)
    s = frozenset(f(x) for x in v)
    return next(iter(s)) if len(s) == 1 else s


def unroll(code):
    """`code` with every counted loop (`mov reg, n` ... `sub reg, 1` / `jne`) written out, so that copies of long arrays resolve."""
    for j, (addr, _, mn, text) in enumerate(code):
        if mn != "jne" or not text.startswith("0x") or int(text, 16) >= addr:
            continue
        start = next((i for i, c in enumerate(code) if c[0] == int(text, 16)), None)
        if start is None or not j:
            continue
        step, ops = code[j - 1][2], operands(code[j - 1][3])
        if not (step == "dec" or step == "sub" and ops[1] == ("i", 1)) or ops[0][0] != "r":
            continue
        for _, _, m, t in reversed(code[:start]):
            o = operands(t)
            if o and o[0][0] == "r" and o[0][1] == ops[0][1]:
                if m == "mov" and o[1][0] == "i" and 0 < o[1][1] <= 64 and all(c[2] != "call" for c in code[start:j]):
                    return unroll(code[:start] + code[start:j] * o[1][1] + code[j + 1:])
                break
    return code


class Tracer:
    """Follows constants through one function and reports calls, compares and returns.

    `code` is [(address, size, mnemonic, operand string)] in address order, `image` gives static data. After `run`:
      calls     [(site, target or None, slot, is_tail, [ecx, edx, r8, r9], [arg 5, arg 6], spans, untouched)]; slot is the vtable
                offset of a virtual call; spans is [(argument, ids or None per element, static rva or None)]; untouched is the
                argument registers nobody wrote since the function was entered
      compares  [(site, value, immediate)]
      returns   [value]
      refs      {static address used or taken}
      constants [(site, value)] of every immediate from LOW_ID up
      kept      {own parameter stored or added to memory outside the frame}
    """

    def __init__(self, code, image, parts=None):
        self.code, self.image = code, image
        self.parts = parts or [(code[0][0], code[-1][0] + code[-1][1])] if code else []
        self.calls, self.compares, self.returns, self.refs, self.constants = [], [], [], set(), []
        self.kept = set()
        self.untouched = set(ARGS)   # argument registers still as the caller set them

    def inside(self, rva):
        return any(b <= rva < e for b, e in self.parts)

    def run(self):
        code = self.code
        back, writes, stores = {}, defaultdict(list), []
        addresses = {c[0] for c in code}
        for addr, size, mn, text in code:
            if mn[0] == "j":
                try:
                    t = int(text, 0)
                except ValueError:
                    continue
                if t <= addr and t in addresses:
                    back[t] = max(back.get(t, 0), addr)
                continue
            if "0x" in text and mn != "call":
                for op in operands(text):
                    if op[0] == "i" and op[1] >= LOW_ID:
                        self.constants.append((addr, op[1]))
            if mn in _NOWRITE and mn != "call":
                continue
            if mn == "call":
                for r in VOLATILE:
                    writes[r].append(addr)
                continue
            ops = operands(text)
            if ops:
                if ops[0][0] == "r":
                    writes[ops[0][1]].append(addr)
                elif ops[0][0] == "m" and ops[0][1] in (RSP, RBP) and ops[0][2] is None:
                    stores.append((addr, ops[0][1], ops[0][4], ops[0][5]))
        store_at = [s[0] for s in stores]

        regs = [None] * 16
        for n, r in enumerate(ARGS):
            regs[r] = ("P", n, 0)
        regs[RSP] = ("S", 0)
        self.regs, self.xmm, self.shared = regs, [None] * 16, False
        self.mem = {0x28: ("P", 4, 0), 0x30: ("P", 5, 0)}
        self.flags = None
        pending, body, switch, live, skipped = {}, None, None, True, None

        def snapshot():
            self.shared = True
            return self.regs[:], self.xmm[:6], self.mem

        def restore(state):
            self.regs, self.xmm, self.mem = state[0][:], state[1] + [None] * 10, state[2]
            self.shared = True

        for addr, size, mn, text in code:
            incoming = pending.pop(addr, None)
            if not live:
                state = incoming or switch
                if state is None and addr in back:
                    state = skipped
                if state is None and body is not None:
                    keep = [None] * 16
                    for r in SAVED:
                        v = body[0][r]
                        if type(v) is tuple and v[0] in "SPD":
                            keep[r] = v
                    state = (keep, [None] * 6, {})
                if state is not None:
                    restore(state)
                live = True
            elif incoming is not None:
                self.merge(incoming)
            if addr in back:
                self.enter_loop(addr, back[addr], writes, stores, store_at)
            if mn[0] == "j":
                if body is None:
                    body = snapshot()
                target = None
                if text[:2] == "0x":
                    target = int(text, 16)
                if target is not None and self.inside(target):
                    if target > addr:
                        state, old = snapshot(), pending.get(target)
                        pending[target] = state if old is None else self.joined(old, state)
                    if mn == "jmp":
                        live, skipped = False, snapshot()
                elif mn == "jmp":
                    if target is None and operands(text)[0][0] == "r" and self.virtual(operands(text)[0]) is None:
                        switch = snapshot()
                    else:
                        self.call(addr, size, text, True)
                    live = False
                elif target is not None:
                    self.call(addr, size, text, True)
                continue
            if mn == "call":
                if body is None:
                    body = snapshot()
                self.call(addr, size, text, False)
                continue
            if mn == "ret":
                self.returns.append(self.regs[RAX])
                live = False
                continue
            if mn in ("int3", "ud2", "hlt"):
                live = False
                continue
            self.step(addr, size, mn, operands(text))
        if live and code and code[-1][2] != "call" and not self.inside(addr + size):
            self.call(addr, 0, hex(addr + size), True)   # runs on into the next function
        return self

    # joins

    def joined(self, a, b):
        regs = [x if x == y else join(x, y) for x, y in zip(a[0], b[0])]
        xmm = [x if x == y else None for x, y in zip(a[1], b[1])]
        ma, mb = a[2], b[2]
        if ma is not mb:
            m = {}
            for k, v in ma.items():
                w = mb.get(k)
                if w is not None:
                    v = v if v == w else join(v, w)
                    if v is not None:
                        m[k] = v
            ma = m
        return regs, xmm, ma

    def merge(self, state):
        regs, xmm, mem = self.joined((self.regs, self.xmm[:6], self.mem), state)
        self.regs, self.xmm, self.mem, self.shared = regs, xmm + self.xmm[6:], mem, True

    def enter_loop(self, start, end, writes, stores, store_at):
        for r in range(16):
            v = self.regs[r]
            if v is None or r == RSP:
                continue
            w = writes.get(r)
            if not w:
                continue
            i = bisect.bisect_left(w, start)
            if i < len(w) and w[i] <= end:
                if ints(v):
                    self.regs[r] = ("U", frozenset(ints(v)))   # the value of the first pass
                    continue
                tag = v[0] if type(v) is tuple else None
                self.regs[r] = (v if tag in ("D", "AX", "SX", "U") else ("AX", v[1]) if tag == "A" else ("SX", v[1]) if tag == "S"
                                else ("D", v[1], None) if tag == "P" and v[2] == 0 and r not in VOLATILE else None)
        for i in range(bisect.bisect_left(store_at, start), bisect.bisect_right(store_at, end)):
            _, base, disp, size = stores[i]
            v = self.regs[base]
            if type(v) is tuple and v[0] == "S":
                self.put(v[1] + disp, [None] * max(1, size // 4))

    # memory

    def put(self, off, values):
        if self.shared:
            self.mem, self.shared = dict(self.mem), False
        for i, v in enumerate(values):
            if v is None:
                self.mem.pop(off + 4 * i, None)
            else:
                self.mem[off + 4 * i] = v

    def address(self, op, end):
        """Tagged address of a memory operand."""
        _, base, index, scale, disp, _ = op
        if disp is None:
            return None
        if base == RIP:
            self.refs.add(end + disp)
            return ("A", end + disp)
        b = self.regs[base] if base is not None else 0
        i = self.regs[index] if index is not None else 0
        if type(i) is tuple and i[0] in ("A", "S") and scale == 1 and not (type(b) is tuple and b[0] in ("A", "S")):
            b, i = i, b
        if type(b) is tuple:
            tag = b[0]
            if tag in ("S", "A"):
                if type(i) is int:
                    k = i - (1 << 64) if i >> 63 else i
                    return (tag, b[1] + disp + k * scale)
                if tag == "A":
                    self.refs.add(b[1] + disp)
                return (tag + "X", b[1] + disp)
            if tag in ("AX", "SX"):
                return (tag, b[1] + disp)
            if tag in ("P", "D"):
                return ("D", b[1], disp if index is None else None)
        return None

    def load(self, op, end):
        size = op[5]
        a = self.address(op, end)
        if a is None:
            return ("F", op[4]) if size == 8 and op[2] is None else None
        tag = a[0]
        if tag == "S":
            return self.mem.get(a[1]) if size in (4, 8) and self.mem.get(a[1]) is not HI else None
        if tag == "SX":
            found, off = set(), a[1]
            while size == 4:
                v = self.mem.get(off)
                if not ints(v):
                    break
                found.update(ints(v))
                off += 4
            return None if not found or len(found) > MAX_SET else next(iter(found)) if len(found) == 1 else frozenset(found)
        if tag == "A":
            if not self.image.constant(a[1]):
                return ("G", a[1]) if size == 4 else None
            raw = self.image.read(a[1], size) if size in (1, 2, 4, 8) else None
            if raw is None:
                return None
            v = int.from_bytes(raw, "little")
            if size == 8 and self.image.base <= v < self.image.base + self.image.size:
                return ("A", v - self.image.base)
            return v
        if tag == "AX":
            return ("L", a[1], size, op[3] if op[2] is not None else 0) if size in (2, 4) else None
        if tag == "D":
            return a
        return None

    def halves(self, v, size):
        """Slot values of a stored register."""
        if size == 4:
            return [v]
        if type(v) is int:
            return [v & MASK32, v >> 32 & MASK32]
        return [None, None] if v is None else [v, HI]

    # instructions

    def step(self, addr, size, mn, ops):
        if not ops:
            if mn in ("cdq", "cqo"):
                self.regs[RDX] = None
            elif mn.startswith("rep"):
                self.regs[RCX] = self.regs[RSI] = self.regs[RDI] = None
            elif mn == "leave":
                v = self.regs[RBP]
                self.regs[RSP] = ("S", v[1] + 8) if type(v) is tuple and v[0] == "S" else None
                self.regs[RBP] = None
            elif mn not in ("cdqe", "nop"):
                self.regs[RAX] = self.regs[RDX] = None
            return
        regs, dst, end = self.regs, ops[0], addr + size
        kind = dst[0]
        if kind == "r" and dst[1] in self.untouched and mn not in _NOWRITE:
            self.untouched.discard(dst[1])
        if kind == "x" or (kind == "m" and len(ops) > 1 and ops[1][0] == "x"):
            self.vector(mn, ops, end)
            return
        if mn in ("mov", "movabs", "movsxd", "movzx", "movsx"):
            src = ops[1]
            if kind == "r":
                n = dst[2]
                if src[0] == "r":
                    v = regs[src[1]]
                    if mn in ("movzx", "movsx") or n < 4:
                        v = v if type(v) in (int, frozenset) and max(ints(v)) < 1 << (8 * src[2] - 1) else None
                    elif n == 4 and ints(v):
                        v = _map(v, lambda x: x & MASK32)
                elif src[0] == "i":
                    v = src[1] & (MASK64 if n == 8 else MASK32) if n >= 4 else None
                elif src[0] == "m":
                    v = self.load(src, end) if n >= 4 else None
                    if mn == "movsx" and type(v) is int:
                        v = None
                else:
                    v = None
                regs[dst[1]] = v
            elif kind == "m":
                a = self.address(dst, end)
                if type(a) is tuple and a[0] == "S":
                    n = dst[5]
                    v = src[1] if src[0] == "i" else regs[src[1]] if src[0] == "r" else None
                    if n in (4, 8):
                        if src[0] == "i":
                            v &= MASK64 if n == 8 else MASK32
                        elif n == 4 and ints(v):
                            v = _map(v, lambda x: x & MASK32)
                        self.put(a[1], self.halves(v, n))
                    else:
                        self.put(a[1] & ~3, [None])
                elif src[0] == "r" and dst[5] == 4:
                    self.keep(regs[src[1]])
            return
        if mn == "lea":
            if dst[2] < 4:
                regs[dst[1]] = None
                return
            regs[dst[1]] = self.lea(ops[1], end, dst[2])
            return
        if mn == "push":
            v = regs[RSP]
            if type(v) is tuple and v[0] == "S":
                regs[RSP] = ("S", v[1] - 8)
                val = regs[dst[1]] if kind == "r" else dst[1] & MASK64 if kind == "i" else None
                self.put(v[1] - 8, self.halves(val, 8))
            return
        if mn == "pop":
            v = regs[RSP]
            val = None
            if type(v) is tuple and v[0] == "S":
                val = self.mem.get(v[1])
                regs[RSP] = ("S", v[1] + 8)
            if kind == "r":
                regs[dst[1]] = None if val is HI else val
            return
        if mn in ("cmp", "test", "bt"):
            if mn == "cmp" and len(ops) == 2:
                left = regs[dst[1]] if kind == "r" else self.load(dst, end) if kind == "m" and dst[5] == 4 else None
                right = ops[1][1] if ops[1][0] == "i" else regs[ops[1][1]] if ops[1][0] == "r" else None
                for a, b in ((left, right), (right, left)):
                    if type(a) is tuple and ints(b):
                        for x in ints(b):
                            self.compares.append((addr, a, x))
            return
        if kind == "m":
            a = self.address(dst, end)
            if type(a) is tuple and a[0] == "S":
                self.put(a[1] & ~3, [None] * max(1, dst[5] // 4))
            elif mn == "add" and ops[1][0] == "r" and dst[5] == 4:
                self.keep(regs[ops[1][1]])
            if mn in ("xchg", "xadd") and ops[1][0] == "r":
                regs[ops[1][1]] = None
            if mn in ("mul", "div", "idiv", "imul"):
                regs[RAX] = regs[RDX] = None
            return
        if kind != "r":
            return
        d, n = dst[1], dst[2]
        old = regs[d]
        src = ops[1] if len(ops) > 1 else None
        val = None
        if src is not None:
            val = src[1] if src[0] == "i" else regs[src[1]] if src[0] == "r" else self.load(src, end) if src[0] == "m" else None
        mask = MASK64 if n == 8 else MASK32
        same = src is not None and src[0] == "r" and src[1] == d
        new = None
        if mn in ("xor", "sub") and same:
            new = 0
        elif mn == "sbb" and same:
            new = frozenset((0, mask))
        elif mn[:3] == "set":
            new = frozenset((0, 1)) if old == 0 or old == frozenset((0, 1)) else None
        elif mn[:4] == "cmov":
            new = join(old, val)
        elif n < 4:
            new = None
        elif mn in ("add", "sub") and src is not None:
            sign = 1 if mn == "add" else -1
            if d == RSP and old is not None and val is None and mn == "sub":
                val = self.probe
            if ints(old) and ints(val) and len(ints(old)) * len(ints(val)) <= MAX_SET:
                s = frozenset(x + sign * y & mask for x in ints(old) for y in ints(val))
                new = next(iter(s)) if len(s) == 1 else s
            elif type(val) is int and type(old) is tuple:
                k = val - (1 << 64) if val >> 63 else val
                new = self.shift(old, sign * k)
                if mn == "sub" and old[0] == "P" and n == 4:
                    self.compares.append((addr, old, val))
            elif type(val) is int and old is None and n == 4 and mn == "add":
                new = ("O", val & mask)
            elif type(old) is tuple and old[0] in ("A", "AX", "S", "SX", "D") and mn == "add":
                new = (old[0][0] + "X", old[1]) if old[0] != "D" else old
            elif type(val) is tuple and val[0] in ("A", "AX", "D") and mn == "add" and n == 8:
                new = ("AX", val[1]) if val[0] != "D" else val
        elif mn in ("inc", "dec"):
            k = 1 if mn == "inc" else -1
            if ints(old):
                new = _map(old, lambda x: x + k & mask)
            elif type(old) is tuple:
                new = self.shift(old, k)
        elif mn in ("and", "or", "xor", "shl", "sal", "shr", "imul") and src is not None:
            if len(ops) == 3:
                old, val = val, ops[2][1] if ops[2][0] == "i" else None
            if ints(old) and ints(val) and len(ints(old)) * len(ints(val)) <= MAX_SET:
                f = {"and": lambda x, y: x & y, "or": lambda x, y: x | y, "xor": lambda x, y: x ^ y, "imul": lambda x, y: x * y,
                     "shl": lambda x, y: x << (y & 63), "sal": lambda x, y: x << (y & 63), "shr": lambda x, y: x >> (y & 63)}[mn]
                s = frozenset(f(x, y) & mask for x in ints(old) for y in ints(val))
                new = next(iter(s)) if len(s) == 1 else s
            elif mn == "and" and type(val) is int and old is None and val & (val - 1) == 0:
                new = frozenset((0, val & mask))
        elif mn == "neg" and ints(old):
            new = _map(old, lambda x: -x & mask)
        elif mn == "not" and ints(old):
            new = _map(old, lambda x: ~x & mask)
        elif mn in ("xchg", "xadd") and src is not None and src[0] == "r":
            regs[src[1]] = old if mn == "xchg" else None
            new = val if mn == "xchg" else None
        elif mn in ("mul", "div", "idiv") or (mn == "imul" and src is None):
            regs[RAX] = regs[RDX] = None
            return
        elif mn in ("bts", "btr", "btc", "bsf", "bsr", "prefetchw"):
            new = None
        regs[d] = new

    def keep(self, v):
        if type(v) is tuple and v[0] == "P":
            self.kept.add(v[1])

    @staticmethod
    def shift(v, k):
        if v[0] == "P":
            return ("P", v[1], v[2] + k)
        if v[0] in ("S", "SX", "A", "AX"):
            return (v[0], v[1] + k)
        return v if v[0] == "D" else None

    def lea(self, op, end, n):
        _, base, index, scale, disp, _ = op
        if disp is None:  # a segment prefix: data between functions read as code
            return None
        if base == RIP:
            self.refs.add(end + disp)
            return ("A", end + disp)
        b = self.regs[base] if base is not None else 0
        i = self.regs[index] if index is not None else 0
        mask = MASK64 if n == 8 else MASK32
        if ints(b) and ints(i) and len(ints(b)) * len(ints(i)) <= MAX_SET:
            s = frozenset(x + y * scale + disp & mask for x in ints(b) for y in ints(i))
            return next(iter(s)) if len(s) == 1 else s
        if type(b) is tuple and b[0] == "P" and i == 0:
            return ("P", b[1], b[2] + disp)
        a = self.address(op, end)
        if a is None and n == 4:
            c = disp + (b if type(b) is int else 0) + (i * scale if type(i) is int else 0)
            return ("O", c) if 0 < c < 1 << 31 else None
        return a

    def vector(self, mn, ops, end):
        dst, src = ops[0], ops[1] if len(ops) > 1 else None
        if dst[0] == "x":
            v = None
            if src is None:
                v = None
            elif mn in ("xorps", "pxor", "xorpd") and src == dst:
                v = (0, 0, 0, 0)
            elif mn in ("movaps", "movups", "movdqa", "movdqu", "movapd", "movupd", "lddqu"):
                v = self.wide(src, end, 4)
            elif mn in ("movq", "movsd"):
                if src[0] == "r":
                    v = tuple(self.halves(self.regs[src[1]], 8)) + (0, 0)
                elif src[0] == "m":
                    v = (self.wide(src, end, 2) or (None, None)) + (0, 0)
            elif mn in ("movd", "movss") and src[0] in "rm":
                v = (self.regs[src[1]] if src[0] == "r" else self.load(src, end) if src[5] == 4 else None, 0, 0, 0)
            elif mn in ("punpcklqdq", "movlhps", "unpcklpd") and src[0] == "x":
                a, b = self.xmm[dst[1]], self.xmm[src[1]]
                v = (a or (None,) * 4)[:2] + (b or (None,) * 4)[:2]
            elif mn in ("punpckldq", "unpcklps") and src[0] == "x":
                a, b = self.xmm[dst[1]] or (None,) * 4, self.xmm[src[1]] or (None,) * 4
                v = (a[0], b[0], a[1], b[1])
            elif mn == "movhps" and src[0] == "m":
                v = (self.xmm[dst[1]] or (None,) * 4)[:2] + (self.wide(src, end, 2) or (None, None))
            if dst[1] < 16:
                self.xmm[dst[1]] = v
        elif dst[0] == "m":
            a = self.address(dst, end)
            if type(a) is tuple and a[0] == "S":
                count = 4 if dst[5] == 16 else 2 if dst[5] == 8 else 1
                v = self.xmm[src[1]] if src[1] < 16 else None
                if mn in ("movhps", "movhpd"):
                    v = v and v[2:]
                self.put(a[1], (v or (None,) * 4)[:count])

    def wide(self, src, end, count):
        """`count` dwords of a vector register or memory operand."""
        if src[0] == "x":
            v = self.xmm[src[1]] if src[1] < 16 else None
            return v and v[:count]
        if src[0] != "m":
            return None
        a = self.address(src, end)
        if type(a) is not tuple:
            return None
        if a[0] == "S":
            return tuple(self.mem.get(a[1] + 4 * i) for i in range(count))
        if a[0] == "A" and self.image.constant(a[1]):
            raw = self.image.read(a[1], 4 * count)
            return raw and struct.unpack(f"<{count}I", raw)
        return None

    # calls

    probe = None

    def virtual(self, op):
        """Vtable offset of an indirect call operand."""
        if op[0] == "m":
            return op[4] if op[1] not in (None, RIP) and op[2] is None else None
        v = self.regs[op[1]]
        return v[1] if type(v) is tuple and v[0] == "F" else v[2] if type(v) is tuple and v[0] == "D" else None

    def call(self, addr, size, text, tail):
        regs = self.regs
        ops = operands(text)
        target = slot = None
        if ops and ops[0][0] == "i":
            target = ops[0][1]
        elif ops and ops[0][0] == "m":
            a = self.address(ops[0], addr + size)
            slot = self.virtual(ops[0])
            if type(a) is tuple and a[0] == "A" and self.image.constant(a[1]):
                v = self.load(ops[0], addr + size)
                target = v[1] if type(v) is tuple and v[0] == "A" else None
        elif ops and ops[0][0] == "r":
            v = regs[ops[0][1]]
            target, slot = v[1] if type(v) is tuple and v[0] == "A" else None, self.virtual(ops[0])
        args = [regs[r] for r in ARGS]
        sp = regs[RSP]
        extra = []
        if type(sp) is tuple and sp[0] == "S":
            # a tail jump runs with the return address on the stack, a call pushes it
            k = sp[1] + (8 if tail else 0)
            extra = [self.mem.get(k + 0x20 + 8 * i) for i in range(2)]
        spans = []
        for n, v in enumerate(args):
            if type(v) is tuple and v[0] in ("S", "A"):
                s = self.span(v, args[n + 1] if n < 3 else None)
                if s is not None:
                    spans.append((n,) + s)
        self.calls.append((addr, target, slot, tail, args, extra, spans, frozenset(self.untouched)))
        self.untouched.clear()
        if type(args[0]) is tuple and args[0][0] == "S" and type(args[1]) is tuple and args[1][0] == "A" \
                and type(args[2]) is int and 0 < args[2] <= 0x4000 and args[2] % 4 == 0 and self.image.constant(args[1][1]):
            raw = self.image.read(args[1][1], args[2])   # memcpy of a static array
            if raw:
                self.put(args[0][1], struct.unpack(f"<{len(raw) // 4}I", raw))
        else:
            for v in args:
                if type(v) is tuple and v[0] == "S":
                    self.put(v[1], [None] * 4)
        self.probe = regs[RAX] if type(regs[RAX]) is int else None
        for r in VOLATILE:
            regs[r] = None
        self.xmm[:6] = [None] * 6
        if target is not None:
            regs[RAX] = ("R", target)

    def slot(self, at):
        """Value behind a frame or static address, 8 bytes."""
        if at[0] == "S":
            return self.mem.get(at[1])
        raw = self.image.read(at[1], 8) if self.image.constant(at[1]) else None
        v = raw and int.from_bytes(raw, "little")
        return ("A", v - self.image.base) if v and self.image.base <= v < self.image.base + self.image.size else v

    def span(self, v, following):
        """Elements of an array argument: {begin, end} or {begin, count} in memory, or begin with end or count in the next register."""
        for begin, end in ((self.slot(v), self.slot((v[0], v[1] + 8))), (v, following)):
            if begin == 0 and end == 0:
                return [], None
            if type(begin) is not tuple or begin[0] not in ("S", "A"):
                continue
            if type(end) is tuple and end[0] == begin[0]:
                count, odd = divmod(end[1] - begin[1], 4)
            elif type(end) is int:
                count, odd = end, 0
            else:
                continue
            if odd or not 0 < count <= 4096:
                continue
            if begin[0] == "S":
                got = [self.mem.get(begin[1] + 4 * i) for i in range(count)]
                got = [x if type(x) is int else None for x in got]
                if any(x is not None for x in got):
                    return got, None
            else:
                raw = self.image.read(begin[1], 4 * count) if self.image.constant(begin[1]) else None
                if raw:
                    return list(struct.unpack(f"<{count}I", raw)), begin[1]
        return None


# ---------------------------------------------------------------- scan

def compact(root, tracer, top):
    """Events of one traced function that can matter for stat indices 1..top - 1 (`top` itself is the bounds check).

    (root, consts, forwards, registers, guards, compares, returned, chained, refs, constants, blind, kept, relays). `consts` is
    [(site, callee, argument, kind, payload)], `forwards` {(callee, argument, own parameter)}, `registers` the calls with an array
    in r9, `blind` [(site, callee)] of direct calls whose edx is not known, `relays` the vtable offsets called with edx as the caller left it.
    A callee is an RVA or ("V", vtable offset).
    """
    consts, forwards, spans, guards, compares, returned, chained = [], set(), [], set(), [], set(), set()
    blind, relays = [], set()
    for site, target, slot, _, args, extra, arrays, untouched in tracer.calls:
        callee = target if target is not None else ("V", slot) if slot is not None else None
        if callee is None:
            continue
        if target is not None and (args[1] is None or type(args[1]) is tuple and args[1][0] in ("D", "F", "A", "S", "AX", "SX", "U")):
            blind.append((site, target))
        for q, v in enumerate(args + extra):
            if v is None:
                continue
            if type(v) is int or type(v) is frozenset:
                ids = tuple(sorted(x for x in ints(v) if 0 < x < top))
                if ids:
                    consts.append((site, callee, q, "const", ids))
            elif v[0] == "U":
                ids = tuple(sorted(x for x in v[1] if 0 < x < top))
                if ids and target is not None:
                    consts.append((site, callee, q, "partial", ids))
            elif v[0] == "P":
                if v[2] == 0:
                    # a register nobody wrote since entry is an argument only if the callee is known to take it
                    if target is not None or q > 3 or ARGS[q] not in untouched:
                        forwards.add((callee, q, v[1]))
                    elif q == v[1] == 1:
                        relays.add(slot)
                elif 0 < v[2] < top:
                    consts.append((site, callee, q, "offset", (v[2],)))
            elif v[0] == "O":
                if 0 < v[1] < top:
                    consts.append((site, callee, q, "offset", (v[1],)))
            elif v[0] == "L":
                consts.append((site, callee, q, "array", v[1:]))
            elif v[0] in "GR":
                consts.append((site, callee, q, "global" if v[0] == "G" else "result", (v[1],)))
        for q, ids, static in arrays:
            if q == 3 and type(args[1]) is int and all(x is None or 0 < x < top for x in ids):
                r8 = args[2]
                spans.append((site, callee, args[1], r8 if type(r8) is int else r8[1] if type(r8) is tuple and r8[0] == "A" else None,
                              tuple(ids)))
    for site, v, x in tracer.compares:
        if v[0] == "P":
            if x == top and v[2] == 0:
                guards.add(v[1])
            elif 0 < x - v[2] < top:
                compares.append((site, v[1], x - v[2]))
    for v in tracer.returns:
        returned.update(x for x in ints(v) if 0 < x < top)
        if type(v) is tuple and v[0] == "R":
            chained.add(v[1])
    code_end = tracer.image.text[1] + tracer.image.text[2]
    refs = {x for x in tracer.refs if x >= code_end}
    constants = {}
    for site, x in tracer.constants:
        if x < top:
            constants.setdefault(x, site)
    return root, consts, forwards, spans, guards, compares, returned, chained, refs, constants, blind, tracer.kept, relays


_WORK = {}


def decoder():
    """decode(rva, bytes) -> [(address, size, mnemonic, operand string)], with capstone."""
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    md.skipdata = True
    return lambda rva, code: md.disasm_lite(code, rva)


def _open(path, top):
    _WORK.update(image=Image(Path(path).read_bytes()), decode=decoder(), top=top)


def _scan(chunk):
    image, decode, top = _WORK["image"], _WORK["decode"], _WORK["top"]
    out = []
    for root, parts in chunk:
        code = []
        for b, e in parts:
            code += decode(b, image.read(b, e - b))
        if code:
            if len(code) < 400:
                code = unroll(code)
            out.append(compact(root, Tracer(code, image, parts).run(), top))
    return out


class Spool:
    """Events of a scan in a file, read back a chunk at a time on every pass: the whole set does not fit in a small memory budget.

    The file starts with `key`, what the events depend on: {what: hash}.
    """

    def __init__(self, path, key=None):
        self.path, self.key = path, key

    def differs(self):
        """What the events in the file were made from that is not as in `key`, as a list of words."""
        try:
            with open(self.path, "rb") as f:
                saved = pickle.load(f)
        except (OSError, EOFError, pickle.UnpicklingError):
            return ["no saved scan"]
        if not isinstance(saved, dict):
            return ["a scan saved without its hashes"]
        return [k for k in self.key if saved.get(k) != self.key[k]]

    def write(self, chunks):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".part")
        with open(tmp, "wb") as f:
            pickle.dump(self.key, f, -1)
            for c in chunks:
                pickle.dump(c, f, -1)
        os.replace(tmp, self.path)
        return self

    def __iter__(self):
        with open(self.path, "rb") as f:
            pickle.load(f)
            while True:
                try:
                    chunk = pickle.load(f)
                except EOFError:
                    return
                yield from chunk


def scan(path, functions, top, jobs):
    """Lists of compact events, a chunk of functions each, in `jobs` processes."""
    items = sorted(functions.items())
    chunks = [items[i:i + 500] for i in range(0, len(items), 500)]
    if jobs <= 1:
        _open(path, top)
        for c in chunks:
            yield _scan(c)
        return
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(jobs, initializer=_open, initargs=(str(path), top)) as pool:
        yield from pool.map(_scan, chunks)


# ---------------------------------------------------------------- analysis

GET, REGISTER, LINK = "get", "register", "link"


MIN_REGISTRATIONS = 1000   # functions that call the registrar; 5270 in build 27491293


def find_seeds(events, top, minimum=MIN_REGISTRATIONS):
    """The primitives: {"getters", "registrar"} RVAs, found by shape.

    The getter is the function that checks its own edx against the number of rows. The registrar is the function called with a stat
    index, a calculating function and an array of stat indices from more functions than any other: at least `minimum`, and ten times
    as many as the next.
    """
    getters = sorted(e[0] for e in events if 1 in e[4])
    if not getters:
        raise ValueError(f"no function checks edx against {top} (stat rows + 1): the stats table is not this executable's, or the getter changed")
    count = defaultdict(set)
    for e in events:
        for site, callee, *_ in e[3]:
            count[callee].add(e[0])
    ranked = sorted(((len(v), str(c), c) for c, v in count.items()), reverse=True)
    if not ranked or ranked[0][0] < minimum:
        raise ValueError(f"no registrar: the best candidate is called from {ranked[0][0] if ranked else 0} functions, expected {minimum} or more")
    if len(ranked) > 1 and ranked[1][0] * 10 > ranked[0][0]:
        raise ValueError(f"no clear registrar: {ranked[0][1]} is called from {ranked[0][0]} functions, {ranked[1][1]} from {ranked[1][0]}")
    return {"getters": getters, "registrar": ranked[0][2]}


def virtual_getters(image, events, names):
    """Vtable offsets other than 0 at which a stats interface has its getter.

    Such an offset has a function in a table the code uses that hands its edx on to offset 0 of another object, and the literal ids given
    to it are stats that belong together (3 or more, nearly all from LOW_ID up, related names).
    """
    used, starts, relays = defaultdict(list), set(), set()
    for e in events:
        starts |= e[8]
        if 0 in e[12]:
            relays.add(e[0])
        for _, callee, q, kind, payload in e[1]:
            if isinstance(callee, tuple) and callee[1] and q == 1 and kind == "const":
                used[callee[1]] += payload
    _, va, vsize, raw, rsize = image.by_name[".rdata"]
    at = [va + 8 * i for i, (v,) in enumerate(struct.iter_unpack("<Q", image.data[raw:raw + min(vsize, rsize) // 8 * 8]))
          if v - image.base in relays]
    out = []
    for slot, ids in used.items():
        real = sorted({x for x in ids if x >= LOW_ID})
        if len(real) >= 3 and sum(x >= LOW_ID for x in ids) >= 0.9 * len(ids) and coherence(real, names) >= 0.25 \
                and any(p - slot in starts for p in at):
            out.append(slot)
    return sorted(out)


def stat_parameters(events, getters, finds=(), slots=(0,)):
    """{(callee, argument): (callee, argument) it hands the index on to, or None for a primitive}, closed over the call graph.

    Primitives are the getters, the list searches `finds` and the getter offsets `slots` of vtables. Offset 0 is the destructor of most
    classes and the others have their own uses too, so a function that hands an argument on to a virtual call counts only when it or a
    function that calls it that way is given a literal id from LOW_ID up or compares the argument with one.
    """
    users, literal = defaultdict(list), set()
    for e in events:
        for callee, q, n in e[2]:
            users[(callee, q)].append((e[0], n))
        for _, callee, q, kind, payload in e[1]:
            if kind == "const" and max(payload, default=0) >= LOW_ID:
                literal.add((callee, q))
        literal |= {(e[0], n) for _, n, x in e[5] if x >= LOW_ID}

    def close(known, todo):
        while todo:
            k = todo.pop()
            for u in users[k]:
                if u not in known:
                    known[u] = k
                    todo.append(u)
        return known
    known = {(f, 1): None for f in (*getters, *finds)}
    close(known, list(known))
    for v in [("V", k) for k in slots]:
        for u in sorted(set(users[(v, 1)]), key=str):
            if u not in known and literal & close({u: None}, [u]).keys():
                known[u] = (v, 1)
                close(known, [u])
    known.update({(("V", k), 1): None for k in slots})
    return known


def lower_bounds(image, events, getters):
    """Leaf functions `cmp dword [rcx], edx; setl al; ret` that a getter calls: the search step of every sorted stat list."""
    called = {c for e in events if e[0] in getters for c, q, _ in e[2] if q == 1 and isinstance(c, int)}
    return sorted(c for c in called if image.read(c, 6) == b"\x39\x11\x0f\x9c\xc0\xc3")


def static_run(image, start, stops, top, limit=1024):
    """Stat indices from `start` up to a value that is none, the end of the data, or the next address the code uses."""
    out = []
    while len(out) < limit:
        at = start + 4 * len(out)
        v = image.u32(at)
        if v is None or not 0 < v < top or (out and at in stops):
            break
        out.append(v)
    return out


_COMMON = {"", "+", "%", "of", "per", "to", "the", "a", "with", "on", "final", "is", "and", "for", "in", "if", "when", "chance",
           "damage", "number"}


def coherence(ids, names):
    """Mean share of words that neighbours in a list have in common: about 0.01 for unrelated stats."""
    words = [set(names[i].replace("_", " ").split(" ")) - _COMMON for i in ids]
    pairs = [(a, b) for a, b in zip(words, words[1:]) if a or b]
    return sum(len(a & b) / len(a | b) for a, b in pairs) / len(pairs) if pairs else 0.0


def record_step(ids, names):
    """Numbers per record of a static list: 1 for a plain list, 2 to 4 when the stat stands first in a record with other fields."""
    for k in (2, 3, 4):
        first = ids[::k]
        if len(first) >= 3 and len(set(first)) == len(first) and max(first) >= LOW_ID and coherence(first, names) >= coherence(ids, names) + 0.25:
            return k
    return 1


def built_at_start(image, start, fillers, consts, refs, names):
    """Stat ids that start-up code puts in the table at `start`: its numbers from LOW_ID up and those of the 16 byte constants it copies.

    Only those with a related name among the others. Smaller ids are not told apart from the other fields and are left out.
    """
    top, ids = len(names), set()
    for f in fillers:
        ids |= {x for x in consts[f] if LOW_ID <= x < top}
        for at in refs[f]:
            if image.constant(at) and at != start:
                ids |= {v for v in (image.u32(at + 4 * k) for k in range(4)) if v is not None and LOW_ID <= v < top}
    ids = sorted(x for x in ids if any(coherence((x, y), names) >= 0.25 for y in ids - {x}))
    return ids if len(ids) >= 3 else []


STATUSES = ("derived", "read in code", "input only", "other code use", "data array only", "no reference found")


def status_of(flags):
    """Primary status from the kinds of evidence, strongest first."""
    for name, status in (("derived", 0), ("read", 1), ("input", 2), ("other", 3), ("array", 4)):
        if flags.get(name):
            return STATUSES[status]
    return STATUSES[5]


SCHEMA = """
create table meta(key text primary key, value text);
create table functions(rva integer primary key, end integer, size integer, kind text);
create table fragments(start integer primary key, end integer, func integer);
create table stats(idx integer primary key, id text unique, status text, semantic text, is_local integer, is_virtual integer,
  main_hand_alias integer, off_hand_alias integer, hash32 integer, derived integer, linked integer, reads integer, writes integer,
  compares integer, inputs_of integer, in_arrays integer, constants integer);
create table refs(stat integer, func integer, site integer, role text, form text, via integer);
create table registrations(id integer primary key, stat integer, thunk integer, site integer, calc integer, init_order integer,
  effective integer, inputs_complete integer);
create table inputs(reg integer, pos integer, stat integer);
create table stat_parameters(func integer, arg text, role text, passes_to integer);
create table arrays(rva integer, func integer, evidence text, coherence real, length integer, step integer);
create table array_items(rva integer, pos integer, stat integer);
create table constants(stat integer, func integer, site integer, callee integer, arg text);
create table unresolved(site integer, func integer, callee integer, reason text);
create table skill_stats(input integer, output integer, skills integer);
create view derived as select s.idx, s.id, r.calc, r.thunk, r.id as reg from registrations r join stats s on s.idx = r.stat
  where r.effective and r.calc != 0;
"""
INDEXES = """
create index refs_stat on refs(stat);
create index refs_func on refs(func);
create index reg_stat on registrations(stat);
create index reg_calc on registrations(calc);
create index inputs_reg on inputs(reg);
create index inputs_stat on inputs(stat);
create index const_stat on constants(stat);
create index const_func on constants(func);
create index items_stat on array_items(stat);
create index frag_func on fragments(func);
create index skill_in on skill_stats(input);
create index skill_out on skill_stats(output);
"""
ARG_NAMES = ("ecx", "edx", "r8d", "r9d", "arg5", "arg6")
VIRTUAL_SITE = 0   # `via` of a read through vtable offset 0; another offset is stored negative


def analyse(image, events, rows, minimum=MIN_REGISTRATIONS):
    """Tables of the database from the scan events, as {table: [row]}. `rows` are the `Stats` rows."""
    top = len(rows) + 1
    names = [None] + [r["Id"] for r in rows]
    seeds = find_seeds(events, top, minimum)
    registrar = seeds["registrar"]
    finds = lower_bounds(image, events, seeds["getters"])
    if not finds:
        raise ValueError("the getter calls no list search step of the known form: the sorted stat lists changed")
    slots = virtual_getters(image, events, names)
    known = stat_parameters(events, seeds["getters"], finds, (0, *slots))
    # a function that searches the list and stores another of its parameters there writes the stat
    searches = {e[0] for e in events if any(f in finds and q == 1 for f, q, _ in e[2])}
    writers = {(e[0], q) for e in events if e[0] in searches for f, q in known if f == e[0] and e[11] - {0, q}}

    out = defaultdict(list)
    seen_const = defaultdict(set)
    refs = set()
    returned, chained = {}, {}
    for e in events:
        if e[6]:
            returned[e[0]] = e[6]
        if e[7]:
            chained[e[0]] = e[7]

    def results(f, seen=()):
        ids = set(returned.get(f, ()))
        for g in chained.get(f, ()):
            if g != f and g not in seen:
                ids |= results(g, (*seen, f))
        return ids

    stops = {r for e in events for r in e[8]}
    arrays, empty = {}, []

    def role(callee, q):
        k = (callee, q)
        while k is not None:
            if k in writers:
                return "write"
            k = known[k]
        return "read"

    reg_at = {}
    for e in events:
        func = e[0]
        for site, callee, q, kind, payload in e[1]:
            if callee == registrar and q == 1 and kind == "const":
                reg_at[site] = (func, payload)
                continue
            if (callee, q) not in known:
                if kind == "const":
                    where = (callee, ARG_NAMES[q]) if isinstance(callee, int) else (None, f"virtual +{callee[1]:#x} {ARG_NAMES[q]}")
                    for x in payload:
                        if x >= LOW_ID:
                            seen_const[(x, func)].add((site, *where))
                continue
            via = -callee[1] if isinstance(callee, tuple) else callee
            if kind in ("const", "offset", "partial"):
                ids = [x for x in payload if via > 0 or not virtual_noise(x)]
                out["constants"] += [(x, func, site, None, "virtual") for x in payload if x not in ids]
                form = {"offset": "offset", "partial": "on some paths"}.get(kind) or ("constant" if len(payload) == 1 else "one of several")
                refs.update((x, func, site, role(callee, q), form, via) for x in ids)
            elif kind in ("array", "global"):
                start = payload[0]
                ids = static_run(image, start, stops, top)
                if ids:
                    step = max(1, payload[2] // 4) if kind == "array" and payload[2] else record_step(ids, names)
                    arrays[(start, func)] = ("read by index", ids[::step], step)
                    refs.update((x, func, site, role(callee, q), "static array", via) for x in ids[::step])
                else:
                    empty.append((start, func, site, via, role(callee, q)))
            elif kind == "result":
                ids = {x for x in results(payload[0]) if via > 0 or not virtual_noise(x)}
                if ids and len(ids) <= 64:
                    refs.update((x, func, site, role(callee, q), "returned by a call", via) for x in ids)
                elif via > 0:
                    out["unresolved"].append((site, func, via, "result of a call"))
        for site, n, x in e[5]:
            if (func, n) in known:
                refs.add((x, func, site, "compare", "parameter compared", func))
        for site, callee in e[10]:
            if (callee, 1) in known:
                out["unresolved"].append((site, func, callee, "loaded at run time"))

    # tables without data in the file: the ids are in the start-up code that fills them
    starts = {a for a, *_ in empty}
    initial = initialisers(image, {f for f, _ in reg_at.values()})
    fillers = defaultdict(set)
    own_refs, own_consts = {}, {}
    for e in events:
        if e[0] in initial and starts & set(e[8]):
            own_refs[e[0]], own_consts[e[0]] = e[8], e[9]
            for a in starts & set(e[8]):
                fillers[a].add(e[0])
    built = {a: built_at_start(image, a, f, own_consts, own_refs, names) for a, f in fillers.items()}
    for start, func, site, via, ro in empty:
        ids = built.get(start)
        if ids:
            arrays[(start, func)] = ("built at start-up", ids, None)
            refs.update((x, func, site, ro, "table built at start-up", via) for x in ids)
        else:
            out["unresolved"].append((site, func, via, "array or variable filled at run time"))
    out["refs"] = sorted(refs)

    order = _init_order(image, {f for f, _ in reg_at.values()})
    spans = {site: (stat, calc, ids) for e in events for site, callee, stat, calc, ids in e[3] if callee == registrar}
    regs = []
    for site, (func, payload) in reg_at.items():
        _, calc, ids = spans.get(site, (None, None, None))
        for stat in payload:
            regs.append([stat, func, site, calc, order.get(func, -1), ids])
    regs.sort(key=lambda r: (r[4], r[1]))
    last = {r[0]: i for i, r in enumerate(regs)}
    for i, (stat, func, site, calc, at, ids) in enumerate(regs):
        complete = ids is not None and None not in ids and calc is not None
        out["registrations"].append((i, stat, func, site, calc, at, int(last[stat] == i), int(complete)))
        out["inputs"] += [(i, k, x) for k, x in enumerate(ids or ()) if x is not None]

    # lists of stats in the data that code outside the registration thunks points at
    thunks = {r[1] for r in regs}
    users = defaultdict(set)
    for e in events:
        for r in e[8]:
            users[r].add(e[0])
    for start, funcs in users.items():
        s = image.section(start)
        if start % 4 or s is None or s[0] not in (".rdata", ".data") or funcs <= thunks:
            continue
        ids = static_run(image, start, stops, top)
        step = record_step(ids, names) if len(ids) >= 6 else 1
        ids = ids[::step]
        if len(ids) >= 3 and len(set(ids)) >= 3 and max(ids) >= LOW_ID:
            if coherence(ids, names) >= 0.25:
                for f in funcs - thunks:
                    arrays.setdefault((start, f), ("related names only", ids, step))
    items = {}
    for (start, func), (evidence, ids, step) in sorted(arrays.items()):
        out["arrays"].append((start, func, evidence, round(coherence(ids, names), 3), len(ids), step))
        items[start] = ids
    out["array_items"] = [(start, k, x) for start, ids in sorted(items.items()) for k, x in enumerate(ids)]

    confirmed = {(r[0], r[1]) for r in refs} | {(r[0], r[1]) for r in regs}
    confirmed |= {(x, r[1]) for r in regs for x in r[5] or ()}
    for e in events:
        for x, site in e[9].items():
            if (x, e[0]) not in confirmed:
                calls = sorted(seen_const.get((x, e[0]), ()), key=str) or [(site, None, None)]
                out["constants"] += [(x, e[0], *c) for c in calls]

    for (callee, q), to in sorted(known.items(), key=str):
        if isinstance(callee, int):
            out["stat_parameters"].append((callee, ARG_NAMES[q], role(callee, q), None if to is None else
                                           -to[0][1] if isinstance(to[0], tuple) else to[0]))
    out["stat_parameters"].append((registrar, "edx", "register", None))

    tally = {k: defaultdict(int) for k in ("reads", "writes", "compares", "inputs", "arrays", "constants")}
    for x, _, _, ro, _, _ in refs:
        tally[{"read": "reads", "write": "writes", "compare": "compares"}[ro]][x] += 1
    for _, _, x in out["inputs"]:
        tally["inputs"][x] += 1
    for x in {(a, x) for a, _, x in out["array_items"]}:
        tally["arrays"][x[1]] += 1
    for c in out["constants"]:
        tally["constants"][c[0]] += 1
    effective = {r[1]: r for r in out["registrations"] if r[6]}
    ref = lambda v: None if v is None else (v["r"] if isinstance(v, dict) else v) + 1
    for i, row in enumerate(rows, 1):
        reg = effective.get(i)
        derived, linked = bool(reg and reg[4] != 0), bool(reg and reg[4] == 0)
        n = {k: v.get(i, 0) for k, v in tally.items()}
        status = status_of({"derived": derived, "read": n["reads"], "input": n["inputs"],
                            "other": n["writes"] or n["compares"] or linked, "array": n["arrays"]})
        sem = row.get("Semantic")
        out["stats"].append((i, row["Id"], status, sem.get("id") if isinstance(sem, dict) else sem, int(bool(row.get("IsLocal"))),
                             int(bool(row.get("IsVirtual"))), ref(row.get("MainHandAlias_Stat")), ref(row.get("OffHandAlias_Stat")),
                             row.get("HASH32"), int(derived), int(linked), n["reads"], n["writes"], n["compares"], n["inputs"],
                             n["arrays"], n["constants"]))
    out["meta"] = [("getters", " ".join(map(hex, seeds["getters"]))), ("registrar", hex(registrar)),
                   ("list_search", " ".join(map(hex, finds))), ("virtual_getters", " ".join(map(hex, [0, *slots]))),
                   ("stat_rows", str(top - 1))]
    return out


def initialisers(image, thunks):
    """Functions in the table of static initialisers: the run of code pointers that holds the registration thunks."""
    _, va, vsize, raw, rsize = image.by_name[".rdata"]
    blob = [v - image.base for v, in struct.iter_unpack("<Q", image.data[raw:raw + min(vsize, rsize) // 8 * 8])]
    code = range(image.text[1], image.text[1] + image.text[2])
    out = set()
    for i in (i for i, v in enumerate(blob) if v in thunks):
        if blob[i] in out:
            continue
        for step in (-1, 1):
            k = i
            while 0 <= k < len(blob) and blob[k] in code:
                out.add(blob[k])
                k += step
    return out


def _init_order(image, thunks):
    """{thunk: position} from the table of static initialisers, which run in order."""
    out = {}
    _, va, vsize, raw, rsize = image.by_name[".rdata"]
    blob = image.data[raw:raw + min(vsize, rsize) // 8 * 8]
    for i, (v,) in enumerate(struct.iter_unpack("<Q", blob)):
        if v - image.base in thunks:
            out[v - image.base] = i
    return out


def write_db(path, tables, functions, leaves, meta):
    """Write the database beside `path` and move it into place, so that readers never see a part of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript(SCHEMA)
    db.executemany("insert into functions values(?,?,?,?)", ((r, max(e for _, e in p), sum(e - b for b, e in p),
                   "leaf" if r in leaves else "pdata") for r, p in functions.items()))
    db.executemany("insert or ignore into fragments values(?,?,?)", ((b, e, r) for r, p in functions.items() for b, e in p))
    for table, rows in tables.items():
        if rows:
            db.executemany(f"insert into {table} values({','.join('?' * len(rows[0]))})", rows)
    db.executemany("insert into meta values(?,?)", meta)
    db.executescript(INDEXES)
    db.execute("analyze")
    db.commit()
    db.close()
    for attempt in range(60):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:   # a reader has it open
            time.sleep(1)
    raise SystemExit(f"{path} is in use; the new index is {tmp}")


def build_id(exe, stats, install=STEAM):
    """Build id of the dump that holds `stats`. The analysis folder of `exe` and, for the installed executable, Steam must agree."""
    manifest = stats.parent.parent / "manifest.json"
    if not manifest.is_file():
        raise ValueError(f"{manifest} is missing: the stats table must come from a dump of scripts/client_dump.py")
    build = str(json.loads(manifest.read_text(encoding="utf-8"))["build"])
    folder = exe.resolve().parent.parent.name
    if folder.isdigit() and folder != build:
        raise ValueError(f"the executable is in the folder of build {folder}, the stats table is of build {build}")
    installed = install / exe.name
    if installed.is_file() and installed.stat().st_size == exe.stat().st_size and installed.read_bytes() == exe.read_bytes():
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from client_dump import steam_build
        steam = steam_build(install)
        if steam != build:
            raise ValueError(f"the executable is that of the installed build {steam}, the stats table is of build {build}")
    return build


def shape_problems(tables):
    """What in a finished analysis says that the method no longer fits the executable, as sentences. Empty when it does."""
    stats, registered = tables["stats"], [r for r in tables["registrations"] if r[6]]
    virtual, odd = sum(s[5] for s in stats), sum(s[5] != s[9] for s in stats)
    partial = sum(not r[7] for r in tables["registrations"])
    out = []
    if odd * 100 > max(virtual, 1):
        out.append(f"{odd} stats have an IsVirtual flag that disagrees with a calculating function, of {virtual} virtual stats")
    if partial * 20 > len(tables["registrations"]):
        out.append(f"the inputs of {partial} of {len(tables['registrations'])} registrations were not fully read")
    reads = sum(r[3] == "read" for r in tables["refs"])
    if len(tables["unresolved"]) * 10 > reads:
        out.append(f"{len(tables['unresolved'])} getter calls without a known stat against {reads} with one")
    if not registered:
        out.append("no registrations")
    return out


def skill_stats(folder):
    """[(input, output, skills)] from ActiveSkills: for the skills of a row, the k-th of Input_Stats counts as the k-th of Output_Stats."""
    path, out = folder / "ActiveSkills.jsonl", defaultdict(int)
    if not path.is_file():
        return []
    for row in load_stats(path):
        for a, b in zip(row["Input_Stats"] or (), row["Output_Stats"] or ()):
            if a and b:
                out[a["r"] + 1, b["r"] + 1] += 1
    return [(*k, n) for k, n in sorted(out.items())]


SIZES = {"string": 8, "foreignrow": 16, "row": 8, "enumrow": 4, "i32": 4, "u32": 4, "f32": 4, "i64": 8, "u64": 8, "i16": 2, "u16": 2, "bool": 1}


def column_offsets(path):
    """{column: (offset in a row, is a list)} of a dumped table. The client keeps the packed row of the file: a list is a count and an address."""
    out, at = {}, 0
    with open(path, encoding="utf-8") as f:
        for c in json.loads(f.readline())["columns"]:
            out[c["name"]] = (at, bool(c["array"]))
            at += 16 if c["array"] else SIZES[c["type"]]
    return out


def uses_offsets(code, low, high):
    """Whether decoded instructions read or take both offsets off one register other than the stack (a loop may keep the row in a second one)."""
    seen = {low: set(), high: set()}
    for _, _, name, ops in code:
        m = re.search(r"\[(?!rbp|rsp|rip)([^\]]+) \+ (0x[0-9a-f]+|\d+)\]", ops)
        if m and int(m[2], 0) in seen and "byte ptr" not in ops and "xmm" not in ops:
            seen[int(m[2], 0)].add(m[1])
    return bool(seen[low] and seen[high])


def columns(args):
    """Functions that use the count and the address of a list column. The offsets are not tied to the table: the hits have to be read."""
    paths = default_paths(args.build)
    image, decode, db = Image((args.exe or paths["exe"]).read_bytes()), decoder(), connect(args.db)
    offsets = column_offsets((args.stats or paths["stats"]).with_name(f"{args.table}.jsonl"))
    _, va, vsize, raw, rsize = image.text
    text = image.data[raw:raw + min(vsize, rsize)]
    parts = db.execute("select start, end, func from fragments order by start").fetchall()
    starts = [p["start"] for p in parts]
    for name in args.column:
        at, is_list = offsets[name]
        if not is_list:
            raise SystemExit(f"{name} is not a list: one offset alone is too common to search for")
        disp = rb"[\x40-\x7f][\x00-\xff]?" + re.escape(bytes([at])) if at < 0x80 else rb"[\x80-\xbf][\x00-\xff]?" + re.escape(at.to_bytes(4, "little"))
        funcs = set()
        for m in re.finditer(rb"(?=[\x8b\x8d\x39\x3b\x83\x03\x85\x63]" + disp + b")", text, re.S):
            k = bisect.bisect_right(starts, va + m.start()) - 1
            if k >= 0 and va + m.start() < parts[k]["end"]:
                funcs.add(parts[k]["func"])
        hits = []
        for f in sorted(funcs):
            code = [i for b, e in db.execute("select start, end from fragments where func=?", (f,)) for i in decode(b, image.read(b, e - b))]
            if uses_offsets(code, at, at + 8):
                hits.append(f)
        print(f"{args.table}.{name}: offsets {at:#x} and {at + 8:#x} in {len(hits)} functions: {' '.join(map(hex, hits))}")


def known_starts(path):
    """Function starts of the decompile, or None without it."""
    if not path.is_file():
        return None
    db = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        return {r[0] for r in db.execute("select rva from fn")}
    finally:
        db.close()


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def build(args):
    start = time.time()
    paths = default_paths(args.build)
    exe, stats, target = args.exe or paths["exe"], args.stats or paths["stats"], args.db or paths["db"]
    try:
        build = build_id(exe, stats)
        data = exe.read_bytes()
        image, decode = Image(data), decoder()
        functions = image.functions()
        leaves = image.leaves(functions, decode)
        starts = known_starts(args.decompiled or paths["decompiled"])
        if starts is None:
            leaf_source = f"split by the code alone, no decompile at {args.decompiled or paths['decompiled']}"
        else:
            alone, leaves = {b for b, _ in leaves}, image.leaves(functions, decode, starts)
            seen = {b for b, _ in leaves} & starts
            leaf_source = f"split with the decompile; the code alone finds {len(alone & seen)} of its {len(seen)} leaf functions"
        print(f"{len(leaves)} leaf functions, {leaf_source}")
        functions.update({b: [(b, e)] for b, e in leaves})
        rows = load_stats(stats)
        own = Path(__file__).read_text(encoding="utf-8").split("# " + "-" * 64 + " analysis")[0].replace(__doc__, "")
        events = Spool(target.with_name("events.pickle"), {
            "executable": sha256(data), "stats table": sha256(stats.read_bytes()), "scan code": sha256(own.encode()),
            "list of functions": sha256(repr(sorted(functions.items())).encode())})
        if args.reuse:
            if events.differs():
                raise ValueError(f"--reuse: the saved scan does not fit ({', '.join(events.differs())}); build without it")
        else:
            events.write(scan(exe, functions, len(rows) + 1, args.jobs))
            print(f"scanned {len(functions)} functions in {time.time() - start:.0f} s")
        tables = analyse(image, events, rows)
        tables["skill_stats"] = skill_stats(stats.parent)
    except (ValueError, OSError, struct.error) as e:
        raise SystemExit(f"no index built: {e}") from e
    meta = [("build", build), ("exe_sha256", sha256(data)), ("exe_size", str(len(data))), ("leaf_functions", leaf_source)]
    problems = shape_problems(tables)
    path = target.with_name("rejected.sqlite") if problems else target
    write_db(path, tables, functions, {b for b, _ in leaves}, meta)
    print(f"{path} written after {time.time() - start:.0f} s")
    summary(connect(path))
    if problems:
        raise SystemExit("the executable no longer has the expected shape, the index was not replaced:\n  " + "\n  ".join(problems))


# ---------------------------------------------------------------- queries

def connect(path):
    """Read-only connection."""
    if not path.exists():
        raise SystemExit(f"{path} does not exist: run the build")
    db = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=60)
    db.row_factory = sqlite3.Row
    return db


def label(db, idx):
    row = db.execute("select id from stats where idx=?", (idx,)).fetchone()
    return f"{row[0]} [{idx}]" if row else f"[{idx}]"


def containing(db, rva):
    """Start of the function that contains `rva`, or None."""
    row = db.execute("select func, end from fragments where start<=? order by start desc limit 1", (rva,)).fetchone()
    return row["func"] if row and rva < row["end"] else None


def summary(db):
    total = db.execute("select count(*) from stats").fetchone()[0]
    print(f"{total} stats")
    counts = dict(db.execute("select status, count(*) from stats group by 1").fetchall())
    for s in STATUSES:
        print(f"  {counts.get(s, 0):6} {s}")
    for text, sql in (("functions", "select count(*) from functions"), ("stat loads", "select count(*) from refs"),
                      ("registrations", "select count(*) from registrations"),
                      ("registrations without a function (links)", "select count(*) from registrations where calc=0"),
                      ("registrations not fully read", "select count(*) from registrations where not inputs_complete"),
                      ("stats registered more than once", "select count(*) from (select 1 from registrations group by stat having count(*)>1)"),
                      ("derived stats", "select count(*) from derived"),
                      ("calculating functions", "select count(distinct calc) from derived"),
                      ("getter calls with an index known only at run time", "select count(*) from unresolved"),
                      ("stats read from a static array", "select count(distinct stat) from refs where form='static array'"),
                      ("stats read from a table built at start-up", "select count(distinct stat) from refs where form='table built at start-up'"),
                      ("stats that count as another one for some skills", "select count(distinct input) from skill_stats")):
        print(f"{db.execute(sql).fetchone()[0]:8} {text}")


def show_stat(db, key):
    key = key.strip()
    rows = db.execute("select * from stats where id=? or idx=?", (key, int(key) if key.isdigit() else -1)).fetchall()
    if not rows:
        rows = db.execute("select * from stats where instr(id, ?) order by idx", (key,)).fetchall()
        if len(rows) > 3:
            print(f"{len(rows)} stats contain {key}")
            for r in rows[:200]:
                print(f"  {r['idx']:6} {r['status']:18} {r['id']}")
            return
    if not rows:
        print(f"{key}: not in Stats")
    for r in rows:
        i = r["idx"]
        print(f"{r['id']} [{i}]: {r['status']}")
        for col, what in (("main_hand_alias", "main hand"), ("off_hand_alias", "off hand")):
            if r[col]:
                print(f"  {what} alias {label(db, r[col])}")
            for a in db.execute(f"select idx from stats where {col}=?", (i,)):
                print(f"  is the {what} alias of {label(db, a[0])}")
        for g in db.execute("select * from registrations where stat=? order by id", (i,)):
            what = f"calculated by {g['calc']:#x}" if g["calc"] else "linked to its inputs, no calculation"
            print(f"  {what} (registered at {g['thunk']:#x}{'' if g['effective'] else ', replaced by a later registration'}), inputs:")
            for x in db.execute("select stat from inputs where reg=? order by pos", (g["id"],)):
                print(f"    {label(db, x[0])}")
        outs = db.execute("select distinct r.stat, r.calc from inputs i join registrations r on r.id=i.reg where i.stat=?", (i,)).fetchall()
        if outs:
            print("  input of:")
            for o in outs:
                print(f"    {label(db, o['stat'])}" + (f" calc {o['calc']:#x}" if o["calc"] else " (link)"))
        for x in db.execute("select * from refs where stat=? order by role, func, site", (i,)):
            via = f"virtual getter +{-x['via']:#x}" if x["via"] <= VIRTUAL_SITE else f"{x['via']:#x}"
            print(f"  {x['role']} at {x['site']:#x} in {x['func']:#x} ({x['form']}, {via})")
        for a in db.execute("select a.* from arrays a join array_items t on t.rva=a.rva where t.stat=?", (i,)):
            print(f"  in the array at {a['rva']:#x} ({a['length']} stats, {a['evidence']}) used by {a['func']:#x}")
        for x in db.execute("select * from skill_stats where input=? or output=? order by input, output", (i, i)):
            text = f"counts as {label(db, x['output'])}" if x["input"] == i else f"takes in {label(db, x['input'])}"
            print(f"  {text} for {x['skills']} skills (ActiveSkills table, not client code)")
        c = db.execute("select * from constants where stat=? order by func", (i,)).fetchall()
        for x in c[:20]:
            to = (f" passed to {x['callee']:#x} as {x['arg']}" if x["callee"] else
                  " passed to a virtual function that may be the getter" if x["arg"] == "virtual" else "")
            print(f"  unconfirmed: the number {i} at {x['site']:#x} in {x['func']:#x}{to}")
        if len(c) > 20:
            print(f"  and {len(c) - 20} more unconfirmed")


def show_func(db, key):
    rva = int(key, 16)
    rva -= 0x140000000 if rva >= 0x140000000 else 0
    f = containing(db, rva)
    if f is None:
        print(f"{rva:#x}: in no function")
        return
    row = db.execute("select * from functions where rva=?", (f,)).fetchone()
    print(f"function {f:#x}, {row['size']} bytes")
    show_calc(db, f)
    for x in db.execute("select * from refs where func=? order by site", (f,)):
        print(f"  {x['site']:#x} {x['role']} {label(db, x['stat'])} ({x['form']})")
    for g in db.execute("select * from registrations where thunk=?", (f,)):
        print(f"  registers {label(db, g['stat'])}")
    for x in db.execute("select site, reason from unresolved where func=? order by site", (f,)):
        print(f"  {x['site']:#x} reads a stat not known here: {x['reason']}")
    for x in db.execute("select distinct a.rva, a.evidence, a.length from arrays a where func=?", (f,)):
        print(f"  uses the array at {x['rva']:#x} ({x['length']} stats, {x['evidence']})")


def show_calc(db, rva):
    for g in db.execute("select * from registrations where calc=? order by id", (rva,)):
        print(f"  calculates {label(db, g['stat'])} from")
        for x in db.execute("select stat from inputs where reg=? order by pos", (g["id"],)):
            print(f"    {label(db, x[0])}")


# ---------------------------------------------------------------- batches, recall

def split(items, parts):
    """`items` [(key, weight)] in order, cut into `parts` runs of about equal weight."""
    total, out, acc = sum(w for _, w in items), [[] for _ in range(parts)], 0
    for key, w in items:
        out[min(parts - 1, int((acc + w / 2) * parts / total))].append(key)
        acc += w
    return out


def batches(args):
    """Calculating functions in address order (the order of the source files, so neighbours belong together), cut by code size."""
    db = connect(args.db)
    stats, size = defaultdict(list), dict(db.execute("select rva, size from functions").fetchall())
    for calc, reg, name in db.execute("select calc, reg, id from derived order by calc, idx"):
        stats[calc].append({"stat": name, "inputs": [r[0] for r in db.execute(
            "select s.id from inputs i join stats s on s.idx=i.stat where i.reg=? order by i.pos", (reg,))]})
    groups = split([(c, size.get(c, 0) + 200) for c in sorted(stats)], args.parts)
    out = {"build": db.execute("select value from meta where key='build'").fetchone()[0], "batches": []}
    for n, calcs in enumerate(groups, 1):
        words = defaultdict(int)
        for c in calcs:
            for s in stats[c]:
                for w in set(s["stat"].split("_")) - _COMMON - {"combined", "virtual", "total", "base", "maximum", "minimum"}:
                    words[w] += 1
        topics = [w for w, _ in sorted(words.items(), key=lambda x: (-x[1], x[0]))[:10]]
        out["batches"].append({"batch": n, "first": hex(calcs[0]), "last": hex(calcs[-1]), "functions": len(calcs),
                               "stats": sum(len(stats[c]) for c in calcs), "code_bytes": sum(size.get(c, 0) for c in calcs),
                               "topics": topics, "calcs": [{"rva": hex(c), "size": size.get(c, 0), "derives": stats[c]} for c in calcs]})
    path = args.db.parent / "batches.json"
    path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    for b in out["batches"]:
        print(f"batch {b['batch']}: {b['functions']} functions, {b['stats']} stats, {b['code_bytes']} bytes, "
              f"{b['first']} to {b['last']}: {', '.join(b['topics'])}")
    print(path)


def recall(db, readers):
    """[(source, rva, stat, found or None)] for recorded readers: how the index knows the stat in the function at that RVA."""
    out = []
    for r in readers:
        rva = int(r["rva"], 16)
        f = containing(db, rva)
        for stat in r["stats"]:
            row = db.execute("select idx from stats where id=?", (stat,)).fetchone()
            how = None
            if row and f is not None:
                hit = db.execute("select role, form from refs where stat=? and func=? order by role='read' desc", (row[0], f)).fetchone()
                if hit:
                    how = f"{hit['role']}, {hit['form']}"
                elif db.execute("select 1 from registrations where stat=? and (thunk=? or calc=?)", (row[0], f, f)).fetchone():
                    how = "registered or calculated there"
                elif db.execute("select 1 from inputs i join registrations r on r.id=i.reg where i.stat=? and (r.thunk=? or r.calc=?)",
                                (row[0], f, f)).fetchone():
                    how = "input only"
            out.append((r["source"], r["rva"], stat, how))
    return out


def validate(args):
    readers = json.loads(args.known.read_text(encoding="utf-8"))["readers"]
    db = connect(args.db)
    rows = recall(db, readers)
    missing = [r for r in rows if r[3] is None]
    kinds = defaultdict(int)
    for r in rows:
        kinds[r[3] or "missing"] += 1
    odd = db.execute("select count(*) from stats where is_virtual != derived").fetchone()[0]
    print(f"stats whose IsVirtual flag in the data disagrees with a calculating function: {odd}")
    print(f"{len(rows) - len(missing)} of {len(rows)} recorded readers found")
    for k, n in sorted(kinds.items()):
        print(f"  {n:4} {k}")
    for source, rva, stat, _ in missing:
        print(f"missing: {stat} at {rva} ({source})")
    return 1 if missing or odd else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", default=BUILD, help="build id: a folder of the analysis folder (default: the newest)")
    ap.add_argument("--db", type=Path)
    sub = ap.add_subparsers(dest="mode", required=True)
    b = sub.add_parser("build")
    b.add_argument("--exe", type=Path)
    b.add_argument("--stats", type=Path)
    b.add_argument("--decompiled", type=Path, help="functions.sqlite with the function starts of a decompile, optional")
    b.add_argument("--jobs", type=int, default=1, help="processes, about 250 MB each")
    b.add_argument("--reuse", action="store_true", help="analyse the events of the last scan again (after a change to the analysis only)")
    sub.add_parser("summary")
    p = sub.add_parser("batches")
    p.add_argument("--parts", type=int, default=6)
    v = sub.add_parser("validate")
    v.add_argument("--known", type=Path, default=Path(__file__).resolve().parents[1] / "docs/evidence/EXE-STAT-INDEX/known-readers.json")
    c = sub.add_parser("column")
    c.add_argument("table")
    c.add_argument("column", nargs="+")
    c.add_argument("--exe", type=Path)
    c.add_argument("--stats", type=Path)
    for name in ("stat", "func", "calc"):
        sub.add_parser(name).add_argument("key", nargs="+")
    args = ap.parse_args(argv)
    args.db = args.db or default_paths(args.build)["db"]
    run = {"build": build, "batches": batches, "validate": validate, "column": columns}.get(args.mode)
    if run:
        return run(args)
    db = connect(args.db)
    if args.mode == "summary":
        return summary(db)
    for key in args.key:
        if args.mode == "stat":
            show_stat(db, key)
        elif args.mode == "func":
            show_func(db, key)
        else:
            show_calc(db, int(key, 16))


if __name__ == "__main__":
    sys.exit(main())
