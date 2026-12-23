# Client constants (#259, part 1)

Rule: engine data and rules come from the game client. PoB is a development reference and a test oracle only.
This lists every constant in shipped code that was copied from PoB, the client source that replaces it, and
what stays.

## Snapshot

`catalog.client_constants/1`: `python -m pob2opt.catalog.client_constants --install $game --tools $tools` prints
the Steam build and the snapshot hash. `catalog.client_constants.load(snapshot, digest)` returns `Constants`.
The reader is `scripts/client_files.mjs` (same pinned tools, schema digest and bundle index as
`chayula_dat.mjs`), called through `chayula.client.read_files`. Sources, with SHA-256 of every bundle and file read:

* `Metadata/Characters/Character.ot` and `Metadata/Monsters/Monster.ot` (both `extends "nothing"`, so no parent
  file): the `Stats` block, parsed as `stat = value` (100 and 33 stats). A file that extends another is refused.
* `Data/Balance/GameConstants.datc64`: `DefaultMaxEvadeChancePercent`.
* `Data/Balance/ExperienceLevels.datc64`: levels 1..100 (the cap is the largest level).
* `Data/Balance/HideoutResistPenalties.datc64`: `Penalty` per progression step.

Build 27491293, hash `6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b`.

## Inventory

| Constant | PoB source | Client source | Status |
|---|---|---|---|
| `life_per_level` 12 | Misc.lua 293, CalcSetup 969 | Character.ot `life_per_level` | replaced, equal |
| `mana_per_level` 4 | Misc.lua 294, CalcSetup 970 | Character.ot `mana_per_level` | replaced, equal |
| `mana_regen_per_minute_percent` 240 (4% of maximum Mana per second) | Data.lua 271 `ManaRegenBase`, CalcSetup 971 | Character.ot `character_inherent_mana_regeneration_rate_per_minute_%` | replaced, equal (`combat.mana_model`, #280) |
| `accuracy_rating_per_level` 6 | Misc.lua 295, CalcSetup 977 | Character.ot | replaced, equal |
| `base_evasion_rating` 7 | Misc.lua 292, CalcSetup 976 | Character.ot | replaced, equal |
| `max_level` 100 | CalcSetup 967 | ExperienceLevels rows | replaced, equal |
| player physical reduction cap 90 | Misc.lua 287 | Character.ot `maximum_physical_damage_reduction_%` | replaced, equal (`incoming`) |
| monster physical reduction cap 75 (`ARMOUR_CAP`) | monsterConstants | Monster.ot `maximum_physical_damage_reduction_%` | replaced, equal (`mitigation`) |
| player base maximum resistance 75 (`RESIST_MAX`) | Misc.lua 286, CalcSetup 27-30 | Character.ot `base_maximum_all_resistances_%` | replaced, equal (`defences`) |
| monster maximum resistance 75 (`BASE_RESIST_CAP`) | monsterConstants | Monster.ot `base_maximum_all_resistances_%` | replaced, equal; applied in `mitigate` after exposure, so an `Enemy` can hold more |
| player crit damage bonus 100 (`CRIT_BONUS`) | characterConstants | Character.ot `base_critical_hit_damage_bonus` | replaced, equal (`damage_replay`) |
| monster crit damage bonus 30 | ConfigOptions enemyCritDamage | Monster.ot `base_critical_hit_damage_bonus` | replaced in the incoming audit; `Hit.crit_bonus` stays an input |
| evade cap 95 (`EVADE_CAP`) | gameConstants, Misc.lua 124 | GameConstants `DefaultMaxEvadeChancePercent` | replaced, equal |
| resistance penalties 0, -10 .. -60 (`PENALTIES`) | ConfigOptions.lua 113 | HideoutResistPenalties (0, -10, -20, -30, -40, -50, -50, -60) | replaced, same set |
| unarmed min, max, speed | Data.lua 638-649 | `Characters` table (already read by `class_base`) | already client |
| unarmed base crit 500 | characterConstants | Character.ot `unarmed_base_critical_strike_chance` | not used by the engine |
| `strength_per_level` etc. 0 | Misc.lua 298-300 | Character.ot, all 0 | not used |
| weapon sets (`base_number_of_weapon_sets` 2, `enable_weapon_sets`, `base_weapon_swap_duration_ms`) | `catalog/rules.py` reads `characterConstants` from the PoB export | Character.ot has all three | not replaced: part of the PoB export pipeline (`catalog.export`), outside this change |
| `life_per_strength` 2, `mana_per_intelligence` 2, `accuracy_per_dexterity` 6 | CalcPerform 706, 717, 712; Data.lua 250 | none in Character.ot, Monster.ot or GameConstants. Candidate: attribute stat definitions, unverified | found later (#318): KeywordPopups `Strength`, `Dexterity`, `Intelligence` give 2, 2 and 6; `catalog/engine_constants.py` reads them from `catalog.client_values`, see [client-values.md](client-values.md) |
| quest rewards (+20 Life, 5% Life, 5% Mana, +100 Spirit, +10% resistances) | QuestRewards.lua, ConfigOptions 56-80 | `QuestStaticRewards`, `PassiveSkillQuestStaticRewards` and the `QuestFlagReward*` passive rows | replaced: `catalog.campaign_rewards/1`, see docs/specs/campaign-rewards.md; the client set is larger than PoB's default |
| `ARMOUR_RATIO` 10 | Data.lua 270 | none found | no client source found, declared in `catalog/engine_constants.py` |
| `RESIST_CAP` 90 (maximum maximum resistance) | Data.lua 256-257 | KeywordPopups `MaximumResistances` | replaced, equal (#318) |
| `RESIST_FLOOR` -200 | Data.lua 256-257 | none found | no client source found, declared in `catalog/engine_constants.py` |
| `HITS_SPEEDUP` 8, `HITS_MAX_DAMAGE` 1e8, `HITS_MAX_ITERATIONS` 50 | Data.lua 312-316 | none: PoB's own EHP solver limits | solver limits, declared in `catalog/engine_constants.py` |
| `CHAOS_ES_MULTIPLIER` 2 | CalcDefence 591 | KeywordPopups `Chaos` ("twice as much Energy Shield") | replaced, equal (#318) |
| enemy hit chance 0.95 / 4 factors, armour formula shape | CalcDefence 41, 57-69 | none found | kept (formula, not a table) |
| `typed_hit`, `modifiers` caps (crit chance 0..100, rounding) | CalcOffence 4054-4232 | none found | kept (formula) |

No client value differs from the PoB value for any replaced constant.

## Recovery constants (#286)

`catalog.client_constants/2` (`capture(install, tools, recovery=True)`, `--recovery`) adds GameConstants `BaseShieldRegenCooldownTimeMs` (4000, the Energy Shield recharge delay in ms) to `game_constants`;
`Constants.es_recharge_delay_ms` reads it and `Constants.es_recharge_per_minute_percent` reads Character.ot `energy_shield_recharge_rate_per_minute_%` (750). `/1` snapshots, `capture` by default and the
hash above are unchanged; both fields are `None` on a `/1` snapshot and `combat.recovery_model` refuses then. Hash of the `/2` capture of build 27491293:
`1d02804d9588605fc1d662c4f7d14a503f5fc46115097f1824218975d6095dc2`. Both values equal the PoB ones (12.5% a second, 4 s). Character.ot has no Life regeneration stat.

## Engine inputs

* `class_base.capture(install, tools, constants=None)` embeds the snapshot; `load` returns a `ClassIndex` with
  `.constants` (`Constants`). `defences`, `character`, `accuracy` read it. Schema is now `catalog.class_base/3` (campaign rewards embedded).
* `incoming.evade_chance`, `taken_per_hit`, `max_hit`, `survival` take a keyword `rules` (`Constants`).
* `mitigation.mitigate(damage, enemy, rules)`; `typed_hit.resolve_hit(..., rules=)`.
* `DamageReplay(..., constants=(snapshot, hash))`; required for typed hits (`typed-hit/1` and up). A class base
  supplies its own copy and the two must be equal.
* Audits: `check_typed_replay`, `check_stat_sets`, `check_typed_v3`, `check_typed_v6` and
  `check_incoming` take `--constants-hash`; `check_incoming` and `check_defences` need `--install` and `--tools`
  for it. `check_defences` with excerpts takes `--constants-snapshot` and `--constants-hash` instead (`python -m pob2opt.catalog.client_constants --install $game --tools $tools --out constants.json` writes the snapshot).
