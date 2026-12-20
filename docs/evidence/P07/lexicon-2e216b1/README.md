# PoB scenarios for lexicon stats (PoB 0.26.0, commit 2e216b1)

> Digest note (#292): the damage snapshot hash is now `890901cb...` (was `6a14155b...`; the support catalog is v3, read from the client stat text). The commands below use it; the results are unchanged; the typed-hit/4 and typed-hit/5 command lines are retired audits and only historical (the rule label of scored builds reads typed-hit/8 where it read typed-hit/6). See `docs/evidence/P07/supports-client-434e656/README.md`.

31 scenarios computed by Path of Building PoE2 0.26.0 at commit 2e216b1, passive tree 1_0, 8 classes, character levels 30 to 89.
They exercise stats that the client stat lexicon (docs/specs/passives.md, #259) reads and the old hand tables did not:
`targets.json` lists 195 targeted stat ids, 59 that the lexicon names and PoB has no template for (`no_pob_template`) and 136 that PoB
parses too (`pob_has_template`). Nodes are allocated directly, gear is rolled at 50% of each range (Rare items, `Implicits: 0`), enemy
None at the character level, quality 0. Default weapon skills run above gem level 1 (`skill_level` records it). PoB is a test oracle here.

| File | Content |
|---|---|
| `scenarios_lex_in.json` | The scenario definitions (class, level, skill, nodes, items with mod ids and PoB roll lines, targets). Same shape as `../pob-scenarios-2e216b1/scenarios_in.json`. |
| `pob_lex_hits.json` | PoB hit outputs, in the `--pob-hits` format of `check_typed_v4.py`, `check_typed_v5.py` and `check_typed_v6.py`. Each scenario carries `targets` and `carried_node_stats`. |
| `pob_lex_def.json` | PoB defence outputs (`pob_def` per scenario), read by `check_defences.py` (it also reads the `pob_def_items.json` shape). |
| `typed6_hit_output.txt` | Output of the typed-hit/6 hit command below: the scenario results, the coverage summary and one line per target stat (`--detail`). |
| `targets.json` | Per targeted stat: scenarios, carrier (node or item mod), PoB template, class and why it was chosen. |
| `pob_lex_raw.json`, `pob_lex_def_raw.json` | Runner output before `assemble_lex.py`. |
| `scripts/` | `list_targets.py`, `gen_lex_inputs.py` (build the inputs), `runner_lex.lua`, `runner_lex_def.lua`, `run_lex.py` (run them), `assemble_lex.py` (build the result files). Paths are arguments. |

## Reproduce the dataset

Needs a PoB checkout at 2e216b1, `pob2-mcp` on the path, and the client excerpts (`passive-excerpt`, `gear-excerpt`, as for the other P07 sets).
`$runs` is a directory holding `passive-excerpt/`, `gear-excerpt/` and `lexicon-excerpt/` (with `client_stats_snapshot.json` from
`python -m pob2opt.catalog.client_stats --install $game --tools $tools --out ...`).

```powershell
python -I scripts/list_targets.py <this worktree> $runs        # candidates.json
python -I scripts/gen_lex_inputs.py $runs                      # scenarios_lex_in.json, targets.json
python scripts/run_lex.py <PoB checkout at 2e216b1> $runs/lexicon-excerpt   # pob_lex_raw.json, pob_lex_def_raw.json
python -I scripts/assemble_lex.py $runs/lexicon-excerpt $runs/passive-excerpt   # pob_lex_hits.json, pob_lex_def.json
```

## Audits

`$game`, `$tools` as in the specs; repo root; hashes for build 27491293: constants `6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b`,
class base `01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf`, passives
`ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a`, gear `188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8`, armour bases
`1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b`. Both audits print the ok and mismatch counts and, with `--targets`,
the coverage per targeted stat: applied (a row reached the hit or the defence totals), unapplied (a row exists; the consumer leaves it
out, with the reason), refused (no row: the lexicon cannot read the stat, with the reason) and not run (the scenario could not be mapped).

Defences (`check_defences.py`, expected: 28 ok, 3 allowed, exit 0; records `505cba5d70c832217aa36b54d8fcab4804b519957b3c07ea40f432d1fc4abe26` with the allow list):

```powershell
python scripts/check_defences.py --install $game --tools $tools --class-base-hash 01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash 188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8 --armour-hash 1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --class-stats docs/evidence/P07/defence-2e216b1/class_stats.json --pob-defences docs/evidence/P07/lexicon-2e216b1/pob_lex_def.json --scenarios docs/evidence/P07/lexicon-2e216b1/scenarios_lex_in.json --targets docs/evidence/P07/lexicon-2e216b1/targets.json --allow def_max_resists,mixed_10,mixed_11
```

> Retired (#259 PR 2): the typed-hit/5 audit below (`check_typed_v5.py` as a command) no longer exists with `catalog.gear_mods/1`; its first digest line is printed by `check_typed_v6.py`.

Hit (typed-hit/5, expected: 10 ok, 21 allowed, exit 0; the first line is the unchanged typed-hit/5 scenario digest `a12ee642954391e3d1932de870c99282c693598003c0b365123397f7faecfba1`):

```powershell
python scripts/check_typed_v5.py --install $game --tools $tools --conversions-hash 15d773ddae09da0d4245ac9b430d3e4a21d4882236aa35e764badfc95dff2526 --cost-hash 449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3 --timing-hash d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895 --profile-hash 28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77 --damage-hash 890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash e7b55cc8446cace9653a3be96bbdd80adbd407b2159ff9b934f628acf49e3dbe --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --pob-hits docs/evidence/P07/lexicon-2e216b1/pob_lex_hits.json --targets docs/evidence/P07/lexicon-2e216b1/targets.json --allow sword_one_hand,spear_stab,quarterstaff_strike,def_spirit_misc,mixed_05,mixed_07,axe_two_hand,flail_melee,crossbow_shot,mixed_06,rain_of_arrows_misc,def_max_resists,def_life_mana,dagger_stab,bow_shot_class,spell_area_phys,spell_focus_final,spell_staff_final,spell_mana_arcane,mixed_09,mixed_12
```

## Results

### Defences: 28 ok, 3 mismatch

Every mismatch is a row the engine lists as `ignored` or `refused` (none is a wrong value on an applied row). def_life_mana and def_es_evasion_armour now equal PoB: MORE rows of Life, Mana, Armour and Evasion are summed. None is allowed without a cause:

| Scenario | Difference | Cause |
|---|---|---|
| def_max_resists | Chaos resistance 51 against PoB 85 (total 102) | Node 59759 `chaos_damage_resistance_is_doubled` is a FLAG row (ignored: not a defence stat). The doubling rule is not modeled. |
| mixed_10 | Life 1174 against 1, Mana 420 against 0 | Six keystones are FLAG rows, listed as ignored (`keystone_chaos_inoculation`, `keystone_eldritch_battery`, `keystone_blood_magic`, `keystone_charge_cycle`, `keystone_conduit`, `keystone_bulwark`); PoB's Life 1 is Chaos Inoculation's. Keystone rules are not modeled. Which keystone gives Mana 0 is unverified. |
| mixed_11 | Life 494 against 486, Armour 0 against 7, Evasion 7 against 0 | Six keystones are FLAG rows, listed as ignored (`keystone_iron_reflexes` converts evasion to armour, which fits the swap; `keystone_glancing_blows`, `keystone_giants_blood`, `keystone_emergency_aid`, `keystone_eternal_youth`, `keystone_mana_shield`). Their rules are not modeled. The Life difference is attributed to them by exclusion, unverified. |

Defence coverage of the 195 targets: 33 applied, 143 unapplied, 19 refused (after #259 PR 2: 33 applied, 162 unapplied, 0 refused: the 19 refusals were the gear hand table's; with `gear_mods/1` retired the lexicon reads those item stats and the defence model does not use their rows; the `records` digest `505cba5d...` is unchanged). Applied are 33 of the `pob_has_template` stats (life, mana, energy shield,
evasion, armour, resistances, maximum resistances, spirit, and their MORE stats). Unapplied: hit stats and flags (the defence consumer reads defence names only: 'not a defence stat'). Refused: 10 `pob_has_template` and 9 `no_pob_template` stats the lexicon cannot read.

### Hit (typed-hit/5): 10 ok, 21 allowed

Allowed scenarios and why. Both mismatches marked verified were rerun with the weapon-class rows applied (an experiment, not committed) and then equal PoB.

| Scenarios | Status | Cause |
|---|---|---|
| dagger_stab, bow_shot_class | mismatch | The weapon-class rows (`dagger_damage_+%`, `dagger_attack_speed_+%`, `critical_strike_multiplier_with_dagger_+`; `bow_damage_+%`, `bow_attack_speed_+%`, `bow_accuracy_rating_+%`, ...) are unapplied by design (the hit does not apply weapon classes yet). Verified: with the rows applied both scenarios match PoB exactly. |
| spell_area_phys, spell_staff_final | mismatch | Gear refuses the weapon and focus mods `spell_physical_damage_+%`, `wand_mod_all_spell_damage_+%_final`, `staff_mod_all_spell_damage_+%_final` (the gear hand table, #238; gear is not switched this round). `spell_staff_final` also has passive gain-as rows (unapplied, kind EXTRA, open subject). Cause read from the refused list. |
| spell_focus_final | mismatch | Passive gain-as rows (`ElementalDamageGainAsFire`, `ColdDamageGainAsLightning`) are EXTRA rows, open subject, unapplied; PoB's fire and cold ends [0, 1] come from them. Also refused: `foci_mod_all_spell_damage_+%_final` (gear). |
| spell_mana_arcane | mismatch | Cast speed 1.045 against 0.909: `base_should_have_arcane_surge_from_stat` (the Arcane Surge buff) is a FLAG row, open subject, unapplied. |
| mixed_09 | mismatch | PoB gives fire damage only: `keystone_avatar_of_fire` is a FLAG row, unapplied (its conversion rule is not modeled). |
| mixed_12 | mismatch | PoB crit chance 0: `resolute_technique` is a FLAG row, unapplied. |
| sword_one_hand, spear_stab, quarterstaff_strike, def_spirit_misc, mixed_05, mixed_07 | unmapped | No client base of the weapon's class reproduces PoB's weapon block (the base tables differ: Broadsword 9 to 12 at 1.5, Hunting Spear 10 to 17, Wrapped Quarterstaff 7 to 12). |
| axe_two_hand, flail_melee, crossbow_shot, mixed_06, def_life_mana | refused | `missing weapon or unsupported requirement`: the typed-hit replay does not model that skill's weapon requirement (two-handed axe, flail, crossbow). |
| rain_of_arrows_misc, def_max_resists | refused | `two weapons worn: ambiguous`: a quiver or shield in Weapon 2 counts as a second weapon in the hit replay. |

The causes of spell_area_phys, spell_staff_final, spell_focus_final, spell_mana_arcane, mixed_09 and mixed_12 are read from the engine's refused and
unapplied lists; a rerun with those rows applied was not done (unverified). No wrong value comes from an applied lexicon row.

Hit coverage of the 195 targets: 0 applied (no unconditional named row of these stats reaches the hit), 170 unapplied, 25 refused, 0 not run. The command prints the per-reason lists. (Before `hit_coverage` mapped PoB's quarterstaff type `Staff` to the client class `Warstaff`, 19 targets were `not run` and the others 154 and 22.)
Unapplied are the weapon-class stats (`weapon class: needs <class>`), defence names (`modifier name not used by the hit`), names with no consumer
(`AreaOfEffect`, `Duration`, `ManaRegen`, ...) and open subjects. This is the list of rows the next round turns on: applying a weapon-class row when
the worn weapon matches is what fixes `dagger_stab` and `bow_shot_class`.

## Hit (typed-hit/6)

`--gear-hash` is the `catalog.gear_mods/2` snapshot (`python -m pob2opt.catalog.gear --install $game --tools $tools`; since #259 PR 2 it captures `gear_mods/2` by default and the `--schema` option is gone), which selects the rule.
Expected: 14 ok, 17 allowed, exit 0. The first three output lines are the ones of the typed-hit/6 command in `../pob-scenarios-2e216b1/README.md` (digests
`a12ee642...`, `723790ed...`, `1a7ef8f6...`). `--detail` prints one line per target stat: its status, the reason and the scenarios that carry it.

```powershell
python scripts/check_typed_v6.py --install $game --tools $tools --conversions-hash 9011172d1174756786dd947b866c458e3778b5008fb43b830fba6c6b431bbbc4 --cost-hash 449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3 --timing-hash d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895 --profile-hash 28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77 --damage-hash 890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash 188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8 --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --pob-hits docs/evidence/P07/lexicon-2e216b1/pob_lex_hits.json --targets docs/evidence/P07/lexicon-2e216b1/targets.json --detail --allow sword_one_hand,spear_stab,quarterstaff_strike,def_spirit_misc,mixed_05,mixed_07,axe_two_hand,flail_melee,crossbow_shot,mixed_06,def_life_mana,rain_of_arrows_misc,def_max_resists,spell_focus_final,spell_mana_arcane,mixed_09,mixed_12
```

Result: `dagger_stab` and `bow_shot_class` are ok (the weapon-class rows apply), and so are `spell_area_phys` and `spell_staff_final` (the weapon and focus
mods `spell_physical_damage_+%`, `wand_mod_all_spell_damage_+%_final`, `staff_mod_all_spell_damage_+%_final` now come from the gear lexicon). The other
mismatches and the refused and unmapped scenarios are as below.

Hit coverage of the 195 targets: 40 applied, 155 unapplied, 0 refused, 0 not run. Applied are 35 weapon-class stats (the quarterstaff ones included),
`attack_critical_strike_chance_+%`, `foci_mod_all_spell_damage_+%_final`, `wand_mod_all_spell_damage_+%_final`, `staff_mod_all_spell_damage_+%_final` and
`spell_physical_damage_+%`. Unapplied are defence names (`modifier name not used by the hit`, 33), names with no consumer (`AreaOfEffect`, `ManaRegen`,
gain-as names with a non-skill source, ...), open subjects (97) and one scaled stat. The full list is in `typed6_hit_output.txt`.

### Causes of the 17 allowed scenarios, rechecked by rerun

Each cause was checked by rerunning the scenario with the blamed input changed (experiments on a copy of the engine, not committed), not by reading the unapplied lists.

| Scenarios | Rerun | Result |
|---|---|---|
| sword_one_hand, spear_stab, quarterstaff_strike, def_spirit_misc, mixed_05, mixed_07 (unmapped) | Weapon base replaced by a copy of a client base of the class with PoB's damage, rate and crit | All six equal PoB, including the weapon-class rows of the quarterstaff and spear. The cause is the weapon base tables (Broadsword 9 to 12 at 1.5, Hunting Spear 10 to 17, Wrapped Quarterstaff 7 to 12), nothing else. |
| axe_two_hand, flail_melee (Guillotine Drop, requirement `Any Martial Weapon`) | Requirement accepted | Still mismatch: hit chance 100 against 90 and 97, crit 5 against 4.5 and 10 against 9.7, speed 0.0997 against 0.618 and 0.769. The requirement refusal hides the skill's own timing and hit rules. |
| crossbow_shot, def_life_mana, mixed_06 | Requirement `Crossbow` and the crossbow class gate lifted | Only the speed differs (PoB 1.067 and 1.255, engine 1.2325 and 1.45). Damage, crit and hit chance equal PoB. Crossbow attack time is the next gap. |
| def_max_resists | A shield in Weapon 2 no longer mapped to a weapon base | ok. The cause is `build_scenario`, which maps every item in a weapon slot to a weapon base ("two weapons worn"). |
| rain_of_arrows_misc | The same | Refused by the manual gem gate (#221) next. |
| spell_focus_final | Gain-as rows applied (`Elemental` as a source expands to fire, cold and lightning) | ok. `conversion.py` has no consumer for the passives' non-skill gain-as rows. |
| spell_mana_arcane | +15% cast speed for `base_should_have_arcane_surge_from_stat` | ok. 15 is back-solved (PoB 1.0455 over engine 0.9091 is 1.15); what the Arcane Surge buff gives is unverified. |
| mixed_12 | Crit chance 0 for `resolute_technique` | ok. |
| mixed_09 | All damage converted to fire (100%) for `keystone_avatar_of_fire` | Not equal: fire 16.98 to 28.3 against PoB 13 to 21. The keystone rule is not modeled and the forced rule is a guess. |

### Why the 320 named tree stats changed nothing

The vocabulary round names more stats, but a named row only reaches the hit when the hit reads its name. Rows per scenario under typed-hit/6:

| Scenario | Rows | Outcome |
|---|---|---|
| sword_one_hand, axe_two_hand, spear_stab, crossbow_shot | 8, 6, 5, 4 | All applied (weapon-class and damage rows that were already named). Nothing new to apply. |
| flail_melee, dagger_stab, bow_shot_class | 7, 5, 6 | 5, 4, 5 applied; the rest open subjects (`melee_splash`, `gain_accuracy_rating_equal_to_...`, `bow_attacks_have_culling_strike`). |
| quarterstaff_strike | 5 | 4 applied, 1 attribute (no effect on the hit). |
| rain_of_arrows_misc | 6 | 2 applied; `ProjectileSpeed` and `AreaOfEffect` have no consumer; 1 open subject; 1 scaled (`additional_base_critical_strike_chance`, 1/100). |
| spell_area_phys, spell_staff_final | 7, 5 | 2 and 1 applied; `AreaOfEffect`, `CooldownRecovery`, `Duration` and the gain-as names have no consumer. |
| spell_focus_final | 9 | 1 applied; 8 no consumer (gain-as names, `ChillMagnitude`, `ShockChance`, ...); 3 refused (`base_reduce_enemy_*_resistance_%`, variants differ in wording). |
| spell_mana_arcane | 14 | 0 applied; `ManaRegen` has no consumer, 9 open subjects (Arcane Surge, ...), `Mana` is a defence name, 4 refused. |
| def_* scenarios | 5 to 25 | Defence names (not used by the hit), open subjects, conditions (`requires ...`), no consumer. None applied. |
| mixed_01 to mixed_12 | 5 to 11 | Almost all open subjects (keystones and flags, `resolute_technique`, `keystone_avatar_of_fire`), a few conditions, `no consumer` names. 0 applied. |

A row changes the hit only when the hit reads its name (damage, crit, accuracy and speed names). The names seen above without a consumer are `AreaOfEffect`, `ManaRegen`,
`CooldownRecovery`, `Duration`, `ProjectileSpeed`, `StunThreshold`, `MovementSpeed`, the charge names and the non-skill gain-as names. Which of these are the 320 stats of the
vocabulary round was not diffed row by row (unverified); the table is the state under typed-hit/6.
