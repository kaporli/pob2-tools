"""Project every passive node and compare modeled rows with PoB's own parse.

Input is the client (--install, --tools) or a public excerpt (--excerpt). With
--pob the modeled rows of each node are checked against PoB's modifiers. --pob-lines (dump_pob_lines.py)
replaces --pob, adds coverage per ascendancy and per node kind, and checks the derived table
(docs/specs/ascendancy.md). --pob-asc checks PoB scenarios with an ascendancy selected.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from pob2opt.catalog import derived_stats, passives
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


def add_input_args(ap):
    ap.add_argument("--install", type=Path)
    ap.add_argument("--tools", type=Path)
    ap.add_argument("--passives-hash", help="expected snapshot digest (required with --install)")
    ap.add_argument("--excerpt", type=Path, help="passives.json instead of the client")


def read_index(args, ap):
    """(passive index, label) from the client or an excerpt."""
    if args.excerpt:
        return passives.project_passives(excerpt_tables(args.excerpt)), "excerpt (no client build)"
    if args.install and args.tools:
        if not args.passives_hash:
            ap.error("--passives-hash is required with --install")
        snapshot = passives.capture(args.install.resolve(), args.tools.resolve())
        return passives.load(snapshot, args.passives_hash), f"steam build {snapshot['sources']['steam_build']}"
    ap.error("give --excerpt or both --install and --tools")


def pob_from_lines(lines):
    """The pob_nodes.json shape (mods per node, in sd order) from a per-line dump."""
    return {"pob_version": lines["pob_version"], "tree_version": lines["tree_version"],
            "nodes": [{"id": n["id"], "name": n["name"], "mods": [m for line in n["lines"] for m in line["mods"]]}
                      for n in lines["nodes"]]}


def group(stat):
    """Which stat table models it: hit, defence, weapon-class, or derived (None when it is not modeled)."""
    t = passives.all_templates()
    if stat not in t:
        return "derived, requires" if passives.requires(stat) else "derived"             if passives.classify(stat, node=True) == "" else None
    return "weapon-class" if stat in passives._WEAPON_STATS else "defence" if stat in passives._DEFENCE_STATS else "hit"


# (label, scope, derived templates read): typed-hit/4 table, + defence and weapon-class tables, + derived table.
MODES = (("hit", "hit", False), ("all", "all", False), ("all+derived", "all", True))


def coverage(index, scope="all", derived=True):
    """(nodes by reason, stat occurrences by reason, node state, modeled stat occurrences by table).

    Scope "hit" is the typed-hit/4 table; "all" adds the defence and weapon-class tables, derived the derived table.
    """
    nodes, stats, state, groups = Counter(), Counter(), Counter(), Counter()
    for graph, node in index.items():
        reasons = set()
        for stat, _ in node["stats"]:
            reason = passives.classify(stat, scope, node=derived) or "modeled"
            stats[reason] += 1
            reasons.add(reason)
            if reason == "modeled":
                groups[group(stat) if derived or scope == "hit" or stat in passives.all_templates() else None] += 1
        for reason in reasons:
            nodes[reason] += 1
        state["no stats" if not node["stats"] else "all modeled" if reasons == {"modeled"}
              else "none modeled" if "modeled" not in reasons else "partly modeled"] += 1
    return nodes, stats, state, groups


# PoB mods that come with a modeled stat line and are deliberately not modeled.
EXTRA_OK = {
    "skill_speed_+%": {"WarcrySpeed", "TotemPlacementSpeed"},
    "base_all_attributes": {"All"},
    "additional_all_attributes": {"All"},
    "base_strength_and_dexterity": {"StrDex"},
    "base_strength_and_intelligence": {"StrInt"},
    "base_dexterity_and_intelligence": {"DexInt"},
    # Node 50062: ArmourDefense 20 comes from `defend_with_%_of_armour_while_not_on_low_energy_shield` (120),
    # a stat that is refused; its value only coincides with the energy shield line.
    "maximum_energy_shield_+%": {"ArmourDefense"},
    # Node 17725: PoB gives the unparsed Freeze Buildup line the mods of the next line.
    "penetrate_elemental_resistance_%_while_shapeshifted": {"ElementalPenetration"},
}


def compare(index, pob, flags):
    """Return (counts, problems, missing-by-prefix, verified (stat, name) pairs, extras)."""
    by_id = {n["id"]: n for n in pob["nodes"]}
    out, missing, verified = Counter(), Counter(), set()
    problems, extras = [], []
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
        found, refused = [], []
        for mod in theirs["mods"]:
            try:
                found.append((passives.comparable(passives.pob_row(mod, flags)), mod))
            except ValueError:
                try:
                    found.append((passives.comparable(derived_stats.pob_row(mod, flags)), mod))
                except ValueError:
                    refused.append(mod)
        bad = []
        for row in expected:
            want = passives.comparable(row)
            hit = next((f for f in found if f[0] == want), None)
            if hit:
                found.remove(hit)
                verified.add((row["stat"], row["name"]))
                out[f"compared {group(row['stat'])} rows"] += 1
                continue
            same = [f[0] for f in found if f[0]["name"] == row["name"]]
            if same and any(f["value"] != row["value"] for f in same):
                bad.append(("drift: value differs", row, same))
            elif any(m["name"] == row["name"] for m in refused):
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
        # A leftover PoB mod carrying the value of a modeled line, and of no unmodeled
        # line on the node, is attributed to the modeled line.
        other = {v for st, v in node["stats"] if passives.classify(st, node=True) != ""}
        for mod in [f[1] for f in found] + refused:
            stats = sorted({r["stat"] for r in expected if r["value"] == mod["value"]})
            if stats and mod["value"] not in other:
                ok = any(mod["name"] in EXTRA_OK.get(st, ()) for st in stats)
                extras.append((graph, stats[0], mod["name"], ok))
    return out, problems, missing, verified, extras


def kind_of(node, tree):
    """Node kind: start, small, notable or keystone (PoB's tree when given, else the client flags)."""
    if tree is not None:
        return {"ascstart": "start"}.get(tree["kind"], tree["kind"])
    return "keystone" if node.get("keystone") else "notable" if node.get("notable") else "small"


STATES = ("all modeled", "partly modeled", "none modeled", "no stats")


def node_state(node, scope, derived=True):
    reasons = {passives.classify(s, scope, node=derived) or "modeled" for s, _ in node["stats"]}
    return ("no stats" if not node["stats"] else "all modeled" if reasons == {"modeled"}
            else "none modeled" if "modeled" not in reasons else "partly modeled")


def tables_by_group(index, lines):
    """{(group, kind): {scope: Counter of node states}} for the groups ascendancy name, "all ascendancies",
    "no ascendancy" and "any". Nodes absent from PoB's tree are not counted."""
    by_id = {n["id"]: n for n in lines["nodes"]}
    out = {}
    for graph, node in index.items():
        tree = by_id.get(graph)
        if tree is None:
            continue
        kind = kind_of(node, tree)
        for g in (tree.get("asc") or "(no ascendancy)", "(all ascendancies)" if tree.get("asc") else None, "(any)"):
            if g:
                for key in ((g, kind), (g, "any kind")):
                    for label, scope, derived in MODES:
                        out.setdefault(key, {}).setdefault(label, Counter())[node_state(node, scope, derived)] += 1
    return out


def print_tables(tables):
    """Coverage per ascendancy and per kind: states as all/partly/none/no-stats for each of MODES."""
    print("coverage by ascendancy and node kind (all modeled/partly/none/no stats): "
          + " -> ".join(m[0] for m in MODES))
    for (g, kind), by in sorted(tables.items(), key=lambda kv: (kv[0][0].startswith("("), kv[0][0] != "(any)",
                                                                kv[0])):
        cells = ["/".join(str(by[m[0]][s]) for s in STATES) for m in MODES]
        print(f"  {g} | {kind} | {sum(by['hit'].values())} nodes | " + " -> ".join(cells))


def derived_report(index, lines, flags, table):
    """Table counts, the hand-written stats it disagrees with, and the derivation made again."""
    t = table["templates"]
    conditional = sorted(s for s, ts in t.items() if any(derived_stats.split_flags(x)[3] for x in ts))
    single = sum(1 for s in t if table["occurrences"].get(s) == 1)
    print(f"derived table: {len(t)} templates ({len(t) - len(conditional)} unconditional, {len(conditional)} "
          f"with requires, {single} seen once); refused {len(table['refused'])} "
          f"{dict(Counter(r['reason'] for r in table['refused'].values()))}")
    for stat, r in sorted(table["refused"].items()):
        if r["reason"] == derived_stats.CONFLICT:
            print("  conflict", stat, json.dumps(r["evidence"]))
    kinds = {n["id"]: n["kind"] for n in lines["nodes"]}
    modeled = sorted(n["name"] for g, n in index.items()
                     if kinds.get(g) == "keystone" and any(st in t for st, _ in n["stats"]))
    print(f"keystones modeled ({len(modeled)}, rows exist; applied only where the engine reads the row name):",
          ", ".join(modeled))
    for stat, r in sorted(table["refused"].items(), key=lambda kv: kv[1]["evidence"].get("name", "")
                          if isinstance(kv[1]["evidence"], dict) else ""):
        if r["reason"] == derived_stats.KEYSTONE:
            print("  keystone refused", derived_stats.keystone_detail(stat))
    differs = 0
    for stat, ts in sorted(t.items()):
        if stat in passives.all_templates():
            mine = sorted(map(str, (passives.comparable(r) for r in passives.make_rows(stat, 7, "x"))))
            derived = sorted(map(str, (passives.comparable(r) for r in derived_stats.rows(stat, ts, 7, "x"))))
            if mine != derived:
                differs += 1
                names = sorted({x["name"] for x in ts} - {r["name"] for r in passives.make_rows(stat, 7, "x")})
                print(f"  hand-written differs from derived: {stat}, derived adds {names}")
    print(f"  hand-written stats seen on the tree: {sum(1 for s in t if s in passives.all_templates())} derived, "
          f"{differs} differ")
    fresh = derived_stats.build_table(derived_stats.derive(index, lines, flags), table["source"])
    print("  committed table", "equals" if fresh == table else "DIFFERS FROM", "the derivation from these inputs")
    return fresh == table


def asc_scenarios(path, index, flags):
    """PoB scenarios with an ascendancy selected (run_asc.py). Every node PoB includes in its calculation must have
    each derived row among the mods PoB applies; nodes it leaves out (Master at Arms weapon options, which a
    selection enables) are counted; with another ascendancy selected PoB must include none. Returns (counts, problems)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    out, problems = Counter(), []
    for sc in data["wrong_ascendancy"]:
        out["wrong-ascendancy scenarios"] += 1
        problems += [(sc["selected"], n["id"], n["name"], "in PoB's calculation under another ascendancy")
                     for n in sc["nodes"] if n["in_calc"]]
    for sc in data["scenarios"]:
        if not sc["nodes"]:
            continue
        out["scenarios"] += 1
        for n in sc["nodes"]:
            out["nodes"] += 1
            if n["id"] not in index:
                out["not in client"] += 1
            elif not n["in_calc"]:
                out["not in PoB's calculation (selection-gated)"] += 1
            else:
                got = []
                for m in n["mods"]:
                    try:
                        got.append(passives.comparable(derived_stats.pob_row(m, flags)))
                    except ValueError:
                        pass
                for row in passives.node_modifiers(index, [n["id"]])["rows"]:
                    want = passives.comparable(row)
                    if want in got:
                        got.remove(want)
                        out["rows found in PoB's mod list"] += 1
                    else:
                        problems.append((sc["ascendancy"], n["id"], n["name"], f"{row['stat']} {row['name']} absent"))
    return out, problems


def uncompared(verified):
    """Modeled (stat, name) templates never matched on a PoB node."""
    return sorted({(st, t[0]) for st, ts in passives.all_templates().items() for t in ts} - verified)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    add_input_args(ap)
    ap.add_argument("--pob", type=Path, help="pob_nodes.json")
    ap.add_argument("--pob-lines", type=Path, help="pob_lines.json: PoB's parse per sd line (replaces --pob)")
    ap.add_argument("--pob-flags", type=Path, help="pob_flags.json (default: next to --pob)")
    ap.add_argument("--pob-asc", type=Path, help="pob_asc.json: PoB scenarios with an ascendancy selected")
    ap.add_argument("--allow-drift", action="store_true",
                    help="do not fail on value or stat drift (client newer than PoB)")
    ap.add_argument("--allow-uncompared", action="store_true",
                    help="do not fail when a modeled stat was never compared with PoB")
    ap.add_argument("--top", type=int, default=15)
    ap.add_argument("--show", type=int, default=10, help="mismatch examples to print")
    args = ap.parse_args(argv)
    index, label = read_index(args, ap)
    print(label)
    print("records digest", content_hash([index[g] for g in sorted(index)]))
    for label, scope, derived in MODES:
        nodes, stats, state, groups = coverage(index, scope, derived)
        print(f"scope {label}: nodes", len(index), dict(state))
        print("  modeled stat occurrences by table", dict(groups))
        print("  coverage by reason (nodes with the reason, stat occurrences)")
        for reason, n in stats.most_common(args.top):
            print(f"    {reason}: {nodes[reason]} nodes, {n} stats")
    source = args.pob_lines or args.pob
    if not source:
        return 0
    pob = json.loads(source.read_text(encoding="utf-8"))
    flags = json.loads((args.pob_flags or source.with_name("pob_flags.json")).read_text(encoding="utf-8"))
    fail = False
    if args.pob_lines:
        print_tables(tables_by_group(index, pob))
        fail |= not derived_report(index, pob, flags, derived_stats.table())
        pob = pob_from_lines(pob)
    print("PoB", pob["pob_version"], "tree", pob["tree_version"])
    result, problems, missing, verified, extras = compare(index, pob, flags)
    for key, n in sorted(result.items()):
        print(f"  {key}: {n}")
    print("  missing from PoB tree by node id prefix:", dict(missing.most_common()))
    skipped = uncompared(verified)
    print(f"  modeled stat templates compared: {len(verified)}, never compared: {len(skipped)}")
    for st, name in skipped:
        print("    never compared", st, name)
    by_stat = {}
    for _, stat, name, ok in extras:
        by_stat.setdefault((stat, name, ok), 0)
        by_stat[stat, name, ok] += 1
    print("  PoB extra mods (stat, mod, allowlisted): count")
    for (stat, name, ok), n in sorted(by_stat.items()):
        print(f"    {stat} {name} {'allowed' if ok else 'NOT ALLOWED'}: {n}")
    for p in problems[:args.show]:
        print("  mismatch", *p)
    if args.pob_asc:
        counts, asc_problems = asc_scenarios(args.pob_asc, index, flags)
        print("PoB ascendancy scenarios:", dict(counts), f"{len(asc_problems)} problems")
        for p in asc_problems[:args.show]:
            print("  asc mismatch", *p)
        fail |= bool(asc_problems)
    fatal = [p for p in problems if not (args.allow_drift and p[2].startswith("drift:"))]
    bad_extra = any(not e[3] for e in extras)
    return 1 if fail or fatal or bad_extra or (skipped and not args.allow_uncompared) else 0


if __name__ == "__main__":
    sys.exit(main())
