# P09 reference candidate for p09-flicker-v2 (#89 item 3)

Part of #89. Result: a candidate reference, owner approval pending, unranked (coverage 71/118 = 0.6017, threshold 0.9). It is a G3M, model_estimate result, not an approved reference and not gameplay validated.

`reference.json` is written by `python scripts/p09_reference_run.py --out-dir docs/evidence/P09-REF` (PYTHONPATH `pob2-optimizer;scripts`; Steam build 27491293 client, tools `client-v1`, passives v3, round3, charges snapshot `e0faffe6...9c9a`). The importer is `scripts/p09_seed_import.py` (dev tool; no engine code). `passives.nodes` and each item's `mods` list the mapping.

- Build hash `3ec1932b3596afba64746d553eb718942b2323d2de500a9f0c07876a6a6dc463`. Skill `FlickerStrikePlayer` level 20, 1 of 5 supports in the support catalog, `ChargeMethod("pob-community-v2", 5)` (the maximum; 5 is above the client base 3, noted, not checked). One mapped mod (Gloves, evasion more) was dropped after the scorer refused it.
- Mapping: 117 of 126 passive nodes (stand-ins are effect-equivalent, positions and connectivity unchecked), 55 of 79 worn item lines. Flasks, charms, jewels and the swap weapon are not scored. Reasons are in the file.
- Benchmark `flicker_sustained_v1` (`scripts/p09_flicker_benchmark.py`, timed replay, v1 enemy armour 8063, evasion 1175, resistance 50/50/50/0): sustained 14003 DPS (24 uses in [0, 120) s, 1,680,360 damage), burst 14003 DPS (1 use in [0, 5) s, 70,015). Result hash `e0b282aee980868a301b72447feb2010d902dff9e79ecf77f00f96b43b77b8ea`, score digest `327ff0449f13a58e7367ba7c94fb1a4b719a2b5d9ac18593037e8d3e290d8bc2`. Flicker Strike alone back to back, no Whirling Assault or Charged Staff, unlimited mana, uses land at action end (a use ending after 120 s is not counted).
- Workloads in contact mode: model-tier diagnostics, NOT p09-flicker-v2 results. Boss open and boss phased pass; both clears fail (build dies, timeout). The build runs Chaos Inoculation, life 1.
- Diagnostic only: the same build with its basic attack, passives v3, round3, mana. Coverage 3/5, not ranked; all four workloads fail.
