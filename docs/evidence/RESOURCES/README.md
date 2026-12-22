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
  (`always_spend`): with these plain weapons most of them cost more than they give, and would not be used.
* Spenders scored for their use time only, because the hit model reads nothing they do: Ancestral Cry, Apocalypse, Archon of Chayula,
  Eclipse, Shock and Awe, Walking Calamity. Claimed as partial, never ranked.
* War, Defiance and Dread Banner: `uses_per_s` from `glory_rate`, no dps (`score_banner`). Claimed as partial.
* Refused: Skyfall (cost type), Spear of Solaris, Starborn Onslaught and Mounted Charge (the hit model refuses every spear base: an implicit
  without stats), Nightmare (requirement).
* Consumers whose own infused damage is in the score: Arc, Firestorm, Lightning Tendrils.
* Consumers scored for the bonuses that ask for a consumed Infusion, not for what it does to the skill: Fireball, Flame Wall, Ice Nova, Shard
  of Winter and two item skills. Claimed as partial, as are Firestorm's Cold and Lightning Infusions (they swap its stat set).
* Refused: Comet, Spark, Ball Lightning, Frost Wall, Frost Darts and Ember Fusillade (infused stat set), Incinerate and Skyfall (cost).

## exe-stat-index.json

96 stats are read by the model. The index was searched by stat id for each. 23 have no reference: no code of the client loads them by name.
That does not prove the server applies them (a stat can be read through a table row, see the limits of the index), so no formula was
checked for them: their rule is the stat text. They are the Remnant and Infusion pickup chances, the Siphon Elements, Verisium, Mana Flask, Warcry
and Stealth gains, the keep, retain and refund of Glory, the Glory consumed bonus, the unique monster Glory, the Grim Bargain buffs, the
Darkness gain stats and Firestorm's infused damage. `no_reference` lists them.

## Coverage

From one cached collection, with the script of main 1c38afe and of this branch: overall 31.48% to 31.94% (9086 to 9221 of 28867), family
"charges and resource economy" 26.08% to 37.20% (265 to 378 of 1016). `partial` 1324 to 1385. `modeled_declared` 224 to 212: 12 stats whose
Combo count or Infusion condition the user had to declare now get it from the model.

| Stat | Units |
|---|---|
| `spell_damage_+%_if_have_consumed_infusion_recently` | 7 passives |
| `<type>_damage_..._infusion_collected_last_8_seconds` | 3 belt mods |
| `damage_+%_per_combo_consumed` | 1 unique mod |
| `combo_finisher_damage_+%_up_to_40%` | 1 passive |

## Open

* The infused stat sets the hit model refuses, and what else an Infusion does (Arc chains, Firestorm bolts and area, exposure).
* What the time-only spenders do; the refused spenders above; Mantra of Destruction, Imbued Attacks, Spiritrealm Infusions.
* Remnants that give Life, Mana, Ward or Charges, Remnant effect and pickup range (Infusion Remnants use the declared `pickup`).
* Bonuses for Combo lost or spent (Guard, Finality, Tailwind, power charge) and the Eclipse drain (`score_eclipse` has its own model).
* Glory gated maximum Rage and Death's Fury (Rage from Darkness consumed): rules of the Rage model.
