# Whole-build score from the client (#267)

Rule: engine data and rules come from the game client. Path of Building (PoB) is a test oracle only.
`pob2opt.evaluation.client_score` scores one build against one enemy on the client snapshots: expected damage per second,
survival against an explicit enemy hit, and a coverage number that says how much of the build the engine read.
Reproduce with `docs/evidence/P07/score-2e216b1/README.md`.
Most callers start with `modes.standard` (`docs/specs/standard-mode.md`), which turns on every option below. "Default" here means `from_client` without options, the minimal scorer.

## API

```python
scorer = client_score.from_client(install, tools, hashes)           # every snapshot pinned to a SHA-256, ~75 s
build = Build("Warrior", 50, "Melee1HMacePlayer", 12, nodes=(...), items=(...), supports=(("SupportX", 1),),
              rewards="all", conditions=frozenset({...}), counts={...})
enemy = client_score.profile(enemy_presets.natural(scorer.monsters, scorer.rules, 50), shares, multiplier,
                             crit_chance=5, hit_rate=1 / 0.7, window_s=10)
score = scorer.score(build, enemy)
```

`ClientScorer(replay, costs, armour, pins, threshold, monsters, snapshots)` takes a built `DamageReplay` (typed-hit/5 or
later: class base, passives, gear, conversions); tests build it from fixtures. A score needs the engine bundle, never install
paths.

* `Build`: class, level, skill (client effect id) and level, allocated node ids, worn items (as `catalog.gear.item_modifiers`
  takes them), supports `((effect id, level), ...)`, campaign rewards (`"all"` is the client preset, `None`, or reward ids),
  `conditions` and `counts` (typed-hit/7 wording), stat set `part`, resistance penalty.
* `EnemyProfile(name, enemy, hit, window_s)`: the hit side (`Enemy`: armour, evasion, resistances), the enemy's hit on the player
  (`incoming.Hit`) and the survival window. All explicit.
* `Score`: `status` (`scored` or `refused`), `ranked`, `dps`, `damage`, `average_hit`, `rate`, `hit_pct`, `survival`
  (`life`, `energy_shield`, `armour`, `evasion`, `resistances`, `ehp`, `hits`, `total_hits`, `time_to_death`, `survives`),
  `coverage`, `applied`, `unapplied`, `refused`, `partial`, `threshold`, `rule`, `pins`, `digest`.

## What is computed

* `damage` is the expected damage of one use: the typed-hit breakdown's `after` summed (hit chance, crit and the enemy's armour
  and resistances included). `rate` is sustained uses per second from the timed replay (`1e6 / max(duration_us, cooldown_us)`). `dps = damage x rate`.
  `average_hit = damage / hit chance`. The actor has unlimited mana: payment is not scored.
* Survival: `combat.defences.defences()` gives Life, energy shield, armour, evasion and capped resistances;
  `combat.incoming.survival()` runs the enemy hit against them (`ehp`, `time_to_death`, `survives` = does not die inside
  `window_s`). One repeating hit, no recovery, as in `docs/specs/survival.md`.
* A hit or defence refusal (`ValueError` from the engine, an unsupported skill, two weapons, an unknown base) gives
  `status = "refused"` with the reasons and no numbers. Nothing is guessed.
* Deterministic: no clock, no randomness. `digest` is the SHA-256 of the whole result with the snapshot hashes (`pins`) inside.
  The survival floats come from `incoming` and differ in the last bit between Python 3.10 and 3.12 (3.12 sums floats with compensation), so the score
  rounds them to 12 significant digits. A value within one ulp of a rounding boundary could still differ between interpreters; none did over the three smoke pools
  (about 8000 values). Ranking uses the exact `Fraction` dps and does not depend on these floats.

## Coverage

`coverage = applied / (applied + unapplied + refused + partial unread)`, counted once per unit over both consumers:

* unit: one modifier row `(source, name, kind, value)`, or one unread stat id `(source, stat)`;
* applied: a row the hit or the defences used; a row is never counted twice because both consumers list it;
* unapplied: a row neither used, including a row read correctly but out of scope for this skill (`scope: needs Spell` on an attack). The reason is the hit's, and the defences' for a defence or attribute row. The hit's "modifier
  name not used by the hit" for a defence row and the defences' "not a defence stat" for a hit row are not failures and are
  dropped. Campaign reward stats that no total reads (`class_base.reward_rows` ignored) are unapplied rows;
* refused and partial: stat ids no row stands for (refusals of passives and items, and mods read in part). `partial` stat ids
  are usually also refused; each `(source, stat)` is one unit. A defence "not summed" row that the hit also lists as unapplied
  counts once, as unapplied;
* a build with no unit has nothing unread: coverage 1.

