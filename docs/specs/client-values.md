# Game values sourced from the client (#318)

Owner direction: every game value comes from the game. A "not found" is a search gap. `catalog.client_values/1` reads the values
below from the client (Steam build 27491293) and is pinned in `catalog/client_values_pinned.py` (hash
`4b060f64da36cfcf37337b3207a68c7558dc5267d6b44c83f0f5624551f3d989`). Refresh: `python -m pob2opt.catalog.client_values --install
$game --tools $tools --write snap.json`. Each text is kept as a SHA-256 and parsed with a fixed pattern; a text that changes is refused.

The earlier searches missed `KeywordPopups` (1174 rows of glossary text with numbers), `ClientStrings` and the `Mods` rows of monster
rarity. Most values were there.

## Found and wired

| Value | Client source | Engine |
|---|---|---|
| Base charge duration 15 s, 3 charges per type | KeywordPopups `Charges` | `charge_sources/3` `base_duration`; `uptime.Scenario.duration_s` is optional (a declared value still wins) |
| Life per Strength 2, mana per Intelligence 2, accuracy per Dexterity 6 | KeywordPopups `Strength`, `Intelligence`, `Dexterity` | `engine_constants` (equal to the old declared values, no digest moves) |
| Maximum maximum resistance 90 | KeywordPopups `MaximumResistances` | `engine_constants.MAX_RESIST_CAP` |
| Armour reduction cap 90% | ClientStrings `CharacterPanelArmourDesc` | in the snapshot (equal to the player cap read from Character.ot) |
| Chaos damage takes 2 energy shield per point | KeywordPopups `Chaos` | `engine_constants.CHAOS_ES_MULTIPLIER` |
| Monster rarity life: Magic +148, Rare +700, Unique +2800 (% final, so 248, 800, 2900 percent); damage Unique -35, others 0 | Mods `MonsterMagic2`, `MonsterRare2`, `MonsterUnique2` and the `...5` rows (`monster_life_+%_final_from_rarity`, `monster_rarity_damage_+%_final`) | workload set `p09-model-workloads/3` (`workloads.rarity_percents`, `WorkloadDef.with_rarity`) |
| Withered 5% increased Damage Over Time taken per stack, 10 stacks | KeywordPopups `Withered`; `BuffDefinitions.BuffLimit` | `round3.check_states`: `("Withered", stacks)` takes 5 per stack |
| Archon of Chayula: 20% more Physical and Chaos damage, 25% Withered on hit for 4 s, tornado every 3000 ms, 100 Glory | GrantedEffectStatSets `ArchonOfChayulaPlayer` constant stats | in the snapshot (`archon_of_chayula`) |
| Engulfed in Darkness: 6 s duration, 12 s remnant; consumed 1 more time from Rare, 2 from Unique | stat set `EngulfedInDarknessFromHitWithChaosSkillsPlayer`; KeywordPopups `EngulfedInDarkness` | in the snapshot (`engulfed_in_darkness`, `engulf_extra_consumes`) |
| Monster Power: Normal 1, Magic 2, Rare 5, Unique 20, player 1 (average monster 1) | KeywordPopups `Power` | in the snapshot (`monster_power`) |
| Glory: once per 0.5 s per monster, equal to the monster's Power, loses 2 per second after 15 s idle | KeywordPopups `Glory`; stat sets (`active_skill_generates_mp_%_glory_per_*`, 100 = 100% of Power) | in the snapshot (`glory`) |
| Chain distance: projectiles 6 m, other effects 4 m; the unit is 10 per metre (`arc_chain_distance` 40 is the 4 m) | KeywordPopups `Chain` | `geometry.skill_geometry(client_chain_range=True)` falls back to it when the skill has no distance stat |
| Quality: 1% more per point, default maximum 20 | KeywordPopups `Quality` | `item_quality.PER_QUALITY_PCT` in `defences.item_defences` and `modifiers` |
| Hit and Run: usable again after moving 10 metres (stat `skill_unusable_until_moved_X_distance`, tenths of a metre) | stat text | unchanged: the movement is a scenario choice, declared by the caller |
| Herald reservation: 30 Spirit for Ash, Ice, Thunder, Plague, Blood; 0 for Chayula | GrantedEffectsPerLevel `Reservation` | in the snapshot (`herald_reservation`) |

## Archon passives (`archon_*` stats)

The baseline of the Archon of Chayula buff is 0 (BuffTemplates `ArchonOfChayula`). The values that change an Archon live on
passives, captured as `archon_passives` (every `PassiveSkills` row with an `archon_*` stat, 31 rows):

| Stat | Passives (value) |
|---|---|
| `archon_grants_movement_speed_+%` and `archon_grants_all_elemental_resistance_+%` | `archon11` Invigorating Archon (10, 20) |
| `archon_grants_base_critical_strike_multiplier_+` | `oracle_archon_crit4` Exhaust All Power (30) |
| `archon_effect_on_you_+%` | 5 to 15 on `archon1`, `archon8`, `archon9`, `archon10`, `archon15` to `18`, `archon24`, the `fire`, `cold`, `lightning` Archon Effect nodes, `oracle_archon_crit4` (15) and Bhatair's Storm (10) |
| `archon_duration_+%` | 8 to 30 on `archon2_` to `archon4`, `archon8`, `archon12` to `14`, `oracle_archon_crit1` to `3` (10) |
| `archon_delay_expires_x%_faster`, `archon_no_recovery_period`, `archon_effect_on_you_+%_final_from_passive` (-66, Dominion) | `archon5__` to `archon7`, `oracle_archon_crit4` (-30), `DeliriumAnoint_Dominion` |

The stat `archon_grants_critical_strike_chance_+%` exists but no passive carries it. The exact values are in the snapshot.

