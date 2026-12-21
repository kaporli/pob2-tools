# Minion data and oracle evidence (#330)

Kind of evidence: independently measured on the client files (`snapshot.json`) and compared with PoB 0.26.0 run headless (`parity.json`).
Spec: `docs/specs/minions.md`.

`snapshot.json` is `catalog.minion_stats/1` captured from Steam build 27491293 with `python -m pob2opt.catalog.minion_stats --install
<install> --tools <tools> --out snapshot.json`. Digest `143273ade83b45e8a14c2642bc4e083c3272814277c5719ef3e81e1fe12bf22f` (the printed
digest is `content_hash` of the snapshot). Client sources: `DefaultMonsterStats` (`AllyLife`, `MinionDamage`, `Armour`, `Evasion`),
`MinionGemLevelScaling`, `PlayerMinionIntrinsicStats`, `MinionStats`, `MinionType`, `MonsterVarieties` (rows with `PlayerSummoned` in the
id; `AttackCrit` and all six mod lists), `DisplayMinionMonsterType`, `MonsterTypes`, `MonsterResistances`, `Mods`, `GrantedEffects`, `GrantedEffectStatSets`, `GrantedEffectStatSetsPerLevel`,
`GrantedEffectsPerLevel`, `ActiveSkills`, `ActiveSkillType`, `Stats`.

`parity.json` is `check_minions_pob/1`: 455 fields over 27 scenarios, 0 mismatches, no known differences. Oracle: PoB 0.26.0 through
`pob2mcp.engine.Pob2Engine` on `runs/p12-dev` (never the MCP server).

Skill to variety (#356): `links.json` is `catalog.minion_links/1` (`python -m pob2opt.catalog.minion_links --install <install> --tools <tools>
--out links.json`), the rules the client holds. `varieties.json` is `check_minion_links_pob/1`: PoB 0.26.0 (headless, `Pob2Engine` on
`runs/p12-dev`) names the minion of 33 skills, matched to client varieties on numbers. The client resolves 3 of 62 gem summon skills;
the rest is declared, with the search record in `docs/specs/minions.md`.

Checks on this change: `tests/unit` in full on Python 3.12 and 3.10 (6195 passed, 1 skipped, 1 xfailed each); coverage map `--check-record` ok and
`--baseline` with the client exit 0 (pins unchanged); `check_minions_pob.py` 455 fields, 0 mismatches.
