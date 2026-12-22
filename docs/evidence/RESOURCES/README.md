# Resources: Glory, Combo, Infusions, Darkness (#375)

Steam build 27491293. The rules and their sources are in docs/specs/resources.md.

| File | What | Command |
|---|---|---|
| `runs.json` | the score on the client snapshots, one row per spender, consumer and claimed stat | `python scripts/check_resources.py --install <PoE2> --tools <client tools> --json docs/evidence/RESOURCES/runs.json` |
| `exe-stat-index.json` | how the executable refers to the stats, from the stat index (#374) | `python scripts/exe_resource_stats.py --index <stat_index.sqlite> --json docs/evidence/RESOURCES/exe-stat-index.json` |

## runs.json

Level 90 builds with a plain weapon and no tree against the natural level 82 monster with 50% elemental resistances. The rates are examples,
not a build. A row `stat X` is one scenario without and with the client passive or mod that has X (`carrier`); its other stats act too.
`tests/unit/test_resource_claims.py` checks that every claimed stat has a row that moves the score, and that the claimed skills are exactly
the ones scored here.

* Spenders whose damage or buff is in the score: Hammer of the Gods, Rain of Steel, Sandblast, Tempest Bell, War Banner.
* Spenders scored for their use time only, because the hit model reads nothing they do: Ancestral Cry, Apocalypse, Archon of Chayula,
  Defiance Banner, Dread Banner, Eclipse, Shock and Awe, Walking Calamity. Claimed as partial.
* Refused: Skyfall (cost type), Spear of Solaris, Starborn Onslaught and Mounted Charge (the hit model refuses every spear base: an implicit
  without stats), Nightmare (requirement).
* Consumers whose own infused damage is in the score: Arc, Firestorm, Lightning Tendrils.
* Consumers scored for the bonuses that ask for a consumed Infusion, not for what it does to the skill: Fireball, Flame Wall, Ice Nova, Shard
  of Winter and two item skills. Claimed as partial.
* Refused: Comet, Spark, Ball Lightning, Frost Wall, Frost Darts and Ember Fusillade (infused stat set), Incinerate and Skyfall (cost).

## exe-stat-index.json

95 stats are read by the model. 23 of them have no reference in the executable: the client has no code for them by name, so their rule is
the stat text and the server applies them. They are the Remnant and Infusion pickup chances, the Siphon Elements, Verisium, Mana Flask, Warcry
and Stealth gains, the keep, retain and refund of Glory, the Glory consumed bonus, the unique monster Glory, the Grim Bargain buffs, the
Darkness gain stats and Firestorm's infused damage. `no_reference` lists every such stat of the family, read by the model or not.

Coverage, from one cached collection with the script of main and of this branch: overall 30.78% to 31.25% (8885 to 9022 of 28867), family
"charges and resource economy" 10.63% to 21.95% (108 to 223 of 1016).
