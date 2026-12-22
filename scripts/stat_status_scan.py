"""Executable and dump search behind the non_scoring / server_side classification (#377). Read only.

    <python with pefile and capstone> scripts/stat_status_scan.py --stats-file <ids, one per line> --json out.json

For each stat id: its executable index (Stats data row + 1), every instruction of `.text` whose immediate is that index (the
function is decoded from its .pdata start, so a byte match that is not an operand is dropped), and every dump table column that
references the Stats row. An instruction with the same number is not proof of a read: only `mov edx, index` is the stat getter's
form. No match does not prove the client never reads the stat. Output holds indices, counts, RVAs and column names only.
"""
import argparse
import bisect
import json
import os
import sqlite3
import struct
from collections import Counter
from pathlib import Path

import capstone
import pefile

BUILD = "27491293"
LOCAL = Path(os.environ["LOCALAPPDATA"])
EXE = Path("C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2/PathOfExileSteam.exe")


def stat_rows(dump):
    with open(dump / "tables" / "Stats.jsonl", encoding="utf-8") as f:
        cols = [c["name"] for c in json.loads(f.readline())["columns"]]
        i = cols.index("Id")
        return {json.loads(line)[i]: n for n, line in enumerate(f)}


def dump_refs(dump, rows):
    """{Stats row: {"Table.Column": count}} of every table cell that references the row."""
    db = sqlite3.connect(f"file:{(dump / 'index.sqlite').as_posix()}?mode=ro", uri=True)
    tables = dict(db.execute("select id, name from tbls"))
    stats = next(t for t, n in tables.items() if n == "Stats")
    cols = {(t, c): n for t, c, n, ref in db.execute("select t, c, name, ref from cols") if ref == "Stats"}
    out = {r: Counter() for r in rows}
    for v, t, c in db.execute("select v, t, c from nums where k=1"):
        if (t, c) in cols and t != stats and int(v) in out:
            out[int(v)][f"{tables[t]}.{cols[(t, c)]}"] += 1
    return out


class Exe:
    def __init__(self, path):
        pe = pefile.PE(str(path), fast_load=False)
        text = next(s for s in pe.sections if s.Name.startswith(b".text"))
        self.va, self.data = text.VirtualAddress, text.get_data()
        self.funcs = sorted((e.struct.BeginAddress, e.struct.EndAddress) for e in pe.DIRECTORY_ENTRY_EXCEPTION)
        self.starts = [s for s, _ in self.funcs]
        self.md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
        self.md.detail = True
        self.cache = {}

    def function(self, rva):
        i = bisect.bisect_right(self.starts, rva) - 1
        return self.funcs[i] if i >= 0 and rva < self.funcs[i][1] else None

    def decoded(self, func):
        """{rva of each byte of an instruction with an immediate: (address, mnemonic, op_str, immediates)}."""
        if func not in self.cache:
            start, end = func
            out = {}
            for ins in self.md.disasm(self.data[start - self.va:end - self.va], start):
                imms = [o.imm & 0xFFFFFFFF for o in ins.operands if o.type == capstone.x86.X86_OP_IMM]
                if imms:
                    rec = (ins.address, ins.mnemonic, ins.op_str, imms)
                    for a in range(ins.address, ins.address + ins.size):
                        out[a] = rec
            self.cache[func] = out
        return self.cache[func]

    def uses(self, index):
        pat, i, out = struct.pack("<I", index), 0, []
        while True:
            i = self.data.find(pat, i)
            if i < 0:
                return out
            rva = self.va + i
            func = self.function(rva)
            rec = self.decoded(func).get(rva) if func else None
            if rec and index in rec[3] and rec[1] not in ("call", "jmp"):
                dest = rec[2].split(",")[0]
                out.append({"rva": hex(rec[0]), "function": hex(func[0]), "op": f"{rec[1]} {dest}",
                            "getter": rec[1] == "mov" and dest == "edx"})
            i += 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--stats-file", type=Path, required=True)
    ap.add_argument("--dump", type=Path, default=LOCAL / "pob2-client-dump" / BUILD)
    ap.add_argument("--exe", type=Path, default=EXE)
    ap.add_argument("--json", type=Path, required=True)
    args = ap.parse_args(argv)
    ids = args.stats_file.read_text(encoding="utf-8").split()
    rows = stat_rows(args.dump)
    ids = sorted(i for i in set(ids) if i in rows)
    refs = dump_refs(args.dump, [rows[i] for i in ids])
    exe = Exe(args.exe)
    out = {s: {"index": rows[s] + 1, "exe": exe.uses(rows[s] + 1), "tables": dict(sorted(refs[rows[s]].items()))} for s in ids}
    args.json.write_text(json.dumps({"build": BUILD, "exe": args.exe.name, "stats": out}, indent=1, sort_keys=True) + "\n",
                         encoding="utf-8", newline="\n")
    print(len(out), "stats scanned")


if __name__ == "__main__":
    main()
