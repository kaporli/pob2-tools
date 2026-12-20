# Coverage map (#317)

A reproducible count of how much of the game the client-data engine models. Owner direction: no build recommendations until the
engine models everything, so coverage has to be measurable. Code: `scripts/coverage_map.py` (a script, not engine code). Tests:
`tests/unit/test_coverage_map.py`. Evidence: `docs/evidence/COVERAGE-MAP/README.md`.

The script changes no engine behaviour. It calls the engine's own readers and reads the client only. Path of Building is not used.

## What is classified

A unit is one entity-stat occurrence: one stat on one skill, support, mod or passive node. Each unit is `modeled`, `partial` or
`missing`, with the engine reader that claims it or the reason it is not read, and a mechanic family.

| Category | Entities | Population |
|---|---|---|
| skills | every non-support effect of a gem (`SkillGems` > `GemEffects` > `GrantedEffects`) | every stat of its primary and additional stat sets: constants, implicit stats, per-level float and additional stats |
| supports | every support effect | every stat the catalog v4 survey reads (`hit_supports.survey_v3(..., "v4")`, `supports_ceiling.classify_support`) |
| mods | `Mods` rows of the item, flask and jewel mod domains with generation prefix, suffix, corrupted or unique | every stat slot, plus one unit for a mod that grants a skill |
| passives | every node of the default character tree and the ascendancies (the snapshot `tree.nodes`) | every node stat, plus one unit for a node that grants a skill |

Out of the mod population: the other mod domains (map, monster, area, atlas, heist, league and so on). Their row counts are in
`excluded_mod_domains` of the output. Unique-generation mods include the implicits of bases; the client does not mark which ones sit on a
unique item.

Out of the passive population: nodes that are not in the character graph (atlas, league and map nodes) and unused ascendancies.

## Which reader decides

1. Skill stats: a stat is modeled when an engine skill reader names it: the damage levels (`damage_levels._STAT`), the conversions
   (`skill_conversions.STAT_MAP`, the area flag), the geometry (`skill_geometry.STATS_4` and `FLAGS`), the charges (`skill_charges.STATS`)
   and the implicit flags the support catalog applies. A skill whose delivery has no engine model (minions, totems, traps and mines,
   triggers and meta skills), or whose effect is not a hit (curse, aura, buff, movement, damage over time, no damage at all), has every stat missing under
   that family. A hit skill (type `Hit`, or a spell base damage stat) is `modeled` when all its stats are,
   `partial` when some are, `missing` otherwise.
2. Support stats: `hit_supports.stat_class` in catalog v4 with the support lexicon. `modeled`, `neutral`, `ignored`, `gate` and ramp
   classes count as modeled; `refused` stats are missing. A support is `modeled` when the v4 survey models it, `partial` when some
   stat is covered, `missing` otherwise.
3. Mod stats: the gear locals (`gear._LOCAL`, `gear._LOCAL_ARMOUR`), then the keystone rules, then the stat lexicon version 2 (the round 3
   opt-in): `client_stats.derive` and `client_stats.rows`. A row with an `unapplied` key (no consumer for the row name, open subject)
   is not applied. A stat that needs a condition counts as modeled (the caller supplies conditions, typed-hit/7).
4. Node stats: the same chain. A keystone stat is decided by `keystones.status_of` through an index with the Mind Over Matter opt-in
   (`keystones.enable_mana`): `modeled`, `partial` (the rule lists unmodeled lines) or refused (`missing` with the rule's reason).
   Ascendancy nodes are kept apart in the group table.

A stat the lexicon cannot read is `missing` with the lexicon's own reason (`no description text`, `item-local stat`, `text is not a
sentence shape the grammar reads`, and so on).

## Numbers

* Category coverage: modeled units over all units of the category. Partial counts as not modeled. Entity counts (modeled, partial,
  missing) for skills and supports are listed beside it.
* Overall (the number CI tracks): modeled units over all units of the four categories pooled. It is occurrence weighted, so a stat
  that sits on many mods counts once per mod.
* Balanced: the mean of the four category numbers (each category counts the same whatever its size).
* Families mean: the mean over mechanic families of modeled units over units of the family (each mechanic counts the same).

## Mechanic families

Each unit gets one family from an ordered table (`FAMILIES`, first match wins) of regular expressions over the stat id and the English
description text of the stat. A unit of a skill with an unmodeled delivery or effect takes the family of that delivery. A keystone unit
takes the family of its rule reason. Stats that match nothing are `other`. The grammar is a heuristic: read the sample in the evidence
and fix a rule when a stat lands in the wrong family; the numbers per category do not depend on it, only the grouping of the backlog.

## Backlog

Units that are not modeled are grouped by family into engine work packages. A package is ranked by the number of distinct stat ids in
it (the stats it would unlock), then by units. It lists the units per category, the three most common reasons and five example stats.
A stat that several families could block is assigned to one (the first match), so the counts do not overlap; a package may unlock fewer
units than listed when a unit is also blocked by another reader.

## Pins and reproducibility

The collector captures the engine snapshots (`catalog.client_stats`, the support text, `catalog.passives` with the tree, `catalog.keystones`)
from one install and records the Steam build and the SHA-256 of each. `--cache DIR` stores the reduced collection as
`collection.json`; the analysis reads it with no client, so the same collection always gives the same JSON (byte for byte, sorted keys,
LF). `--baseline recorded.json` exits 1 when the build or any snapshot hash differs from the recorded run, or when the overall number
falls by more than `--tolerance`. An engine change that models more raises the number; refresh the evidence in the same change.

```
python scripts/coverage_map.py --install <game> --tools <reader tools> --cache <dir> --json <out.json> --md <out.md>
python scripts/coverage_map.py --cache <dir> --baseline docs/evidence/COVERAGE-MAP/coverage-map.json
```
