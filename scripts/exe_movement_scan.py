"""Static check of the movement rules against the game executable (#370): each function of a list loads the stats its rule names.

    python scripts/exe_movement_scan.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl --functions <functions.json> [--json out.json] [--full DIR]

The list pairs functions with stat ids, so it stays outside the repository, as the output does (docs/evidence/MOVEMENT/README.md says
where). Its format: {"rules": {rule: {"function": RVA, "length": bytes, "stats": [stat id]}}, "slots": {action: {"vtable": RVA, "slots":
{virtual slot: function RVA}}}}, with the RVAs as hex strings.

A stat is loaded as a 32-bit immediate, its `Stats` data row + 1 (docs/specs/client-executable.md). For each function the scan looks for
the index of each stat inside it as the immediate of a register move (0xB8 to 0xBF) and reports the RVA of the first one. The virtual
functions of the travel actions are read from their vtables. Read only: the file is opened for reading, nothing is run or written but the
optional JSON: --json the functions with the number of stats found, --full the RVA of each load. Exit code 1 when a stat or a slot is not
found, as after a client update.
"""
import argparse
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from exe_stat_loads import stat_indices, text_section  # noqa: E402


def pointer(data, rva):
    """The 64-bit pointer at an RVA, as an RVA."""
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    count, size = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
    for i in range(count):
        _, va, raw_size, raw = struct.unpack_from("<IIII", data, pe + 24 + size + 40 * i + 8)
        if va <= rva < va + raw_size:
            return struct.unpack_from("<Q", data, raw + rva - va)[0] - struct.unpack_from("<Q", data, pe + 24 + 24)[0]
    raise ValueError(f"RVA {rva:#x} is in no section")


def find(text_va, text, start, length, index):
    """RVA of the first register move of `index` in the function, or None."""
    lo, hi, pat = start - text_va, start - text_va + length, struct.pack("<I", index)
    i = text.find(pat, lo, hi)
    while i >= 0:
        if 0xB8 <= text[i - 1] <= 0xBF:
            return text_va + i - 1
        i = text.find(pat, i + 1, hi)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--stats", type=Path, required=True)
    ap.add_argument("--functions", type=Path, required=True)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--full", type=Path)
    args = ap.parse_args(argv)
    listed = json.loads(args.functions.read_text(encoding="utf-8"))
    rules = {rule: (int(r["function"], 16), r["length"], r["stats"]) for rule, r in listed["rules"].items()}
    tables = {action: (int(t["vtable"], 16), {int(k, 16): int(f, 16) for k, f in t["slots"].items()}) for action, t in listed["slots"].items()}
    data = args.exe.read_bytes()
    va, text = text_section(data)
    index, out, short, missing = stat_indices(args.stats), {}, {}, []
    for rule, (start, length, stats) in rules.items():
        found = {s: find(va, text, start, length, index[s]) for s in stats}
        missing += [f"{rule}: {s}" for s, at in found.items() if at is None]
        out[rule] = {"function": hex(start), "loads": {s: at and hex(at) for s, at in found.items()}}
        short[rule] = {"function": hex(start), "stats": len(found), "found": sum(at is not None for at in found.values())}
        print(rule, hex(start), f"{sum(at is not None for at in found.values())} of {len(found)} stats")
    for action, (table, slots) in tables.items():
        bad = [k for k, f in slots.items() if pointer(data, table + k) != f]
        missing += [f"{action}: virtual slot {k:#x}" for k in bad]
        out["slots of " + action] = {"vtable": hex(table), "slots": {hex(k): hex(f) for k, f in slots.items() if k not in bad}}
        short["slots of " + action] = {"vtable": hex(table), "slots": len(slots), "found": len(slots) - len(bad)}
        print("slots of", action, hex(table), f"{len(slots) - len(bad)} of {len(slots)}")
    for m in missing:
        print("NOT FOUND", m)
    for path, body in ((args.json, short), (args.full and args.full / "movement-scan.json", out)):
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
