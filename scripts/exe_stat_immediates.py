"""Where a stat index occurs as a 32-bit value anywhere in the client executable (static read of the file; #378).

    python scripts/exe_stat_immediates.py --exe PathOfExileSteam.exe --stats Stats.json --json FILE STAT...

`exe_stat_loads.py` finds the `mov edx, imm32` loads. This finds the rest: any other instruction operand in .text and the aligned table
entries of .rdata and .data. A match in .text can be a coincidence (a call displacement), so the three bytes before it are listed.
No match in any section means the client's code holds no reference to the stat: the server alone applies it.
"""
import argparse
import json
import struct
from pathlib import Path

from exe_stat_loads import stat_indices

SECTIONS = {".text": 1, ".rdata": 4, ".data": 4}  # name: alignment of a match


def sections(data):
    """[(name, virtual address, bytes)] of the sections scanned."""
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    count, optional = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
    out = []
    for n in range(count):
        at = pe + 24 + optional + 40 * n
        name = data[at:at + 8].rstrip(b"\0").decode("ascii", "replace")
        if name in SECTIONS:
            _, va, raw_size, raw = struct.unpack_from("<4I", data, at + 8)
            out.append((name, va, data[raw:raw + raw_size]))
    return out


def scan(parts, value, limit=20):
    """{section: {"count", "at": [[rva, the three bytes before it]]}} of a 32-bit value."""
    pattern, out = struct.pack("<I", value), {}
    for name, va, body in parts:
        found, at = [], body.find(pattern)
        while at >= 0:
            if at % SECTIONS[name] == 0:
                found.append([hex(va + at), body[max(at - 3, 0):at].hex()])
            at = body.find(pattern, at + 1)
        out[name] = {"count": len(found), "at": found[:limit]}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--stats", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("stat", nargs="+")
    args = ap.parse_args(argv)
    index, parts = stat_indices(args.stats), sections(args.exe.read_bytes())
    out = {}
    for stat in args.stat:
        if stat not in index:
            raise SystemExit(f"{stat} is not in the Stats table")
        out[stat] = {"index": index[stat], "sections": scan(parts, index[stat])}
        print(stat, index[stat], {k: v["count"] for k, v in out[stat]["sections"].items()})
    if args.json:
        args.json.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
