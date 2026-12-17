# Passive routes for #150

Use [passives.py](../../pob2-optimizer/pob2opt/chayula/passives.py) on a
bounded induced graph. Map #148 kind and endpoint fields with TableMeta.
The caller supplies reachable free roots, lock policy, point types and
available choices. Omitting the cost column declares unit costs. Selecting a
cost column requires every row to provide one. Locked nodes still cost points.

enumerate_sets emits all connected assignments in this finite domain. Given
a base it retains only reachable assignments. Each refund costs one swap,
including refunds to change choices. A* finds a shortest legal sequence.
The number of moves equals twice the refund count plus the net allocation
change. The lower bound counts differing node-choice pairs. Temporary nodes
are possible. replay verifies intermediate states. Exhaustive search is
exponential. Restrict the input domain and refund budget for #154 and #163.
No final game legality, client parity or full-tree search is implied.

## Reproduction

From the repository with pob2-optimizer on PYTHONPATH run

~~~powershell
python scripts/chayula_dawn_projection.py $privatePoBJson
python -m pytest tests/unit/test_chayula_passives.py tests/unit/test_chayula_dawn.py -q
~~~

Compare the first output with benchmarks/chayula/inputs/regression/dawn-catalog.json.
The local #149 PoB 3d6df1a export matched its recorded hash and all 40 node
kinds and 39 induced edges. Only the small ID projection is kept. The test
uses 24491 as a free subgraph boundary, 26 fixed paid nodes and unit costs.
This is a route regression, with no assertion about a real class start or
the imported build. The attribute policy comes from dawn-topology.json.

All 302 tests passed. Path, diamond, cycle, trunk and disconnected fixtures
and 80 seeded graphs agreed with the independent subset oracle. Forty seeded
swap cases checked reachable sets and minimum refunds against breadth-first
search, including infeasible bases. The two branches cost 8 each, shared 4,
combined 12. Both intermediate stops and the separate Chaos allocation were
reachable. The forward and reverse 38-point swaps took one refund each.
Allocating first at the cap and disconnecting the trunk both failed.
