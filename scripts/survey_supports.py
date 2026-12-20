"""Count modeled and excluded support gems by reason.

Usage: python scripts/survey_supports.py supports.json [--list]
"""
from __future__ import annotations

import argparse
import collections
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-optimizer"))
from pob2opt.catalog.hit_supports import classify_v3  # noqa: E402


def record(s):
    return {"id": s["id"], "allowed": s["allowed_types"], "excluded": s["excluded_types"],
            "added": s["added_types"], "weapons": s["weapon_restrictions"], "sets": s["additional_sets"],
            "cost_types": s["cost_types"], "implicit": s["implicit_stats"], "constants": s["constant_stats"],
            "levels": s["levels"], "cost_reservation": s["cost_reservation"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("supports")
    ap.add_argument("--list", action="store_true", help="print modeled support ids with their stats")
    args = ap.parse_args()
    data = json.loads(Path(args.supports).read_text(encoding="utf8"))
    modeled, first, only_cost = {}, collections.Counter(), []
    levels = collections.Counter()
    for s in data:
        verdict = classify_v3(record(s))
        mods = verdict["mods"] if verdict["modeled"] else None
        info = verdict["neutral"] if verdict["modeled"] else verdict["reasons"]
        ignored = verdict["ignored"]
        n = len(s["levels"])
        if mods is not None:
            modeled[s["id"]] = (mods, info, ignored)
            levels["modeled"] += n
            continue
        first[info[0]] += 1
        levels[info[0]] += n
        if info == ["cost or reservation multiplier"]:
            only_cost.append(s["id"])
    print(f"supports {len(data)}: modeled {len(modeled)} ({levels['modeled']} levels), "
          f"excluded {len(data) - len(modeled)}")
    print("excluded by first reason (supports, levels):")
    for reason, n in first.most_common():
        print(f"  {n:4d} {levels[reason]:5d}  {reason}")
    print(f"excluded only by cost or reservation: {len(only_cost)}")
    if args.list:
        for sid, (mods, neutral, ignored) in sorted(modeled.items()):
            top = mods[max(mods)]
            print(f"  {sid}: levels {min(mods)}..{max(mods)} " +
                  ", ".join(f"{m['kind']} {m['stat']}" for m in top) + (f" neutral {neutral}" if neutral else "") + (f" ignored {ignored}" if ignored else ""))


if __name__ == "__main__":
    main()
