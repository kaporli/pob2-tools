# Minion data and oracle evidence (#330)

Kind of evidence: independently measured on the client files (`snapshot.json`) and compared with PoB 0.26.0 run headless (`parity.json`).
Spec: `docs/specs/minions.md`.

`snapshot.json` is `catalog.minion_stats/1` captured from Steam build 27491293 with `python -m pob2opt.catalog.minion_stats --install
<install> --tools <tools> --out snapshot.json`. Digest `6a1acc87beb689e1490608c3f425bddec62be49d3d47e96ca9f820819dd93918` (the printed
digest is `content_hash` of the snapshot). Client sources: `DefaultMonsterStats` (`AllyLife`, `MinionDamage`, `Armour`, `Evasion`),
`MinionGemLevelScaling`, `PlayerMinionIntrinsicStats`, `MinionStats`, `MinionType`, `MonsterVarieties` (rows with `PlayerSummoned` in the
id), `MonsterTypes`, `MonsterResistances`, `Mods`, `GrantedEffects`, `GrantedEffectStatSets`, `GrantedEffectStatSetsPerLevel`,
`GrantedEffectsPerLevel`, `ActiveSkills`, `ActiveSkillType`, `Stats`.

`parity.json` is `check_minions_pob/1`: 455 fields over 27 scenarios, 0 mismatches, 4 known differences (Raging Spirits attack speed:
PoB applies a monster mod the installed client does not give the variety; each row names it). Oracle: PoB 0.26.0 through
`pob2mcp.engine.Pob2Engine` on `runs/p12-dev` (never the MCP server); the base critical chance 5% is passed in as the declared input.

Searches that found no client link between a minion skill and the variety it summons: ActiveSkills, GrantedEffects, the stat sets,
`SummonedSpecificMonsters`, `DisplayMinionMonsterType` (one row), `MinionType`, `KeywordPopups`, the stat descriptions of the minion skills,
the Monster object files and the path index. The variety stays a declared input.

Checks on this change: `tests/unit` in full on Python 3.12 and 3.10 (6138 passed, 1 xfailed each); coverage map `--check-record` ok and
`--baseline` with the client exit 0 (pins unchanged); `check_minions_pob.py` 455 fields, 0 mismatches.
