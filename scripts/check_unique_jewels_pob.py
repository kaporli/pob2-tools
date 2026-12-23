"""Check only: the passives in the radius of every jewel socket (`combat.unique_jewels.radius` on the client's distance list) against
PoB 0.26.0 (2e216b1), which works them out from node positions.

    python scripts/check_unique_jewels_pob.py --install <PoE2 Steam dir> --tools <client tools> --mcp <pob2-mcp> --pob <PoB source>

Mastery icons (no stats, not in the client's lists), sockets and class starts are left out. Prints the sets that are equal, and for the
others how far the differing passives are from the edge of the radius.
"""
import argparse
import sys
import tempfile
from collections import Counter
from pathlib import Path

LUA = """local f=io.open("%s","w")
for id,node in pairs(build.spec.tree.nodes) do if node.nodesInRadius then for i=1,12 do
  local t={} for k in pairs(node.nodesInRadius[i] or {}) do t[#t+1]=k end f:write(id," ",i," ",table.concat(t,","),"\\n") end end end
f:close() return 1"""


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("--install", "--tools", "--mcp", "--pob"):
        ap.add_argument(name, type=Path, required=True)
    args = ap.parse_args(argv)
    from pob2opt.catalog import unique_jewels as catalog
    from pob2opt.combat import unique_jewels as uj
    from pob2opt.domain.identity import content_hash
    snap = catalog.capture(args.install.resolve(), args.tools.resolve())
    index = catalog.load(snap, content_hash(snap))
    sys.path.insert(0, str(args.mcp))
    from pob2mcp.engine import Pob2Engine
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp, "radius.txt")
        Pob2Engine(str(args.pob)).eval_lua(LUA % out.as_posix())
        rows = [line.split(" ") for line in out.read_text().splitlines()]
    fixed = [1000, 1150, 1300, 1500]  # its first four rows; the next eight are the rings in the client's order
    counts, edges = Counter(), []
    for socket, i, nodes in rows:
        socket, i = int(socket), int(i)
        if socket not in index.sockets:
            counts["socket the client does not list"] += 1
            continue
        low, high = uj.radius(index, {uj.BASE_RADIUS: fixed[i - 1]} if i <= 4 else {uj.RING: i - 4})
        at = {n: d for d, n in index.sockets[socket] if index.kinds[n] not in ("socket", "start")}
        mine = {n for n, d in at.items() if low <= d <= high}
        theirs = {int(n) for n in nodes.split(",") if n and index.kinds.get(int(n), "socket") not in ("socket", "start")}
        counts["equal" if mine == theirs else "different"] += 1
        edges += [min(abs(at.get(n, 1e9) - low), abs(at.get(n, 1e9) - high)) for n in mine ^ theirs]
    print(dict(counts), "passives that differ:", len(edges), "at most", round(max(edges, default=0), 1), "from the edge", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
