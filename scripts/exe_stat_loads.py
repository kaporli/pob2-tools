"""Static scan of the game executable for code-immediate loads of stat indices (#329, method of docs/specs/client-executable.md).

    python scripts/exe_stat_loads.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl [--json out.json] STAT [STAT ...]

The client reads a stat with `mov edx, <index>` and a call to one getter, where index = `Stats` data row + 1. For each stat id this
reports its index, the byte matches of the index as a little-endian 32-bit value in `.text`, and the RVAs of the matches that are a
`mov edx, imm32` instruction (opcode 0xBA right before the value). A byte match that is not one (a call displacement, a constant) is
not a stat load. No load does not prove the client never reads the stat in another form; it is what the scan shows. Read only: the
file is opened for reading, nothing is run, patched or written but the optional JSON of indices, counts and RVAs.
"""
import argparse
import json
import struct
from pathlib import Path


def text_section(data):
    """(virtual address, bytes) of the `.text` section, from the PE headers."""
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    if data[pe:pe + 4] != b"PE\0\0":
        raise ValueError("not a PE file")
    count, opt_size = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
    table = pe + 24 + opt_size
    for i in range(count):
        off = table + 40 * i
        name = data[off:off + 8].rstrip(b"\0")
        vsize, va, rsize, raw = struct.unpack_from("<IIII", data, off + 8)
        if name == b".text":
            return va, data[raw:raw + min(vsize, rsize)]
    raise ValueError("no .text section")


def stat_indices(path):
    """{stat id: executable index} from a client dump `Stats.jsonl` (a header line, then one row per line, Id first)."""
    out = {}
    with open(path, encoding="utf-8") as f:
        header = json.loads(f.readline())
        col = [c["name"] for c in header["columns"]].index("Id")
        for row, line in enumerate(f):
            out[json.loads(line)[col]] = row + 1
    return out


def scan(text_va, text, index):
    pat = struct.pack("<I", index)
    matches, loads, i = 0, [], text.find(pat)
    while i >= 0:
        matches += 1
        if i > 0 and text[i - 1] == 0xBA:
            loads.append(hex(text_va + i - 1))
        i = text.find(pat, i + 1)
    return matches, loads


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--stats", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("stat", nargs="+")
    args = ap.parse_args(argv)
    va, text = text_section(args.exe.read_bytes())
    idx = stat_indices(args.stats)
    rows = []
    for stat in args.stat:
        if stat not in idx:
            raise SystemExit(f"{stat}: not in Stats")
        matches, loads = scan(va, text, idx[stat])
        rows.append({"stat": stat, "index": idx[stat], "byte_matches": matches, "mov_edx_loads": loads})
        print(f"{stat} index {idx[stat]}: {matches} byte matches, mov edx loads {loads or 'none'}")
    if args.json:
        args.json.write_text(json.dumps({"exe": args.exe.name, "text_va": hex(va), "rows": rows}, indent=1) + "\n",
                             encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
