"""Stat templates derived from client data (catalog/client_stats.py), measured (#246, #261).

1. Coverage by reason over the stats of the passive tree, of item-domain mods and of support effects (from the
   snapshot: client_stats.py --out).
2. How much of the hand-written tables (passives `_STATS`, defence and weapon-class stats) the client-derived templates
   reproduce exactly, with every difference listed.
3. Agreement with the PoB oracle (pob_oracle.py, from --pob-lines) on the tree stats: per stat, same rows or not; every
   disagreement is classified, none is resolved toward either side.
Input passives as in check_passives.py.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import check_passives
import pob_oracle
from pob2opt.catalog import client_stats, passives

ALIASES = {"All", "StrDex", "StrInt", "DexInt", "WarcrySpeed", "TotemPlacementSpeed"}


def short(reason):
    return reason.split(":")[0].split(" (")[0]


def derive_all(stat_ids, data):
    """{stat: derive() result} for the given stat ids."""
    return {s: client_stats.derive(s, data["stats"].get(s), data["text"].get(s)) for s in sorted(stat_ids)}


def tree_stats(index):
    return {s for n in index.values() for s, _ in n["stats"]}


def coverage(results):
    """Counts: accepted split into named (vocabulary), open (subject unknown), flags; conditional; refusals by reason."""
    acc = {s: r for s, r in results.items() if r["templates"]}
    flag = [s for s, r in acc.items() if r["templates"][0]["kind"] == "FLAG"]
    opened = [s for s, r in acc.items() if any(t["open"] for t in r["templates"]) and s not in flag]
    named = [s for s in acc if s not in flag and s not in opened]
    return {"stats": len(results), "accepted": len(acc), "named": len(named), "open subject": len(opened),
            "flags": len(flag), "with requires": sum(1 for r in acc.values() if r["requires"]),
            "scaled": sum(1 for r in acc.values() if r["scale"]),
            "refused": Counter(short(r["reason"]) for r in results.values() if not r["templates"])}


def key(row):
    c = passives.comparable(row)
    c["requires"] = bool(row.get("requires"))
    return json.dumps(c, sort_keys=True, default=list)


def reproduction(results):
    """Hand-written stats: {"same", "differs": [(stat, mine, theirs)], "refused": [(stat, why)], "off": [...]}."""
    out = {"same": [], "differs": [], "refused": [], "off": []}
    for stat in sorted(passives.all_templates()):
        r = results.get(stat)
        if r is None:
            out["off"].append(stat)
        elif not r["templates"]:
            out["refused"].append((stat, r["reason"]))
        else:
            mine = passives.make_rows(stat, 7, "x")
            theirs = client_stats.rows(stat, 7, "x", r)
            if sorted(map(key, mine)) == sorted(map(key, theirs)):
                out["same"].append(stat)
            else:
                out["differs"].append((stat, [passives.comparable(m) for m in mine],
                                       [passives.comparable(t) for t in theirs]))
    return out


def explain(mine, pob):
    """Class of a disagreement between client rows and PoB rows (key() JSON lists); the rules are explicit."""
    a, b = [json.loads(x) for x in mine], [json.loads(x) for x in pob]
    if any(x["name"].startswith("text:") or x["kind"] not in ("INC", "MORE", "BASE", "FLAG") for x in a):
        return "client subject open or shape not a modifier"
    names_a, names_b = sorted(x["name"] for x in a), sorted(x["name"] for x in b)
    if len(a) == len(b):
        for x, y in zip(sorted(a, key=lambda r: r["name"]), sorted(b, key=lambda r: r["name"])):
            fields = [f for f in ("name", "kind", "tags_required", "keywords_required", "weapon_class", "requires")
                      if x[f] != y[f]]
            if not fields:
                continue
            extra = set(y["tags_required"]) - set(x["tags_required"])
            if fields == ["tags_required"] and extra == {"Hit"} and set(x["tags_required"]) <= set(y["tags_required"]):
                return "PoB adds the Hit tag to hit-scoped rows"
            if x["requires"] and y["requires"] != x["requires"] and ("name" in fields or "keywords_required" in fields
                                                                      or "tags_required" in fields):
                return "game state or scope phrase the vocabulary lacks (PoB has a dedicated name or flag)"
            if fields == ["tags_required"] and set(x["tags_required"]) < set(y["tags_required"]):
                return "PoB adds a tag the text does not give"
            if fields == ["tags_required"] and set(x["tags_required"]) > set(y["tags_required"]):
                return "client text gives a tag PoB lacks"
            return "differs in " + "+".join(fields)
        return "same rows"
    if set(names_a) <= set(names_b) and set(names_b) - set(names_a) <= ALIASES:
        return "PoB alias mods (All, StrDex, WarcrySpeed, ...)"
    if len(set(names_b)) == 1 and len(b) > len(a):
        return "PoB repeats the row per case"
    return "row count differs"


def oracle(results, index, lines, bits):
    """Agreement with PoB's parse on the tree stats."""
    pob = pob_oracle.derive(index, lines, bits)
    out = {"agree": [], "disagree": [], "refused": [], "client only": [], "open": []}
    for stat, r in results.items():
        theirs = pob["templates"].get(stat)
        if not r["templates"]:
            if theirs:
                out["refused"].append((stat, r["reason"]))
            continue
        if theirs is None:
            out["client only"].append(stat)
            continue
        mine = sorted(map(key, client_stats.rows(stat, 7, "x", r)))
        pobs = sorted(map(key, pob_oracle.rows(stat, theirs, 7, "x")))
        if mine == pobs:
            out["agree"].append(stat)
        elif any(t["open"] for t in r["templates"]):
            out["open"].append(stat)
        else:
            out["disagree"].append((stat, explain(mine, pobs), mine, pobs))
    return out


