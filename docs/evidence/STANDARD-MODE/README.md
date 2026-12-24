# Standard mode (#388): evidence

Spec: `docs/specs/standard-mode.md`. Main a1ca3399, Steam build 27491293. From the repository root, `PYTHONPATH` = `pob2-optimizer` and `scripts`:

```
python scripts/check_standard_mode.py --install <PoE2 Steam dir> --tools <client tools> --causes --stats --json docs/evidence/STANDARD-MODE/reference.json
```

`reference.json` holds client ids and numbers only. The PoB 0.26.0 values are the ones of `docs/evidence/P07`: a check, never a source.

## Reference

| Scorer | Records digest | Ranked |
|---|---|---|
| minimal | `cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5` | 28 of 45 |
| standard | `060bd738cb2fe24fdc65a4983dfc28faf591830e8e5a862d5871fd65e3abd0db` | 27 of 45 |

This is client build 27491293. On 27615557 the minimal digest is the same and the standard one is
`40c6a71005bfdb6771e65804b1a8d628e248cc0eef72ed9d7f21893fcacbb9cc` ([client-build-rules.md](../../specs/client-build-rules.md)). `units.json` is of the new build.
The granted skills ([granted-skills.md](../../specs/granted-skills.md)) are in the mode since #329: no scenario moves and both digests stay. `units.json` lists skills an event releases under `refused`: that
is the verdict on a use by the player. The reason there says that `score_triggered` has the number, or what is missing (`granted_rules.MISSING`). `dots` has two skills more, Creeping Chill and Wasting Hex.
The guard, granted and ramped buffs ([granted-buffs.md](../../specs/granted-buffs.md)) are in the mode since #351: both digests stay, and `units.json` changes its pin and digest only.
The monsters and gems of minions ([minion-score.md](../../specs/minion-score.md), `catalog.minion_skills`) are in the mode since #330: no scenario moves, both digests stay, and `units.json` changes in its pins and the digest over them only.
The same holds for `catalog.minion_skills/3`, which adds the action that sets an effect off, cooldown groups and damage over time of chosen monsters.

The minimal digest is the one of the older evidence. The standard mode ranks one more (`spell_staff_final`) and two fewer (the two bows without the Dexterity).

42 of 70 scenarios change. `--causes` switches one option off at a time and lists each one that moves the scenario; a cause can hide behind another, and then it is not listed.

30 change by `hit_rules` alone (whole minimum and maximum damage, whole average damage). Their largest distance to PoB falls from 8.0% to 0 (`freezing_shards_nodes_weapon`).
`dagger_stab` stays 1.3% off (was 2.5%): hit chance 95 against 96, `gain_accuracy_rating_equal_to_intelligence` is not read.

`arc_cold_fire_mix`, `armour_breaker_flat_fire_nodes`, `boneshatter_phys_aspd`, `bow_shot_bare`, `bow_shot_class`, `bow_shot_phys_flat`,
`dagger_stab`, `def_resists`, `fireball_controlled_destruction`, `fireball_fire_nodes`, `fireball_spell_dmg_weapon`, `fireball_witch_ring_amulet`,
`firebolt_cast_speed_ring`, `firebolt_crit_nodes`, `firebolt_elemental_focus`, `freezing_shards_controlled_destruction`,
`freezing_shards_nodes_weapon`, `frostbolt_cold_flat_res_pen`, `frostbolt_cold_nodes`, `ice_shot_elemental_nodes`, `lightning_arrow_conc_area`,
`mace_strike_bare_club`, `mace_strike_phys_pct`, `mixed_01`, `mixed_02`, `spark_added_lightning_amulet`, `spark_lightning_nodes`, `spell_area_phys`,
`spell_staff_final`, `tornado_shot_deadly_poison_pct_acc`

The other 12:

| Scenario | Value | Minimal | Standard | PoB | Cause |
|---|---|---|---|---|---|
| `axe_two_hand` | dps | refused | 0.848 | 0.848 | `open_skills`, `hit_rules`, `block`. Guillotine Drop always hits (`global_always_hit`) |
| `flail_melee` | dps | refused | 1.725 | 1.725 | the same skill |
| `mixed_09` | dps | 6.913 | 20.765 | 20.775 | `keystones`, `hit_rules`. Now ok |
| `mixed_10` | EHP | 862.4 | 0.788 | 0.788 | `keystones` (`hit_rules` for the dps). Now ok |
| `mixed_11` | EHP | 366.7 | 514.0 | 514.0 | `keystones`, `mana`. Now ok |
| `mixed_12` | dps | 9.100 | 8.125 | 8.125 | `keystones` |
| | EHP | 418.2 | 415.2 | 418.2 | `ascendancy`: Pain Attunement also gives the enemy's critical hits more damage, which the PoB record does not read |
| `spell_focus_final` | dps | 9.506 | 11.679 | 11.679 | `damage_conversion`, `hit_rules`. Now ok |
| `spell_mana_arcane` | dps | 10.405 | 11.965 | 11.965 | `ascendancy` |
| `def_es_evasion_armour` | EHP | 647.8 | 648.9 | 654.8 | `ascendancy` (evasion also lowers physical damage taken). What is left is the Sorcery Ward a passive grants, about 8 points, which the mode does not read |
| `def_immunities` | EHP | 837.5 | 907.5 | 837.5 | `ascendancy`. Was ok, now a mismatch, see below |
| `bow_shot_aspd_crit`, `lightning_arrow_phys_lightning` | | scored | refused | | `item_properties`: the bow needs 31 Dexterity, the character has 15. Not possible in the game |

