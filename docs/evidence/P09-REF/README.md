# P09 reference candidate for p09-flicker-v2 (#89 item 3)

Since #388 the script starts in the standard mode. The numbers here need `--mode records`: `python scripts/p09_reference_run.py --mode records --out-dir docs/evidence/P09-REF`.

Part of #89. Two candidate references, both "candidate reference, owner approval pending", both unranked (coverage below the 0.9 threshold), both G3M, model_estimate, not gameplay validated. Which assumption set the owner approves, if either, is not decided here. Rerun for #305 with support catalog v4 (damage hash `0635adbb...`), passives v4 (the 1.0 tree), round3, Mage's Legacy, charges (`pob-community-v2`, 5 Power Charges), marks. `reference.json` is written by `python scripts/p09_reference_run.py --mode records --out-dir docs/evidence/P09-REF` (PYTHONPATH `pob2-optimizer;scripts`).

## Refusals asked for (`reference.json` `checks`)

* `tree="connected"` and `tree="on-tree"` both refuse the seed: 13 allocated nodes are not on the 1.0 passive tree (2416, 2496, 2936, 4513, 5339, 13407, 38537, 39369, 45702, 46197, 54983, 55621, 61333). So the run is without a tree check, as before. With those 13 removed, `connected` refuses two nodes of other ascendancies (1347 Monk3, 3987 Ranger1) and then 92 more of the remaining 102 as not joined to the Monk start on the 1.0 graph (the seed is a 0_5 allocation with stand-in nodes; the cause is unverified). The variants `set_a_tree_clean` and `set_b_tree_clean` score the 10 nodes that remain: not a usable build, recorded as a sensitivity only (coverage 0.6588 and 0.6824, sustained 6,564 and 15,422 DPS).
* Item quality (opt-in) refuses the whole build: body armour quality 22 is outside 0..20 ("the whole item is refused"). Quality in the seed: body armour 22, boots 20, helmet 20, weapon 20. The runs below set every item quality to 0 (no quality scored); with quality 0 the build scores under the quality scorer. The importer now reads `Quality:` from the item header.

## Results on flicker_sustained_v1 (Flicker Strike alone, 5 charges, benchmark enemy armour 8063, evasion 1175, resistance 50/50/50/0)

| | Set A: no declared conditions | Set B: declared conditions |
|---|---|---|
| Coverage | 25/41 = 0.6098 | 161/246 = 0.6545 |
| Ranked | no | no |
| Use time | 2.802 s | 2.0048 s (PoB 2.0026 s) |
| Sustained DPS (42 and 59 uses in [0, 120) s) | 36,933 | 139,546 |
| Burst DPS ([0, 5) s) | 21,105 | 113,529 |
| Damage per use | 105,530 | 283,824 |
| Result hash | `c79fdd4d17713f3ddea14bd924b451fd650bf6c1a7d61a1933b4c792dd62e80a` | `7efe6f8655566b8a26a64ff44f4e49f044781b2a4569f8d78792d0134fa36067` |
| Score digest | `09cef43fe985...` | `62f8ae03ef4c...` |
| Workloads (contact, model tier) | boss open pass (2.0 s), boss phased pass (2.0 s), clear dense fail (dies at 3.32 s, proxy 134.9 s), clear spread fail (dies at 3.0 s, proxy 101.5 s) | boss open pass, boss phased pass, clear dense fail (dies at 3.32 s, proxy 98.2 s), clear spread fail (dies at 3.0 s, proxy 75.2 s) |

Set A matches the #301 numbers (36,933 sustained; the v4 catalog now holds Close Combat II and Hit and Run, but without a declared distance or movement their rows stay unapplied). The result hash differs from #301 because the rule inputs and pins changed. The workload rows are model-tier diagnostics, NOT p09-flicker-v2 results; the build runs Chaos Inoculation, life 1. Same mapping as before (117 of 126 nodes, 63 of 79 worn lines; supports Perpetual Charge and Rakiata's Flow are still not in the catalog; the Gloves evasion MORE mod is dropped by the scorer).

## Set B assumptions (`set_b_assumptions` in reference.json)

Each is declared to the scorer by its client wording. None is a client fact about the seed.

