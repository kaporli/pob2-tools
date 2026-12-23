"""What the client says about the four values of a MonsterResistances cell and the rarity of a monster (#330, #388). Static and read only.

    python scripts/monster_resistance_tiers.py --dump <client dump>/tables [--exe <PathOfExileSteam.exe>] [--json FILE]

A row holds per element four pairs of lists: values, and one level per value (`pairs_hold` checks it on every row). The fourth list of
levels is the column the schema calls Fire5, so there are four tiers, not five. The rest is the search for what selects a tier: columns of any
table that name the table or a resistance tier, stat ids that do, strings of the executable, and the functions that load a base resistance
stat (`exe_stat_loads`; read by hand: 0x22d1960 and 0x2ac1af0 set one, 0x271f1b0 adds them up, and none was seen to take a cell of the table).
None names a tier (Steam build 27491293). `differ` counts the monsters whose tiers hold different values.

Of the decompiled functions that use the row size 0x208 only the loader 0x2990da0 concerns this table, and no function was seen to read a
value with a list of levels. So two things in `catalog.monster_resistances` are choices: the tiers are the rarities, and a value between two
levels is on a line. What speaks for the first: the client's Rarity table has the same four, in the order of the stat `monster_rarity`
(`rarity_mods`), and 0x2820b10 picks one of four stats by it. For a monster no table states a rarity: `varieties_with_a_rarity` lists those
whose modifiers do (none), `skills_that_state_a_rarity` the skills that give the summoned monster one (monster and chest skills). Read by hand: the object
files of the monsters, which state none.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "pob2-optimizer")]
import exe_stat_loads  # noqa: E402

from pob2opt.catalog import monster_resistances  # noqa: E402

BASE_STAT = "base_chaos_damage_resistance_%"  # the elemental ones have an index too small to tell a load from another constant
ELEMENTS, TIERS, WIDTH = monster_resistances.ELEMENTS, len(monster_resistances.RARITIES), 8  # columns of an element after Id: four pairs
RARITY_STATS = ("monster_rarity", "summoned_monster_rarity")


def rows(path):
    """(column names, rows) of a dumped table: the first line is its header."""
    lines = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    return [c["name"] for c in lines[0]["columns"]], lines[1:]


def pairs(row):
    """{element: [(values, levels) of each tier]} of one MonsterResistances row."""
    return {e: [(row[1 + WIDTH * i + 2 * k], row[2 + WIDTH * i + 2 * k]) for k in range(TIERS)] for i, e in enumerate(ELEMENTS)}


def pairs_hold(table):
    """Whether every tier of every row has as many levels as values, the levels rising from 0."""
    return all(len(v) == len(lv) and (not lv or lv[0] == 0) and list(lv) == sorted(set(lv)) for r in table for e in pairs(r).values() for v, lv in e)


def first_values(table, wanted):
    """[(element, first value of each tier, summed over the rows)] of a monster type's rows."""
    return [(e, [sum((pairs(table[i])[e][k][0] or [0])[0] for i in wanted) for k in range(TIERS)]) for e in ELEMENTS]


def rarity_mods(names, mods):
    """{mod id: {rarity stat: value}} of the modifiers that state a rarity."""
    out = {}
    for r in mods:
        cell = dict(zip(names, r))
        found = {cell[f"Stat{n}"]["id"]: cell[f"Stat{n}Value"][0] for n in range(1, 9) if (cell[f"Stat{n}"] or {}).get("id") in RARITY_STATS}
        if found:
            out[cell["Id"]] = found
    return out


def carriers(names, table, wanted):
    """The Id of each row that refers to one of `wanted` (ids) in any column."""
    refers = lambda v: any(map(refers, v)) if isinstance(v, list) else isinstance(v, dict) and v.get("id") in wanted  # noqa: E731
    return [r[names.index("Id")] for r in table if refers(r)]


def search(dump, exe=None):
    names, table = rows(dump / "MonsterResistances.jsonl")
    th, types = rows(dump / "MonsterTypes.jsonl")
    vh, varieties = rows(dump / "MonsterVarieties.jsonl")
    col, kind = th.index("MonsterResistances"), vh.index("MonsterType")
    differ = Counter()
    for v in varieties:
        t = v[kind]
        tiers = [] if t is None else first_values(table, [x["r"] for x in types[t["r"]][col] or []])
        for n in (3, 4):
            differ[f"first {n} tiers"] += any(len(set(x[:n])) > 1 for _, x in tiers)
    columns = []
    for f in sorted(dump.glob("*.jsonl")):
        with f.open(encoding="utf-8") as fh:
            columns += [f"{f.stem}.{c['name']}" for c in json.loads(fh.readline())["columns"] if c.get("name") and re.search("Resist", c["name"], re.I)]
    sh, stats = rows(dump / "Stats.jsonl")
    out = {"rows": len(table), "columns": len(names), "pairs_hold": pairs_hold(table),
           "levels": sorted({tuple(lv) for r in table for e in pairs(r).values() for _, lv in e if len(lv) > 1}), "monsters": len(varieties), "differ": dict(differ),
           "resistance_columns": columns, "tier_stats": [s for s in (r[sh.index("Id")] for r in stats) if "resist" in s and re.search("tier|rarity|rank", s)]}
    mh, mods = rows(dump / "Mods.jsonl")
    out["rarities"] = [r[0] for r in rows(dump / "Rarity.jsonl")[1]]
    out["rarity_mods"] = rarity_mods(mh, mods)
    out["varieties_with_a_rarity"] = carriers(vh, varieties, out["rarity_mods"])
    out["skills_that_state_a_rarity"] = carriers(*rows(dump / "GrantedEffectStatSets.jsonl"), RARITY_STATS)
    if exe is not None:
        data = exe.read_bytes()
        out["exe_strings"] = dict(Counter(m.decode() for m in re.findall(rb"[\w:]*(?:MonsterResist|ResistanceTier|resistance_tier)[\w:]*", data)))
        index, (va, text) = exe_stat_loads.stat_indices(dump / "Stats.jsonl"), exe_stat_loads.text_section(data)
        out["exe_loads"] = {BASE_STAT: exe_stat_loads.scan(va, text, index[BASE_STAT])[1]}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dump", type=Path, required=True)
    ap.add_argument("--exe", type=Path)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    text = json.dumps(search(args.dump, args.exe), indent=1)
    if args.json:
        args.json.write_text(text + "\n", encoding="utf-8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()
