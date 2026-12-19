"""Project every passive node and compare modeled rows with PoB's own parse.

Input is the client (--install, --tools) or a public excerpt (--excerpt). With
--pob the modeled rows of each node are checked against PoB's modifiers.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from pob2opt.catalog import passives
from pob2opt.domain.identity import content_hash


def excerpt_tables(path):
    """Client-shaped tables from a passives.json excerpt."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    ids = sorted({s[0] for p in data["passives"] for s in p["stats"]})
    ref = {s: i for i, s in enumerate(ids)}
    rows = []
    for p in data["passives"]:
        row = {"Id": p["id"], "Name": p["name"], "PassiveSkillGraphId": p["graph_id"],
               "Stats": [ref[s[0]] for s in p["stats"]]}
        row.update({f"Stat{k}Value": s[1] for k, s in enumerate(p["stats"], 1)})
        rows.append(row)
    return {"Stats": [{"Id": s} for s in ids], "PassiveSkills": rows}


def coverage(index):
    nodes, stats, state = Counter(), Counter(), Counter()
    for graph, node in index.items():
        reasons = set()
        for stat, _ in node["stats"]:
            reason = passives.classify(stat) or "modeled"
            stats[reason] += 1
            reasons.add(reason)
        for reason in reasons:
            nodes[reason] += 1
        state["no stats" if not node["stats"] else "all modeled" if reasons == {"modeled"}
              else "none modeled" if "modeled" not in reasons else "partly modeled"] += 1
    return nodes, stats, state


def compare(index, pob, flags):
    by_id = {n["id"]: n for n in pob["nodes"]}
    out = Counter()
    problems = []
    missing = Counter()
    for graph, node in sorted(index.items()):
        expected = passives.node_modifiers(index, [graph])["rows"]
        if not expected:
            continue
        theirs = by_id.get(graph)
        if theirs is None:
            out["missing from PoB tree"] += 1
            missing[node["id"].rstrip("0123456789_") or "(none)"] += 1
            continue
        if theirs["name"] != node["name"]:
            out["not comparable: node name differs (tree drift)"] += 1
            continue
        found, refused = [], Counter()
        for mod in theirs["mods"]:
            try:
                found.append(passives.pob_row(mod, flags))
            except ValueError as exc:
                refused[mod["name"]] += 1
        bad = []
        for row in expected:
            want = {k: row[k] for k in ("name", "kind", "value", "damage_types", "tags_required")}
            if want in found:
                found.remove(want)
                continue
            same = [f for f in found if f["name"] == row["name"]]
            if same and any(f["value"] != row["value"] for f in same):
                bad.append(("drift: value differs", row, same))
            elif refused[row["name"]]:
                bad.append(("PoB parse is conditional or unmodeled", row, []))
            elif same:
                bad.append(("kind or tags differ", row, same))
            else:
                bad.append(("drift: stat absent from PoB parse", row, []))
        if bad:
            out["mismatched nodes"] += 1
            for kind, row, same in bad:
                out["mismatch: " + kind] += 1
                problems.append((graph, node["name"], kind, row["stat"], row["value"],
                                 [(f["name"], f["value"]) for f in same]))
        else:
            out["comparable nodes"] += 1
        out["compared rows"] += len(expected) - len(bad)
    return out, problems, missing


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path)
    ap.add_argument("--tools", type=Path)
    ap.add_argument("--passives-hash", help="expected snapshot digest (required with --install)")
    ap.add_argument("--excerpt", type=Path, help="passives.json instead of the client")
    ap.add_argument("--pob", type=Path, help="pob_nodes.json")
    ap.add_argument("--pob-flags", type=Path, help="pob_flags.json (default: next to --pob)")
    ap.add_argument("--allow-drift", action="store_true",
                    help="do not fail on value or stat drift (client newer than PoB)")
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--show", type=int, default=10, help="mismatch examples to print")
    args = ap.parse_args(argv)
    if args.excerpt:
        index = passives.project_passives(excerpt_tables(args.excerpt))
        print("excerpt (no client build)")
    elif args.install and args.tools:
        if not args.passives_hash:
            ap.error("--passives-hash is required with --install")
        snapshot = passives.capture(args.install.resolve(), args.tools.resolve())
        index = passives.load(snapshot, args.passives_hash)
        print("steam build", snapshot["sources"]["steam_build"])
    else:
        ap.error("give --excerpt or both --install and --tools")
    print("records digest", content_hash([index[g] for g in sorted(index)]))
    nodes, stats, state = coverage(index)
    print("nodes", len(index), dict(state))
    print("coverage by reason (nodes with the reason, stat occurrences)")
    for reason, n in stats.most_common(args.top):
        print(f"  {reason}: {nodes[reason]} nodes, {n} stats")
    if not args.pob:
        return 0
    pob = json.loads(args.pob.read_text(encoding="utf-8"))
    flags = json.loads((args.pob_flags or args.pob.with_name("pob_flags.json"))
                       .read_text(encoding="utf-8"))
    print("PoB", pob["pob_version"], "tree", pob["tree_version"])
    result, problems, missing = compare(index, pob, flags)
    for key, n in sorted(result.items()):
        print(f"  {key}: {n}")
    print("  missing from PoB tree by node id prefix:", dict(missing.most_common()))
    for p in problems[:args.show]:
        print("  mismatch", *p)
    fatal = [p for p in problems if not (args.allow_drift and p[2].startswith("drift:"))]
    return 1 if fatal else 0


if __name__ == "__main__":
    sys.exit(main())