def show(label, cov):
    print(f"{label}: {cov['stats']} stats, accepted {cov['accepted']} (named {cov['named']}, open subject "
          f"{cov['open subject']}, flags {cov['flags']}; with requires {cov['with requires']}, scaled {cov['scaled']})")
    for reason, n in cov["refused"].most_common():
        print(f"    refused {n:5d}  {reason}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    check_passives.add_input_args(ap)
    ap.add_argument("--client-stats", type=Path, required=True)
    ap.add_argument("--pob-lines", type=Path)
    ap.add_argument("--pob-flags", type=Path)
    ap.add_argument("--show", type=int, default=12)
    args = ap.parse_args(argv)
    index, label = check_passives.read_index(args, ap)
    snapshot = json.loads(args.client_stats.read_text(encoding="utf-8"))
    data = client_stats.load(snapshot)
    print(label, "| client stats", len(data["stats"]), "| described", len({k for k, v in data["text"].items() if v}))
    tree = derive_all(tree_stats(index), data)
    show("passive tree", coverage(tree))
    for name, ids in (("item-domain mods", snapshot.get("item_stats")), ("support effects", snapshot.get("support_stats"))):
        if ids:
            show(name, coverage(derive_all(ids, data)))
    rep = reproduction(tree)
    hand = len(passives.all_templates())
    print(f"hand-written stats {hand} ({hand - len(rep['off'])} on the tree): reproduced exactly {len(rep['same'])}, "
          f"differ {len(rep['differs'])}, refused {len(rep['refused'])}")
    for stat, m, t in rep["differs"][:args.show]:
        print("  differs", stat, [(r["name"], r["kind"], r["tags_required"], r["weapon_class"]) for r in m], "->",
              [(r["name"], r["kind"], r["tags_required"], r["weapon_class"]) for r in t])
    for stat, why in rep["refused"][:args.show]:
        print("  refused", stat, why)
    if args.pob_lines:
        lines = json.loads(args.pob_lines.read_text(encoding="utf-8"))
        bits = json.loads((args.pob_flags or args.pob_lines.with_name("pob_flags.json")).read_text(encoding="utf-8"))
        res = oracle(tree, index, lines, bits)
        print(f"PoB oracle ({lines['pob_version']}): agree {len(res['agree'])}, disagree {len(res['disagree'])}, "
              f"client open subject {len(res['open'])}, client-only {len(res['client only'])}, "
              f"PoB template where the client refused {len(res['refused'])}")
        for cls, n in Counter(c for _, c, _, _ in res["disagree"]).most_common():
            print(f"    disagree {n:4d}  {cls}")
        for stat, cls, m, p in res["disagree"][:args.show]:
            print("  disagree", stat, "|", cls)
        print("  PoB template, client refused, by reason:",
              dict(Counter(short(w) for _, w in res["refused"]).most_common(8)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
