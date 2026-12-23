# Monsters a minion can be (#330)

Spec: `docs/specs/minion-score.md`. Steam build 27491293.

`snapshot.json` is client data, `catalog.minion_monsters/1`, digest `66bb8d60854c6e879af9f4f47c78b1f5a49114a0fb5390e80ad58a10f9f8bf10`, made by
`python -m pob2opt.catalog.minion_monsters --install <install> --tools <tools> --out snapshot.json` (about a minute: 1226 object files).

| Content | Rows | Source |
|---|---|---|
| monsters | 1723, of which 1654 can be a spectre | `MonsterVarieties` byte 0x2a3, read by 0x21f4d20 into `cannot_be_used_as_minion`; 0x1e611a0 turns the skill of such a spectre off |
| category | 409 beasts and 314 undead of the 1654 | `MonsterVarieties.MonsterCategory` |
| own stats | per monster | its `.ot` file and those it extends, over `Metadata/Monsters/Monster.ot`; `Mods`, `Special_Mods` and the first of `Mods2` |
| stances | 45 monsters | the later entries of `Mods2`, only the names of the stats they change |
| spectre overrides, ancestral spirits, Dead Ringers | 192, 4, 12 | `SpectreOverrides`, `TotemDefenderVarieties`, `Characters.DeadRinger` |
| kept modifiers | 113 | `Mods` rows with the id prefix `PlayerMonster` |

`Mods2` is one modifier per stance, not a list to add up: the ids are those of stances, a list holds the same modifier twice, and 607 of the 661 lists
start with the empty one. The monster loader walks only `Mods` and `Special_Mods`. That the first is the stance a monster starts in is a reading of the
table: no function that indexes the list was found (searched: the decompiled functions for an indexed read of a list with its count at 0xe8 and its rows at 0xf0; the two found release table rows).

Left out: `BloodClan/BloodClanVillager` and `BeehiveBehemoth/FungusBehemothVine`, whose object file the client does not have. An own stat that touches neither
life, defences nor recovery is dropped when the snapshot is made (`OTHER` in the module); any other is in it and is read, named as left out or refuses the monster
(`combat/minion_own.py`).

Path of Building 0.26.0 lists 611 spectres; 609 are among the 1654. The other two are the villager above and one whose row has the byte set.
