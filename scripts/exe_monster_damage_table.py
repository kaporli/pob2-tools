"""Who in the game executable reads the client's monster damage table, and which of its columns (#330): does a minion's spell get the minion damage factor?

    python scripts/exe_monster_damage_table.py --exe <PathOfExileSteam.exe> [--json out.json]

`Data/Balance/DefaultMonsterStats` holds a row per level with the damage of a monster and that of a minion. The attack formulas of the client start from the second for a
player's minion. This scan looks for any other reader:

1. the table's path string and every instruction that takes its address, with the function around it (from `.pdata`, chained parts followed);
2. in each of these functions, the row pointer (a multiple of the row size added to the table's data) followed through registers and stack slots, and the columns read through it;
3. for the client's spell damage formulas (docs/specs/minion-score.md), the functions they call directly, SPELL_DEPTH calls deep, and whether one is a reader of step 1.

Two functions get their row from a helper, so step 2 does not follow it. Read by hand in build 27615557: 0x47a3c0 takes the armour of a level (offset 0x20) and 0x1e7a3e0 the life of a
monster (0x14).

What it cannot see: calls through pointers, a row handed to another function, and what the server does. The rows and the column names are those of the client's own table
definition; no stat id is written. Read only: the file is opened for reading, nothing is run or patched. Needs `capstone`.
"""
import argparse
import bisect
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exe_stat_loads import text_section  # noqa: E402

PATH, ROW = "Data/Balance/DefaultMonsterStats", 0x58
COLUMNS = {0x8: "Damage", 0xC: "Evasion", 0x10: "Accuracy", 0x14: "MonsterLife", 0x18: "Experience", 0x1C: "AllyLife", 0x20: "Armour", 0x24: "Difficulty", 0x28: "MinionDamage",
           0x2C: "EvasiveEvasion", 0x30: "AilmentThreshold"}
SPELL, SPELL_DEPTH = (0x2B5F560, 0x2B5EDB0, 0x2682190), 3  # build 27615557
VOLATILE = {"rax", "rcx", "rdx", "r8", "r9", "r10", "r11"}


class Image:
    def __init__(self, data):
        from capstone import CS_ARCH_X86, CS_MODE_64, Cs
        self.data, self.md = data, Cs(CS_ARCH_X86, CS_MODE_64)
        self.va, self.text = text_section(data)
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        count, opt = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
        self.sections = [(data[q:q + 8].rstrip(b"\0"), *struct.unpack_from("<IIII", data, q + 8)) for q in (pe + 24 + opt + 40 * i for i in range(count))]
        _, vsize, _, _, raw = next(s for s in self.sections if s[0] == b".pdata")
        self.parts = sorted(p for p in struct.iter_unpack("<III", data[raw:raw + vsize // 12 * 12]) if p[0])
        self.starts = [p[0] for p in self.parts]

    def offset(self, rva):
        return next(raw + rva - va for _, vsize, va, rsize, raw in self.sections if va <= rva < va + max(vsize, rsize))

    def rva(self, offset):
        return next((va + offset - raw for _, _, va, rsize, raw in self.sections if raw <= offset < raw + rsize), None)

    def start(self, rva):
        """The start of the function that holds an address, None outside of one."""
        i = bisect.bisect_right(self.starts, rva) - 1
        begin, end, unwind = self.parts[i]
        if i < 0 or rva >= end:
            return None
        while True:
            p = self.offset(unwind)
            if not self.data[p] >> 3 & 4:
                return begin
            codes = self.data[p + 2] + (self.data[p + 2] & 1)
            begin, end, unwind = struct.unpack_from("<III", self.data, p + 4 + 2 * codes)

    def code(self, start):
        """The instructions of a function, all its parts."""
        i = bisect.bisect_left(self.starts, start)
        while i < len(self.parts) and self.start(self.parts[i][0]) == start:
            a, b, _ = self.parts[i]
            yield from self.md.disasm(self.text[a - self.va:b - self.va], a)
            i += 1

    def references(self, target):
        """Addresses of the `lea reg, [rip + x]` that give the target."""
        return [self.va + m.start() for m in re.finditer(rb"[\x48\x4c]\x8d[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]", self.text)
                if self.va + m.start() + 7 + struct.unpack_from("<i", self.text, m.start() + 3)[0] == target]

    def calls(self, start):
        return {int(i.op_str, 16) for i in self.code(start) if i.mnemonic in ("call", "jmp") and re.fullmatch(r"0x[0-9a-f]+", i.op_str)}


def columns(code):
    """The offsets read through a pointer to a row of the table."""
    rows, found, made = set(), set(), False
    for i in code:
        to, _, rest = i.op_str.partition(", ")
        for reg, off in re.findall(r"\[(r\w+)(?: \+ (0x[0-9a-f]+|\d))?\]", rest if i.mnemonic != "cmp" else i.op_str):
            if reg in rows and i.mnemonic != "lea":
                found.add(int(off or "0", 0))
        if i.mnemonic == "imul" and re.search(rf", {ROW:#x}$", i.op_str):
            rows.add(to)
            made = True
        elif i.mnemonic == "mov" and (rest in rows or rest.removeprefix("qword ptr ") in rows):
            rows.add(to.removeprefix("qword ptr "))
        elif i.mnemonic == "call":
            rows -= VOLATILE
        elif i.mnemonic in ("mov", "movabs", "lea", "xor", "movsxd", "movzx", "pop"):
            rows.discard(to.removeprefix("qword ptr "))
            rows.discard(re.sub(r"^e(..)$", r"r\1", to))
    return sorted(found), made


def scan(image):
    """({function: columns read}, functions that get the row from a helper, places the path is written)."""
    at = [image.rva(m.start()) for enc in ("utf-16le", "ascii") for m in re.finditer(re.escape(PATH.encode(enc)), image.data)]
    users = sorted({image.start(x) or 0 for t in at for x in image.references(t)})
    read = {f: columns(image.code(f)) for f in users}
    return {f: c for f, (c, made) in read.items() if made}, [f for f, (_, made) in read.items() if not made], at


def reached(image, start, depth):
    seen, edge = {start}, {start}
    for _ in range(depth):
        edge = {f for s in edge for f in image.calls(s) if image.start(f) == f} - seen
        seen |= edge
    return seen


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    image = Image(args.exe.read_bytes())
    rows, others, at = scan(image)
    out = {"path": PATH, "path_strings": len(at), "functions": len(rows) + len(others), "row_from_a_helper": [hex(f) for f in others],
           "columns": {}, "spell_formulas": {}}
    for f, cols in rows.items():
        for c in cols:
            out["columns"].setdefault(COLUMNS.get(c, hex(c)), []).append(hex(f))
    for f in SPELL:
        seen = reached(image, f, SPELL_DEPTH)
        out["spell_formulas"][hex(f)] = {"functions_reached": len(seen), "readers_reached": [hex(x) for x in sorted(seen & {*rows, *others})]}
    print(json.dumps(out, indent=1))
    if args.json:
        args.json.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
