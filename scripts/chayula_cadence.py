#!/usr/bin/env python3
"""Diagnostic sensitivity scan of attack speed by weapon group. Not a recommendation."""
import json
import sys


def qualifies(r):
    if any(type(r.get(k)) is not int for k in ("speed", "cooldown", "attackTime")):
        raise ValueError("missing or invalid timing data")
    return (r.get("manual") is True and r.get("gem") is True
            and "Hit" in (r.get("types") or []) and bool(r.get("weapons"))
            and r.get("cooldown") == 0 and r.get("attackTime") == 0)


def rate(speed):
    if speed <= -100:
        raise ValueError("nonpositive speed multiplier")
    return (100 + speed) / 100


def screen(rows):
    best = {}
    for r in filter(qualifies, rows):
        rate(r["speed"])
        cur = best.get((r["weapons"], r["id"]))
        key = (r["speed"], -r["level"])
        if cur is None or key > (cur["speed"], -cur["level"]):
            best[r["weapons"], r["id"]] = r
    if not best:
        raise ValueError("no qualifying attack rows")
    groups = {}
    for r in best.values():
        groups.setdefault(r["weapons"], []).append(r)
    out = []
    for weapons in sorted(groups):
        speeds = sorted({r["speed"] for r in groups[weapons]}, reverse=True)
        pick = lambda s: sorted(
            ({"id": r["id"], "level": r["level"], "speed": r["speed"]}
             for r in groups[weapons] if r["speed"] == s), key=lambda x: x["id"])
        top = pick(speeds[0])
        entry = {"weapons": weapons, "skills": len(groups[weapons]),
                 "top": top, "topRate": rate(speeds[0]), "runnerUp": None}
        if len(speeds) > 1:
            entry["runnerUp"] = pick(speeds[1])
            entry["runnerUpRate"] = rate(speeds[1])
            entry["runnerUpTwoHitRate"] = 2 * rate(speeds[1])
            entry["twoHitRatioToTop"] = round(2 * rate(speeds[1]) / rate(speeds[0]), 4)
        out.append(entry)
    return out


def main(argv):
    if len(argv) != 2:
        print("usage: chayula_cadence.py DECAY_JSON", file=sys.stderr)
        return 2
    with open(argv[1], encoding="utf-8") as f:
        data = json.load(f)
    rows = data.get("attacks", []) if isinstance(data, dict) else data
    try:
        groups = screen(rows)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    json.dump({"diagnostic": True, "assumptions": "One hit per action vs hypothetical two-hit runner-up. No access or DPS claims.", "groups": groups}, sys.stdout, indent=2)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
