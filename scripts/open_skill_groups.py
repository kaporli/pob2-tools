#!/usr/bin/env python3
"""What each group of refused skills blocks in the coverage map (#391).

Groups the player skills that are not persistent and that the hit model refused with the open skills snapshot of an older census, by the reason
of the refusal. For every group the coverage map is computed again as if the open skills snapshot took the group and nothing else, from the
recorded evidence and a cached collection. A unit that changes its status "moves"; a partial unit that counts more
skills "comes closer". The groups are ranked by how many more skills all units count together. The gem level claims come from a check on the client and are not simulated.

  python scripts/open_skill_groups.py --before <older census.json> --cache <directory with collection.json> [--md table.md]
"""
from __future__ import annotations

import argparse
import copy
import json
import re
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "pob2-optimizer"), str(ROOT / "scripts")]
import coverage_map as cm  # noqa: E402
from refused_skills import after, group_of, main_reason  # noqa: E402

from pob2opt.catalog import movement  # noqa: E402
from pob2opt.combat import skill_kinds  # noqa: E402

COUNT = re.compile(r"(\d+) of (?:the )?(\d+)")  # "scored for n of m" in a reason
OWN = (movement.ACTION, movement.RAMP, movement.LOCK)


def reason_of(parts):
    """The reason of a refused skill: its most common group, and for a skill that is not settled the first thing that is open."""
    main = main_reason(parts)
    if main != "skill is not settled":
        return main
    texts = sorted(r.split("skill is not settled: ", 1)[1] for r in parts["1"] if "skill is not settled: " in r)
    return texts[0].split("; ")[0]


def groups(census, types):
    """{reason: [skill ids]} of the refused skills a player can get that are not persistent. types: {skill id: its client types}."""
    out = defaultdict(list)
    for skill, row in census["skills"].items():
        parts = after(row)
        if "out" not in row and not any("scored" in p for p in parts.values()) and "Persistent" not in types.get(skill, ()):
            out[reason_of(parts)].append(skill)
    return dict(out)


def world(census, kinds, moving, types, stats, scored, refused=()):
    """The three records as they would be with the skills `scored` taken by the open skills snapshot and `refused` not."""
    census, kinds, moving = copy.deepcopy(census), copy.deepcopy(kinds), copy.deepcopy(moving)
    for skill in refused:
        row = census["skills"][skill]
        row["after"] = {p: {"refused": []} for p in row["before"]}
        moving["moves"].pop(skill, None)
    for skill in scored:
        row = census["skills"][skill]
        row["after"] = {p: {"scored": []} for p in row["before"]}
        own = sorted(set(OWN) & set(stats.get(skill, ())))
        if own:
            moving["moves"].setdefault(skill, own)
    left = {*kinds["left_out"]["unused"], *kinds["left_out"]["ammunition"]}
    for kind, row in kinds["kinds"].items():
        mine = {s for s in scored if s in types and s.endswith("Player") and s not in left and skill_kinds.holds(kind, types[s], "Attack" in types[s])}
        row["open"] = sorted((set(row["open"]) - set(refused) | mine) - set(row["scored"]))
    return census, kinds, moving


def units(data, records, where):
    for name, record in zip(("OPEN_SKILLS", "SKILL_KINDS", "MOVING_SKILLS"), records):
        path = Path(where) / (name + ".json")
        path.write_text(json.dumps(record), encoding="utf-8")
        setattr(cm, name, path)
    return {(u["category"], u["entity"], u["stat"]): (u["status"], u["reason"]) for u in cm.analyse(data)["units"]}


def compare(old, new):
    """(units that change status, partial units that count more skills, how many more skills they count together, those that then count all)."""
    changed = [k for k in old if old[k] != new.get(k)]
    counts = [(COUNT.search(old[k][1]), COUNT.search(new[k][1])) for k in changed if old[k][0] == new[k][0] == "partial"]
    more = [(int(a[1]), int(b[1]), int(b[2])) for a, b in counts if a and b and int(b[1]) > int(a[1])]
    return sum(old[k][0] != new[k][0] for k in changed), len(more), sum(b - a for a, b, _ in more), sum(b == m for _, b, m in more)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--before", type=Path, required=True)
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--md", type=Path)
    args = ap.parse_args(argv)
    def read(path):
        return json.loads(Path(path).read_text(encoding="utf-8"))
    data, old = read(args.cache / "collection.json"), read(args.before)
    census, kinds, moving = read(cm.OPEN_SKILLS), read(cm.SKILL_KINDS), read(cm.MOVING_SKILLS)
    types, stats = {s["id"]: s["types"] for s in data["skills"]}, {s["id"]: s["stats"] for s in data["skills"]}
    for skill, row in old["skills"].items():  # which skills a player can get is no change of a score: the recorded census says it for both
        row.pop("out", None)
        row.update({k: v for k, v in census["skills"].get(skill, {}).items() if k == "out"})
    was = groups(old, types)
    now = {s for g in groups(census, types).values() for s in g}
    opened = sorted({s for g in was.values() for s in g} - now)
    lines = ["| Reason | Refused before | Refused now | Units that move | Units closer | Skills counted more, over all units | Units that then count all |", "|---|---|---|---|---|---|---|"]
    with tempfile.TemporaryDirectory() as where:
        def run(scored=()):
            return units(data, world(census, kinds, moving, types, stats, scored, opened), where)
        base, rows = run(), []
        for reason, skills in sorted(was.items(), key=lambda x: (-len(x[1]), x[0])):
            rows.append((reason, len(skills), sum(s in now for s in skills), *compare(base, run(skills))))
            print(*rows[-1], sep=" | ", flush=True)
        lines += [f"| {' | '.join(map(str, r))} |" for r in sorted(rows, key=lambda r: (-r[5], -r[3], r[0]))]
        for name, skills, left in (("what this change opened", opened, 0), ("all", [s for g in was.values() for s in g], len(now))):
            lines.append(f"| {name} | {len(skills)} | {left} | " + " | ".join(map(str, compare(base, run(skills)))) + " |")
    print("\n".join(lines[-2:]))
    if args.md:
        args.md.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
