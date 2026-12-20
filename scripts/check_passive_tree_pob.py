"""Compare the engine's on-tree passive set with PoB's tree (oracle only), issue #303.

Engine side: `catalog.passives` schema /4 captured from the client (--install, --tools). PoB side: the nodes of a
TreeData tree.json (--pob-tree). Prints the counts and every difference, with the client row of each; --out writes the
same as JSON. Exit code 0 when PoB's set is inside the engine's and the extra nodes are only the empty placeholders
named in EXPLAINED (no stat, no usable name); anything else is a failure.
"""
import argparse
import json
import sys
from pathlib import Path

from pob2opt.catalog import passives
from pob2opt.domain.identity import content_hash

# Graph nodes PoB leaves out: placeholder rows with no stat ("[DNT]" is the client's do-not-translate mark).
EXPLAINED = {53403: "AscendancyWitch2Notable10 ('[DNT] Risen Flesh', no stat)", 63710: "mastery_bleeding81 (no name, no stat)"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--pob-tree", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    snap = passives.capture(args.install.resolve(), args.tools.resolve(), tree=True)
    index = passives.load(snap, content_hash(snap))
    ours = set(index.tree.nodes)
    pob = {int(k) for k in json.loads(args.pob_tree.read_text(encoding="utf-8"))["nodes"]}
    only_ours, only_pob = sorted(ours - pob), sorted(pob - ours)
    detached = sorted(n for n in ours if index.tree.detached(n))
    out = {"steam_build": snap["sources"]["steam_build"], "passives_hash": content_hash(snap),
           "client_rows": len(index),
           "unused_ascendancies": snap["tree"]["unused_ascendancies"], "on_tree": len(ours), "pob_nodes": len(pob),
           "in_both": len(ours & pob), "only_engine": [[n, index[n]["id"], index[n]["name"], index[n]["stats"]] for n in only_ours],
           "only_pob": only_pob, "detached": len(detached), "edges": len(snap["tree"]["edges"]),
           "starts": snap["tree"]["starts"], "ascendancy_starts": len(snap["tree"]["ascendancy_starts"])}
    print(json.dumps(out, indent=1))
    if args.out:
        args.out.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    ok = not only_pob and set(only_ours) == set(EXPLAINED)
    print("OK" if ok else "DIFFERENCES NOT EXPLAINED", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
