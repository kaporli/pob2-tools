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
| standard | `eec6cf52b8c914e7e7129ab0f3619c864fc01b0f47d24f0f91cb98f239eab3e3` | 27 of 45 |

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
| `axe_two_hand` | dps | refused | 0.757 | 0.848 | `open_skills`, `hit_rules`. Guillotine Drop has `global_always_hit`, which is unread (`unread` in the open skills census): the hit chance is 90%, not 100% |
| `flail_melee` | dps | refused | 1.628 | 1.725 | the same skill, hit chance 95% |
| `mixed_09` | dps | 6.913 | 20.765 | 20.775 | `keystones`, `hit_rules`. Now ok |
| `mixed_10` | EHP | 862.4 | 0.717 | 0.788 | `keystones` (`hit_rules` for the dps) |
| `mixed_11` | EHP | 366.7 | 514.0 | 514.0 | `keystones`, `mana`. Now ok |
| `mixed_12` | dps | 9.100 | 8.125 | 8.125 | `keystones` |
| | EHP | 418.2 | 415.2 | 418.2 | `ascendancy` (Pain Attunement) |
| `spell_focus_final` | dps | 9.506 | 11.679 | 11.679 | `damage_conversion`, `hit_rules`. Now ok |
| `spell_mana_arcane` | dps | 10.405 | 11.965 | 11.965 | `ascendancy` |
| `def_es_evasion_armour` | EHP | 647.8 | 648.9 | 654.8 | `ascendancy` (evasion also lowers physical damage taken) |
| `def_immunities` | EHP | 837.5 | 907.5 | 837.5 | `ascendancy`. Was ok, now a mismatch, see below |
| `bow_shot_aspd_crit`, `lightning_arrow_phys_lightning` | | scored | refused | | `item_properties`: the bow needs 31 Dexterity, the character has 15. Not possible in the game |

`def_immunities` is the one scenario that was ok and now differs: 907.5 is what the client data gives. Node 25438 has two stats. The first,
`body_armour_grants_unaffected_by_damaging_ailments`, asks for a body armour. The second, `base_physical_damage_reduction_rating_no_display` with 200, has no text of
its own. Its text is on the root of the twelve connected nodes, 9988 (`connected_notables_grant_armour_display`, 200): Armour for each connected notable that is
allocated, without a word on a body armour. The function that sums flat armour reads the stat (index 0x5f08, exe 0x2729052) with no test before it but the one for a
value it already has. The PoB record of the scenario gives the node no armour, and its total is 0. The scenario takes the node without its root, which the game does not allow.

`check_client_score.py` in the standard mode gives the standard digest and fails on three scenarios, `def_immunities` and the two bows: they are not on its list of known causes.

## Skills

The 965 skills of `docs/evidence/OPEN-SKILLS/census.json`, each stat set with a weapon the census used: 210 scored without a gap, 38 scored with one, 717 refused.
The refused runs are 1712 "not covered yet" and 233 "not possible in the game".

All 32 skills of `refused_only_when_opened` keep a number with a gap. By `hits_err`, a stat set other than the first is named:

| Errs | Stat sets | |
|---|---|---|
| high | 20 | AbyssalLivingBomb, AbyssalPact, BladeVortex, Bunkerbuster, DetonateDead, HammerOfNgamahu, HammerOfTheGods, Hexblast, LightningWarp, LivingBomb, MagneticSalvo, ParryDagger, ParryQuarterstaff, ParrySword, ParrySwordTwoHand, PowerSiphon, RainOfSteel, Redirection, Snap, VileDisruption |
| low | 2 | BallLightning, OrbOfStorms |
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
| not finished in 9 minutes | support effects |
| not run this way | elemental score, charge skills |

## Coverage map

`units.json` is the output of `python scripts/check_second_options.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/STANDARD-MODE/units.json`
(under a minute; a new pin needs it again, a unit test checks that). It scores, in the standard mode, a build with and without each stat that was partial for a second option: 17 mod and node stats and 129 own stats of
41 skills move a score, 44 move none. It also names the skills that the mode never scores without a gap. Every unit that goes up was run this way, not a sample. Rule: `docs/specs/standard-mode.md`. On a new collection of main a1ca3399:

| | Units | |
|---|---|---|
| up | 142 | 85 to modeled, 57 to modeled_declared |
| down to partial | 224 | of 34 of the 38 skills with a gap; the other 4 had no modeled unit |
| modeled | 12673 to 12606 of 28867 | 43.90% to 43.67% |
| modeled_declared | 1371 to 1356 | |

Up, by model: movement 57 (declared, the player's route is), skill geometry 23, open skills 17, mana 11, conditions 11, marks 9, held buffs 8, damage conversion 2,
glancing blows 2, damage taken over time 1, client rules 1.

The figure falls because the skills with a gap counted as modeled before: the minimal scorer gives them a number and says nothing of what is missing.

Still partial although a second option is named in the reason, because the reason names more: scored for n of m skills, gems, minions or marks; read for one kind of skill or
use only; a report field (timing); a declared kill rate or presence; Mana that reaches the survival only through Mind Over Matter. 13 units of the opened grenade and
spear skills are partial with "only with open_skills on" alone: their stat moved no score or was not tried (ailment chances and multipliers, projectile counts).

## Triggered skills, heralds and event skills (#438)

The mode holds the joined snapshot, 169 skills. With the snapshot of `check_triggered_skills.py` each skill was scored with its own scorer and with the standard one: both
score the same 92 and refuse the same 77. Before a fix the mode refused four of them, the two heralds of ice and thunder and their unique versions: the open skills rules
asked when their later stat set hits, which the trigger answers. 50 of the 92 differ in dps, by whole damage and by the three steps of Ice Strike as the source.

`TriggeredHaemocrystalsPlayer` falls at some higher attack speeds, because the events that a cooldown lets through are counted in whole uses. The scorer of #438 has
the same steps (436 dps at 180% speed, 350 at 200%); its check does not try those speeds. The steps are what a cooldown does to events at a fixed pace
(`docs/specs/heralds-and-events.md`, choice 9).

## Client build

The mode reads 57 captures. 56 were given the build number of another client, one at a time, and `modes.standard` refused each time. The other one, the client constants,
compares its hash while it reads. A kept capture is used only from the folder of the same build, index size and index time, and only with a pinned hash, so builds
cannot mix.


Every pin of the mode is of build 27491293. Steam queued build 27615557 on 2026-12-23, and the engine reads no client while an update is pending. The last
runs therefore read a local copy of build 27491293. `check_item_properties_score.py` with its own scorer gives the same file on this branch and on main f6083475. The single
model checks and the probe on equipped builds ran before the join with b2c2b153, `reference.json`, both digests and the triggered skill check after the join with a1ca3399.

## Open

* `global_always_hit` on a skill outside the block score and the triggered ones.
* The 32 skills above, and the 717 refused ones.
* A stat whose reason for partial names more than a second option, see the coverage map above.