`def_immunities` is the one scenario that was ok and now differs: 907.5 is what the client data gives. Node 25438 has two stats. The first,
`body_armour_grants_unaffected_by_damaging_ailments`, asks for a body armour. The second, `base_physical_damage_reduction_rating_no_display` with 200, has no text of
its own. Its text is on the root of the twelve connected nodes, 9988 (`connected_notables_grant_armour_display`, 200): Armour for each connected notable that is
allocated, without a word on a body armour. The function that sums flat armour reads the stat (index 0x5f08, exe 0x2729052) with no test before it but the one for a
value it already has. The PoB record of the scenario gives the node no armour, and its total is 0. The scenario takes the node without its root, which the game does not allow.

`axe_two_hand`, `flail_melee`, `mixed_12`, `spell_mana_arcane`, `def_es_evasion_armour` and `def_immunities` still differ from their record in at least one field. For the first two and
`spell_mana_arcane` it is only the speed field of the older audit: the speed of the score is equal.
`check_client_score.py` holds every known difference with its fields and its cause, per mode, and exits 0 with both. A difference in another field, or an entry that no longer differs, fails it.

## Skills

The 966 skills of `docs/evidence/OPEN-SKILLS/census.json` on client build 27615557, each stat set with a weapon the census used, by the best of its sets: 215 scored without a gap, 54 scored with one,
206 deal no damage themselves, 491 refused. The runs without a number are 1363 "not covered yet", 542 "deals no damage itself" and 8 "not possible in the game": Cyclone with a
single one-handed sword, PlaytestAttack with a Talisman, and 6 skills whose row names a shield or a Wand, on a build without one. The census has no build with a shield, so Shield
Throw and Soaring Midnight, which score with one, count as refused here. 93 skills have a gap on some stat set (`gap_on_a_stat_set`): the 54, and 39 whose other sets have none. By `hits_err`,
25 of these sets err high, 13 low and 88 unknown.