## Still missing (every location searched)

Searched for all of them: every `Stats` id (30151) by name; `GameConstants` (257 rows); `KeywordPopups` (1174) and both
`ClientStrings` tables by text; all 849 `.csd` stat description files; the `Metadata/Characters/Character.ot` and
`Metadata/Monsters/Monster.ot` stat blocks; a text scan of 10706 `.ot`, `.otc`, `.ais` and `.it` files under `Metadata/` (they hold no
charge duration, no rarity multiplier and no Power value: `monster_power` occurs only as `ignore_monster_power_from_self` and the flask
stat `monster_base_flask_charges_percent_of_monster_power`); schema table and column names matching Monster, Buff, Charge, Rarity,
Difficulty, Constants, Stat, Power, Resist, AttackSpeed, AttackTime. The client executable was not searched.

| Value | State |
|---|---|
| Armour ratio 10 (`ARMOUR_RATIO`) | The `Armour` popup says reduction is proportional to the hit and better against small hits, with no ratio. Not found. Declared. |
| Resistance floor -200 (`RESIST_FLOOR`) | No text or stat gives a lowest resistance (the popups give the cap, the uncapped and overcapped terms and the Penetration floor 0). Declared. |
| Hit solver limits (`HITS_*`) | Engine search limits, not game values. |
| MonsterResistances columns `Fire1` to `Fire5` (same for the other elements) | Four pairs per element: a list of values and an equally long list of levels. `Fire1` to `Fire4` are the values, `Fire5` is the level list of `Fire4` (0, 45, 64, 76; chaos 0, 30, 45, 50); the other three level lists hold 0 only. No table, text or function found names the four or reads a cell (only the loader 0x2990da0). Two choices, in one reader (`catalog.monster_resistances`): the four are the rarities Normal, Magic, Rare, Unique, the order of the client's `Rarity` table and of the stat `monster_rarity`, by which 0x2820b10 picks one of four stats; and a value between two levels is on a line (15 at both 0 and 45 would say nothing in steps). Search: `scripts/monster_resistance_tiers.py`. |
| MonsterVarieties `AttackSpeed` unit | Stated nowhere. Consistent with milliseconds (1000 and 1500 sit among the player `GrantedEffectsPerLevel.AttackTime` values, which are ms), so it stays read as milliseconds. Inference only. |
| Withered fire and chaos hit lines | The buff lists `fire_damage_taken_+%_from_hits` and `chaos_damage_taken_+%_from_hits` with no values; the client text says Damage Over Time only. The engine's chaos-only hit application is a model choice; it now has a client per-stack number but not a client target. |
| Engulf trigger rate | The skill triggers on each hit with a Chaos skill (`trigger_engulfed_in_darkness_on_hit_with_chaos_skills`); no chance, cooldown or rate is stated (`GrantedEffectsPerLevel` has none, and no passive grants it through `PassiveSkills.Stats`). |
| Monster Power of one variety (weak 0.5, strong 2 to 3) | The popup gives the range and the rarity multiplier; no `MonsterVarieties`, `MonsterTypes`, `DefaultMonsterStats` or object file column holds a per-variety Power. |
| Rarity scaling files (`MagicMonsterLifeScalingPerLevel` and others) | Not in the installed client; the rarity Mods rows above replace them. |

## Moved digests

One: `catalog.minion_monsters` is `/2`, digest `002e4147...` (`/1` was `76a3e7d4...`, no old path kept: it held only the first value of a resistance list).
Old paths kept where a digest would have moved:

* Workload set `p09-model-workloads/2` (set hash `fd80e081...`) is kept unchanged for its pinned evidence (`docs/evidence/P09-MODEL`, the
  protocol suites): `WORKLOADS`, `BY_ID` and `workload_set()` are still /2. It lists `rarity_life_pct` 100 with 150 and 300.
* Workload set `p09-model-workloads/3` (`WORKLOADS_3`, `BY_ID_3`, `workload_set(SET_VERSION_3)`) is kept unchanged. It replaces
  `rarity_life_pct` by `rarity` (normal, with alternatives magic, rare, unique): life x1, x2.48, x8, x29 and damage x1, x1, x1, x0.65 as
  more multipliers, from the client Mods rows. Set hash `c691296eb479c95d95e52666f43f40569ce4e80be08a02848f083c71845bb0fb`; workloads
  `p09-model-clear-dense` `dcec4afe...`, `p09-model-clear-spread` `a33e4f6d...`, `p09-model-boss-open` `0c9edb03...`,
  `p09-model-boss-phased` `9e7b2612...` (full values in `tests/unit/test_workloads.py`). The workload scorer in `run` reads
  `wl.set_version` and the rarity of the workload it is given; the scorer has no other default.
* Workload set `p09-model-workloads/4` is the default for new runs (`workloads.DEFAULT_SET_VERSION`, `WORKLOADS_4`, `BY_ID_4`; `python -m
  pob2opt.evaluation.workloads --write f` writes it unless `--set` names another). It is /3 with the resistances of the workload's rarity at its
  monster level; /2 and /3 read the unique value at its first level whatever the rarity. Set hash
  `777035b04540d507bf8f437d1b28642c1e38d9ed68f65b1db49e4b4a87e912b5` (workload hashes in `tests/unit/test_workloads.py`).
* `catalog.charge_sources/2` is unchanged (`base_duration` null) and still accepted; `/3` adds `base_duration`. A new capture is `/3` (hash `800cff61a54871bc1fd37ca60e00bc7efaec36dbfa0b1b83c2d1e6a3fc83436a`); the `/2` capture hash in condition-uptime.md is the old path.
* `catalog.class_base/3` constants are equal, so its hashes are unchanged.
