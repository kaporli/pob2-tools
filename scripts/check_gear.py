"""Project every item-domain mod and compare modeled rows with PoB's own parse.

Input is the client (--install, --tools) or a public excerpt (--excerpt mods.json).
With --pob each modeled mod is rolled at its minimum and maximum and its rows (global
rows and local weapon blocks) are checked against PoB's modifiers for that roll.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import pob_oracle
import pob_stat_table
from pob2opt.catalog import client_stats, gear, passives
from pob2opt.domain.identity import content_hash

SLOT = "Weapon 1"
WEAPONS = [{"base_id": "probe"}]


def excerpt_tables(path):
    """Client-shaped tables from a mods.json excerpt."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    ids = sorted({s[0] for m in data["mods"] for s in m["stats"]})
    ref = {s: i for i, s in enumerate(ids)}
    rows = []
    for m in data["mods"]:
        row = {"Id": m["id"], "Level": m["level"], "Domain": m["domain"],
               "GrantedEffectsPerLevel": [0] if m["granted"] else []}
        for k in range(1, 9):
            stat = m["stats"][k - 1] if k <= len(m["stats"]) else None
            row[f"Stat{k}"] = ref[stat[0]] if stat else None
            row[f"Stat{k}Value"] = stat[1] if stat else None
        rows.append(row)
    return {"Stats": [{"Id": s} for s in ids], "Mods": rows}


def classify(stat, index):
    """Reason a stat is refused by the gear path, or "" when it is modeled: a local stat, or a lexicon row."""
    if stat in gear._LOCAL or stat in gear._LOCAL_ARMOUR:
        return ""
    result = index.derived.get(stat) or {"templates": None, "reason": passives.NO_STAT_TEXT}
    return "" if result["templates"] else result["reason"]


def excerpt_index(path, stats_path):
    """A GearIndex from a mods.json excerpt and a client stats snapshot (the lexicon's input)."""
    index = gear.GearIndex(gear.project_item_mods(excerpt_tables(path)))
    data = client_stats.load(json.loads(Path(stats_path).read_text(encoding="utf-8")))
    wanted = {s for m in index.values() for s, _ in m["stats"]}
    index.derived = passives.derive_all({s: {"row": data["stats"].get(s), "entry": data["text"].get(s)}
                                         for s in wanted})
    return index


def group(stat):
    """Which table models a stat: local (weapon block), hit, defence or weapon-class."""
    if stat in gear._LOCAL:
        return "local"
    if stat in gear._LOCAL_ARMOUR:
        return "local armour"
    return ("weapon-class" if stat in pob_stat_table._WEAPON_STATS
            else "defence" if stat in pob_stat_table._DEFENCE_STATS else "hit")


def coverage(index):
    """(mods by reason, stat occurrences by reason, mod state, modeled stat occurrences by table)."""
    mods, stats, state, groups = Counter(), Counter(), Counter(), Counter()
    for entry in index.values():
        if entry["granted"]:
            state["granted effects (refused)"] += 1
            continue
        reasons = set()
        for stat, _ in entry["stats"]:
            reason = classify(stat, index) or "modeled"
            stats[reason] += 1
            reasons.add(reason)
            if reason == "modeled":
                groups[group(stat)] += 1
        for reason in reasons:
            mods[reason] += 1
        state["no stats" if not entry["stats"] else "all modeled" if reasons == {"modeled"}
              else "none modeled" if "modeled" not in reasons else "partly modeled"] += 1
    return mods, stats, state, groups


def compare_roll(entry, end, theirs, index, flags, seen):
    """Problems for one mod at one roll: list of (kind, stat, value), plus compared counts."""
    armour = any(s in gear._LOCAL_ARMOUR for s, _ in entry["stats"])
    slot = "Body Armour" if armour else SLOT
    item = [{"slot": slot, "base_id": "probe",
             "mods": [{"mod_id": entry["id"], "values": [s[1][end] for s in entry["stats"]]}]}]
    got = gear.item_modifiers(item, index, WEAPONS)
    block = got["local"].get(slot) or gear._block(slot, "probe")
    if not got["rows"] and not block["sources"]:
        return None
    raw = theirs["min" if end == 0 else "max"]
    found, refused, refused_mods = [], Counter(), []
    for mod in raw:
        try:
            found.append((pob_oracle.comparable(pob_oracle.pob_gear_mod_row(mod, flags)), mod))
        except ValueError:
            refused[mod["name"]] += 1
            refused_mods.append(mod)
    bad, rows_ok, local_ok, consumed = [], 0, 0, []
    for row in got["rows"]:
        seen[row["stat"]] += 1
        want = pob_oracle.comparable(row)
        hit = next((f for f in found if f[0] == want), None)
        if hit:
            found.remove(hit)
            rows_ok += 1
            continue
        same = [f[0] for f in found if f[0]["name"] == want["name"]]
        if theirs["unparsed"]:
            kind = "PoB unparsed"
        elif same and any(f["value"] != want["value"] for f in same):
            kind = "drift: value differs"
        elif refused[want["name"]]:
            kind = "PoB parse is conditional or unmodeled"
        elif same:
            kind = "kind or tags differ"
        else:
            kind = "drift: stat absent from PoB parse"
        bad.append((kind, row["stat"], want["value"]))
    for name, kind, flags_, value in pob_oracle.pob_local(block):
        # PoB calcLocal takes a mod as local only on exact flags, no keyword flags, no tags.
        hit = [m for m in raw if m["name"] == name and m["type"] == kind and m["flags"] == flags_
               and m["keywordFlags"] == 0 and not m["tags"]]
        if any(round(m["value"], 2) == round(value, 2) for m in hit):
            local_ok += 1
            consumed.append(hit[0])
        elif theirs["unparsed"]:
            bad.append(("PoB unparsed", name, value))
        else:
            bad.append(("local entry differs or is not local in PoB", name, value))
    if not any(b[0].startswith("local") or b[1] in {n for n, *_ in pob_oracle.pob_local(block)} for b in bad):
        for stat, _ in entry["stats"]:
            if stat in gear._LOCAL:
                seen[stat] += 1
    # Reverse check: PoB mods nothing modeled explains. A mod with refused client stats
    # owns its leftovers; on a fully modeled mod each leftover needs an allowlist entry.
    left = [f[1] for f in found] + refused_mods
    left = [m for m in left if not any(m is c for c in consumed)]
    owned = any(classify(s, index) != "" for s, _ in entry["stats"])
    extras = [] if owned else [(m["name"], m["value"]) for m in left]
    return bad, rows_ok, local_ok, extras


