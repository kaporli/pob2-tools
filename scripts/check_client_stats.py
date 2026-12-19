"""Stat templates derived from client data (catalog/client_stats.py), measured (#246). See docs/specs/ascendancy.md.

1. Coverage over the stats on the passive tree: accepted (unconditional, with `requires`) and refusals by reason.
2. How much of the hand-written tables (passives `_STATS`, defence and weapon-class stats) the client-derived
   templates reproduce, with every difference listed.
3. Agreement with the PoB oracle (pob_oracle.py, from --pob-lines): per stat, same rows or not. Disagreements are
   listed, not resolved toward either side.
--client-stats is the client_stats.py --out snapshot; input passives as in check_passives.py.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import check_passives
import pob_oracle
from pob2opt.catalog import client_stats, passives


def short(reason):
    return reason.split(":")[0].split(" (")[0]


def derive_all(index, data):
    """{stat: (templates, requires, reason)} for every stat on the passive tree."""
    return {stat: client_stats.derive(stat, data["stats"].get(stat), data["text"].get(stat))
            for stat in sorted({s for n in index.values() for s, _ in n["stats"]})}


def coverage(derived):
    ok = [s for s, (t, _, _) in derived.items() if t]
    cond = [s for s in ok if derived[s][1]]
    return {"stats": len(derived), "accepted": len(ok), "unconditional": len(ok) - len(cond), "with requires": len(cond),
            "refused": Counter(short(r) for _, (t, _, r) in derived.items() if not t)}


def key(row):
    c = passives.comparable(row)
    c["requires"] = bool(row.get("requires"))
    return json.dumps(c, sort_keys=True, default=list)


def reproduction(derived):
    """Hand-written stats on the tree: {"same": [...], "differs": [(stat, mine, theirs)], "refused": [(stat, why)]}."""
    out = {"same": [], "differs": [], "refused": [], "off tree": []}
    for stat in sorted(passives.all_templates()):
        if stat not in derived:
            out["off tree"].append(stat)
            continue
        templates, needs, why = derived[stat]
        if not templates:
            out["refused"].append((stat, why))
            continue
        mine = sorted(map(key, passives.make_rows(stat, 7, "x")))
        theirs = sorted(map(key, client_stats.rows(stat, 7, "x", templates, needs)))
        if mine == theirs:
            out["same"].append(stat)
        else:
            out["differs"].append((stat, [passives.comparable(r) for r in passives.make_rows(stat, 7, "x")],
                                   [passives.comparable(r) for r in client_stats.rows(stat, 7, "x", templates, needs)]))
    return out


def oracle(derived, index, lines, bits):
    """Agreement with PoB's parse: {"agree", "disagree": [(stat, client rows, pob rows)], "no pob template"}."""
    pob = pob_oracle.derive(index, lines, bits)
    out = {"agree": [], "disagree": [], "no pob template": [], "pob only": []}
    for stat, (templates, needs, why) in derived.items():
        theirs = pob["templates"].get(stat)
        if not templates:
            if theirs:
                out["pob only"].append((stat, why))
            continue
        if theirs is None:
            out["no pob template"].append(stat)
            continue
        mine = sorted(map(key, client_stats.rows(stat, 7, "x", templates, needs)))
        pobs = sorted(map(key, (r for r in pob_oracle.rows(stat, theirs, 7, "x"))))
        if mine == pobs:
            out["agree"].append(stat)
        else:
            out["disagree"].append((stat, mine, pobs))
    return out


def classify_difference(mine, theirs):
    """One word for how two row lists differ (comparable dicts as JSON)."""
    a, b = [json.loads(x) for x in mine], [json.loads(x) for x in theirs]
    if len(a) != len(b):
        return "row count"
    for field in ("name", "kind", "tags_required", "keywords_required", "weapon_class", "requires"):
        if [x[field] for x in a] != [x[field] for x in b]:
            return field
    return "other"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    check_passives.add_input_args(ap)
    ap.add_argument("--client-stats", type=Path, required=True)
    ap.add_argument("--pob-lines", type=Path)
    ap.add_argument("--pob-flags", type=Path)
    ap.add_argument("--show", type=int, default=12)
    args = ap.parse_args(argv)
    index, label = check_passives.read_index(args, ap)
    data = client_stats.load(json.loads(args.client_stats.read_text(encoding="utf-8")))
    derived = derive_all(index, data)
    print(label, "| client stats", len(data["stats"]), "| descriptions", len({k for k, v in data["text"].items() if v}))
    cov = coverage(derived)
    print("coverage:", {k: v for k, v in cov.items() if k != "refused"})
    for reason, n in cov["refused"].most_common():
        print(f"  refused {n:5d}  {reason}")
    rep = reproduction(derived)
    hand = len(passives.all_templates())
    on_tree = hand - len(rep["off tree"])
    print(f"hand-written stats {hand} ({on_tree} on the tree): reproduced exactly {len(rep['same'])}, "
          f"differ {len(rep['differs'])}, refused {len(rep['refused'])}")
    how = Counter(classify_difference([json.dumps(r, sort_keys=True, default=list) for r in m],
                                      [json.dumps(r, sort_keys=True, default=list) for r in t])
                  for _, m, t in rep["differs"])
    print("  differences by field:", dict(how))
    for stat, m, t in rep["differs"][:args.show]:
        print("  differs", stat, [(r["name"], r["kind"], r["tags_required"], r["weapon_class"]) for r in m], "->",
              [(r["name"], r["kind"], r["tags_required"], r["weapon_class"]) for r in t])
    for stat, why in rep["refused"][:args.show]:
        print("  refused", stat, why)
    if args.pob_lines:
        lines = json.loads(args.pob_lines.read_text(encoding="utf-8"))
        bits = json.loads((args.pob_flags or args.pob_lines.with_name("pob_flags.json")).read_text(encoding="utf-8"))
        res = oracle(derived, index, lines, bits)
        print(f"PoB oracle ({lines['pob_version']}): agree {len(res['agree'])}, disagree {len(res['disagree'])}, "
              f"client-derived without a PoB template {len(res['no pob template'])}, "
              f"PoB template where the client derivation refused {len(res['pob only'])}")
        how = Counter(classify_difference(m, p) for _, m, p in res["disagree"])
        print("  disagreements by field:", dict(how))
        for stat, m, p in res["disagree"][:args.show]:
            print("  disagree", stat, "client", [(json.loads(x)["name"], json.loads(x)["kind"]) for x in m],
                  "PoB", [(json.loads(x)["name"], json.loads(x)["kind"]) for x in p])
    return 0


if __name__ == "__main__":
    sys.exit(main())
