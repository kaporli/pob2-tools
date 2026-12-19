# PoB scenarios for lexicon stats (PoB 0.26.0, commit 2e216b1)

31 scenarios computed by Path of Building PoE2 0.26.0 at commit 2e216b1, passive tree 1_0, 8 classes, character levels 30 to 89.
They exercise stats that the client stat lexicon (docs/specs/passives.md, #259) reads and the old hand tables did not:
`targets.json` lists 195 targeted stat ids, 59 that the lexicon names and PoB has no template for (`no_pob_template`) and 136 that PoB
parses too (`pob_has_template`). Nodes are allocated directly, gear is rolled at 50% of each range (Rare items, `Implicits: 0`), enemy
None at the character level, quality 0. Default weapon skills run above gem level 1 (`skill_level` records it). PoB is a test oracle here.

| File | Content |
|---|---|
| `scenarios_lex_in.json` | The scenario definitions (class, level, skill, nodes, items with mod ids and PoB roll lines, targets). Same shape as `../pob-scenarios-2e216b1/scenarios_in.json`. |
| `pob_lex_hits.json` | PoB hit outputs, in the `--pob-hits` format of `check_typed_v4.py` and `check_typed_v5.py`. Each scenario carries `targets` and `carried_node_stats`. |
| `pob_lex_def.json` | PoB defence outputs (`pob_def` per scenario), read by `check_defences.py` (it also reads the `pob_def_items.json` shape). |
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
class base `47187066512830bb51c9d9b03cf096c5ba9e899f0159072df37a77b98ce6d188`, passives
`ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a`, gear `e7b55cc8446cace9653a3be96bbdd80adbd407b2159ff9b934f628acf49e3dbe`, armour bases
`1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b`. Both audits print the ok and mismatch counts and, with `--targets`,
the coverage per targeted stat: applied (a row reached the hit or the defence totals), unapplied (a row exists; the consumer leaves it
out, with the reason), refused (no row: the lexicon cannot read the stat, with the reason) and not run (the scenario could not be mapped).

Defences (`check_defences.py`, expected: 26 ok, 5 allowed, exit 0; records `b3a1d2ba0c35e8e769dc9f1b21c4b7dc226e409825bfcfb67437e7ea1af756bd` with the allow list):

```powershell
python scripts/check_defences.py --install $game --tools $tools --class-base-hash 47187066512830bb51c9d9b03cf096c5ba9e899f0159072df37a77b98ce6d188 --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash e7b55cc8446cace9653a3be96bbdd80adbd407b2159ff9b934f628acf49e3dbe --armour-hash 1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --class-stats docs/evidence/P07/defence-2e216b1/class_stats.json --pob-defences docs/evidence/P07/lexicon-2e216b1/pob_lex_def.json --scenarios docs/evidence/P07/lexicon-2e216b1/scenarios_lex_in.json --targets docs/evidence/P07/lexicon-2e216b1/targets.json --allow def_max_resists,def_life_mana,def_es_evasion_armour,mixed_10,mixed_11
```

Hit (typed-hit/5, expected: 10 ok, 21 allowed, exit 0; the first line is the unchanged typed-hit/5 scenario digest `a12ee642954391e3d1932de870c99282c693598003c0b365123397f7faecfba1`):

```powershell
python scripts/check_typed_v5.py --install $game --tools $tools --conversions-hash 15d773ddae09da0d4245ac9b430d3e4a21d4882236aa35e764badfc95dff2526 --cost-hash 449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3 --timing-hash d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895 --profile-hash 28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77 --damage-hash 6a14155b19d40b406f2bf4921e5e223a403cac8bea13b49855dc55a332eb2cb7 --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash e7b55cc8446cace9653a3be96bbdd80adbd407b2159ff9b934f628acf49e3dbe --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --pob-hits docs/evidence/P07/lexicon-2e216b1/pob_lex_hits.json --targets docs/evidence/P07/lexicon-2e216b1/targets.json --allow sword_one_hand,spear_stab,quarterstaff_strike,def_spirit_misc,mixed_05,mixed_07,axe_two_hand,flail_melee,crossbow_shot,mixed_06,rain_of_arrows_misc,def_max_resists,def_life_mana,dagger_stab,bow_shot_class,spell_area_phys,spell_focus_final,spell_staff_final,spell_mana_arcane,mixed_09,mixed_12
```

## Results

### Defences: 26 ok, 5 mismatch

Every mismatch is a row the engine lists as `ignored` or `refused` (none is a wrong value on an applied row). None is allowed without a cause:

| Scenario | Difference | Cause |
|---|---|---|
| def_max_resists | Chaos resistance 51 against PoB 85 (total 102) | Node 59759 `chaos_damage_resistance_is_doubled` is a FLAG row (ignored: not a defence stat). The doubling rule is not modeled. |
| def_life_mana | Life 1121 against 1099, Mana 382 against 325 | Nodes 12000 (Life MORE 15) and 30904 (Life and Mana MORE -15) are MORE rows, refused as `not summed`. Mana: 364 x 1.05 x 0.85 = 324.9, PoB 325. Life: 1121.04 x 1.15 x 0.85 = 1095.8, PoB 1099; 1121.04 x 0.98 (the product 0.9775 rounded to two places) = 1098.6 fits PoB. Unverified: PoB's rounding of MORE products was not read in its source (no checkout here). |
| def_es_evasion_armour | Armour 27 against 14, Evasion 32 against 12 | Node 38601 (ArmourAndEvasion MORE -50) and node 65173 (Evasion MORE -25) are refused as `not summed`. |
| mixed_10 | Life 1174 against 1, Mana 420 against 0 | Six keystones are FLAG rows, listed as ignored (`keystone_chaos_inoculation`, `keystone_eldritch_battery`, `keystone_blood_magic`, `keystone_charge_cycle`, `keystone_conduit`, `keystone_bulwark`); PoB's Life 1 is Chaos Inoculation's. Keystone rules are not modeled. Which keystone gives Mana 0 is unverified. |
| mixed_11 | Life 494 against 486, Armour 0 against 7, Evasion 7 against 0 | Six keystones are FLAG rows, listed as ignored (`keystone_iron_reflexes` converts evasion to armour, which fits the swap; `keystone_glancing_blows`, `keystone_giants_blood`, `keystone_emergency_aid`, `keystone_eternal_youth`, `keystone_mana_shield`). Their rules are not modeled. The Life difference is attributed to them by exclusion, unverified. |

Defence coverage of the 195 targets: 28 applied, 148 unapplied, 19 refused. Applied are 28 of the `pob_has_template` stats (life, mana, energy shield,
evasion, armour, resistances, maximum resistances, spirit). Unapplied: hit stats and flags (the defence consumer reads defence names only: 'not a defence stat'),
and the 5 MORE stats (`not summed`). Refused: 10 `pob_has_template` and 9 `no_pob_template` stats the lexicon cannot read.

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

Hit coverage of the 195 targets: 0 applied (no unconditional named row of these stats reaches the hit), 154 unapplied, 22 refused, 19 not run (no scenario could be built: item quality, or no client base for the weapon class). The command prints the per-reason lists.
Unapplied are the weapon-class stats (`weapon class: needs <class>`), defence names (`modifier name not used by the hit`), names with no consumer
(`AreaOfEffect`, `Duration`, `ManaRegen`, ...) and open subjects. This is the list of rows the next round turns on: applying a weapon-class row when
the worn weapon matches is what fixes `dagger_stab` and `bow_shot_class`.
