# Coverage map (#317)

A reproducible count of how much of the game the client-data engine models. Owner direction: no build recommendations until the
engine models everything, so coverage has to be measurable, and it must never be overstated. Code: `scripts/coverage_map.py` (a
script, not engine code). Tests: `tests/unit/test_coverage_map.py`. Evidence: `docs/evidence/COVERAGE-MAP/README.md`.

The script changes no engine behaviour. It calls the engine's own readers and reads the client only. Path of Building is not used.

## What is classified

A unit is one entity-stat occurrence: one stat on one skill, support, mod or passive node. Each unit has a status, the engine reader
that claims it or the reason it is not read, and a mechanic family. Only `modeled` counts toward coverage.

| Status | Meaning |
|---|---|
| modeled | an engine reader applies it and a scoring path reads the result |
| partial | scored for some builds or skills only, a report field, a mix of statuses, a partly modeled keystone, or a skill, or a stat set of it, for which the standard mode has no number without a gap (`docs/specs/standard-mode.md`) |
| conditional | the row is scored but needs a condition that nothing evaluates |
| neutral, ignored, gate | support stats the catalog v4 sets apart: not applied, so not modeled |
| missing | no template, no consumer, no scoring path, or no reader |

| Category | Entities | Population |
|---|---|---|
| skills | every non-support effect of a gem row, tagged by what grants it: gem, item (`ModGrantedSkills`), passive, ascendancy | every stat of its primary and additional stat sets: constants, implicit stats, per-level float and additional stats |
| supports | every support effect | every stat the catalog v4 survey reads (`hit_supports.survey_v3(..., "v4")`, `supports_ceiling.classify_support`) |
| mods | `Mods` rows of the item, flask, jewel, crafted (10), reforged (29) and conqueror (30) domains with generation prefix, suffix, corrupted or unique; base implicit mods; every rune, soul core, idol and similar (`SoulCoreStats`, socketed and bonded stats) | every stat slot, plus one unit for a mod that grants a skill |
| passives | every node of the default character tree and the ascendancies (the snapshot `tree.nodes`) | every node stat, plus one unit for a node that grants a skill |

Base implicits (the mods listed in `BaseItemTypes.Implicit_Mods`) are their own kind and each counts once, not once per unique that
carries the base. Unique-generation mods are the rest. A skill granted by an item, a passive or an ascendancy is one entity tagged by
its grant (precedence ascendancy, passive, item); some of them are also obtainable as gems.

Out of the mod population: the other mod domains (map, monster, area, atlas, heist, league and so on). They are not part of a player's
gear, so their row counts are only in `excluded_mod_domains`. Domains 10, 29 and 30 are in: their mods are crafted, reforged or
conqueror mods on player gear. Out of the passive population: nodes that are not in the character graph (atlas, league and map nodes)
and unused ascendancies.

## Which reader decides

The rule for every reader: a stat is `modeled` only when a `ClientScorer` path consumes it (the hit, defence or survival path, in the default
scorer or in an opt-in one such as `score_uptime`, `mana=` or `flasks=`). A stat an opt-in reader reads that no scoring path consumes in
full is `partial` with the reader and the reason named. A second option is no reason for `partial` when both options are in the standard mode and
a score there was seen to move with the stat (`scripts/standard_units.py`).

1. Skill stats: a stat is modeled when an engine skill reader names it: the damage levels (`damage_levels._STAT`), the conversions
   (`skill_conversions.STAT_MAP`, the area flag), the geometry (`skill_geometry.STATS_4` and `FLAGS`) and the charges
   (`skill_charges.STATS`). A minion skill (a `delivery` skill of the minions and companions family) is read by the opt-in minion model
   (`combat/minions.py`, docs/specs/minions.md): the stats it names (`minions.skill_claims`: summon count, duration, the limit stat of the
   minion type, the damage multipliers and the physical conversions) are modeled, its other stats stay
   missing, and the skill is `partial` when it has a modeled stat. Every minion stat is `partial` while a minion kind it reaches is not
   scored (`combat.minion_reach`, computed from the snapshots). The minion score (`minion_mods.claims`, docs/specs/minion-score.md) adds
   its own skill, support, mod and passive stats, only where no other model reads the stat; one that needs a declared state, count, command or shades is
   `modeled_declared`, and a support stat is `partial`, because the scenario declares the supports and nothing checks them against the build. A skill whose delivery has no engine model (totems, traps and mines, triggers and meta skills;
   `ReadiedSkill` is not a delivery marker, a Readied skill is a hit),
   or that is a standing effect (a type of herald, aura, persistent or reserved buff, curse, mark or warcry: `Herald`, `Aura`,
   `Persistent`, `HasReservation` and so on, even with the `Hit` type), or whose effect is not a hit (movement, damage over time, no
   damage), has every stat missing under that family. A hit skill (type `Hit`, or a spell base damage stat) is `modeled` when all its
   stats are, `partial` when some are, `missing` otherwise.
2. Support stats: `hit_supports.stat_class` in catalog v4 with the support lexicon. Only `modeled` counts. `neutral`, `ignored` and
   `gate` are reported apart and are not modeled: none is claimed provably irrelevant to every outcome the engine scores (a geometry
   stat changes the area, an ailment stat changes what a hit applies, a gate stat gates rows). A support is `modeled` when the v4 survey
   models it and every stat is modeled, `partial` when some stat is modeled, `missing` otherwise.
