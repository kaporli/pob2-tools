"""Compare the engine's switchable passive nodes with PoB (oracle only), issue #289.

Engine side: the client's class and ascendancy node options (`catalog.passives` schema /3), read from the client
(--install, --tools, --passives-hash) or from the saved excerpt (--excerpt, --excerpt-hash). PoB side: the saved results
(--pob-results) or a fresh run (--pob-root, --pob2-mcp, optionally --save-pob). Writes nothing else.

Checks, all of which must hold for exit code 0:
 * option: for every node and class in both PoB's tree and the client, the option PoB reads is the node the client names
   (graph id and name);
 * mods: the unconditional rows the engine reads from the allocated node equal PoB's mods of that node in a spec of the
   class (name, type, value; a minion row is a PoB MinionModifier);
 * default: a class with no option for a node reads the same rows as the default node;
 * calc: PoB's energy shield recharge rate of a spec holding node 17973 moves by the rate the engine's rows give, for the
   classes in --calc (a Witch gets Living Death instead of +12% recharge rate).
Pairs only one side has (a client newer than the PoB tree) are counted and listed, not failures.
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

from pob2opt.catalog import passives
from pob2opt.domain.identity import content_hash

ROOT = Path(__file__).resolve().parent
# (class, node, PoB output, engine row name, tolerance): the output of a spec with the node against one without it
# moves by the INC the engine reads. PoB rounds the recharge to one decimal and the energy shield to a whole number.
CALC = [(c, 17973, "EnergyShieldRecharge", "EnergyShieldRecharge", 0.1)
        for c in ("Witch", "Sorceress", "Shadow", "Duelist", "Druid", "Ranger")]
CALC += [("Druid", n, "EnergyShield", "EnergyShield", 1) for n in (44951, 58651, 5777)]
CALC += [("Witch", 44951, "EnergyShield", "EnergyShield", 1), ("Sorceress", 44951, "EnergyShield", "EnergyShield", 1)]
ES_ITEM = {"slot": "Body Armour",
           "text": "\n".join(["Rarity: Rare", "Parity Robe", "Silk Robe", "Quality: 0", "Item Level: 60", "Implicits: 0"])}


def engine_index(args):
    if args.excerpt:
        snap = json.loads(args.excerpt.read_text(encoding="utf-8"))
        return passives.load(snap, args.excerpt_hash), snap["sources"]["steam_build"]
    snap = passives.capture(args.install.resolve(), args.tools.resolve(), overrides=True)
    return passives.load(snap, args.passives_hash), snap["sources"]["steam_build"]


def make_excerpt(args):
    """The nodes the options name and every stat they read, as a loadable /3 snapshot (public: no client files)."""
    snap = passives.capture(args.install.resolve(), args.tools.resolve(), overrides=True)
    if content_hash(snap) != args.passives_hash:
        raise SystemExit("passives hash differs from --passives-hash")
    o = snap["overrides"]
    keep = {x[k] for kind in ("class", "ascendancy") for x in o[kind] for k in ("node", "to")}
    nodes = [n for n in snap["nodes"] if n["graph_id"] in keep]
    stats = {s for n in nodes for s, _ in n["stats"]}
    out = {"schema": snap["schema"],
           "sources": {"steam_build": snap["sources"]["steam_build"], "excerpt": "nodes named by the node options"},
           "nodes": nodes, "stat_text": {s: t for s, t in snap["stat_text"].items() if s in stats}, "overrides": o}
    args.save_excerpt.write_text(json.dumps(out, sort_keys=True, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("excerpt hash", content_hash(out), f"({len(nodes)} nodes)")


def variants(index, pob_classes):
    """Per class one spec holding every switchable node; the Witch also with the Abyssal Lich ascendancy."""
    nodes = sorted({n for d in index.overrides["class"].values() for n in d}
                   | {n for d in index.overrides["ascendancy"].values() for n in d})
    out = [{"name": f"all:{c}", "class": c, "nodes": nodes} for c in sorted(pob_classes)]
    out.append({"name": "all:Witch+Abyssal Lich", "class": "Witch", "ascendancy": "Abyssal Lich", "nodes": nodes})
    for c, n, *_ in CALC:
        out.append({"name": f"calc:{c}:none", "class": c, "nodes": [], "item": ES_ITEM})
        out.append({"name": f"calc:{c}:{n}", "class": c, "nodes": [n], "item": ES_ITEM})
    return out


def run_pob(inputs, pob2_mcp, pob_root):
    sys.path.insert(0, str(pob2_mcp))
    from pob2mcp.engine import Pob2Engine
    engine = Pob2Engine(str(pob_root))
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp, "in.json"), Path(tmp, "out.json")
        src.write_text(json.dumps({"variants": inputs}), encoding="utf-8")
        runner = (ROOT / "pob_switchable_runner.lua").as_posix()
        engine.eval_lua(f'SWITCH_IN="{src.as_posix()}" SWITCH_OUT="{dst.as_posix()}" dofile("{runner}")')
        return json.loads(dst.read_text(encoding="utf-8"))


def rows_of(index, node, character, ascendancy):
    out = passives.node_modifiers(index, [node], character=character, ascendancy=ascendancy)
    return [r for r in out["rows"] if not r.get("unapplied") and r["kind"] in ("INC", "MORE", "BASE")
            and not r.get("scale") and not r.get("weapon_class")]


def key(name, kind, value, minion):
    return (name, kind, value, bool(minion))


def compare_mods(index, node, character, ascendancy, theirs):
    """(problems, matched, pob mods the engine does not model) for one allocated node."""
    # A set: one PoB mod can be two engine rows (an attack and a cast speed row). PoB drops a mod of value 0.
    want = {key(r["name"], r["kind"], r["value"], bool(r["requires"]))
            for r in rows_of(index, node, character, ascendancy) if r["requires"] in ((), ("for Minions",)) and r["value"]}
    have = [key(m["name"], m["type"], m["value"], m["minion"]) for m in theirs["mods"]]
    left, problems = list(have), []
    for w in want:
        if w in left:
            left.remove(w)
        else:
            problems.append(("engine row PoB lacks", node, character, w))
    return problems, len(want) - len(problems), left


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", type=Path)
    ap.add_argument("--tools", type=Path)
    ap.add_argument("--passives-hash")
    ap.add_argument("--excerpt", type=Path)
    ap.add_argument("--excerpt-hash")
    ap.add_argument("--save-excerpt", type=Path, help="write the public excerpt (needs --install, --tools)")
    ap.add_argument("--pob-results", type=Path, help="saved PoB results (replay)")
    ap.add_argument("--pob-root", type=Path, help="PoB checkout to run (needs --pob2-mcp)")
    ap.add_argument("--pob2-mcp", type=Path)
    ap.add_argument("--save-pob", type=Path)
    ap.add_argument("--json", type=Path, help="write the compared rows")
    args = ap.parse_args(argv)
    if args.save_excerpt:
        make_excerpt(args)
        return 0
    if not (args.excerpt or (args.install and args.tools and args.passives_hash)):
        ap.error("give --excerpt and --excerpt-hash, or --install, --tools and --passives-hash")
    index, build = engine_index(args)
    ov = index.overrides
    print("client build", build, "class options", {c: len(d) for c, d in ov["class"].items() if d},
          "ascendancy options", {c: len(d) for c, d in ov["ascendancy"].items() if d})
    if args.pob_results:
        pob = json.loads(args.pob_results.read_text(encoding="utf-8"))
    elif args.pob_root and args.pob2_mcp:
        classes = [c for c in ov["class"]]
        pob = run_pob(variants(index, classes), args.pob2_mcp, args.pob_root)
        if args.save_pob:
            args.save_pob.write_text(json.dumps(pob, sort_keys=True, indent=1) + "\n", encoding="utf-8", newline="\n")
    else:
        ap.error("give --pob-results, or --pob-root and --pob2-mcp")
    for r in pob["results"]:
        if "skipped" in r:
            print("skipped", r["name"], r["skipped"])
    bad = [r for r in pob["results"] if "error" in r]
    for r in bad:
        print("PoB error", r["name"], r["error"])
    results = {r["name"]: r for r in pob["results"] if "error" not in r and "skipped" not in r}
    problems, notes, rows = [], [], []

    # option identity
    asc_name = {}
    for r in pob["results"]:
        if r.get("ascendancy"):
            asc_name["Abyssal Lich"] = r["ascendancy"]["internalId"]
    theirs_pairs, matched_pairs = set(), 0
    for opt in pob["options"]:
        for k, o in opt["options"].items():
            if k in ov["class"]:
                kind, who = "class", k
            elif asc_name.get(k) in ov["ascendancy"]:
                kind, who = "ascendancy", asc_name[k]
            else:
                notes.append(f"PoB option key {k!r} not in the client (node {opt['id']})")
                continue
            theirs_pairs.add((kind, who, opt["id"]))
            to = ov[kind][who].get(opt["id"])
            if to is None:
                notes.append(f"PoB has {kind} {who} node {opt['id']}, the client has no option")
            elif to != o["id"] or index[to]["name"] != o["name"]:
                problems.append(("option differs", opt["id"], who, (to, index[to]["name"]), (o["id"], o["name"])))
            else:
                matched_pairs += 1
    ours = {(kind, who, n) for kind in ("class", "ascendancy") for who, d in ov[kind].items() for n in d}
    only_client = sorted(ours - theirs_pairs)
    by = {}
    for kind, who, n in only_client:
        by[who] = by.get(who, 0) + 1
    print(f"options: {matched_pairs} equal; client-only {len(only_client)} {by} (client newer than the PoB tree)")
    print(f"options: PoB-only {sum(1 for n in notes if 'has no option' in n or 'no option' in n)}")

    # mods per allocated node
    compared = unmodeled = defaults = diverging = 0
    for name, res in sorted(results.items()):
        if not name.startswith("all:"):
            continue
        character = name[4:].split("+")[0]
        ascendancy = asc_name["Abyssal Lich"] if "+" in name else None
        for sid, theirs in res["nodes"].items():
            node = int(sid)
            if node not in index:
                continue
            chain = [("class", character)] + ([("ascendancy", ascendancy)] if ascendancy else [])
            ours_src = next(((k, w) for k, w in chain if node in ov[k][w]), None)
            pob_src = next(((k, w) for k, w in chain if (k, w, node) in theirs_pairs), None)
            if ours_src != pob_src:
                diverging += 1
                continue
            switched = ours_src is not None
            p, ok, left = compare_mods(index, node, character, ascendancy, theirs)
            problems += p
            compared += ok
            unmodeled += len(left)
            defaults += 0 if switched else 1
            rows.append({"variant": name, "node": node, "switched": switched, "name": theirs["name"], "rows": ok,
                         "pob_mods_not_read": len(left)})
    print(f"mods: {compared} engine rows equal PoB's, over {len(rows)} (class, node) cases "
          f"({sum(1 for r in rows if r['switched'])} switched, {defaults} default); PoB mods the engine does not read: {unmodeled}; "
          f"skipped, only one side has the option: {diverging}")

    # calc: the output moves as the engine's rows say
    for c, n, field, name, tol in CALC:
        none, one = results.get(f"calc:{c}:none"), results.get(f"calc:{c}:{n}")
        if not none or not one:
            continue
        base, got = none["out"][field], one["out"][field]

        def inc(character):
            read = passives.node_modifiers(index, [n], character=character)["rows"]   # also rows no consumer applies yet
            return sum(r["value"] for r in read if r["name"] == name and r["kind"] == "INC" and not r["requires"])
        want = base * (100 + inc(c)) / 100
        ok = abs(got - want) <= tol
        unswitched = base * (100 + inc(None)) / 100
        print(f"calc {c} node {n} {field}: {base:g} -> {got:g}; engine +{inc(c)}% -> {want:g} {'ok' if ok else 'MISMATCH'}"
              f"; default reading +{inc(None)}% -> {unswitched:g}")
        rows.append({"variant": f"calc:{c}", "node": n, "field": field, "base": base, "pob": got, "engine": want,
                     "default_reading": unswitched, "ok": ok})
        if not ok:
            problems.append(("calc differs", n, c, got, want))
    # The faster start of Rapid Recharge: a Witch reads Living Death, which has no such stat; PoB's delay stays the baseline.
    none, one = results.get("calc:Witch:none"), results.get(f"calc:Witch:{17973}")
    if none and one:
        stats = [x[0] for x in index[passives.resolve_node(index, 17973, "Witch")]["stats"]]
        ok = "energy_shield_delay_-%" not in stats and none["out"]["EnergyShieldRechargeDelay"] == one["out"]["EnergyShieldRechargeDelay"]
        print(f"calc Witch node 17973 EnergyShieldRechargeDelay: {none['out']['EnergyShieldRechargeDelay']:g} -> "
              f"{one['out']['EnergyShieldRechargeDelay']:g}; engine reads no delay stat: {'ok' if ok else 'MISMATCH'}")
        if not ok:
            problems.append(("delay differs", 17973, "Witch"))
    for n in notes:
        print("note", n)
    for p in problems[:20]:
        print("PROBLEM", *p)
    if args.json:
        args.json.write_text(json.dumps(rows, sort_keys=True, indent=1) + "\n", encoding="utf-8", newline="\n")
    print("problems", len(problems))
    return 1 if problems or bad else 0


if __name__ == "__main__":
    sys.exit(main())
