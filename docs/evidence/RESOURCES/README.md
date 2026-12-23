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
the ones scored here. `consumed` lists the stats the model read in the row; the test asks for the claimed one there.

* Spenders whose damage is in the score: Hammer of the Gods, Rain of Steel, Sandblast, Tempest Bell. The spender rows ask for every use
  (`always_spend`), also where a use costs more than it gives. Sandblast and Tempest Bell are scored with the stat sets that deal damage: the
  disk's 66 hits, and the Bell's impact without shockwaves (no hits on the Bell are declared).
* Spenders scored for their use time only, because the hit model reads nothing they do: Ancestral Cry, Apocalypse, Archon of Chayula,
  Eclipse, Shock and Awe, Walking Calamity. Claimed as partial, never ranked.
* War, Defiance and Dread Banner: `uses_per_s` from `glory_rate`, no dps (`score_banner`). Claimed as partial.
* Refused: Skyfall (cost type), Spear of Solaris, Starborn Onslaught and Mounted Charge (the hit model refuses every spear base: an implicit
  without stats), Nightmare (requirement).
* Consumers whose own infused damage is in the score: Arc, Firestorm, Lightning Tendrils.
* Consumers scored for the bonuses that ask for a consumed Infusion, not for what it does to the skill: Fireball, Flame Wall, Ice Nova, Shard
  of Winter and two item skills. Claimed as partial, as are Firestorm's Cold and Lightning Infusions (they swap its stat set).
* Refused: Comet, Spark, Ball Lightning, Frost Wall, Frost Darts and Ember Fusillade (infused stat set), Incinerate and Skyfall (cost).

The Glory rows moved by at most 0.2% when #401 replaced the duration rounding (up to the next server tick) by the client's own (nearest
millisecond, 0x272e9a0): a Glory skill's effect ends slightly earlier. With the old rounding put back, the first record returns except
for one unit in the fourth decimal of one row.

## exe-stat-index.json

96 stats are read by the model. The index was searched by stat id for each. 23 have no reference: no code of the client loads them by name.
That does not prove the server applies them (a stat can be read through a table row, see the limits of the index), so no formula was
checked for them: their rule is the stat text. They are the Remnant and Infusion pickup chances, the Siphon Elements, Verisium, Mana Flask, Warcry
and Stealth gains, the keep, retain and refund of Glory, the Glory consumed bonus, the unique monster Glory, the Grim Bargain buffs, the
Darkness gain stats and Firestorm's infused damage. `no_reference` lists them.

## Coverage

From one cached collection, with the script of main df5cd8c and of this branch: overall 32.17% to 32.24% (9287 to 9306 of 28867), family
"charges and resource economy" 26.10% to 27.77% (266 to 283 of 1019). `partial` 2138 to 2286. `modeled_declared` 263 to 251: 12 units whose
Combo count or Infusion condition the user had to declare now get it from the model, 5 of them for every case (`modeled`), 7 only when the
main skill itself consumes the Infusions (`partial`).

A stat of a resource is `partial` while a skill that uses the resource is not scored; its reason names the skills that are missing. `modeled`:
the resource stats of Hammer of the Gods, Rain of Steel, Sandblast and Tempest Bell, the infused damage of Arc, Firestorm and Lightning
Tendrils, the damage per Combo consumed, and the damage after an Infusion was collected.
`gain_X_darkness_on_hit_with_chaos_skills` is not claimed: the gear catalog does not load the one mod that has it.
The stats of Combo Finisher, Culmination, Meginord's Pride, Zerphi's Legacy and the inhibitor supports are `partial`: the scorer refuses these
supports in a build, so the scenario has to declare them.

## Open

* The infused stat sets the hit model refuses, and what else an Infusion does (Arc chains, Firestorm bolts and area, exposure).
* What the time-only spenders do; the refused spenders above; Mantra of Destruction, Imbued Attacks, Spiritrealm Infusions.
* Remnants that give Life, Mana, Ward or Charges, Remnant effect and pickup range (Infusion Remnants use the declared `pickup`).
* Bonuses for Combo lost or spent (Guard, Finality, Tailwind, power charge) and the Eclipse drain (`score_eclipse` has its own model).
* Glory gated maximum Rage and Death's Fury (Rage from Darkness consumed): rules of the Rage model.