Opt-in `coverage="defence-read"` (`ClientScorer(..., coverage=)`, `from_client(..., coverage=)`, rule `client-score/1+defence-read`): a local
armour, evasion or energy shield stat (`gear._LOCAL_ARMOUR`) that the defences applied is not an unread unit. The hit's scope lists it as
item-local and refused, the defences apply it, so the pinned rule counts one stat as applied and unread. The default `rows` rule is unchanged (parity
digest `cdcf7014...`); on the Warrior uniform smoke it moves the maximum from 7/15 to 8/17 and no candidate across the 0.9 line.

All four lists are in the result. The threshold is declared per scorer (`THRESHOLD = 9/10`). A build below it is `scored` but not
`ranked`, with a reason. `to_candidate` turns it into an unsupported `frontier.Obs`, so `chayula.frontier` excludes it (`Report.excluded`)
and never ranks it low. `rank()` returns the ranked list (dps descending, then identity), the exclusions and the frontier report;
only damage, survival and spend are measured, the route, boss and clear axes stay unmeasured and setup is 0.

Coverage counts rows, not effect. A unit that matters (a keystone) weighs as much as a +1 life row: of the 8 PoB mismatches of
the parity set that are not boss tier, the threshold refuses 7 and lets one through (`def_es_evasion_armour`, coverage 0.923,
EHP 1% off through one conditional row). The converse holds too: nine scenarios equal to PoB are not ranked, six of them at coverage 0 (`def_immunities`, `mixed_01` to `mixed_04`, `mixed_08`), because every node row is unread. Coverage 1 does not mean equal to PoB either: the two
boss-tier scenarios have coverage 1 (the enemy, not the build, differs).

## Enemy presets

`catalog.monster_stats/1` reads `Data/Balance/DefaultMonsterStats.datc64` (damage, accuracy, evasion, armour, life, the two
"more damage" columns, difficulty per level 1 to 100). It is a separate snapshot: `catalog.client_constants/1` and its hash
`6eb8b1b7...` do not change. `combat.enemy_presets.natural(levels, rules, level)` gives the natural monster of a level:
`Enemy(armour, evasion)` for the hit side; `hit(shares, multiplier, ...)` for the defence side, with the level's damage and accuracy
and the crit bonus of `Monster.ot` (`rules.monster_crit_bonus`). The monster caps (75 physical reduction, 75 maximum resistance) are
`Monster.ot` values the mitigation already reads.

