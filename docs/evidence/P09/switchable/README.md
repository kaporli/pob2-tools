# Switchable passive nodes (#289)

The client replaces some tree nodes for a class or an ascendancy (`ClassPassiveSkillOverrides`, `AscendancyPassiveSkillOverrides`). `catalog.passives/3` holds them and
`node_modifiers(..., character=, ascendancy=)` reads them (`docs/specs/passives.md`, "Switchable nodes"). Build 27491293: 255 class options over 158 nodes (Witch 23, Marauder 32,
Warrior 32, Duelist 30, Mercenary 30, Shadow 35, Monk 35, Huntress 18, Druid 20) and 13 options of the ascendancy `Witch3b`.

| File | Content |
|---|---|
| `passives_options_excerpt.json` | A loadable `catalog.passives/3` snapshot of the 439 nodes the options name (no client files), hash `01c87026cc90e1fcaf0e2e7349606d97c61e753a2df890a6d8f9558b3ba07e9d` |
| `pob_switchable.json` | PoB 0.26.0 (2e216b1) results: every switchable tree node with its options, the mods of every allocated node in 11 specs, the energy shield outputs |
| `oracle.txt`, `oracle-rows.json` | The comparison output and its rows |
| `pob_recovery_options.json`, `oracle-rows-recovery-options.json` | The recovery oracle with node options: 84 variants and their rows |

## Snapshot

```powershell
$game = 'C:\Program Files (x86)\Steam\steamapps\common\Path of Exile 2'
$tools = "$env:LOCALAPPDATA\pob2-chayula-audit\client-v1"
$env:PYTHONPATH = 'pob2-optimizer;scripts'
python -m pob2opt.catalog.passives --install $game --tools $tools --overrides
python scripts/check_switchable_pob.py --install $game --tools $tools --passives-hash <hash printed above> --save-excerpt docs/evidence/P09/switchable/passives_options_excerpt.json
```

Without `--overrides` the snapshot is `/2` with its old hash `ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a`; `scripts/check_passives.py` still prints the records digest
`58ce0ea1526ea383b02a4118de27dc0ab66fc82286f1418d5471a2fe94680245`.

## PoB comparison

```powershell
$D = 'docs/evidence/P09/switchable'
python scripts/check_switchable_pob.py --excerpt $D/passives_options_excerpt.json `
  --excerpt-hash 01c87026cc90e1fcaf0e2e7349606d97c61e753a2df890a6d8f9558b3ba07e9d `
  --pob-results $D/pob_switchable.json --json $D/oracle-rows.json
```

Replays the saved PoB side (exit 0, `problems 0`; `tests/unit/test_passive_options.py::test_pob_oracle_replay`). To rerun PoB (pob2-mcp engine class, PoB 0.26.0 at 2e216b1; not the pob2 MCP server)
replace `--pob-results` by `--pob-root <checkout> --pob2-mcp <pob2-mcp checkout> --save-pob $D/pob_switchable.json`. The runner is `scripts/pob_switchable_runner.lua`.

Results:
* Options: 169 (class or ascendancy, node) pairs are in both PoB's tree and the client, all with the same option node (graph id and name).
  Only the client has 99 (Marauder 32, a class PoB's tree lacks; Mercenary 30 and Monk 35 which PoB has as classes without options, Druid 2); only PoB has 6 (Abyssal Lich nodes 59, 17788, 23710, 28431, 33570, 58932).
  The PoB tree is older than the client build; these pairs are listed in `oracle.txt` and not failures.
* Mods: 1794 allocated nodes over 11 specs (10 PoB classes, Witch with Abyssal Lich), every switchable node allocated. 1335 unconditional engine rows equal PoB's mods (name, type, value; a minion row is a PoB
  `MinionModifier`); 192 of the cases are switched, 1602 read the default node, 65 are skipped because only one side has the option. 0 differences.
* Calc: a spec with an energy shield body armour (ES 77, recharge 9.6), with and without the node. Node 17973: Witch 9.6 -> 9.6 and delay 4 -> 4 (Living Death, no recharge stat);
  Sorceress, Shadow, Duelist, Druid, Ranger 9.6 -> 10.8 (engine +12% = 10.752, PoB rounds to one decimal). The default reading (no class) would give a Witch 10.752: this is the difference the option makes.
  Nodes 44951 and 58651 (Druid: +12% Armour and Energy Shield instead of minion damage): ES 77 -> 86 (engine 86.24); node 5777 (Druid +16%): 77 -> 89 (89.32). The Witch and the Sorceress hold 44951 at 77.
* Recovery oracle (#286): `scripts/check_recovery_pob.py --passives-options-hash efe2941bd80076e8fc940c7f62f3972e7d5ff227defc2de233778dcbd4adb4a5` reads `/3` with the scenario's class
  and keeps the 6 Witch variants with node 17973 that the default run leaves out. PoB ran them (`pob_recovery_options.json`, 84 variants): 84 ok, 0 mismatch (the Witch reads Living Death, recharge
  and delay stay at the baseline). The default run (`docs/evidence/P09/recovery`) is unchanged: 78 ok. Replay, with the `$H` and `$K` lines of `docs/evidence/P09/recovery/README.md`:

```powershell
python scripts/check_recovery_pob.py --install $game --tools $tools $H $K `
  --passives-options-hash efe2941bd80076e8fc940c7f62f3972e7d5ff227defc2de233778dcbd4adb4a5 `
  --recovery-constants-hash 1d02804d9588605fc1d662c4f7d14a503f5fc46115097f1824218975d6095dc2 `
  --set pob $E/pob-scenarios-2e216b1/pob_hits.json $E/defence-2e216b1/pob_def_raw.json `
  --set lexicon $E/lexicon-2e216b1/pob_lex_hits.json $E/lexicon-2e216b1/pob_lex_def.json `
  --inputs pob $E/pob-scenarios-2e216b1/scenarios_in.json --inputs lexicon $E/lexicon-2e216b1/scenarios_lex_in.json `
  --pob-results $D/pob_recovery_options.json --json $D/oracle-rows-recovery-options.json
```

  (`$H` still carries the `/2` `--passives-hash`; the options hash overrides it.) `oracle-rows-recovery-options.json` holds the rows.