31 of the 32 skills of `refused_only_when_opened` keep a number with a gap; the hits of Orb of Storms are settled (#391). By `hits_err`, a stat set other than the first is named:

| Errs | Stat sets | |
|---|---|---|
| high | 20 | AbyssalLivingBomb, AbyssalPact, BladeVortex, Bunkerbuster, DetonateDead, HammerOfNgamahu, HammerOfTheGods, Hexblast, LightningWarp, LivingBomb, MagneticSalvo, ParryDagger, ParryQuarterstaff, ParrySword, ParrySwordTwoHand, PowerSiphon, RainOfSteel, Redirection, Snap, VileDisruption |
| low | 1 | BallLightning |
| unknown | 19 | BladeVortex (set 2), BladeVortex (set 3), CorpseCloud (set 2), FangsOfAgnarDivide, FangsOfAgnarDivide (set 2), FangsOfAgnarDivide (set 3), FrostWall, FrozenLocus (set 2), FungalTerrain (set 2), GalvanicFieldBuff (set 2), HammerOfNgamahu (set 2), HammerOfNgamahu (set 3), MagneticSalvo (set 2), Sandblast (set 2), TempestBell (set 2), TempestBell (set 3), Thunderstorm, VolatileDead (set 2), VolatileDead (set 3) |

The delayed blasts of #436 come with the open skills snapshot (`docs/evidence/FUSED-SKILLS/README.md`), so these numbers differ from the minimal scorer: Earthquake adds its
blast (level 20, two-hand mace: 104.5 dps, 16.5 for the slam alone), Explosive Spear scores (56.9, refused by the minimal scorer), Pestilent Volley and Frost
Bomb keep their number on a bare build. What that report leaves open (the hit of the projectile as it lands, the blasts of a repeated hit) is a gap here too, and errs low. No scenario of
the reference uses one of the four.

## No stat read twice

`--stats` scores three bare builds (attack, cold spell, lightning spell) with each of 4504 mods and nodes alone, and leaves out each option in turn. 551 move a
value. A stat read by two layers would move the same value in two ways. 14 rows do, from three carriers, and each carrier has two effects that both count:

| Carrier | Two effects |
|---|---|
| mod `AlloyCastSpeedDamageAsExtraColdHybrid1` | cast speed, and damage gained as cold |
| node 30904 | mana lost before life, and maximum life and mana |
| node 58646 | adaptation, and elemental damage taken |

The same probe on two equipped builds (attack and spell, conditions of the stat declared, requirements ignored; not part of the script) took the 5235 stat sets that move a value only there. Four more
carriers move EHP in two ways, each with two effects: nodes 60913 (Life, and armour), 49340 (Strength, and armour), 59759 (chaos resistance, and physical damage taken as chaos) and
65173 (less Evasion, and evasion against physical damage). Without `support_wording` nearly every damage stat moves by another factor, because the supports then share
its additive sum. That option reads the texts of supports only, no worn stat. The probe found one stat that a second option lost: Giant's Blood on an item, now fixed.
Not covered: two carriers together, and a stat that moves nothing in the mode but would without one option (checked only for the options that take a stat off an item
before the others see it: item properties, socketables, Mage's Legacy).

## Checks of the single models, with the standard scorer in place of their own

| Result | Checks |
|---|---|
| pass | paid pools, damage over time, movement, stun, ailments, block, aura, action rules, Dreamer's Wrath, condition derivations, timing, item properties, charges economy, conditions, spirit, gem levels, resources, trigger skills, unique jewels |
| pass once the attributes their builds lack are given | curse and warcry, held buffs, debuffs, on block |
| pass once the Spirit their builds lack is given too | minion score, offerings |
| differ, explained | flat added damage (expects unrounded damage), deployables claims (whole damage hides +1 totem level at low damage), sustain (its builds wear two supports of one category), ascendancy (some stats are also read by the defence layer, with the same value once), triggered skills (two rows with Ice Strike: the open skills rules count its three steps, the third as long as two, so 1.47 uses a second and not 1.96) |
| pass | elemental score: the 12 cases give the same dps as its own scorer, only the coverage share differs |
| pass once the attributes their builds lack are given | charge skills: 24 of 24 rows. With them kept, the staff needs 25 Dexterity and 12 Intelligence and the mode refuses the builds |
| pass | support effects, whole, in nine parts by name (13 to 244 seconds each): 295 pairs, the 294 of `docs/evidence/SUPPORTS-379` and one more. All 230 `modeled` and 24 `modeled_declared` pairs move a score, and 19 of the 41 `partial` ones. Two pairs of Pin need more than the 12 skills the check tries (`--tries 400`) |

## Coverage map

`units.json` is the output of `python scripts/check_second_options.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/STANDARD-MODE/units.json`
(about four minutes; a new pin or option needs it again, a unit test checks that). It scores, in the standard mode, a build with and without each stat that was partial for a second option:
18 mod and node stats and 136 own stats of 49 skills move a score by more than one part in 10000. Every unit that goes up was run this way, not a sample. It also scores every stat set of the
census with every weapon class. Rule: `docs/specs/standard-mode.md`. On a new collection of main a1ca3399:

| | Units | |
|---|---|---|
| up | 141 | 81 to modeled, 60 to modeled_declared |
| down to partial, the whole skill has a gap | 224 | 34 of the 38 skills with a gap; the other 4 had no modeled unit |
| down to partial, the mode refuses the skill | 210 | 68 skills |
| down to partial, only an unsettled stat set has the stat | 93 | 51 skills |
| to modeled_declared, the second area radius | 23 | 21 skills |
| modeled | 12673 to 12289 of 28867 | 43.90% to 42.57% |
| modeled_declared | 1371 to 1369 | |
| partial | 4100 to 4486 | |

Up, by model: movement 57 (declared, the player's route is), skill geometry 23 (3 declared), open skills 17, conditions 11, marks 9, always hit 8, held buffs 6, on block 4,
damage conversion 2, glancing blows 2, damage taken over time 1, mana 1.

The figure falls because a skill counted as modeled while the mode refuses it, or gives it a number that something is missing from.

The channels and repeating skills of #391 came after that table, on the same collection: modeled 12289 to 12294, modeled_declared 1369 to 1372, partial 4486 to 4504, missing 9416 to 9390.
What goes up to modeled is of Orb of Storms, whose number has no gap now. The other 11 skills have one, so their units are partial at most. 48 skills have a gap on the whole skill.

The weapon needs of #391 ([WEAPON-NEEDS](../WEAPON-NEEDS/README.md)) came after that, on a new collection of main 6e83a5b0: modeled 12294 to 12298 (one unit each of the four skills without a gap),
modeled_declared 1372 as before, partial 4504 to 4523, missing 9390 to 9367. On client build 27615557, main c226b954: modeled 12332 to 12336, modeled_declared 1372 as before,
partial 4514 to 4533, missing 9450 to 9427, of 28979. The own weapon stats of the eight skills with a gap are partial. 56 skills have a gap on the whole skill, shields included.

The granted skills of #329 (131 of 204 triggered skills score) came after that, on client build 27615557, main 5fee6a81: modeled 12336 as before, modeled_declared 1372 to 1382, partial 4533 to 4551,
missing 9427 to 9399. The 28 units are stats of Harbinger of Madness (5), Arctic Armour, Briarpatch (4 each), Radiance, Flamewalker, and of gems that release another skill. A skill with something
named as not covered is partial. The census does not change: 215, 54, 206 and 491.
The guard, granted and ramped buffs of #351, on main 0b91c0d4: modeled 12359 to 12372, modeled_declared 1405 to 1421, partial 4517 to 4538, missing 9387 to 9337.
The effects of chosen monsters of #330, on main 41f5e14a: modeled 12372 to 12573, modeled_declared 1421 to 1459, partial 4538 to 4299, missing 9337 as before.

* Weapons: the skills refused for a weapon the engine did not read are now read, except the thrown axe.
* Glancing Blows moved EHP by 0.0005 on a bare build, which was noise. On an evading build (Dexterity, Evasion and deflection nodes) it moves EHP by 3%, so its two units go up.
* Of the six stats on a block, four move the moment of death under `score_block`: Life, Guard, and Energy Shield lost and recovered. The recharge of Energy Shield and Mana move nothing.
* Of the six maximum Mana stats only `oracle_maximum_mana_+%_final` moves a score on every plain build. The other eleven units stay partial.
* Refused skills keep 380 units of 123 skills since #329, counted on client build 27615557: 372 of 120 before it, and 8 of Arctic Armour, Radiance and Flamewalker.
  All are read by another model than the hit. The older count, 373 of 121: triggers 196, totems and traps 42, energy triggers 39, minions 36, own damage over time 16,
  warcries 12, offerings 10, empowering skills 7, marks 6, Dreamer's Wrath 5, buffs 4. That model gives each of these skills a number in the mode (declared events, shades and commands given).
* Second area radius: 35 radii of the bench move only when the area is declared, 11 never, none undeclared. The rest are of skills without a clean number.
* The skills no player can get lose 36 units by the same rules and keep 27. They are counted as before.

48 partial units have a reason that names only an option of the mode. None goes up: 39 moved no score or were not tried, and now say so. 9 belong to a skill without a clean number,
and now give that as the reason. The other partial units with a second option in their reason name more: scored for n of m skills, gems, minions or marks; read for one kind of skill or
use only; a report field (timing); a declared kill rate or presence; Mana that reaches the survival only through Mind Over Matter.

## Triggered skills, heralds and event skills (#438)

The mode holds the joined snapshot, 169 skills. With the snapshot of `check_triggered_skills.py` each skill was scored with its own scorer and with the standard one: both
score the same 92 and refuse the same 77. Before a fix the mode refused four of them, the two heralds of ice and thunder and their unique versions: the open skills rules
asked when their later stat set hits, which the trigger answers. 50 of the 92 differ in dps, by whole damage and by the three steps of Ice Strike as the source.

`TriggeredHaemocrystalsPlayer` falls at some higher attack speeds, because the events that a cooldown lets through are counted in whole uses. The scorer of #438 has
the same steps (436 dps at 180% speed, 350 at 200%); its check does not try those speeds. The steps are what a cooldown does to events at a fixed pace
(`docs/specs/heralds-and-events.md`, choice 9).

## Client build

Before `weapon_needs` the mode read 57 captures. 56 were given the build number of another client, one at a time, and `modes.standard` refused each time. The other one, the client constants,
compares its hash while it reads. A kept capture is used only from the folder of the same build, index size and index time, and only with a pinned hash, so builds
cannot mix.


Every pin of the mode is of build 27491293. Steam queued build 27615557 on 2026-12-23, and the engine reads no client while an update is pending. The last
runs therefore read a local copy of build 27491293. `check_item_properties_score.py` with its own scorer gives the same file on this branch and on main f6083475. The single
model checks and the probe on equipped builds ran before the join with b2c2b153, `reference.json`, both digests and the triggered skill check after the join with a1ca3399.

## Open

* The 93 skills with a gap, and the 491 refused ones.
* A skill that a passive grants (Sorcery Ward) is not read, and the score does not say so.
* A stat whose reason for partial names more than a second option, see the coverage map above.
