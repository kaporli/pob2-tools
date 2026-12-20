# Coverage gap (client-data build evaluator): evidence

> Digest note (#292): the support catalog is v3 (rows read from the client stat text) and the damage snapshot hash is `890901cb...` (was `6a14155b...`, the v2 hand table). The commands below use the new hash. Every smoke `scores_digest` moved by that pin and by the rule id of scored builds (typed-hit/6 is typed-hit/8), and so did the `ranking_digest` of scorable pools (it embeds the per-score digests): the `smoke-*.json` files carry the new values, every other field equal to a rerun. Old and new values: `docs/evidence/P07/supports-client-434e656/README.md`.

> Digest note (#259 PR 2): the `catalog.skill_conversions/2` hash is now `9011172d...` (was `15d773dd...`: refusal wording only), and the smoke `scores_digest` (and, where candidates are ranked, the `ranking_digest`) embeds that pin. The values below are the reruns of these commands on the new hash: `6310feac...` to `c072c515...`, `615cca95...` to `9e5585d3...`, `3807b883...` to `5acb070d...`, `ede68dbb...` to `9881c9af...`. Scores, rankings and coverage are unchanged (`docs/evidence/P07/pob-free-2-8782e4d/README.md`). The `baseline-arc-*.json` files are runs of an older tree and keep the old pin and digests.

Base cfbc04d (origin/main), Steam build 27491293. Spec: `docs/specs/client-score.md` (sections Coverage, Smoke search, Coverage gap, Support catalog v3).
Python 3.12.4 (`.venv/pr2-validation/py312-a`) and 3.10.22 (`py310-a`). All commands run from the repository root with `PYTHONPATH` set to
`pob2-optimizer` and `scripts`. `$game`, `$tools`, `$H`, `$V2` are those of `docs/evidence/P07/score-2e216b1/README.md`.

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = 'C:\Users\Elias\AppData\Local\pob2-chayula-audit\client-v1'
$D = 'docs/evidence/P07/coverage-gap-cfbc04d'
$H = '--cost-hash 449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3 --timing-hash d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895 --profile-hash 28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77 --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash 188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8 --conversions-hash 9011172d1174756786dd947b866c458e3778b5008fb43b830fba6c6b431bbbc4 --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --class-base-hash 01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf --armour-hash 1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b --monsters-hash 896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723'
$V2 = '--damage-hash 890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f'
$SP = '--class-name Sorceress --skill ArcPlayer --weapon-class Wand --weapon-optional'
$E = 'docs/evidence/P07'
$SETS = "--set pob $E/pob-scenarios-2e216b1/pob_hits.json $E/defence-2e216b1/pob_def_raw.json --set lexicon $E/lexicon-2e216b1/pob_lex_hits.json $E/lexicon-2e216b1/pob_lex_def.json"
$V3 = '--damage-hash 890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f'
```

## Result

The criterion (at least 50% of candidates at 9/10 on the row-count metric with `--pool uniform`, for both builds, or every remaining refusal bucket shown
to be outside the single-hit model) is **not met on either branch**. The row-count metric is untouched and ranks 0 of 1944 (Warrior) and 0 of 324 (Sorceress)
before and after. The first branch is out of reach by construction (below). The second fails on 8 stats that are inside the model and not implemented, and on 4
conditions that are inputs.

| Build, pool | Legal | Ranked before | Ranked after | Coverage min / median / max (before and after) |
|---|---|---|---|---|
| Warrior `Melee1HMacePlayer` 12, uniform | 1944 | 0 | 0 | 0 / 1/7 / 7/15 |
| Warrior, scorable | 1944 | 823 | 823 | 1/2 / 15/17 / 1 |
| Sorceress `ArcPlayer` 12, uniform | 324 | 0 | 0 | 0 / 1/5 / 7/19 |
| Sorceress, scorable | 324 (144 scored) | 64 | 64 | 5/8 / 7/8 / 15/16 |

`scores_digest` of every run equals the baseline run, on 3.12 and 3.10 (`smoke-*.json`, `smoke-*-py310.json`; `baseline-arc-*.json` are the Sorceress runs before the
changes of this branch). The Warrior baseline equals `docs/evidence/P07/score-2e216b1/smoke-{uniform,scorable}.json` (`c072c515...`, `9e5585d3...`). Sorceress: ArcPlayer is modeled
at level 12. The damage snapshot has no Wand, Staff or Sceptre base, so the pool has no weapon slot (product 324: 4 trees x 81 item sets) and its item-local bucket is smaller.
The 180 Sorceress scorable candidates that are not scored carry two drawn unique mods that the defences refuse whole (`HandWrapsUnique...: unsupported Evasion MORE`): not a coverage matter.
Other seeds (uniform, `sensitivity.txt`): Warrior seeds 1 to 3 and Sorceress seeds 1 and 2 with 16 trees all rank 0.

Refusal buckets by rows, uniform, before and after (identical):

| Bucket | Warrior | Sorceress |
|---|---|---|
| unapplied: open subject | 3888 | 594 |
| refused: no description text | 3564 | 0 |
| refused: text is not a sentence shape the grammar reads | 2754 | 675 |
| refused: item-local stat | 2592 | 324 |
| unapplied: requires ... | 2430 | 351 |
| unapplied: scope: needs ... | outside the top five | 459 |

Why the threshold is out of reach: a uniform candidate carries 6 nodes and about 10 item mods drawn from the whole passive snapshot (atlas nodes, other
classes' ascendancy nodes, unique and heist mods included). Of the stat occurrences of the two snapshots about 20% (passives) and 17% (item mods) become a row that the hit or
the defences apply. A row the engine correctly judges not to touch this hit (`scope: needs Projectile` on a mace strike) still counts as unapplied.

## The gap table

`scripts/coverage_gap.py` classifies every unapplied row and unread stat id of the two uniform runs with an ordered rule table over client evidence
(`Stats.IsLocal`, `Stats.Category`, the csd files that describe the stat, the English text, the engine's own reason). Every stat of every bucket is listed with that evidence
in `gap.md` (second table) and `gap.json`. No unit is unclassified.

Every classified unit has a `basis`: `client-field:<field>` (`Stats.IsLocal`, `Stats.Category=<name>`, `csd-files=<files>`, `no-csd-file`), `wording:<text that matched>` or
`engine:<reason>` (the engine's own verdict: scope, weapon class). `Stats.Category` is empty for most stats, so most buckets are `wording:` buckets: they read the client's own
description text (and the stat id) with whole-word patterns, so they are a classification of the client's wording, not a client field. The bucket table shows which basis kinds
a bucket used; the per-stat table shows the exact matched text. The csd file kinds are not a hand list of stats: `file_kind` names a file `character` when the engine's snapshots read it
(`stat_descriptions`, `passive_skill_stat_descriptions`, `advanced_mod_stat_descriptions`, plus the passive variant and aura files), `content` when the client's own file name starts with
`atlas`, `map`, `endgame_map`, `expedition`, `leaguestone`, `tablet`, `sanctum`, `sentinel`, `primordial_altar`, `heist`, `chest` or `monster`, and `skill, gem or other` for the rest. The
file names are the client's, and `csd_inventory` in `gap.json` lists every file with its kind and stat count so the split can be read.

```powershell
python scripts/smoke_search_score.py --install $game --tools $tools $H $V2 --pool uniform --dump $D/dump-warrior.json --out $D/smoke-uniform.json
python scripts/smoke_search_score.py --install $game --tools $tools $H $V2 $SP --pool uniform --dump $D/dump-sorceress.json --out $D/smoke-arc-uniform.json
python scripts/coverage_gap.py --install $game --tools $tools $H $V2 --dump warrior=$D/dump-warrior.json --dump sorceress=$D/dump-sorceress.json --json $D/gap.json --md $D/gap.md
```

The dumps (7 MB and 1 MB) are not committed. The `--pool scorable` runs and the 3.10 runs are the same smoke commands with `--pool scorable` and the 3.10 interpreter.

| verdict | bucket (client evidence) | warrior rows | sorceress rows | stats | basis | example |
|---|---|---|---|---|---|---|
| outside | ailments, status and debuffs (Stats.Category Ailments, or ignite, shock, freeze, stun, poison, bleed, pin, slow, armour break) | 3564 | 648 | 7 | client-field, wording | `broken_armour_and_sundered_armour_debuff_effect_+%` |
| outside | content, league or build-slot mechanic (heist, chest, rogue, fish, gold, brequel, ritual, jewel socket) | 3564 | 378 | 7 | wording | `map_heist_npc_perks_effect_+%_final` |
| outside | recovery, leech, regeneration, recoup, on-kill or on-block gains (not scored: no recovery over time) | 3402 | 351 | 5 | wording | `base_life_leech_rate_+%` |
| outside | item property: quality, sockets, synthesis (Stats.IsLocal, no hit or defence quantity) | 1944 | 108 | 4 | client-field, wording | `jewellery_speed_quality` |
| outside | map, atlas, league or monster content: described only in a content file (not a character stat file) | 1620 | 162 | 3 | client-field | `heist_contract_lockdown_timer_+%` |
| outside | minions, companions, allies, totems, traps, mines, banners, extra hits and triggers | 1458 | 243 | 3 | wording | `your_mace_slam_aftershock_chance_%` |
| outside | display or art only: no description in any .csd file and the id says dummy, display or art | 1620 | 0 | 1 | client-field, wording | `dummy_stat_display_nothing` |
| judged | row scope or weapon class does not match this hit: the model's own verdict | 1134 | 459 | 4 | engine | `base_spell_critical_strike_multiplier_+` |
| outside | skill cost, reservation, efficiency (payment is not scored) | 972 | 378 | 4 | wording | `infilitrator_stolen_kalguuran_skill_no_reservation` |
| inside-open | maximum resistances and defence conversions of the survival model, not implemented | 972 | 270 | 3 | wording | `armour_%_applies_to_fire_cold_lightning_damage` |
| inside-open | Runic Ward: a defence pool the survival model has no pool for | 972 | 162 | 2 | wording | `ward_+_per_armour_and_evasion_rating_on_body_armour` |
| outside | utility with no effect on one hit's damage or the survival model: movement, area, range, duration, cooldown, projectile, light, requirements, swap speed, resources | 972 | 162 | 2 | wording | `weapon_swap_speed_+%` |
| outside | charges: generation, consumption and maximum (no charge economy in a single hit) | 810 | 81 | 2 | wording | `quarterstaff_skills_that_consume_power_charges_count_as_consuming_x_additional_power_charges` |
| applied-elsewhere | local armour, evasion or energy shield: the defences applied it | 648 | 216 | 2 | client-field | `local_base_physical_damage_reduction_rating` |
| condition | enemy-state wording (frozen, hindered, ignited ... enemies): a condition the caller supplies, no ailment is simulated | 648 | 0 | 1 | wording | `frozen_monsters_take_increased_damage` |
| outside | reflect and damage over time taken (not the declared hit) | 648 | 0 | 1 | wording | `self_chaos_damage_taken_per_minute_per_endurance_charge` |
| condition | a condition the caller must supply (HitRequest.conditions): requires against Hindered Enemies | 486 | 81 | 1 | wording | `damage_+%_vs_hindered_enemies` |
| condition | a condition the caller must supply (HitRequest.conditions): requires while moving | 486 | 81 | 1 | wording | `attack_damage_+%_while_moving` |
| inside-open | attribute choice node (`+5 to any Attribute`): the chosen attribute is a build input the Build does not carry | 486 | 81 | 1 | wording | `display_passive_attribute_text` |
| condition | a condition the caller must supply (HitRequest.conditions): requires while Ignited | 324 | 0 | 1 | wording | `attack_speed_+%_while_ignited` |
| inside-open | penetration, conversion, gain as extra: changes the hit, not implemented | 324 | 0 | 1 | wording | `non_skill_base_all_damage_%_to_gain_as_lightning_with_attacks` |
| inside-open | skill gem level: changes the skill's level row, not implemented | 324 | 0 | 1 | wording | `melee_skill_gem_level_+` |

Verdicts: `outside` is a named mechanic outside one connected hit and the declared survival. `judged` is inside the model: the engine decided the row does not touch this hit.
`condition` needs `HitRequest.conditions`. `inside-open` is inside the model and not implemented. `applied-elsewhere` is the counting artifact of lever 3.

Units over all candidates (applied / judged / condition / applied-elsewhere / inside-open / outside): Warrior 5508 / 1134 / 1944 / 648 / 3078 / 20574, Sorceress 972 / 459 / 162 / 216 / 513 / 2511.
Second numbers, which do not count toward the target: share of candidates at 9/10 with applied or judged over all units (`decided`) is 0 of 1944 and 0 of 324. With the units outside the model dropped and the
conditions counted as supplied (`in-model`) it is 324 of 1944 and 54 of 324 (16.7% each).

Buckets that keep the second branch from holding:

* `inside-open`: `armour_%_applies_to_fire_cold_lightning_damage`, `base_deflection_rating_%_of_evasion_rating`, `override_maximum_damage_resistance_%` (survival model), `ward_+_per_...`
  (Runic Ward pool), `display_passive_attribute_text` (an attribute choice the `Build` does not carry), `non_skill_base_all_damage_%_to_gain_as_lightning_with_attacks` (gain as extra) and
  `melee_skill_gem_level_+` (skill level). None is implemented.
* `condition`: `while moving`, `against Hindered Enemies`, `while Ignited`, and the enemy-state wording `Enemies Frozen by you take increased Damage` (`frozen_monsters_take_increased_damage`, now a
  condition like Hindered and Ignited, not an ailment mechanic). Inputs, never assumed.

## What each lever gave

1. **No description text.** In the whole passive and item snapshots 1374 stat occurrences (469 ids) have no text in the three files the engine reads. `coverage_gap.py` reads all 845 csd
   files: 874 occurrences (383 ids) are described only in content files (atlas, endgame map, map, expedition, tablet, leaguestone, heist), 54 (6 ids) in a skill or gem file, and 446 (80 ids) in no csd file
   (the id says dummy, display, art or chest, or it is an ailment or mechanic stat). In the smoke draw: `dummy_stat_display_nothing` 1620 rows (no csd file, Stats.Category Misc), `heist_contract_lockdown_timer_+%`,
   `map_pack_size_+%` and `map_rare_strongboxes_have_+X_maximum_prefixes_mods` (content files), `chest_drop_reliquary_items`. They are outside the model, but no class was dropped from the metric: the
   verdict above does not change, and the snapshots that carry the text are pinned.
2. **Vocabulary.** Open subjects are a long tail (2039 distinct names, 3215 occurrences; the top ones are tribute, puppet stacks, birthed items, reservation, remnants). Three entries are in the model
   (`melee attack speed`, `melee critical damage bonus`, `global evasion rating`). Adding them changed the pinned lexicon scenarios (`lexicon:melee_attack_speed_+%`: applied rows differ, `check_typed_v4.py` raised),
   so they need their own versioned rule and were reverted. No lexicon change is in this branch.
3. **Item-local stats.** The weapon locals (physical increase, crit, speed, accuracy, added damage) and the armour locals are already modeled (`gear._LOCAL`, `gear._LOCAL_ARMOUR`). Of the 2592 Warrior rows, 648 are local armour,
   evasion or energy shield that the defences apply and the hit scope lists unread (counted twice by the pinned rule). The other 1944 are quality, sockets and synthesis (`Stats.IsLocal`, no hit or defence quantity).
   The opt-in `coverage="defence-read"` (rule `client-score/1+defence-read`) stops the double count: Warrior uniform maximum 7/15 to 8/17, median 1/7 to 3/20, no candidate ranked.
4. **Requires.** 2430 rows. `--condition` is a new smoke option, default none. Sensitivity only (not a model choice): with `while moving`, `against Hindered Enemies` and `while Ignited` the Warrior uniform median
   goes 1/7 to 1/5 and the maximum 7/15 to 6/11, ranked 0 (`sensitivity.txt`). The other requires rows are scope words (`for Minions`, `for Banner Skills`, ...), outside the model.
5. **v3 support requires.** Opt-in `from_client(..., supports="v3", support_wording=<hash>)`: the stat's client description gives the game's wording (`against Immobilised enemies`), paired
   with each id condition by content (same words once `against` reads as `vs`), not by count or order; an unpaired or ambiguous condition keeps the id words. The wording map is pinned like the
   snapshots: its SHA-256 is `91fdbf56d4186b2e618327a37be248274c1e0958e65788424b63e7af1f4d31bf` (#292: `721d2ab22b785f37b4f4ba33b829846172bc7a408b3f179c5cf03a761bfe729d`, see the evidence of #292) (`client_score.support_wording_hash`), a different map is refused, the pin is listed in the score's pins and
   the score rule id is `client-score/1+support-wording` (`client-score/1+defence-read+support-wording` with both options). Of the two v3 stats with a `requires`, one is mapped. `support_cast_speed_+%_per_num_unique_spells_cast_in_last_8_seconds` has no description text and keeps its id words. Supports ceiling (`supports-ceiling.txt`): **245 of 785 reachable, 22 modeled**, unchanged.

```powershell
python scripts/supports_ceiling.py --install $game --tools $tools --json $D/supports-ceiling.json
```

## Digests unchanged

`digests.txt` holds the result lines of each run. The commands are those of the READMEs under `docs/evidence/P07/`: `pob-scenarios-2e216b1` (typed-hit/4, 5, 6), `defence-2e216b1` (48 and 39 scenarios),
`lexicon-2e216b1` (lexicon defences, typed-hit/6), `conditions-2e216b1`, `score-2e216b1` (parity, with and without `--supports v3`).
The parity check, runnable from this README (expected records `cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5` both times, 29 and 28 of 45 ranked):

```powershell
python scripts/check_client_score.py --install $game --tools $tools $H $V2 $SETS --enemy-check
python scripts/check_client_score.py --install $game --tools $tools $H $V3 --supports v3 $SETS --enemy-check
```

After the review round the default digests were rerun on this branch: parity `cdcf7014...`, smoke `scores_digest` `c072c515...` (Warrior uniform), `9e5585d3...` (Warrior scorable),
`5acb070d...` (Sorceress uniform), `9881c9af...` (Sorceress scorable), equal on 3.12.4 and 3.10.22.

| Check | Result |
|---|---|
| typed-hit/4 records | `664076cae151...` |
| typed-hit/5 records | `a12ee642954391e3...faecfba1` |
| typed-hit/6 | `1a7ef8f654f0...` (29 ok, 8 allowed, 2 skipped), weapon-class `723790eda91b...` |
| defences 48 and 39 | `462c994a1447...` (48 ok), `d6f2bea7a405...` (39 ok) |
| lexicon defences | `505cba5d70c8...` (28 ok, 3 allowed) |
| conditions | `40aeb64f34c0...` |
| scoring parity, v2 and v3 supports | `cdcf70147649...` (29 and 28 of 45 ranked) |
| smoke `scores_digest`, Warrior | `c072c515...` (uniform), `9e5585d3...` (scorable), as before |

Not rerun: `check_passives.py` (`58ce0ea1...`) needs the locally generated excerpt, and this branch changes no passive node or passive code. The typed-hit/4 lexicon line prints `6b58dd84...`
on origin/main as well as on this branch (the `5cfb8bd...` in the older README is stale).

## Tests

`tests/unit/test_coverage_gap.py` (new), `test_client_score.py` (defence-read coverage, rule ids), `test_hit_supports_v3.py` (game wording). The whole `tests/unit` directory:
5523 passed, 1 xfailed on 3.12.4 and on 3.10.22.
