"""Audit ordinary passive topology. Counts are structural, before build legality."""
from __future__ import annotations

import argparse
from collections import deque
import json
from pathlib import Path
import sys


def count_subtrees(graph, root, budget):
    """Count connected sets in one BFS spanning tree. The root is free.

    Dropping non-tree edges can only lose sets. One coefficient per size
    counts each retained set once, independent of the order of allocation.
    """
    if budget < 0:
        raise ValueError("Negative point budget")
    children = {root: []}
    depth = {root: 0}
    queue = deque([root])
    while queue:
        node = queue.popleft()
        if depth[node] == budget:
            continue
        for nxt in sorted(graph[node]):
            if nxt in children or nxt not in graph:
                continue
            children[node].append(nxt)
            children[nxt] = []
            depth[nxt] = depth[node] + 1
            queue.append(nxt)
    counts = {}
    for node in reversed(children):
        ways = [0] * (budget + 1)
        ways[int(node != root)] = 1
        for child in children[node]:
            merged = ways.copy()  # Omit this entire branch.
            branch = counts.pop(child)
            for i, count in enumerate(ways):
                if count:
                    for j in range(1, budget - i + 1):
                        merged[i + j] += count * branch[j]
            ways = merged
        counts[node] = ways
    return len(children) - 1, counts[root]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xml", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    xml = args.xml.read_text(encoding="utf-8-sig")
    out = args.out.resolve()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pob2-mcp"))
    from pob2mcp.engine import Pob2Engine

    with Pob2Engine() as engine:
        engine.eval_lua("print = function() end")
        engine.call("load_build_xml", {"xml": xml})
        state = engine.call("legality_state")
        rows = engine.eval_lua("""
            local rows = {}
            for id,n in pairs(build.spec.nodes) do
                if (n.type=="ClassStart" or n.type=="Normal" or n.type=="Notable")
                  and not n.ascendancyName and not n.isMultipleChoiceOption
                  and not n.isMultipleChoiceVariant and not n.isMultipleChoice then
                    local links, path = {}, {}
                    for _,a in pairs(n.linked or {}) do table.insert(links,a.id) end
                    for _,a in ipairs(n.path or {}) do table.insert(path,1,a.id) end
                    table.insert(rows,{id=id,kind=n.type,name=n.dn,links=links,path=path})
                end
            end
            return rows
        """)
    root = state["classStartNode"]
    graph = {r["id"]: r["links"] for r in rows if r["kind"] != "ClassStart" or r["id"] == root}
    reachable, counts = count_subtrees(graph, root, state["pointsUsed"])
    paths = sorted((dict(id=r["id"], name=r["name"], path=r["path"]) for r in rows
                    if r["kind"] == "Notable" and r["path"]), key=lambda r: (len(r["path"]), r["id"]))
    report = dict(tree=state["treeVersion"], root=root, points=state["pointsUsed"],
                  reachable_in_budget=reachable, spanning_tree_counts_by_points=counts,
                  unallocated_notable_paths_from_build=paths)
    with out.open("x", encoding="utf-8") as f:
        json.dump(report, f, indent=2)


if __name__ == "__main__":
    main()
