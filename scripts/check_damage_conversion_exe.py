"""Check the conversion and penetration vocabulary (#376) against the client executable.

    python scripts/check_damage_conversion_exe.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl

For every stat of `catalog.damage_conversion.VOCAB`: it exists in `Stats`, and one of the client's own conversion, gain or
penetration functions loads it or its main hand twin (`mov edx, <index>` inside `RANGES`). The others are listed in `PRESENCE_ONLY`
and `TEXT_ONLY`: no such function computes with them, so their rule comes from the client's description text. The method and its
limits are those of scripts/exe_stat_loads.py. `UNREAD` holds stats outside the vocabulary for which no load may exist anywhere in the
executable, by index or by name. Read only.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-optimizer"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from exe_stat_loads import scan, stat_indices, text_section  # noqa: E402
from pob2opt.catalog.damage_conversion import PRESENCE_ONLY, TEXT_ONLY, VOCAB  # noqa: E402

BUILD = "27491293"
# RVA ranges of the client's functions that compute the totals (docs/specs/damage-conversion.md).
RANGES = {
    "conversion and gain, both steps": (0x2659C00, 0x2664700),
    "totals per type pair": (0x2664700, 0x266AA00),
    "physical gained as a random element": (0x27DC490, 0x27DC5C0),
    "resistance inverted": (0x272DDB0, 0x272DF00),
    "penetration": (0x2748300, 0x2749600),
    "penetration per hand": (0x27A6F00, 0x27A9000),
    "ignored resistances": (0x27BFD00, 0x27C0200),
    "critical penetration": (0x27C7900, 0x27C7A00),
    "resistances of a hit": (0x2804150, 0x2805200),
}
# These only answer "does the attacker have a stat that depends on the target".
PRESENCE = ((0x27AACA0, 0x27AC680), (0x27A5500, 0x27A56A0))

UNREAD = ("physical_damage_from_hits_%_taken_as_random_element", "chaos_damage_from_hits_%_taken_as_random_element")  # #316


def twins(path):
    """{stat: its main hand twin} from the `MainHandAlias_Stat` column."""
    out = {}
    with open(path, encoding="utf-8") as f:
        cols = [c["name"] for c in json.loads(f.readline())["columns"]]
        i, m = cols.index("Id"), cols.index("MainHandAlias_Stat")
        for line in f:
            row = json.loads(line)
            if row[m]:
                out[row[i]] = row[m]["id"]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exe", type=Path, required=True)
    ap.add_argument("--stats", type=Path, required=True)
    args = ap.parse_args(argv)
    index, twin = stat_indices(args.stats), twins(args.stats)
    raw = args.exe.read_bytes()
    va, text = text_section(raw)
    bad, found = [], dict.fromkeys(RANGES, 0)
    for stat in VOCAB:
        if stat not in index:
            bad.append(f"{stat}: not in Stats")
            continue
        loads = [int(x, 16) for s in {stat, twin.get(stat, stat)} for x in scan(va, text, index[s])[1]]
        where = {name for name, (lo, hi) in RANGES.items() if any(lo <= x < hi for x in loads)}
        for name in where:
            found[name] += 1
        kind = "computed" if where else "presence" if any(lo <= x < hi for x in loads for lo, hi in PRESENCE) else "text"
        listed = "presence" if stat in PRESENCE_ONLY else "text" if stat in TEXT_ONLY else "computed"
        if kind != listed:
            bad.append(f"{stat}: listed as {listed}, the scan says {kind} {sorted(map(hex, loads))[:6]}")
    for stat in UNREAD:
        loads = scan(va, text, index[stat])[1] if stat in index else ["not in Stats"]
        named = any(stat.encode(code) in raw for code in ("ascii", "utf-16-le"))
        print(f"{stat} [{index.get(stat)}]: loads {loads or 'none'}, name in the file: {'yes' if named else 'no'}")
        if loads or named:
            bad.append(f"{stat}: listed as unread")
    for name, n in found.items():
        print(f"{n:4d} stats loaded by: {name}")
    print(f"{len(VOCAB)} stats, {len(PRESENCE_ONLY)} only tested for presence, {len(TEXT_ONLY)} loaded by none of these, {len(bad)} differ from the lists")
    for line in bad:
        print("  " + line)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
