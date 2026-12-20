# Passive tree membership (#303)

The passives index holds all 10948 client `PassiveSkills` rows; the current tree is a subset. `catalog.passives/4` adds the on-tree set, the links and the class starts from the client's passive skill graph
(`docs/specs/passives.md`, "Passive tree"). Build 27491293.

| File | Content |
|---|---|
| `result.json` | Output of `scripts/check_passive_tree_pob.py`: counts, the differences with PoB's tree, starts |

## Reproduce

```powershell
$game = 'C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2'
$tools = "$env:LOCALAPPDATA\pob2-chayula-audit\client-v1"
$env:PYTHONPATH = 'pob2-optimizer;scripts'
python -m pob2opt.catalog.passives --install $game --tools $tools --tree
python scripts/check_passive_tree_pob.py --install $game --tools $tools --pob-tree <PoB>/src/TreeData/1_0/tree.json --out docs/evidence/P09/passive-tree/result.json
```

`/4` hash `726166121596ace5790deff685433873a33eaa8ba4fefe35e441f6434b784f62`. The default snapshots are unchanged: `/2` `ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a`, `/3` `efe2941bd80076e8fc940c7f62f3972e7d5ff227defc2de233778dcbd4adb4a5`.

## Counts

| Set | Nodes |
|---|---|
| Client `PassiveSkills` rows | 10948 |
| In `Metadata/PassiveSkillGraph.psg` | 5615 (all are rows) |
| Of unused ascendancies (Druid3, Duelist3, Marauder1 to 3, Ranger2, Shadow3, Templar1 to 3) | 170, left out |
| On tree (engine) | 5445 |
| PoB tree 1_0 nodes | 5443 |

PoB's set is inside the engine's. The two engine-only nodes are placeholders with no stat: `AscendancyWitch2Notable10` (`[DNT] Risen Flesh`, 53403) and `mastery_bleeding81` (no name, 63710). They are linked in the graph, so the client's
graph lists them; PoB's export leaves them out. They add nothing when allocated.

The 10 unused ascendancies are the ones PoB's tree also lacks (their names are `[DNT-UNUSED] ...`). The four off-tree rows named in the issue (graph ids 2936, 13407, 38493, 39369) are not in the graph, and none of the 46 rows
carrying `fishing_line_strength_+%` is on the tree.

## Connectivity

The graph gives links, so the connectivity check is available (`tree="connected"`). 6441 links; PoB's connections between the same nodes are equal (its two self links, 35653 and 38358, are dropped here; the other
differences name nodes of unused ascendancies). From the 6 roots every linked on-tree node is reachable (5403 nodes); the other 42 have no link: 5 extra jewel sockets and 37 quest, anointment and similar rows.
Class starts: Ranger and Huntress, Marauder and Warrior, Duelist and Mercenary, Templar and Druid, Witch and Sorceress, Shadow and Monk share a root each.
