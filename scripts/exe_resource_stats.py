"""Every use of a resource stat's index in the game executable, by instruction (#375, method of docs/specs/client-executable.md).

    python scripts/exe_resource_stats.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl --json out.json

`exe_stat_loads.py` lists the loads into edx, the register the stat getter takes. A stat can also be read by the flag and the maximum
accessors, or be held by another register or a compare, so this lists every 4 byte match of the index in `.text` with the instruction it
belongs to when the bytes before it are one: a move of an immediate into a register, a compare, a move to memory. The stats are the
player stats whose id names Glory, Combo, Infusion, Remnant, Darkness or Eclipse, and the vocabulary of `combat.resources`. A stat with no
such use is not read by index in this client: it is applied by the server, or only shown. Read only: the file is opened for reading.
"""
import argparse
import json
import re
import struct
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "pob2-optimizer")]
import exe_stat_loads as loads  # noqa: E402

NAMES = re.compile(r"glory|combo(?!_index)|infusion|remnant|darkness|eclipse|banner_expiry", re.I)
SKIP = re.compile(r"^(map_|delve|monster_)|statset_index|animation|_combo_attack")
REGISTERS = ("eax", "ecx", "edx", "ebx", "esp", "ebp", "esi", "edi")


def operand(text, at):
    """The instruction the immediate at offset `at` belongs to, or None when the bytes before it are none of the known forms."""
    one, two, three = text[at - 1], text[at - 2:at], text[at - 3:at]
    if 0xB8 <= one <= 0xBF:
        reg = one - 0xB8
        return f"mov r{8 + reg}d" if two[0] in (0x41, 0x49) else f"mov {REGISTERS[reg]}"
    if one == 0x3D:
        return "cmp eax"
    if two[0] == 0x81 and 0xF8 <= two[1]:
        return "cmp register"
    if two[0] == 0x81 and 0x38 <= two[1] <= 0x3F or three[0] == 0x81 and 0x78 <= three[1] <= 0x7F:
        return "cmp memory"
    if two[0] == 0xC7 and two[1] < 8 or three[0] == 0xC7 and 0x40 <= three[1] <= 0x47 or text[at - 4:at - 1] == b"\xc7\x44\x24":
        return "mov memory"
    return None


def scan(va, text, index):
    pat = struct.pack("<I", index)
    found, other, i = {}, 0, text.find(pat)
    while i >= 0:
        name = operand(text, i) if i > 4 else None
        if name:
            found.setdefault(name, []).append(hex(va + i))
        else:
            other += 1
        i = text.find(pat, i + 1)
    return found, other


def main(argv=None):
    from pob2opt.combat.resources import VOCAB
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--stats", type=Path, required=True)
    ap.add_argument("--json", type=Path, required=True)
    args = ap.parse_args(argv)
    va, text = loads.text_section(args.exe.read_bytes())
    index = loads.stat_indices(args.stats)
    names = sorted(s for s in index if s in VOCAB or (NAMES.search(s) and not SKIP.search(s)))
    rows = []
    for s in names:
        found, other = scan(va, text, index[s])
        rows.append({"stat": s, "index": index[s], "uses": {k: v[:12] for k, v in sorted(found.items())},
                     "counts": {k: len(v) for k, v in sorted(found.items())}, "other_byte_matches": other, "read_by_the_model": s in VOCAB})
    none = [r["stat"] for r in rows if not r["counts"]]
    args.json.write_text(json.dumps({"exe": args.exe.name, "text_va": hex(va), "stats": len(rows), "without_a_use": none, "rows": rows},
                                    indent=1) + "\n", encoding="utf-8", newline="\n")
    print(len(rows), "stats,", len(none), "with no use by index")


if __name__ == "__main__":
    main()
