"""Static scan of the game executable: who reads a GameConstants value, and which stats a derived stat is computed from (#344).

    python scripts/exe_formula_scan.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl [--json out.json]
        [--constant NAME ...] [--formula STAT ...]

`--constant`: the loader (`--loader`) fills one struct (`--struct`) with every GameConstants row, looked up by name, and code reads it
through one accessor (`--accessor`), so a reader is an accessor call followed by a load at the row's offset. A scan for direct
references to the value finds only the loader. Reported: the offset, and per load its RVA and the function it is in.
`--formula`: a derived stat is registered with a calculating function (`lea r8, <function>`, `mov edx, <index>`, `call <--registrar>`).
Reported: that function and the stats it loads (`mov edx, <index>`, then a call), in order.
The default RVAs are those of build 27491293; another build needs them found again. No reader does not prove there is none: a register
the scan loses track of hides one. Needs capstone. Read only: nothing is run or patched, and no instruction text is written.
"""
import argparse
import bisect
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exe_stat_loads import stat_indices  # noqa: E402

VOLATILE = frozenset({"rax", "rcx", "rdx", "r8", "r9", "r10", "r11"})


class Image:
    """The sections and the function table (`.pdata`) of a 64-bit PE file."""

    def __init__(self, data):
        self.data, self.sections = data, []
        pe = struct.unpack_from("<I", data, 0x3C)[0]
        if data[pe:pe + 4] != b"PE\0\0":
            raise ValueError("not a PE file")
        count, opt = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
        for i in range(count):
            off = pe + 24 + opt + 40 * i
            vsize, va, rsize, raw = struct.unpack_from("<IIII", data, off + 8)
            self.sections.append((data[off:off + 8].rstrip(b"\0"), va, raw, min(vsize, rsize)))
        self.text_va, self.text = self._section(b".text")
        table = self._section(b".pdata")[1]
        self.functions = sorted((a, b) for a, b, _ in struct.iter_unpack("<III", table[:len(table) // 12 * 12]) if a)
        self.starts = [a for a, _ in self.functions]

    def _section(self, name):
        for n, va, raw, size in self.sections:
            if n == name:
                return va, self.data[raw:raw + size]
        raise ValueError(f"no {name.decode()} section")

    def read(self, rva, size):
        for _, va, raw, length in self.sections:
            if va <= rva < va + length:
                return self.data[raw + rva - va:raw + min(rva - va + size, length)]
        return b""

    def function(self, rva):
        i = bisect.bisect_right(self.starts, rva) - 1
        return self.functions[i] if i >= 0 and rva < self.functions[i][1] else None

    def matches(self, pattern):
        i = self.text.find(pattern)
        while i >= 0:
            yield self.text_va + i
            i = self.text.find(pattern, i + 1)

    def calls(self, target):
        for at in self.matches(b"\xe8"):
            raw = self.read(at + 1, 4)
            if len(raw) == 4 and at + 5 + struct.unpack("<i", raw)[0] == target:
                yield at


def _capstone():
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    md.detail = True
    return md, capstone.x86


def _name_at(image, rva):
    text = image.read(rva, 200).decode("utf-16le", "ignore").split("\0")[0]
    return text if len(text) > 3 and text.isascii() and text.isprintable() else ""


def constant_offsets(image, loader, base, size=0x4D0):
    """{struct offset: GameConstants name}: the loader names a row, then stores its value."""
    md, x86 = _capstone()
    start, end = image.function(loader)
    out, name = {}, ""
    for ins in md.disasm(image.read(start, end - start), start):
        for n, op in enumerate(ins.operands):
            if op.type != x86.X86_OP_MEM or op.mem.base != x86.X86_REG_RIP:
                continue
            target = ins.address + ins.size + op.mem.disp
            if ins.mnemonic == "lea":
                name = _name_at(image, target) or name
            elif n == 0 and name and base <= target < base + size:
                out.setdefault(target - base, name)
    return out


def constant_readers(image, accessor, window=600):
    """{struct offset: [(load RVA, function RVA)]} of the loads through the pointer the accessor returns."""
    md, x86 = _capstone()
    out = {}
    for call in image.calls(accessor):
        fn = image.function(call)
        held = {"rax"}
        stop = min(fn[1] if fn else call + window, call + window)
        for ins in md.disasm(image.read(call + 5, stop - call - 5), call + 5):
            ops = ins.operands
            for op in ops:
                if (op.type == x86.X86_OP_MEM and op.mem.base and not op.mem.index and ins.mnemonic != "lea"
                        and ins.reg_name(op.mem.base) in held):
                    out.setdefault(op.mem.disp, []).append((ins.address, fn[0] if fn else None))
            if ins.mnemonic == "ret":
                break
            if ins.mnemonic == "call":
                held -= VOLATILE
            elif ops and ops[0].type == x86.X86_OP_REG and ins.mnemonic not in ("cmp", "test", "push"):
                reg = ins.reg_name(ops[0].reg)
                full = "r" + reg[1:] if reg.startswith("e") else reg
                if ins.mnemonic == "mov" and ops[1].type == x86.X86_OP_REG and ins.reg_name(ops[1].reg) in held:
                    held.add(full)
                else:
                    held.discard(full)
            if not held:
                break
    return out


def formula(image, names, index, registrar):
    """(function RVA, [stats it loads]) of the derived stat `index`, or None when no registration was found."""
    md, x86 = _capstone()
    for at in image.matches(b"\xba" + struct.pack("<I", index)):
        fn = image.function(at)
        if not fn or fn[1] - fn[0] > 4000:
            continue
        code = list(md.disasm(image.read(fn[0], fn[1] - fn[0]), fn[0]))
        if not any(i.mnemonic == "call" and i.operands[0].type == x86.X86_OP_IMM and i.operands[0].imm == registrar for i in code):
            continue
        here = next((k for k, i in enumerate(code) if i.address == at), None)
        if here is None:
            continue
        target = None
        for i in code[max(0, here - 14):here + 14]:
            if i.mnemonic == "lea" and i.reg_name(i.operands[0].reg) == "r8" and i.operands[1].mem.base == x86.X86_REG_RIP:
                target = i.address + i.size + i.operands[1].mem.disp
        if target is None:
            continue
        k = bisect.bisect_right(image.starts, target) - 1
        end = image.functions[k][1]
        while (k + 1 < len(image.functions) and image.functions[k + 1][0] == end
               and image.read(end - 1, 1) not in (b"\xcc", b"\xc3")):   # the function goes on in the next table entry
            k, end = k + 1, image.functions[k + 1][1]
        reads = []
        for i in md.disasm(image.read(target, end - target), target):
            if i.mnemonic == "mov" and i.op_str.startswith("edx, 0x") and i.operands[1].type == x86.X86_OP_IMM:
                stat = names.get(i.operands[1].imm)
                if stat and stat not in reads:
                    reads.append(stat)
        return target, reads
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--stats", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--constant", nargs="*", default=[])
    ap.add_argument("--formula", nargs="*", default=[])
    for flag, rva in (("--loader", 0x2B12D40), ("--struct", 0x4D61D30), ("--accessor", 0x2B19330), ("--registrar", 0x26398F0)):
        ap.add_argument(flag, type=lambda v: int(v, 16), default=rva)
    args = ap.parse_args(argv)
    image, index = Image(args.exe.read_bytes()), stat_indices(args.stats)
    out = {"exe": args.exe.name, "constants": {}, "formulas": {}}
    if args.constant:
        offsets = {name: off for off, name in constant_offsets(image, args.loader, args.struct).items()}
        readers = constant_readers(image, args.accessor)
        for name in args.constant:
            if name not in offsets:
                raise SystemExit(f"{name}: not stored by the loader")
            found = sorted(set(readers.get(offsets[name], ())), key=lambda r: r[0])
            out["constants"][name] = {"offset": hex(offsets[name]), "readers": [[hex(a), hex(f) if f else None] for a, f in found]}
            print(f"{name} offset {offsets[name]:#x}: {out['constants'][name]['readers'] or 'no reader'}")
    names = {v: k for k, v in index.items()}
    for stat in args.formula:
        if stat not in index:
            raise SystemExit(f"{stat}: not in Stats")
        got = formula(image, names, index[stat], args.registrar)
        out["formulas"][stat] = {"index": index[stat], "function": hex(got[0]) if got else None, "reads": got[1] if got else []}
        print(f"{stat}: " + (f"{got[0]:#x} reads {', '.join(got[1])}" if got else "no registration found"))
    if args.json:
        args.json.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
