# Monsters a minion can be (#330)

Spec: `docs/specs/minion-score.md`. Steam build 27491293.

`snapshot.json` is client data, `catalog.minion_monsters/2`, digest `002e41474b8460c8a671ad50cd16d7a5bfa6b1a9046e6ad774c136b738b24911`, made by
`python -m pob2opt.catalog.minion_monsters --install <install> --tools <tools> --out snapshot.json` (about a minute: 1228 object files).

| Content | Rows | Source |
|---|---|---|
| monsters | 1725, of which 1656 can be a spectre | `MonsterVarieties` byte 0x2a3, read by 0x21f4d20 into `cannot_be_used_as_minion`; 0x1e611a0 turns the skill of such a spectre off |
| category | 409 beasts and 314 undead of the 1656 | `MonsterVarieties.MonsterCategory` |
| own stats | per monster | its `.ot` file and those it extends, over `Metadata/Monsters/Monster.ot`; `Mods` and `Special_Mods` |
| stances | 45 monsters | `Mods2`, only the names of the stats they change |
| spectre overrides, ancestral spirits, Dead Ringers | 192, 4, 12 | `SpectreOverrides`, `TotemDefenderVarieties`, `Characters.DeadRinger` |
| kept modifiers | 113 | `Mods` rows with the id prefix `PlayerMonster` |

`Mods2` is one modifier per stance, not a list to add up: the ids are those of stances, a list holds the same modifier twice, and 607 of the 661 lists
start with the empty one. The monster loader walks only `Mods` and `Special_Mods`. The first entry changes no stat kept here for any monster, so a monster is
scored without a stance.

The object file is the one `BaseMonsterTypeIndex` names. Two of the 1656 (`BloodClan/BloodClanVillager`, `BeehiveBehemoth/FungusBehemothVine`) name one the client does
not have; the client has a file under their own id, which is used. 45 other monsters have both files, and those give the same own stats.
An own stat that touches neither life, defences nor recovery is dropped when the snapshot is made (`OTHER` in the module); any other is in it and is read, named as
left out or refuses the monster (`combat/minion_own.py`).

A `types` entry ends with its resistance rows, by index in `resistances`; `resistance_columns` names the five cells of an element: the values of the four
rarities and the levels of the unique values (`catalog.monster_resistances`, `scripts/monster_resistance_tiers.py`).

Path of Building 0.26.0 lists 611 spectres; 610 are among the 1656. The row of the other one has the byte set.
