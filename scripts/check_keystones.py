"""Audit of the keystone catalog (#258), client data only.

Captures `catalog.keystones/1` twice (same digest), checks it against the pinned --keystones-hash and the pinned passives
snapshot (--passives-hash: same Steam build, every keystone is a passive node), loads it (the rule tables must match the
client definitions: a changed definition or a new keystone on the tree is refused as stale), and prints the counts and the
table. --markdown writes the table of docs/specs/keystones.md. The off-hand rule flags the legality checks read from the build
(`slotrules.OFF_HAND_KEYSTONES`, #276) must name a keystone node of the tree: its client id exists, its keyword popup id is the flag.
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

from pob2opt.catalog import keystones as K, passives, slotrules
from pob2opt.domain.identity import content_hash


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--keystones-hash", required=True)
    ap.add_argument("--passives-hash", required=True)
    ap.add_argument("--markdown", type=Path, help="write the keystone table here")
    args = ap.parse_args(argv)
    install, tools = args.install.resolve(), args.tools.resolve()
    snap = K.capture(install, tools)
    digest = content_hash(snap)
    print("keystones snapshot", digest, "steam build", snap["sources"]["steam_build"])
    if content_hash(K.capture(install, tools)) != digest:
        print("FAIL: two captures differ")
        return 1
    if digest != args.keystones_hash:
        print("FAIL: stale snapshot, expected", args.keystones_hash)
        return 1
    pas = passives.capture(install, tools)
    index = K.load(snap, digest)
    K.check_pairing(index, passives.load(pas, args.passives_hash), pas["sources"])
    for flag, (node_id, name) in slotrules.OFF_HAND_KEYSTONES.items():
        node = next((n for n in index.nodes.values() if n["id"] == node_id), None)
        if node is None or not node["on_tree"] or node["popup"] != flag or node["name"] != name:
            print(f"FAIL: off-hand flag {flag} does not name the keystone {node_id} ({name})")
            return 1
        print(f"off-hand flag {flag}: keystone {node['name']} ({node['graph_id']}) on the tree")
    rows = K.table(index)
    tree = [r for r in rows if index.nodes[r[0]]["on_tree"]]
    print(f"keystone nodes {len(rows)}; on the default tree {len(tree)}; off the tree with a keystone id "
          f"{sum(1 for r in rows if r[1].startswith(K.PREFIX)) - len(tree)}; other (atlas, league, map) "
          f"{sum(1 for r in rows if not r[1].startswith(K.PREFIX))}")
    print("tree keystones by status", dict(Counter(r[4] for r in tree)))
    print("all keystones by status", dict(Counter(r[4] for r in rows)))
    flags = Counter(f for r in tree for f in r[5])
    print("engine flags of the tree keystones", dict(sorted(flags.items())))
    print("refused by reason", dict(Counter(r[6] for r in rows if r[4] == "refused")))
    for g, i, name, stat, status, flags, reason in tree:
        print(f"{status:>8}  {g:>6}  {name:<26} {stat}  {','.join(flags)}  {reason}")
    print("records", content_hash([list(map(str, r)) for r in rows]))
    if args.markdown:
        lines = ["| Keystone | Stat | Status | Flags | Missing mechanic |", "|---|---|---|---|---|"]
        for g, i, name, stat, status, flags, reason in tree:
            lines.append(f"| {name} ({g}) | `{stat}` | {status} | {', '.join(flags) or '-'} | {reason or '-'} |")
        off = [r for r in rows if r not in tree]
        lines += ["", "Not on the default tree:", "", "| Node | Stat | Reason |", "|---|---|---|"]
        for g, i, name, stat, status, flags, reason in off:
            if i.startswith(K.PREFIX):
                lines.append(f"| {name} ({g}) | `{stat}` | {reason} |")
        lines.append(f"\n{sum(1 for r in off if not r[1].startswith(K.PREFIX))} atlas, league and map keystone nodes: {K.NOT_CHARACTER}.")
        args.markdown.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