# Deliberately omitted PoB mods: (client stat id, PoB name) pairs PoB adds that gear leaves out.
# PoB also keeps an `All` mod as the all-attributes sum next to Str, Dex and Int.
EXTRA_OK = {"additional_all_attributes": ("All",), "base_all_attributes": ("All",)}


def compare(index, pob, flags):
    out, problems, seen, extras = Counter(), [], Counter(), []
    for theirs in pob["mods"]:
        entry = index.get(theirs["id"])
        if entry is None:
            out["missing from client"] += 1
            continue
        if entry["granted"]:
            continue
        for end, label in ((0, "min"), (1, "max")):
            result = compare_roll(entry, end, theirs, index, flags, seen)
            if result is None:
                continue
            bad, rows_ok, local_ok, left = result
            for name, value in left:
                ok = any(name in EXTRA_OK.get(s, ()) for s, _ in entry["stats"])
                extras.append((entry["id"], label, name, value, ok))
            out["compared rows"] += rows_ok
            out["compared local entries"] += local_ok
            out["mismatched rolls" if bad else "comparable rolls"] += 1
            for kind, stat, value in bad:
                out["mismatch: " + kind] += 1
                problems.append((entry["id"], label, kind, stat, value))
    return out, problems, seen, extras


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path)
    ap.add_argument("--tools", type=Path)
    ap.add_argument("--gear-hash", help="expected snapshot digest (required with --install)")
    ap.add_argument("--excerpt", type=Path, help="mods.json instead of the client (needs --client-stats)")
    ap.add_argument("--client-stats", type=Path, help="client stats snapshot: the stat text the lexicon reads")
    ap.add_argument("--pob", type=Path, help="pob_item_mods.json")
    ap.add_argument("--pob-flags", type=Path, help="pob_flags.json (default: next to --pob)")
    ap.add_argument("--allow-drift", action="store_true",
                    help="do not fail on value or stat drift (client newer than PoB)")
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--show", type=int, default=10, help="mismatch examples to print")
    args = ap.parse_args(argv)
    if args.excerpt:
        if not args.client_stats:
            ap.error("--excerpt needs --client-stats (the stat text the lexicon reads)")
        index = excerpt_index(args.excerpt, args.client_stats)
        print("excerpt (no client build)")
    elif args.install and args.tools:
        if not args.gear_hash:
            ap.error("--gear-hash is required with --install")
        snapshot = gear.capture(args.install.resolve(), args.tools.resolve())
        index = gear.load(snapshot, args.gear_hash)
        print("steam build", snapshot["sources"]["steam_build"])
    else:
        ap.error("give --excerpt or both --install and --tools")
    print("records digest", content_hash([index[m] for m in sorted(index)]))
    mods, stats, state, groups = coverage(index)
    print("item-domain mods", len(index), dict(state))
    print("modeled stat occurrences by table", dict(groups))
    print("coverage by reason (mods with the reason, stat occurrences)")
    for reason, n in stats.most_common(args.top):
        print(f"  {reason}: {mods[reason]} mods, {n} stats")
    if not args.pob:
        return 0
    pob = json.loads(args.pob.read_text(encoding="utf-8"))
    flags = json.loads((args.pob_flags or args.pob.with_name("pob_flags.json"))
                       .read_text(encoding="utf-8"))
    print("PoB", pob["source"])
    result, problems, seen, extras = compare(index, pob, flags)
    for key, n in sorted(result.items()):
        print(f"  {key}: {n}")
    modeled = {s for e in index.values() if not e["granted"] for s, _ in e["stats"]
               if classify(s, index) == ""}
    print("  compared stat occurrences by table:", dict(Counter(g for s, n in seen.items() for g in [group(s)] * n)))
    print("  modeled global stats never compared with PoB:", sorted(modeled - set(seen)))
    for p in problems[: args.show]:
        print("  mismatch", *p)
    print("  PoB extra mods on fully modeled mods (mod, roll, PoB mod, value, allowlisted):",
          len(extras))
    for e in extras[: args.show]:
        print("   ", *e[:4], "allowed" if e[4] else "NOT ALLOWED")
    fatal = [p for p in problems if not (args.allow_drift and p[2].startswith("drift:"))]
    return 1 if fatal or any(not e[4] for e in extras) else 0


if __name__ == "__main__":
    sys.exit(main())