What the client does not state stays an argument: resistances (0 by default), the multiplier from a level's damage to one hit, the
split over damage types (`shares`), crit chance, hit rate, penetration. The two "more damage" columns are listed by
`EnemyPreset.unapplied()` and not applied. There is no boss preset: a Pinnacle or Boss tier is PoB configuration (its armour
and evasion at level 82 are 8063 and 1175 against the client's natural 5375 and 941), so a scenario with a boss tier is refused
in the parity run, as `check_incoming` refuses it.

The client does not read a monster's armour and evasion from those columns: it calculates them from the level and the monster type
(`catalog.monster_base`, functions 0x282b440 and 0x282b0f0, #388). `enemy_presets.calculated(levels, rules, level, base_rules, armour_ratio,
evasion_ratio)` and `workloads.load_data(..., base)` use the calculated values. Opt-in, because they change every pinned score.

Equivalence with PoB's monster tables was not read from PoB's data files. It is shown by use: the natural armour and evasion equal
PoB's enemy in 50 scenarios (`--enemy-check`), and `TotalEHP` equals PoB's to 1e-9 on 42 scenarios at the enemy levels of the parity
README, which uses the client's damage and accuracy of each level.

## Campaign rewards in the accuracy

`HitRequest.rewards` (default `None`) names the campaign rewards taken. Their attribute rows (Dexterity) join the base accuracy of a
`character` hit as `class_base.character` already did. Without it the base accuracy lacked reward Dexterity. The default keeps every
earlier result and digest (typed-hit/7 conditions records `40aeb64f...`, typed-hit/6 `1a7ef8f6...`: unchanged). `rewards` without a
`character`, or an unknown or conflicting reward id, refuses the request. No client reward preset and none of PoB's nine defaults carries
Dexterity (the Dexterity tattoo is a choice), so the PoB parity cannot exercise the path; a unit test does. `Score` takes the build's
`rewards` for both the accuracy and `defences()`. PoB's runner had its nine default rewards on: with
`POB_DEFAULT_REWARDS` the 42 `TotalEHP` rows match, with no rewards or the client preset they do not.

## Support catalog v3 (typed-hit/8)

`typed_v3.capture(install, tools)` builds the damage snapshot with the support catalog v3 (stat id grammar plus the client stat text of the
gem description files: `gem_stat_descriptions.csd`, then `meta_gem_stat_descriptions.csd`, then the files of `client_stats.FILES`; read through
`client_stats.load_support` and lexicon version 3, `fixtures/stat_lexicon_support.json`). It is the only catalog since #292: the v1 and v2
catalogs, a hand table of 26 stats, are retired (`project_supports(tables, "v1" or "v2")`, `capture(..., supports="v2")` and a snapshot
that holds their entries are refused with a pointer to v3); the table is `scripts/support_stat_table.py`, a test reference. Geometry-only ids are neutral by an id rule without a text check (`hit_supports._GEOMETRY`: the 8 `support_*area_of_effect_+%[_final]` ids of this build, approaching_storms, concentrated_effect, corrupting_cry, echoing_cry, next_skill_used_from_readied_gains, spell_cascade, upheaval, zerphis_legacy, and `wall_maximum_length_+%`, which has no text), and
`scripts/check_support_table.py` compares it with the client text (20 of the 26 rows are equal, the others listed in
`docs/evidence/P07/supports-client-434e656/README.md`). The damage hash moved from `6a14155b...` (v2) to `890901cb...`. A v3 snapshot on a
typed-hit/6 engine selects **typed-hit/8** (the rule is chosen by the snapshot holding v3 support entries: a v3 snapshot with an empty `supports` list keeps typed-hit/6, and a typed-hit/1 to /5 engine refuses supports): typed-hit/6 plus supports read from v3 entries. `hit_supports.v3_rows` turns each v3 mod into a modifier row (source
`support:<effect id>`: `Damage`, `ElementalDamage` or `<Type>Damage` INC and MORE, `<Type>Min` and `<Type>Max` BASE for added damage, Speed,
Accuracy, CritChance; Penetration stays unapplied as a name the hit does not read) and `modifiers.bucket` applies them with the character's
rows. So the hit tags, `conditions` and `counts` judge a support row like any other, and `Breakdown.applied` and `unapplied` list
them. `scale()` only checks that the support suits the skill for a v3 entry.

Because a v3 support row is a listed row, it is a coverage unit; a v2 support row that the scope skipped left no trace and was never counted. So the coverage of a
build with supports is not comparable with the one of the retired v2 catalog: in the parity set `lightning_arrow_conc_area` goes from 1.0 to 0.0 (the Area-scoped row of Concentrated Effect is
`scope: needs Area` on a non-area hit, hit and DPS unchanged). More generally a row the engine judged not to apply to this skill (`scope: needs ...`) counts as unapplied.

A v3 `requires` entry is a stat id word (`vs_immobilised_enemies`), not the game's wording. By default the engine takes the words with spaces
(`vs immobilised enemies`, `per num unique spells cast in last 8 seconds`; counted when it says `per`) as the condition strings: the caller supplies
them as they are. Opt-in `from_client(..., supports="v3", support_wording=<hash>)` sets `DamageReplay.support_wording`
(`hit_supports.game_requires`): the stat's client description gives the condition in the game's words (`against Immobilised enemies`, as the
description spells it), paired with each id condition by content (not by count or order; an unpaired or ambiguous condition keeps the id words), and the v3 row carries
those, so a caller's lexicon conditions match. The option takes the SHA-256 of the wording map (`client_score.support_wording_hash`), refuses a different map, lists it in the pins and
gives the score the rule id `client-score/1+support-wording` (`+defence-read` combines: `client-score/1+defence-read+support-wording`). A stat with no description text, or whose text gives
another number of conditions than the id, keeps the id words. Of the 24 supports v3 models (the retired v2 catalog modeled 13 entries), the stats with a
`requires` are mapped when their description names the same condition: two are (`support_bloodlust_melee_physical_damage_+%_final_vs_bleeding_enemies`, `critical_strike_chance_+%_vs_immobilised_enemies`);
the cast speed, crossbow reload and weapon set stats have no description of that shape and keep their id words. The wording map hash is `721d2ab2...` (was `91fdbf56...`:
the support wording of the gem files, and one more mapped stat).
The supports ceiling is 264 of 785 reachable, 24 modeled (it was 245 and 22 before the gem description files were read, #292).

## Parity (PoB 0.26.0, 2e216b1)

`scripts/check_client_score.py` scores every scenario of the 39 hit scenarios and the 31 lexicon scenarios (hits, and
`pob_def_raw.json`, `pob_lex_def.json` for `TotalEHP`) as a whole build and compares: the audited per-end fields (`check_typed_v4`:
crit, speed, per-type hit ends), hit chance from the computed accuracy, `AverageHit`, `AverageDamage`, `Speed`, `TotalDPS` (inside the bound
of PoB's integer hit ends and rounded speed) and `TotalEHP` (1e-9 relative). PoB's enemy hit (level damage x 1.5 / 4.40,
chaos / 2.5) is oracle configuration in the script, never engine data. Results and causes per scenario are in the evidence README.

## Smoke search

`scripts/smoke_search_score.py`: one class and one skill, pools drawn from the catalogs with a seeded RNG, candidates from
`chayula.branches.branches` (seeded permutation of the product), `chayula.completion.complete` for legality, `client_score` for the score and
`chayula.frontier` for the ranking. `chayula.search.search()` is not called: it scores through `E.develop` over a synthetic
`repair.Problem`. A hook there would let it take this evaluator. Mods are drawn by stat locality only (the gear snapshot has no
spawn tags: a mod for a two-handed weapon can land on a helmet), `slotrules` decides base categories per slot, not mods. The node sets
are not connected to the class start.

Options for other builds: `--class-name`, `--skill`, `--weapon-class` (a class with no captured base, such as `Wand`, leaves the weapon slot out),
`--weapon-optional` (a spell needs no weapon), `--condition WORDS` (repeatable: conditions that hold for every build, default none: a model
choice that is never assumed), `--coverage rows|defence-read`. The defaults reproduce the earlier runs (`scores_digest` unchanged).

## Coverage gap

`scripts/coverage_gap.py` reads the `--dump` of a smoke run, joins every unapplied and unread unit to its stat id and to the client's evidence for it
(`Stats.IsLocal`, `Stats.Category`, every `Data/StatDescriptions/**/*.csd` file that describes the stat via `scripts/client_csd_files.mjs`, the English text) and
sorts it with an ordered rule table. Verdicts: `applied-elsewhere`, `judged` (inside the model, the row does not touch this hit), `condition` (inside the model,
needs `HitRequest.conditions`), `outside` (a named mechanic outside one connected hit and the declared survival), `inside-open` (inside the model, not
implemented), `unclassified`. Every unit carries a `basis`: `client-field:<field>`, `wording:<matched text>` (the client's own description text; `Stats.Category` is empty for most
stats, so most buckets are wording buckets) or `engine:<reason>`. Result and the per-stat audit are in `docs/evidence/P07/coverage-gap-cfbc04d/README.md`. The row-count
metric is untouched; the script adds two reported numbers that do not count toward the threshold: `decided` (applied, applied elsewhere or judged) and `in-model` (applied,
judged or condition, over the units that are not outside).

Finding: a vocabulary entry such as `melee attack speed` changes the pinned lexicon scenarios (`lexicon:melee_attack_speed_+%` expects it unapplied, digest
`6b58dd84...`), so lexicon additions need their own versioned rule: lexicon version 2 (Coverage round 3).

## Coverage round 3 (opt-in)

`from_client(..., round3=True)` (`DamageReplay(..., round3=True)`, `defences(..., round3=True)`): rule id `client-score/1+round3`, hit reports gain `+r3`
(composes with `+9`). The default engine and every pinned digest are unchanged. It selects stat lexicon version 2 (`catalog/fixtures/stat_lexicon_r3.json`, read by
`client_stats.lexicon(2)`, passed through `passives.load`, `gear.load` and `jewels.load` as `lexicon=2`) and the consumers in `combat/round3.py`. Each rule reads the
client's wording of the stat; the oracle (`scripts/check_round3_pob.py`, saved PoB results `pob_round3.json`) compares the engine with PoB 0.26.0.

| Stat (client text) | Rule | Oracle |
|---|---|---|
| `melee_attack_speed_+%` (`Melee Attack Speed`), `melee_weapon_critical_strike_multiplier_+` (`Melee Critical Damage Bonus`), `global_evasion_rating_...` (`Global Evasion Rating`) | vocabulary v2: Speed (Attack, Melee), CritMultiplier (Melee), Evasion | attack speed on two nodes equal to PoB; the two others have no unconditional item or node stat in the snapshots |
| `non_skill_base_all_damage_%_to_gain_as_lightning_with_attacks` (`Attacks Gain {0}% of Damage as Extra Lightning Damage`) | the row joins the skill's gain table when the hit is an attack | attack and spell, equal |
| `melee_skill_gem_level_+` (`{0:+d} to Level of all Melee Skills`) | the request is replayed at skill level plus the sum when the skill has the Melee tag; the level must exist in the snapshots, else the hit is refused | +1 and +2, equal |
| `override_maximum_damage_resistance_%` (`Your Maximum Resistances are {0}%`, no sentence shape: a `stat_rows` entry keyed by the stat id and its exact text) | the four maximum resistances are that value; different overrides are refused | equal |
| `armour_%_applies_to_fire_cold_lightning_damage` (`{0:+d}% of Armour also applies to Elemental Damage`) | `incoming.Defences.armour_elemental`: fire, cold and lightning damage is reduced by the armour reduction of that share of the armour against the hit before resistance (cap: the physical cap) | TotalEHP equal to 1e-9 on one mod and two nodes |
| penetration stats (`base_reduce_enemy_fire_resistance_%`, `reduce_enemy_elemental_resistance_%`, ... and `Penetrate ... down to a minimum of -50%`) | `round3.PenEnemy`: the hit's enemy resists less by the summed penetration (elemental to fire, cold, lightning); positive resistance stops at 0 (or -50 with the flag row); a negative value (`treat Fire Resistance as {0}% higher`) raises it | 5 variants at 40% enemy fire resistance, equal. A negative value (`treat Fire Resistance as {0}% higher`) is an unsettled model choice, no oracle row: percentage points, `max(res, min(res - pen, cap))` |
| `broken_armour_and_sundered_armour_debuff_effect_+%` (`{0}% increased effect of Fully Broken Armour`) | enemy state input `enemy_states=("Fully Broken Armour",)` (`catalog.enemy_states/1`, `GameConstants.SunderedArmourIncreasedPhysicalDamageTaken` = 25): physical damage after armour x (1 + 25 x (100 + sum) / 10000). Without the state the row is unapplied `enemy state required`. The armour break amount itself (how much armour is broken, and its duration) is not modeled | none (PoB has no armour break state); model choice |
| `exposure_effect_+%`, `base_intimidate_effect_+%`, `withered_magnitude_+%` | enemy-state inputs with a caller-given magnitude (`enemy_states`: `("Exposure", ((type, points), ...))`, `("Intimidated", percent)`, `("Withered", stacks, percent per stack)`); the effect stat scales it by `(100 + sum) / 100`. Without the state the row is unapplied `enemy state required`. Exposure comes off the resistance before penetration and the cap (floor -200); Intimidated is increased damage taken of every type (additive with the Fully Broken Armour physical increase and, for chaos, with Withered); Withered is increased chaos damage taken per stack, at most the client's 10 stacks (`BuffDefinitions.BuffLimit`, in the `catalog.enemy_states/1` snapshot) | exposure and intimidated equal to PoB (its 20 points, its 10 percent; the enemy's reduced damage dealt: next rows); withered none (PoB applies it to damage over time) |
| `critical_strikes_penetrates_%_elemental_resistances_while_affected_by_zealotry` (`Critical Hits Penetrate {0}% of Enemy Elemental Resistances while affected by Zealotry`) and `non_critical_strikes_penetrate_elemental_resistances_%` (`Non-Critical Hits Penetrate {0}% of Enemy Elemental Resistances`); no sentence shape the grammar reads, so `stat_rows` entries by id and exact text, rows `CritElementalPenetration` and `NonCritElementalPenetration` (PENETRATE) | `PenEnemy.crit_penetration` / `plain_penetration`: the penetration is added to the hit's own only for the crit (or the non-crit) part of the expected hit; `typed_hit.expected` mitigates the two parts separately and weighs them by the crit chance (`mitigation.for_hit`). A hit that cannot crit takes the non-crit part. The floor and the 0 stop are those of the other penetration. `while affected by Zealotry` is a `requires` entry: the caller supplies it in `conditions`, else the row is unapplied `requires ...` | Zealotry row at 40% enemy fire resistance, equal (PoB applies it to its crit pass); without the condition the hit equals the baseline; together with 25% fire penetration, equal. The non-crit stat is on no item or node: unit tests only |
| Intimidated, damage dealt (the client buff `intimidated` lists `damage_+%` next to `base_damage_taken_+%`; the monster aura `MonsterNearbyEnemiesAreIntimidated` carries 10 and -10) | `Hit.reduced_pct` (`incoming.py`): every damage type of the declared enemy hit is multiplied by `1 - pct / 100`, in `taken_per_hit` and so in the hits to die. `Survival.ehp` stays in the declared hit (hits x its damage), so Intimidate raises EHP by `1 / (1 - pct / 100)`. The percent is the caller's one Intimidated magnitude, scaled by the Intimidate effect rows (`round3.Taken.intimidated_pct`, at most 100): the engine reads one magnitude for both stats, as the aura values are symmetric. `client_score` sets it from `DamageReplay.intimidated_pct(request)` | TotalEHP equal to 1e-9 on a mace attack and on a spell against 40% fire resistance (PoB 10%) |

Where the caller reads a magnitude: the client puts it on the skill that applies the state, not on the state. Exposure: `all_exposure_on_hit_magnitude` (50 on Primal Strikes), `skill_base_oil_exposure_-_to_total_elemental_resistance` (30, Oil Grenade and Oil Barrage), `active_skill_all_elemental_exposure_magnitude` (30, Frost Bomb), in `GrantedEffectStatSets`. Intimidated: the buff `intimidated` (`BuffDefinitions`) lists `base_damage_taken_+%` and `damage_+%` without values; the only client values are on the monster aura `MonsterNearbyEnemiesAreIntimidated` (`BuffTemplates`: 10 and -10). Withered: the buff `withered` lists `fire_damage_taken_+%_from_hits`, `chaos_damage_taken_+%_from_hits` and `damage_+%` (limit 10 stacks) without values; the skills carry durations (`active_skill_withered_base_duration_ms`). The per-stack value is in the KeywordPopups text (#318): 5% increased Damage Over Time taken per stack, up to 10 (`("Withered", stacks)` takes it). The client does not give the fire and chaos hit lines, so applying it as chaos damage taken from hits stays an engine model choice (`round3.WITHERED_MODEL`); applying it to damage over time is blocked on #315.
| `display_passive_attribute_text` (`+5 to any Attribute`, stat value 1, the 5 is in the text: `factor`) | `Build.choices` / `HitRequest.choices`: ((graph id, "Str"\|"Dex"\|"Int"), ...); without a choice the row stays unapplied as `attribute choice required` | unit tests only (PoB's attribute node is a UI choice) |

Outside the model: `base_deflection_rating_%_of_evasion_rating` and the two `ward_+_per_...` stats. The survival model lists deflect and ward as omitted (`docs/specs/survival.md`),
so they are outside with basis `engine:survival omits deflect` and `engine:survival omits ward`. `max_hit` refuses a build with `armour_elemental`.

Pool filter: `scripts/smoke_search_score.py --pool-filter client` (fields in `scripts/pool_fields.py`): nodes on the default passive graph with no `Ascendancy`, atlas, Brequel, proxy,
anointment-only, jewel socket or ascendancy start flag; mods with `Domain` ITEM, `GenerationType` PREFIX or SUFFIX and a spawn weight above 0.

## Supports ceiling

`scripts/supports_ceiling.py`. A support is reachable when every stat it carries is modeled, neutral or ignored by catalog v3, or refused only
for a mechanic a single hit cannot represent: trigger, totem, mine (and trap), duration only, chain, fork or pierce. The mapping is an explicit
table of regexes on the stat id (and on added skill types); a stat that matches none is `unmapped` and keeps the support out. Implicit stats,
added skill types that are not markers, weapon restrictions and cost or reservation multipliers are structural and counted apart. `--catalog v4` reruns it on the v4 catalog (a cost multiplier is then not structural). The
regexes are the argument to have: the `trigger` and `duration only` ones are broad. Result in the evidence README.

## Support catalog v4 (#305, opt-in)

`from_client(..., supports="v4")`, `typed_v3.capture(..., "v4")`: v3 plus three admissions. The default stays v3 (damage hash `890901cb...`
unchanged); v4 has its own damage hash (`0635adbb...`, 42 supports against 24). Opt-in only: the support rows of a build that names a v4
support are not read by v3.

* Cost multiplier: a support's `CostMultiplier` is no longer a structural refusal (a `ReservationMultiplier` other than 100 still is).
  The entry carries `cost_pct`; the replay multiplies the percents of the selected supports and `TimedRequest.cost_pct` applies the
  product to the Mana (and Mana per minute) cost: the product is exact, then rounded down to a whole number once (model choice; the oracle cost values agree). This
  admits 16 more supports whose only blocker was the multiplier (list in the evidence README). v4 refuses a support whose modeled stat
  is penetration, which no bucket of a plain hit reads (Elemental Penetration).
* Usage condition (Hit and Run, stat `skill_unusable_until_moved_X_distance`, value in tenths of a metre): the stat adds no row. Its client
  words ("after you have moved 10 metres") become a `requires` entry on every row of the support, so the rows apply only when the caller
  declares that condition (`HitRequest.conditions`, `Build.conditions`). The added type `HasUsageCondition` counts as a marker only for a
  support that carries the stat. Never assumed. Each use needs the movement again ("become unusable again after use"): that is the
  caller's to declare, the engine does not track it.
* MORE Speed and MORE Accuracy from a support (`support:` rows only, v4 only) now apply: the speed factor is `round((1 + inc/100) * product of
  more, 2)`; accuracy takes the exact product of the more values, for attacks. Other MORE Speed and Accuracy rows stay listed unapplied.
* Distance ramp (Close Combat I and II, `support_close_combat_attack_damage_+%_final_from_distance`): the client text gives the full value
  within 1 metre and none from 3.5 metres, "scaling down" between. Model choice: a straight line between the two, the value rounded half up
  to a whole percent (30 at 1 metre, 18 at 2, 0 at 3.5). The distance is an input (`HitRequest.distance`, `Build.distance`, metres in whole
  tenths); undeclared, the row is unapplied with the reason "distance not declared". No distance is assumed.

Declarable condition wordings of the P09 reference rows (matching is verbatim against `HitRequest.conditions`; `scripts/check_reference_conditions.py`
lists them from the client): `while affected by a Herald` (tree 28835, 56847), `while affected by Herald of Thunder` / `of Ice` / `of Ash`
(28044, one per element), `while on Full Life` (56453; the same node's `while on Low Life` row is a separate wording), `if you've consumed a
Power Charge in the past 8 seconds` (3336, 30615, 36231), `if you haven't dealt a Critical Hit Recently` (17548), `after you have moved 10 metres`
(Hit and Run). A specific Herald wording does not imply `while affected by a Herald`: declare both. Which of them a reference assumes is not
decided here.

## #259 cleanup

`pob_row` (passives and gear) moved to `scripts/pob_oracle.py` as `pob_mod_row` and `pob_gear_mod_row`: only scripts and tests called them.
The hand tables `_STATS` and `_EXTRA` are out of the engine (#259, PR 2): `gear_mods/1` and typed-hit/4 are retired, and the tables are
`scripts/pob_stat_table.py`, a test reference.

## Limits

Reviewed limits:

* Coverage counts rows, not effect. One refused major "more" stat among nine applied rows still gives 0.9 and passes the threshold, while
  its effect on the damage can be large. Read the `refused` and `unapplied` lists, not only the number.
* A v3 support `requires` entry is a stat id word (`vs_immobilised_enemies`) unless the scorer is built with `support_wording=<hash>`, which
  reads the game's wording from the stat description (one of the two stats with a `requires` has none and keeps its id words).
* The 9/10 threshold on a random pool is out of reach by construction: most stat occurrences of the passive tree and the item mods are outside a
  single hit (see Coverage gap). Read the buckets, not the ranked count.

Rate: `rate = 1e6 / max(action time, cooldown)`, the cooldown as the timed replay binds it (scaled by recovery, rounded to the 33 ms
tick for a single use). Stored uses add an opening burst only: recharge is serial, so the sustained rate stays one use per cooldown.

One connected hit with the supports modeled above: no ailments, damage over time, minions, totems, mines, triggers, chain, fork, pierce,
multiple projectiles, quality, flasks, charges unless supplied as conditions and counts. Item quality, boss tiers, reservation, mana payment,
block, suppression, recovery and regeneration are not scored. Keystones and the rows the lexicon calls open subjects are unapplied, so they
lower the coverage but not the damage.

## Mage's Legacies (#301, opt-in)

`from_client(..., hashes with "mages_legacy")` (`catalog.mages_legacy/1`, read from the client) makes `catalog.gear.item_modifiers` expand the unique belt's legacy mods. The mod stat `local_unique_mages_legacy_<n>` (the client description reads it with the index handler `mages_legacy_index`) is a 1-based row of the client table `UniqueMagesLegacy`, which lists the stats of each legacy. The stat `local_unique_mages_legacy_effect_+%_per_duplicate_mages_legacy` raises every legacy value on the item by that percent per duplicate (a legacy worn n times adds n - 1 duplicates). A result that is not a whole number is refused, not rounded. The rule id gains `+mages-legacy` and the pins list the snapshot. Without the option the legacy stats stay refused as before, and no existing digest moves.

## Mana pool, Mind Over Matter and sustain (#280, opt-in)

`from_client(..., mana=True)` (`ClientScorer(..., mana=True)`): rule id gains `+mana` (`client-score/1+mana`); the default survival and every pinned digest are unchanged. `survival["mana"]` then holds
the pool (`defences()["Mana"]`: class base, 4 per level, Intelligence, modifiers, Eldritch Battery's converted energy shield), `regeneration` per second, `leech`, `on_hit`, `gain`, `cost_per_use`,
`cost_per_second`, `ratio` (gain over cost, `None` for a free skill), `sustains` (reported, never a refusal), `seconds_to_empty`, the unread stats and `mind_over_matter`. The model is
`combat/mana_model.py`, its choices are in the module text. Regeneration is the client constant `character_inherent_mana_regeneration_rate_per_minute_%` (240, `Constants.mana_regen_per_minute_percent`) of the pool per
minute, times the increases of the lexicon rows. Cost per use is the replay's paid cost (Eldritch Battery included) with the lexicon's cost increases and efficiency. Leech (`base_mana_leech_from_physical_attack_damage_permyriad`,
`local_mana_leech_from_physical_damage_permyriad`) and on-hit gains (`mana_gain_per_target`, `local_mana_gain_per_target`) are read by client stat id and have no oracle row; gains on kill are listed unread. Mind Over Matter
(keystones snapshot, and only with this option) takes all damage after energy shield from the Mana pool first (`incoming.Defences.mana`, `mana_share`); without it the keystone row is unapplied as before. With Blood Magic `cost_resource` is "life" and the Mana cost 0; `life_cost_per_use`, `life_cost_per_second` and the `energy_shield_` pair hold what is paid in those pools ([skill timing](skill-timing.md#life-and-energy-shield-paid)).
Oracle: `scripts/check_mana_pob.py`, evidence `docs/evidence/P07/mana-2e216b1/README.md`.

## Item quality and the Marked enemy state (#305, opt-in)

Item quality (`from_client(..., hashes with "item_quality")`, `catalog.item_quality/1`; the rule id gains `+quality`). A worn item's `"quality"` (int) then counts, from 0 to the client maximum. The maximum is `Quality { max_quality }` of the weapon and armour abstract items (20 for both; leaf bases have no metadata file, so it is per group). The maximum of an item is the group maximum plus its `local_maximum_quality_+` mods, or the value of a `local_maximum_quality_is_%` mod (the larger of several; the client gives no combining rule, unverified against the game). A quality above the maximum refuses the whole build, deliberately: the item is dropped from scoring, not clamped, so a score never rests on a quality the item cannot have. Quality on jewellery (anything but a weapon, shield or armour piece) refuses the same way, and so does an item carrying a `local_quality_does_not_increase_damage` or `_defences` mod. Weapon quality only changes the hit; `defences()` does not use it but checks every worn item the same way, so the hit and the defences agree on what is refused. Without the hash the weapon's quality is ignored and an armour piece's must be 0, as before.

Effect (engine model choice for #135: the client holds no table of what a point of quality does, only the stats `local_quality_does_not_increase_damage` and `_defences`, which no modeled mod carries). Weapon: the physical range is `round((base + added physical) x (1 + local increase / 100) x (1 + quality / 100))`, one rounding. Armour: each defence is `round(flat x (1 + local increase / 100) x (1 + quality / 100))`. Quality is a separate multiplier, not an addition to the local increase: the oracle rows with a local increase tell the two apart (25 percent increase and 20 quality: 81..135 multiplicative, 78..131 additive). Not modeled: `local_item_quality_+` (no client mod carries it), catalyst quality, quality on jewellery. The seed's body armour at 22 has no maximum mod in the seed, so it refuses.

Marked (`HitRequest.enemy_states`, round 3; `from_client(..., hashes with "marks")`, `catalog.mark_effects/1`). `("Marked", percent)`: the caller's increased damage taken. `("Marked", "<effect id>")`: read from the client stats of the mark skill, `skill_wolf_mark_damage_taken_+%_per_nearby_enemy` (3) and `_cap` (45) of `WolfPounceMarkPlayer` (the mark Pounce triggers, "Predator's Mark"): `min(per x n, cap)` percent, where n is `counts["for each of its enemies within 6 metres of it"]` (the client wording; without it the hit refuses). It joins Intimidated's increased damage taken (`PenEnemy.taken_pct`, additive). The Marked state is not scaled by effect rows and has no cost or duration.

Oracle: `scripts/check_quality_marks_pob.py` (16 rows, `docs/evidence/P09-QUALITY-MARKS`).

## Dual wield, declared neutral weapon stats and derived Low Life (#311, opt-in)

`Build.hands = ("Weapon 1", "Weapon 2")`: a strike alternates between the hands. The build is scored once per hand (`HitRequest.hand`: that weapon's local stats; the other weapon's
global rows apply to both), and one use of each hand is one cycle: damage per use is the mean of the hands, the rate is `n / sum(1 / rate_hand)`, dps their product. Coverage units are counted once over the hands.
The rule id gains `+dual-wield`; only the `rows` coverage rule is supported. Without `hands`, two worn weapons are still refused ("two weapons worn: ambiguous").

`Build.derive_weapon_neutrals`: weapon base stats that need a skill tag the skill lacks are skipped (`catalog.implicits.NEEDS_TAG`, derived from the skill's client tags). The only entry is the implicit
"Projectile Attacks Chain an additional time" (`local_additional_attack_chain_chance_%`), neutral for a skill without the Projectile tag. A projectile skill stays refused; an unknown stat is never excused.

`Build.derive_low_life`: a worn mod, node or jewel whose client stat is `you_count_as_low_life` declares `LOW_LIFE_WORDS` ("while on Low Life", "on Low Life"), for the hit and the defences. The rule id gains `+low-life`
when the stat was found. Enemy wordings ("against enemies on Low Life") are not declared.

Tests: `tests/unit/test_chayula_engine.py`.