| Declared | Basis |
|---|---|
| `while affected by a Herald` (tree 28835, 56847) | the seed carries Herald of Ice and Herald of Thunder; a Herald is assumed active |
| `while affected by Herald of Thunder`, `while affected by Herald of Ice` (tree 28044) | both gems are in the seed; the generic and the specific wording are declared separately. Herald of Ash is not in the seed, not declared |
| `while on Full Life` (tree 56453) | assumption; the seed has no life condition. Life is 1 under Chaos Inoculation |
| `if you've consumed a Power Charge in the past 8 seconds` (tree 3336, 30615, 36231) | the accepted charge method consumes the charges on every use, and a use takes under 8 s |
| `if you haven't dealt a Critical Hit Recently` (tree 17548) | asked for in the task. It does not hold in steady state (33 percent crit chance); the least consistent of the set |
| `after you have moved 10 metres` (Hit and Run, 40 percent more Speed) | the teleport is assumed to count as movement; the client has no such rule |
| distance 1 metre (Close Combat II) | assumption: a teleport strike lands at melee range. The seed's PoB config says 2 metres, which gives 18 percent more instead of 30 |
| Marked by WolfPounceMarkPlayer, 8 enemies within 6 metres (24 percent increased damage taken, cap 45) | the seed's Pounce group marks the target; 8 is the count PoB's row implies (24), not a client fact |

## Damage against PoB 0.26.0 (set B; oracle only)

PoB 0.26.0 at 2e216b1 (`runs/p12-dev`, headless through `Pob2Engine`, not the MCP). The seed export with 5 Power Charges and config `conditionFullLife=true`, `enemyDistance=10`, `conditionNonCritRecently=true` (the PoB wording of node 17548 is "dealt a Non-Critical Hit Recently"). Herald rows apply in PoB from the socketed Heralds. PoB's enemy reads back as the benchmark enemy.

