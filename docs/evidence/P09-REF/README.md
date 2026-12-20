# P09 reference attempt for p09-flicker-v2 (#89 item 3)

Part of #89. Result: no reference exists. Candidate reference, owner approval pending: not applicable, nothing to approve.

`reference.json` is written by `python scripts/p09_reference_run.py --out-dir docs/evidence/P09-REF` (PYTHONPATH `pob2-optimizer;scripts`; Steam build 27491293 client, tools `client-v1`). The importer is `scripts/p09_seed_import.py` (dev tool; reads the seed and client files, no engine code).

- Passives: 126 seed nodes, 117 mapped (79 same graph id and name, 25 of them attribute nodes with a choice; 30 same id and name with different stat values after a balance change; 8 stand-in nodes of the same name and lines), 9 unmapped with reasons.
- Gems: Flicker Strike (FlickerStrikePlayer, level 20) and 5 supports; 1 support is in the support catalog, 4 are not.
- Worn items: 55 of 79 mod lines mapped to client mod ids; the rest listed with reasons. Flasks, charms, jewels and the swap weapon (30 lines) are not scored. One mapped mod was removed after the scorer refused it.
- Main skill: the timed replay refuses Flicker Strike (ConsumesCharges tag) on all four workloads. No score, no workload result.
- Diagnostic only (not a reference): the same build with its basic attack, scored with passives v3, round3, mana. Coverage 3/5 against 9/10, not ranked. Chaos Inoculation leaves life 1; all four workloads fail (the build dies).
