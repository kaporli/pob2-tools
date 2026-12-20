"""Project every passive node and compare modeled rows with PoB's own parse.

Input is the client (--install, --tools) or a public excerpt (--excerpt). With
--pob the modeled rows of each node are checked against PoB's modifiers. --pob-lines (dump_pob_lines.py)
replaces --pob and adds coverage per ascendancy and per node kind (docs/specs/ascendancy.md). The rows are the client
lexicon's (docs/specs/passives.md): from the client, or with --excerpt from --client-stats (client_stats.py --out).
The scopes "hit" and "all" are the old hand tables, shown for comparison; "lexicon" is what the engine reads.
--pob-asc checks PoB scenarios with an ascendancy selected.
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import pob_oracle
import pob_stat_table
from pob2opt.catalog import client_stats, passives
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
    ap.add_argument("--excerpt", type=Path, help="passives.json instead of the client (needs --client-stats)")
    ap.add_argument("--client-stats", type=Path, help="client_stats.py --out snapshot: the stat text for --excerpt")


def excerpt_index(path, stats_path, only=None):
    """A PassiveIndex from a passives.json excerpt and a client stats snapshot (the lexicon's input)."""
    index = passives.PassiveIndex(passives.project_passives(excerpt_tables(path)))
    data = client_stats.load(json.loads(Path(stats_path).read_text(encoding="utf-8")))
    wanted = {s for n in index.values() for s, _ in n["stats"]}
    index.derived = passives.derive_all({s: {"row": data["stats"].get(s), "entry": data["text"].get(s)}
                                         for s in wanted}, only)
    return index


def read_index(args, ap, only=None):
    """(passive index, label) from the client or an excerpt. only: pin the stat set (see passives.load)."""
    if args.excerpt:
        if not args.client_stats:
            ap.error("--excerpt needs --client-stats (the stat text the lexicon reads)")
        return excerpt_index(args.excerpt, args.client_stats, only), "excerpt (no client build)"
    if args.install and args.tools:
        if not args.passives_hash:
            ap.error("--passives-hash is required with --install")
        snapshot = passives.capture(args.install.resolve(), args.tools.resolve())
        return (passives.load(snapshot, args.passives_hash, only),
                f"steam build {snapshot['sources']['steam_build']}")
    ap.error("give --excerpt or both --install and --tools")


def pob_from_lines(lines):
    """The pob_nodes.json shape (mods per node, in sd order) from a per-line dump."""
    return {"pob_version": lines["pob_version"], "tree_version": lines["tree_version"],
            "nodes": [{"id": n["id"], "name": n["name"], "mods": [m for line in n["lines"] for m in line["mods"]]}
                      for n in lines["nodes"]]}


def group(row):
    """Which table a row belongs to: hit, defence or weapon-class."""
    return "weapon-class" if row.get("weapon_class") else "defence" if row["name"] in passives.DEFENCE_NAMES else "hit"


# (label, what is read): the old typed-hit/4 hand table, the old hand tables with defence and weapon-class stats,
# and the client lexicon (the engine's source).
MODES = (("hit", "hit"), ("all", "all"), ("lexicon", "lexicon"))


def usable(row):
    """Whether a lexicon row can reach a consumer: named, unconditional, a modifier kind, no weapon class, no scale."""
    return not (row.get("requires") or row.get("unapplied") or row.get("weapon_class") or row.get("scale")
                or row["kind"] not in ("INC", "MORE", "BASE"))


def lexicon_reason(index, stat):
    """Why the lexicon's rows for a stat do not apply, or "" when every row can reach a consumer."""
    r = index.derived.get(stat)
    if r is None or not r["templates"]:
        return (r or {}).get("reason", passives.NO_STAT_TEXT)
    rows = client_stats.rows(stat, 1, "x", r)
    for row in rows:
        if row.get("requires"):
            return "condition (requires)"
        if row.get("unapplied"):
            return row["unapplied"]
        if row["kind"] == "FLAG":
            return "flag"
        if row.get("weapon_class"):
            return "weapon class"
        if row.get("scale"):
            return "value scale"
        if row["kind"] not in ("INC", "MORE", "BASE"):
            return "kind not a modifier"
    return ""


def reason(index, stat, mode):
    """Reason a stat is not modeled in a mode, or "" when modeled."""
    if mode == "lexicon":
        return lexicon_reason(index, stat)
    return pob_stat_table.classify(stat, mode)


def coverage(index, mode="all"):
    """(nodes by reason, stat occurrences by reason, node state, modeled stat occurrences by table)."""
    nodes, stats, state, groups = Counter(), Counter(), Counter(), Counter()
    for graph, node in index.items():
        reasons = set()
        for stat, _ in node["stats"]:
            why = reason(index, stat, mode) or "modeled"
            stats[why] += 1
            reasons.add(why)
            if why == "modeled":
                r = index.derived.get(stat)
                rows = (client_stats.rows(stat, 1, "x", r) if mode == "lexicon" else
                        pob_stat_table.make_rows(stat, 1, "x", mode))
                groups[group(rows[0])] += 1
        for why in reasons:
            nodes[why] += 1
        state["no stats" if not node["stats"] else "all modeled" if reasons == {"modeled"}
              else "none modeled" if "modeled" not in reasons else "partly modeled"] += 1
    return nodes, stats, state, groups


# PoB mods that come with a modeled stat line and are deliberately not modeled.
EXTRA_OK = {
    "skill_speed_+%": {"WarcrySpeed", "TotemPlacementSpeed"},
    "base_all_attributes": {"All"},
    "additional_all_attributes": {"All"},
    # "Attributes" in the text names all three; the lexicon gives Str, Dex and Int rows, PoB one `All` alias mod.
    "all_attributes_+%": {"All"},
    "gemling_all_attributes_+%_final": {"All"},
    "base_strength_and_dexterity": {"StrDex"},
    "base_strength_and_intelligence": {"StrInt"},
    "base_dexterity_and_intelligence": {"DexInt"},
    # Node 50062: ArmourDefense 20 comes from `defend_with_%_of_armour_while_not_on_low_energy_shield` (120),
    # a stat that is refused; its value only coincides with the energy shield line.
    "maximum_energy_shield_+%": {"ArmourDefense"},
    # Node 17725: PoB gives the unparsed Freeze Buildup line the mods of the next line.
    "penetrate_elemental_resistance_%_while_shapeshifted": {"ElementalPenetration"},
}


def comparable_rows(rows):
    """The rows PoB's parse can be compared with: unconditional, named by a modifier kind (a weapon class is a flag)."""
    return [r for r in rows if not (r.get("requires") or r.get("unapplied") or r.get("scale"))
            and r["kind"] in ("INC", "MORE", "BASE")]


def equals(theirs, want):
    """Whether a PoB row equals a client row. The one permitted difference is PoB's `Hit` tag: the game text does not
    say "Hit" for a weapon class or a hit-scoped stat, so a row without the tag equals a PoB row with it."""
    if theirs == want:
        return True
    tags = tuple(t for t in theirs["tags_required"] if t != "Hit")
    return "Hit" not in want["tags_required"] and {**theirs, "tags_required": tags} == want


def modeled(index, stat):
    """Whether every lexicon row of a stat is comparable with PoB's."""
    r = index.derived.get(stat)
    return bool(r and r["templates"]) and len(comparable_rows(client_stats.rows(stat, 1, "x", r))) == len(r["templates"])


def compare(index, pob, flags):
    """Return (counts, problems, missing-by-prefix, verified (stat, name) pairs, extras)."""
    by_id = {n["id"]: n for n in pob["nodes"]}
    out, missing, verified = Counter(), Counter(), set()
    problems, extras = [], []
    for graph, node in sorted(index.items()):
        expected = comparable_rows(passives.node_modifiers(index, [graph])["rows"])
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
                found.append((pob_oracle.comparable(pob_oracle.pob_mod_row(mod, flags)), mod))
            except ValueError:
                refused.append(mod)
        bad = []
        for row in expected:
            want = pob_oracle.comparable(row)
            hit = next((f for f in found if equals(f[0], want)), None)
            if hit:
                found.remove(hit)
                verified.add((row["stat"], row["name"]))
                out[f"compared {group(row)} rows"] += 1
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
        other = {v for st, v in node["stats"] if not modeled(index, st)}
        for mod in [f[1] for f in found] + refused:
            stats = sorted({r["stat"] for r in expected if r["value"] == mod["value"]})
            if stats and mod["value"] not in other:
                ok = any(mod["name"] in EXTRA_OK.get(st, ()) for st in stats)
                extras.append((graph, stats[0], mod["name"], ok))
    return out, problems, missing, verified, extras


HIT_NAMES = frozenset(passives._DAMAGE) | {"CritChance", "CritMultiplier", "Accuracy", "Speed"}


def new_rows(index):
    """Unconditional named rows (no condition, name, weapon class or scale) of stats the hand table lacks, by the
    consumer that would apply them: {"stats", "rows", "hit", "defence", "defence MORE (not summed)", "weapon class",
    "scaled", "applied": [(stat, name, kind)]}. Counts are rows over all nodes."""
    hand = pob_stat_table.all_templates()
    out = Counter()
    seen = set()
    for graph in sorted(index):
        for r in passives.node_modifiers(index, [graph])["rows"]:
            if r["stat"] in hand or r["requires"] or r.get("unapplied") or r["kind"] not in ("INC", "MORE", "BASE"):
                continue
            seen.add(r["stat"])
            out["rows"] += 1
            if r.get("scale"):
                out["scaled"] += 1
            elif r.get("weapon_class"):
                out["weapon class"] += 1
            elif r["name"] in HIT_NAMES:
                out["hit"] += 1
            elif r["name"] in passives.DEFENCE_NAMES or r["name"] in ("Str", "Dex", "Int"):
                out["defence" if r["kind"] != "MORE" else "defence MORE (not summed)"] += 1
    out["stats"] = len(seen)
    return out


def kind_of(node, tree):
    """Node kind: start, small, notable or keystone (PoB's tree when given, else the client flags)."""
    if tree is not None:
        return {"ascstart": "start"}.get(tree["kind"], tree["kind"])
    return "keystone" if node.get("keystone") else "notable" if node.get("notable") else "small"


STATES = ("all modeled", "partly modeled", "none modeled", "no stats")


def node_state(index, node, mode):
    reasons = {reason(index, s, mode) or "modeled" for s, _ in node["stats"]}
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
                    for label, mode in MODES:
                        state = node_state(index, node, mode)
                        c = out.setdefault(key, {}).setdefault(label, Counter())
                        c[state] += 1
    return out


def print_tables(tables):
    """Coverage per ascendancy and per kind: states as all/partly/none/no-stats for each of MODES."""
    print("coverage by ascendancy and node kind (all modeled/partly/none/no stats): " + " -> ".join(m[0] for m in MODES))
    for (g, kind), by in sorted(tables.items(), key=lambda kv: (kv[0][0].startswith("("), kv[0][0] != "(any)",
                                                                kv[0])):
        cells = ["/".join(str(by[m[0]][s]) for s in STATES) for m in MODES]
        print(f"  {g} | {kind} | {sum(by['hit'].values())} nodes | " + " -> ".join(cells))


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
                        got.append(pob_oracle.comparable(pob_oracle.pob_row(m, flags)))
                    except ValueError:
                        pass
                for row in comparable_rows(passives.node_modifiers(index, [n["id"]])["rows"]):
                    want = pob_oracle.comparable(row)
                    hit = next((g for g in got if equals(g, want)), None)
                    if hit is not None:
                        got.remove(hit)
                        out["rows found in PoB's mod list"] += 1
                    else:
                        problems.append((sc["ascendancy"], n["id"], n["name"], f"{row['stat']} {row['name']} absent"))
    return out, problems


def uncompared(index, verified):
    """Modeled (stat, name) templates of the tree's stats never matched on a PoB node."""
    stats = {s for n in index.values() for s, _ in n["stats"]}
    return sorted({(st, r["name"]) for st in stats if modeled(index, st)
                   for r in client_stats.rows(st, 1, "x", index.derived[st])} - verified)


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
    n = new_rows(index)
    print(f"unconditional named rows the hand table lacked: {n['rows']} rows of {n['stats']} stats; reach the hit: "
          f"{n['hit']}, the defences: {n['defence']} (MORE, listed as not summed: {n['defence MORE (not summed)']}); "
          f"weapon class (left unapplied): {n['weapon class']}; scaled (left unapplied): {n['scaled']}")
    for label, mode in MODES:
        nodes, stats, state, groups = coverage(index, mode)
        print(f"scope {label}: nodes", len(index), dict(state))
        print("  modeled stat occurrences by table", dict(groups))
        print("  coverage by reason (nodes with the reason, stat occurrences)")
        for why, n in stats.most_common(args.top):
            print(f"    {why}: {nodes[why]} nodes, {n} stats")
    source = args.pob_lines or args.pob
    if not source:
        return 0
    pob = json.loads(source.read_text(encoding="utf-8"))
    flags = json.loads((args.pob_flags or source.with_name("pob_flags.json")).read_text(encoding="utf-8"))
    fail = False
    if args.pob_lines:
        print_tables(tables_by_group(index, pob))
        pob = pob_from_lines(pob)
    print("PoB", pob["pob_version"], "tree", pob["tree_version"])
    result, problems, missing, verified, extras = compare(index, pob, flags)
    for key, n in sorted(result.items()):
        print(f"  {key}: {n}")
    print("  missing from PoB tree by node id prefix:", dict(missing.most_common()))
    skipped = uncompared(index, verified)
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