3. Mod stats: the minion modifier stats (`minions.claims`: parent stats such as `minion_damage_+%`, applied to a minion actor and scored by
   the minion hit and defence models) are modeled before the lexicon is asked; then the gear locals (`gear._LOCAL`, `gear._LOCAL_ARMOUR`), the flask and charm
   stats the opt-in flask model reads (`combat.flasks.claims()`: a flask's own stats on flask-domain mods, the global ones on items, passives and
   jewels; see `docs/specs/flasks.md`), the cooldown recovery, added uses, skill effect duration and cost stats the opt-in timing score reads
   (`skill_timing_mods.VOCAB`, `ClientScorer.score_timing`; see `docs/specs/skill-timing.md`), then the keystone rules, then the stat lexicon version 2 (the
   round 3 opt-in): `client_stats.derive` and `client_stats.rows`. A row is modeled only when it has a consumer, its row name is traced
   to a scoring path, and each condition of the row is evaluated.
   * Scoring paths (`SCORED` in the script, each with the module that reads it): the hit rows (`combat/modifiers.py`), the attributes,
     and the survival rows (`combat/defences.py`: Life, Energy Shield, Armour, Evasion, the resistances and their maxima). A row with a
     consumer whose name is not in that table is not modeled (`NeverCrit` has a consumer in the lexicon but no reader of that name).
   * Mana is scored only in the opt-in mana model, so it is `partial`. Spirit is computed by `combat/defences.py` and nothing scores it,
     so it is `missing`.
   * Conditions: a row with a `requires` entry is `conditional`, unless every entry is evaluated by the uptime model
     (`combat.uptime.classify`: charge counts and maximums, "while you have", herald, full life, "recently" and "in the past N seconds"
     events, and the derived families of `docs/specs/condition-derivations.md`: skill types, worn gear, pool counts, Low Life and Low Mana,
     states of the enemy, space, movement, enemy kind). Those are `modeled` and their reader says so. The uptime model is opt-in
     (`score_uptime`) and a wording is evaluated only where it derives an uptime or a count from the build or from a labelled scenario input.
     Enemy states the engine has no chance source for (pinned, maimed, chilled, stunned) and the build-level `HitRequest.enemy_states` stay
     `conditional`. A wording that names another entity ("for Minions", "for Totems", "on Equipped Helmet") is a scope, not a state: it stays
     `conditional` and its unit takes the family of that entity (`scope_family`), not "conditions and enemy states".
   * The text a mod or node stat is read with is the stat's own (`base`); the gem file's wording (`entry`, "Supported Skills have ...") is used for skills and supports.
4. Node stats: the same chain. A keystone stat is decided by `keystones.status_of` through an index with the Mind Over Matter opt-in
   (`keystones.enable_mana`): `modeled`, `partial` (the rule lists unmodeled lines) or refused (`missing` with the rule's reason).
   Ascendancy nodes are kept apart in the group table.

A stat the lexicon cannot read is `missing` with the lexicon's own reason (`no description text`, `item-local stat`, `text is not a
sentence shape the grammar reads`, and so on).

## Numbers

* Category coverage: modeled units over all units of the category. Only `modeled` counts. Entity counts (modeled, partial, missing)
  for skills and supports are listed beside it.
* Overall (the number CI tracks): modeled units over all units of the four categories pooled. It is occurrence weighted, so a stat
  that sits on many mods counts once per mod.
* Balanced: the mean of the four category numbers (each category counts the same whatever its size).
* Families mean: the mean over mechanic families of modeled units over units of the family (each mechanic counts the same).

## Mechanic families

Each unit gets one family from an ordered table (`FAMILIES`, first match wins) of regular expressions over the stat id and the English
description text of the stat. A unit of a skill with an unmodeled delivery or effect takes the family of that delivery. A conditional
unit takes "conditions and enemy states" (the work is the condition). A keystone unit takes the family of its rule reason. Stats that
match nothing are `other`. `REFILED` names the stats that only the words of "penetration and conversion" match by accident and the family that owns
them. The grammar is a heuristic: read the sample in the evidence and fix a rule when a stat lands in the wrong
family; the category numbers do not depend on it, only the grouping of the backlog.

## Backlog

Units that are not modeled (every status but `modeled`) are grouped by family into engine work packages. A package is ranked by the
number of distinct stat ids in it (the stats it would unlock), then by units. It lists the units per category and status, the three
most common reasons and five example stats. A stat that several families could block is assigned to one (the first match), so the
counts do not overlap; a package may unlock fewer units than listed when a unit is also blocked by another reader.

## Pins and the guard

The collector captures the engine snapshots (`catalog.client_stats`, the support text, `catalog.passives` with the tree,
`catalog.keystones`) from one install and records the Steam build, the schema digest (`schema_sha256`) and the SHA-256 of each
snapshot. `--cache DIR` stores the reduced collection as `collection.json`; the analysis reads it with no client, so the same
collection always gives the same JSON (sorted keys, LF).

```
python scripts/coverage_map.py --install <game> --tools <reader tools> --cache <dir> --json <out.json> --md <out.md>
python scripts/coverage_map.py --install <game> --tools <reader tools> --cache <dir> --baseline <record.json>
python scripts/coverage_map.py --check-record <record.json>
```

* `--baseline` with `--install` reads the pins from the live client, not from the cache, and also checks that the cache has the same
  pins. It exits 1 when the build, the schema digest or a snapshot hash differs, or when any category or the pooled number falls by more
  than `--tolerance`, and exits 2 when the record is unreadable or malformed. Without `--install` it can only compare the cache's own
  pins and says so.
* `--check-record` needs no client and no cache. It checks the record's pins are SHA-256 values and that its counts add up (statuses to
  units, groups to categories, categories to the pooled number, balanced to the mean). CI runs it in `offline-tests.yml`.

What CI can and cannot check: CI can check that the committed record is well formed and consistent. It cannot check that the record
matches the engine or the client, because that needs the game install, and the cache holds client text that this repository does not
publish. The honest guard is `--baseline` with `--install`, run by whoever changes the engine; an engine change that models more
refreshes the record in the same change.