* PoB TotalDPS 285,809, average hit 52,034 (11 strikes per use, 572,371). Engine sustained 139,546, per use 283,824 (average hit 25,802). Ratio per strike 2.017 (was 4.902 for set A and the #302 analysis, kept in `damage-gap.json` `set_a`), DPS ratio 2.048.
* Factors, stage order (`damage-gap.json` `set_b`): weapon base 1.477, base multiplier and gain-as 1.099, increased damage 0.941, more damage 1.000, critical hits 1.352, mitigation 0.976. Product 2.017.
* Weapon base: the cold line `Adds 121 to 182 Cold Damage` has no client mod (not engine), and item quality is not scored (refused above; the weapon's physical is 90.5 against PoB's 108, exactly quality 20).
* Increased damage: Herald and full life now apply. The engine is above PoB (155 against 125 physical, cold 227 against 211): tree 36931 (drifted value, engine only) and 1420 (20 against 15); PoB only: Carrion Breath cold 14 (jewel, not mapped), tree 22713.
* More damage: Close Combat II at 1 metre applies, engine 1.69 and PoB 1.69.
* Critical hits: PoB chance 80.58 against 33.28 (PoB's export is the 0_5 tree and counts dead and off-tree rows, #303), engine multiplier 5.84 against PoB's 4.14. With the off-tree and unmapped seed nodes emptied in PoB (`damage-pob-set-b-nodes-emptied.json`): chance 40.94, multiplier 3.72, crit factor 0.81 and the whole ratio 1.194.
* Mitigation: the mark is declared, the factor is 0.976.
* Remaining engine items: the cold weapon line (no client mod), item quality (the seed's armour is over the maximum), the crit rows PoB counts that the 1.0 tree lacks, and tree 39369 base crit +100 (off the 1.0 tree; value scale 1/100 not converted, moot once a tree check removes it). Reproduce: `scripts/p09_damage_breakdown.py --set set_b`, `scripts/p09_damage_breakdown_pob.py ... --config ...`, `scripts/p09_damage_gap.py ... --merge-key set_b --attribution ...`.

The v2 suite (`benchmarks/p09-flicker-v2/suite.json`, `scripts/p09_protocol_v2.py --write`) records both sets; suite hash `1dfa11ba5aa200f0aaada71981f0accccdd8328e8fd8d66402b70453590e0eeb` became `78a26c323a788f879d7f19e1f8bdc064235da9a7e095cde3f10effb18894ff5d`. The v1 files are unchanged.

## Earlier record (#301, set A before the v4 catalog)

The rest of this file is the record as of #301. Where it says Close Combat II is unmapped, Hit and Run refused, quality not scored or conditions unapplied, the sections above supersede it. Its engine numbers (36,933 sustained, 2.802 s) are the set A engine.

Updated by #301 (speed and coverage gaps). `reference.json` is written by `python scripts/p09_reference_run.py --mode records --out-dir docs/evidence/P09-REF` (PYTHONPATH `pob2-optimizer;scripts`; Steam build 27491293 client, tools `client-v1`, passives v3, round3, charges snapshot `e0faffe6...9c9a`, Mage's Legacy snapshot `ee877560...d653`, opt-in). The importer is `scripts/p09_seed_import.py` (dev tool; no engine code). `passives.nodes` and each item's `mods` list the mapping.

- Build hash `d76d03b3785f885437cb7f9be7ca5516998edf104851444a3922e95bc80d8791`. Skill `FlickerStrikePlayer` level 20, 1 of 5 supports in the support catalog, `ChargeMethod("pob-community-v2", 5)` (the maximum; 5 is above the client base 3, noted, not checked). One mapped mod (Gloves, evasion more) was dropped after the scorer refused it.
- Mapping: 117 of 126 passive nodes (30 of them map to the client node of the same id and name with different stat lines, see `same_id_same_name_values_differ`; some of those carry no damage stat in the client) (stand-ins are effect-equivalent, positions and connectivity unchecked), 55 of 79 worn item lines. Flasks, charms, jewels and the swap weapon are not scored. Reasons are in the file. Rerun after #301: 63 of 79 worn item lines map (was 55): the weapon local attack speed lines, the Mageblood legacy lines and the helmet and ring lines that read as a local and a global stat.
- Benchmark `flicker_sustained_v1` (`scripts/p09_flicker_benchmark.py`, timed replay, v1 enemy armour 8063, evasion 1175, resistance 50/50/50/0): sustained 36,933 DPS (42 uses in [0, 120) s, 4,431,966 damage), burst 21,105 DPS (1 use in [0, 5) s, 105,523), was 14,003 and 14,003. Use time 2.802 s (was 4.816 s). Result hash `4467e63ab86078ecad7a97a9027b01493c9426ae3dd99956b242a3a5cbf3298d` (was `e0b282ae...`), score digest `6602c7afae183ae342930fbd4362928b91b1c41b0903182db64c53b0661d1c85` (was `327ff044...`), rule `client-score/1+round3+mages-legacy+options+charges`. Flicker Strike alone back to back, no Whirling Assault or Charged Staff, unlimited mana, uses land at action end (a use ending after 120 s is not counted). Still unranked, coverage 0.6148 against 0.9.
- Workloads in contact mode: model-tier diagnostics, NOT p09-flicker-v2 results. Boss open and boss phased pass; both clears fail (build dies, timeout). The build runs Chaos Inoculation, life 1. Unchanged by #301.
- Diagnostic only: the same build with its basic attack, passives v3, round3, mana, without the Mage's Legacy option. Coverage 145/244 (was 3/5), not ranked; all four workloads fail.
- Timing against PoB 0.26.0 (same seed, 5 Power Charges): use 2.802 s in the engine against 2.0026 s. The three speed rows of #301: weapon local attack speed (25% LocalIncreasedAttackSpeed7, 8% CorruptionLocalIncreasedAttackSpeed1) mapped; Mageblood mapped from the client (`local_unique_mages_legacy_N` is a 1-based row of `UniqueMagesLegacy`, Silver gives skill_speed_+% 30, raised to 42 by the duplicate effect of two Jades); Hit and Run refused (below). The remaining 1.399 is exactly Hit and Run's 40 percent more speed (2.802 / 1.4 = 2.001 s). Breakdown in `timing-gap.json`.
- Hit and Run is not applied: the client gives it the skill type HasUsageCondition and the stat skill_unusable_until_moved_X_distance 100 (no id grammar), so the skill is unusable until the player has moved. The model has no movement, and whether Flicker Strike's own movement counts is not a client fact (coverage/flicker_v1.py: owner statement only). Its speed stat is readable, so it can be added once an activation rule exists. The supports ceiling lists it as reachable through a mislabelled `trigger` mechanic (the stat id contains `skill_unusable`) with the structural blocker HasUsageCondition.
- DPS against PoB (oracle only; PoB's enemy reads back as the benchmark enemy, armour 8063, evasion 1175, resistance 50/50/50/0, level 82): engine 36,933 sustained against PoB TotalDPS 258,297; damage per use 105,530 against 517,275 (11 strikes averaging 47,025). The engine is at 14 percent of PoB. The PoB export loads on the 0_5 tree, where the dead and off-tree rows of group 1 below still count (PoB crit chance 80.58 percent against the engine's 33.28), so part of the gap is PoB counting rows the 1.0 client does not have. The stage-by-stage split of the damage gap, with the engine row status of each factor, is in `damage-gap.json` (reproduce with `scripts/p09_damage_breakdown.py`, `scripts/p09_damage_breakdown_pob.py`, `scripts/p09_damage_gap.py`).
- Damage per strike, PoB over engine, 4.902 = 1.477 x 1.099 x 1.350 x 1.177 x 1.550 x 1.226 (`damage-gap.json`, stages in order): weapon base (cold line 121 to 182 unmapped, item quality not scored); base multiplier, gain-as and conversion (not attributed); increased damage (conditional rows unapplied: Herald, full life; PoB 125 percent against 91); more damage (Close Combat II unmapped, exactly 1.18); critical hits (PoB 80.58 percent chance, multiplier 4.14, against 33.28 and 4.84); enemy mitigation (PoB's enemy has 24 percent increased damage taken from a mark the engine does not model). With the off-tree and unmapped seed nodes emptied in PoB (`damage-pob-nodes-emptied.json`) the ratio is 2.90 and the crit factor 0.93. No row is a small client-sourced importer or script fix; the engine items are in #305.
- Remaining unmapped or inert rows, by likely effect (none is cheap and client-sourced). Passive nodes fall in three groups (graph ids; #303 tracks refusing off-tree rows in the engine):
  1. Dead or off-tree client rows, applied by the engine as if live. Graph ids 45702, 54983, 55621, 61333, 38537, 46197 each have one client row, a dead `criticals*` row kept with a `fishing_line_strength_+%` placeholder; they are not on the 1.0 tree, so the engine applies no crit from them and there is no crit gap from them against the client. Graph ids 2936, 13407, 38493, 39369 are real client rows that are not on the 1.0 tree (the engine applies 2936 and 13407 as crit multiplier rows; 39369's +100 base crit is unapplied: value scale 1/100 not converted). The passive reader is correct.
  2. Seed nodes with no client row: 4157, 38541, 55088 (Critical Chance 10%; the client ids hold Critical Damage nodes), 13724 Deadly Force, 61601 True Strike, 20677 For the Jugular, 28329 Pressure Points, and the Daze nodes 21945 and 26572 (no client node of the name with these stat lines).
  3. Real value drift: seed node and client node agree on id and name but the client values differ, and the engine applies the client values (Heartbreaking 25 to 20, Crashing Wave 25 to 35, Throatseeker 60 to 50, Martial Artistry crit 25 to 30, Dizzying Sweep 15 to 20, Moment of Truth, Shatter Palm). The list is `same_id_same_name_values_differ` in `reference.json`.
  4. Weapon `Adds 121 to 182 Cold Damage` (fractured): no client mod holds this pair: the minimum 121 is in two unique mods only (118..138, 112..131) and the maximum 182 in a third (174..188).
  5. Body armour `Damage over Time cannot bypass your Energy Shield`, ring `Enemies Chilled by your Hits can be Shattered as though Frozen`: no client description (flag rows).
  6. Gloves `Has +2 to Evasion Rating per player level` and the two other per-level lines: no client description.
  7. Every `Bonded:` line (body, gloves, helmet, weapon): idol-granted bonuses, no client description the lexicon reads.
  8. Gloves mod `HandWrapsLocalIncreasedArmourAndEnergyShield7` (20% more evasion and energy shield): mapped, dropped by the scorer (unsupported Evasion MORE). Supports Close Combat II, Perpetual Charge and Rakiata's Flow: not in the support catalog (cost multiplier, unreadable levels, no grammar; `gems.unmapped`).
