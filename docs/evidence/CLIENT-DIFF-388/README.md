# Differences between the engine and the client's own functions (#388)

Rules read in `PathOfExileSteam.exe`, Steam build 27491293, static reading only. Functions are named by RVA; the rules below are in our own
words. Code: `combat/client_rules.py`, `combat/rage.py`, `combat/impale.py`, `combat/client_hits.py`,
`combat/client_pools.py`. Tests: `test_client_rules.py`, `test_charges_economy.py`, `test_impale.py`, `test_client_hits.py`, `test_client_pools.py`.

## Rules

| Rule | Function | Engine before | Engine now |
|---|---|---|---|
| Critical damage bonus: 0 with `no_critical_strike_multiplier` (or the item-local stat on the weapon that hits), else 250 with `critical_strike_multiplier_is_250`, else the sum | 0x274c6e0 main hand, 0x274c910 off hand, 0x274cb40 spells | the sum | as the client. 10% critical chance, bonus 150: x1.15, with the 250 stat x1.25 |
| Evade cap 50 with `maximum_chance_to_evade_is_50%`, else `DefaultMaxEvadeChancePercent` | 0x2756b70 | the default | accuracy 500, evasion 10000: 79% to 50% |
| `base_cannot_evade`: 0 | 0x2756f00 | not read | 0 |
| Extra evade rolls n: 1 - (1 - p)^(n + 1), or p^(1 - n) below 0. n = min((lucky with Stealth broken Recently) - (Glancing Blows), 1) | 0x2756f00, 0x277c3f0 | one roll | same numbers: lucky 95.66%, unlucky 62.67%; with the cap of 50: 75% and 25% |
| Deflect: 1.5 x (1 - accuracy / (0.12 x rating + accuracy)), 0 to 0.95, times 100, truncated | 0x2b94f10, 0x2757130 | rounded | accuracy 1000, rating 1050: 17 to 16 |
| Extra deflect rolls, -1 to 1: Glancing Blows, lucky on Low Life, lucky with Stealth broken Recently | 0x2757330, 0x27f7cd0 | one roll | same numbers: 30 lucky, 2 unlucky |
| Inherent Life: (Strength, or Intelligence when its bonus is moved) x 2, doubled by the Gemling stat, halved by Giant's Blood | 0x281da90 | 2 per Strength | 100 Strength doubled: 200 to 400 |
| An attribute's inherent bonus is also removed by keystones: Iron Grip, Iron Will (Strength), Supreme Prodigy (all), the alternate bonus keystones | 0x281d980, 0x281d9f0, 0x281da40 | kept | 200 Strength with Iron Will: 400 Life to 0 |
| Inherent Mana: (Intelligence, or Dexterity when moved) x 2, doubled | 0x281dc00 | 2 per Intelligence | as the client |
| Inherent Accuracy: (Dexterity, or Strength when moved) x 6, doubled | 0x281dd10 | 6 per Dexterity | as the client |
| Maximum Rage: more terms; "doubled" is a yes or no | 0x27d5fe0 | doubled once per source; axe in the main hand only | two sources of the stat double once; an axe in either hand counts |
| Rage effect: trunc(Rage x ((increased) x final + 100) / 100), 32 bit floats | 0x27bdeb0 | increased only | 30 Rage, 20% increased, 50% more: 36 to 39 |
| Rage regeneration | 0x27d6680, 0x27d6920 | not read | counted against the inherent loss (a lower bound), scaled by the known Mana regeneration rate (0x27d6610) |
| Rage cost of a use | 0x27d0460, 0x27d3550 | not read | paid from regeneration and gains: Furious Wellspring at one use a second x1.01, not x1.37 |
| Impale magnitude: min(Impales extracted in 8 s x value, 40) is added to the increased magnitude | 0x27b9980 | not read | 5 extracted at 5%: +25%; the expectation of the minimum, 20 even chances at 4%: +36.5%, not +40% |
| Critical chance rolled twice (`local_weapon_roll_crits_twice`, off with `critical_strike_chance_cannot_be_rerolled`): 1 - (1 - p)^2 | 0x2743980 | one roll | 10% to 19% |
| Both rolls critical: p^2, the bonus counts twice | 0x2743bd0 | not read | 10%, bonus 150: x1.15 to x1.30 |
| Double damage: per 500 Strength, against Full Life, item-local against Chilled | 0x27bc7b0 | not read | an expected x2 at the chance, before mitigation |
| Part of the damage bypasses Energy Shield: all types, Chaos, hits while Energy Shield is below half (declared), or none | 0x2791bb0, 0x2791c10, 0x2791dc0, 0x27920a0 | not read | that share goes to Life in the survival run and the hits to die |
| Accuracy: max(0, round(base x increased x more)), each factor at least 0 | 0x270add0 | rounded down | 126.5: 126 to 127 |
| "More" product of one stat: product x 100 - 100 rounded half away from zero, each factor at least 0 | 0x26460a0 Life, 0x2648a40 Mana | half up | 5% less and 10% less: 0.86 to 0.85 |
| Accuracy at a declared distance: x (1 + p x (distance - 2 m) / 10 m) beyond 2 m, p = min(0, round(-90 x (100 + `distance_scaled_accuracy_rating_penalty_+%`) / 100)); off with two stats | 0x270ba20, 0x2755970 | not read | 7 m: x0.55, with 50% reduced penalty x0.775 |
| Block chance against projectiles: round((base + projectile base) x increased x more), one pool | 0x263bb20 | rounded base + unrounded part | 15 and 5, 10% increased: 22.5 to 22 |
| Poise threshold: trunc(level row x variety percent), then round(x rarity) | 0x282b9b0, 0x2643be0 | rounded down once | level 82, 138%, Unique: 1961573 to 1961568 |
| Highest maximum resistance 90, for each type | 0x271e470, 0x271e5c0, 0x271eb00, 0x271f060 | the same, from the client text | source only; the override of the maximum skips the cap in both |
| Armour and evasion of a monster: calculated from the level and the type's ratio, which is added to the base (`catalog/monster_scaling.py`) | 0x282b440, 0x282b0f0, ratios written by 0x21f4d20 | columns of DefaultMonsterStats | opt-in. Level 82: 5375 and 941 to 5356 and 938; a type with 50 armour 13372 |

The rounding of the evade and deflect chance, their exponents and the factor 6 of the accuracy were also checked in the disassembly.

## Model choices

* The stat text of `strength_inherently_grants_accuracy_instead_of_life` says +5 Accuracy per Strength. The function multiplies Strength and
  Dexterity by the same 6. The engine uses 6.
* With an extra evade roll the engine keeps the unrounded chance. The sheet rounds: a lucky 95% shows as 100% and would mean no hit lands.
* Stealth broken Recently and Low Life are declared conditions. Without them the lucky stats stay unread.
* The deflect rules act only with the opt-in defence stats and a hit that declares its kind, as deflection did before.
* A passive is not scored with its drawback alone. Stay Light, Use Cover (`AscendancyMercenary1Notable7`) caps the evade chance at 50% and
  doubles armour, caps physical reduction at 50% and gives enemies an accuracy falloff; only the cap could be read, so it stays unread there and is
  read from an item only. Glancing Blows (unlucky evade, lucky deflect) is read as a whole with the opt-in defence stats, else not at all.
* Iron Grip and Iron Will: only the loss of Strength's bonus is read; the keystone row stays unapplied and lowers the coverage.
* A double critical hit deals 1 + 2 x bonus: the client text says the Critical Damage Bonus applies twice, no function read applies it. Every
  outcome (no, one, two critical rolls) is mitigated on its own.
* Double damage doubles the hit before mitigation, and ailments do not see it: the function gives the chance only. "On Full Life" and
  "against Chilled Enemies" are declared conditions.
* Soulless Form lets damage bypass Energy Shield and regenerates Mana. The Mana is not read, so the bypass stays unread there too.
* The "below half Energy Shield" bypass follows the declared state, the hits-to-die search does not switch it on by itself.
* The "more" rounding was read for Life and Mana. The engine uses one function for every pool and attribute, so the others follow it unverified.
* Accuracy at a distance: the client text (KeywordPopups Accuracy) says up to 90% less beyond 9 metres. The sheet functions reach 90% at 12 metres
  and give 63% at 9; they put no limit on it. The engine follows the functions and stops at 90%. -90 is
  `accuracy_rating_+%_final_at_max_distance_scaled` in Character.ot. Without a declared distance nothing changes.
* Calculated monsters are opt-in (`enemy_presets.calculated`, `workloads.load_data(..., scaling_pair)`): they would move every pinned score and the
  digest. The constants have their own snapshot, `catalog.monster_scaling/1`, live hash `5eb0f29e...`. At level 80 the 32 bit power decides
  the truncation (3382.9985, not 3383.01).
* An explicit `HitRequest.accuracy` keeps its integer floor; the character's own accuracy is rounded.
* Rage and Impale: see `docs/specs/charges-economy.md` (choices 8, 10 and 11) and `docs/specs/impale.md` (choice 12).

## Not read, with the search

Searched in the client tables (Stats, Mods, PassiveSkills, gem stat sets) and the stat index of the executable.

* Rage: the per one hand sword term is read but has no source on the tree, a mod or a gem. The Tribute terms (timeless jewels only) and the per
  Glory Skill term (no source found) are not read. The parts of Mana and Life
  regeneration converted to Rage and conditional increases of the Mana regeneration rate are not modeled.
* `base_deflect_chance_luck` and `base_cannot_deflect`: no source on the tree, a mod or a gem. `always_deflect` (0x2757520) comes from stats
  with a state (Endurance Charges, not hit Recently, Magic Barrier) and is not read.
* The keystone Elemental Overload also removes the critical damage bonus (0x274c6a0). It is not read: the tables reference
  `keystone_elemental_overload` only from two columns of one buff (`elemental_overload_from_unique`) and one ModType row, no passive, mod, skill
  or support carries it.
* Critical chance cap (0x27403b0) and the support's own second roll (`attacks_roll_crits_twice`, 0x2743980): the sources are the support
  Garukhan's Resolve, one unique mod and a timeless jewel keystone (`keystone_sharp_and_brittle`). Open: the lexicon refuses the cap's text (#379).
* Bypass stats without a carrier in the tree, mods, skills and supports: `keystone_divine_flesh`, `%_physical_damage_bypasses_energy_shield`,
  `base_elemental_hit_damage_bypass_energy_shield_%`. The stats for damage over time are not read: the survival model takes hits.
* `accuracy_range_penalty_+%` (0x270ba20) has no source on the tree, a mod or a gem. The accuracy penalty of enemies against the player is not read.
* Wildsurge Incantation (`skill_is_storm_or_plant_spell` 0x27c4530): damage x1.5 (0x26b47a0), duration x0.25 (0x2732510), cost x0.5 (0x2766510).
  Not scored: no score reads a skill's duration, and nearly every Storm or Plant spell gem has one (the ones without: Mana Tempest and three
  item or event skills). It would count the gain without the drawback.
* Shepherd of Souls (`keystone_shepherd_of_souls`, damage x0.7 unless the skill is a Vaal skill, 0x26b47a0): no passive, mod, skill or support
  carries the stat; the dump holds only its description text.
* `base_poise_threshold`: no source.
* The level gap (0x27c2240 damage, 0x27c2620 damage taken, 0x27c29b0 evasion, 0x27c2d50 accuracy, 0x27c30f0 curse effect, table
  `LevelRelativePlayerScaling`): it scales a character whose effective level differs from its level. The effective level (0x27c2110) is the level
  unless `effective_level_override` is set, and no passive, mod, skill, support or text in the dump sets that. For a build the gap is 0, as in
  the engine, so there is nothing to add. It is not a rule about the level of the enemy.
* The minimum and maximum per damage type stay unrounded: see `ROUNDING.md`.

## Coverage

Units of one collection, main 116ce3d against this branch. The record is not regenerated here.

| Family | Before | After | Units |
|---|---|---|---|
| critical strikes | 342 (80.7%) | 349 (82.3%) | 424 |
| charges and resource economy | 265 (26.0%) | 266 (26.1%) | 1019 |
| item properties | 288 (51.2%) | 291 (51.7%) | 563 |
| block, parry and active defence | 13 (2.7%) | 14 (2.9%) | 478 |
| map, atlas and league content (the Gemling node) | 132 (26.9%) | 133 (27.1%) | 490 |
| skill-specific parameters (Nature's Sustenance) | 30 (9.7%) | 31 (10.1%) | 308 |
| all | 9220 (31.94%) | 9234 (31.99%) | 28867 |

Balanced 26.81% to 26.84%, mean of the families 26.66% to 26.75%. The Impale stat stays missing, as the other Impale stats: only the opt-in Impale
model reads it. `gain_no_inherent_bonus_from_intelligence` is partial, it changes Mana only. Partial 1422 to 1437, declared 230 to 237. Glancing Blows also goes from
refused to partial (2 units); the keystone statuses are in the cached collection, so the numbers above do not show it.

Second part (critical chance rolled twice, double damage, Energy Shield bypass), the first part against it on the same collection:

| Family | Before | After | Units |
|---|---|---|---|
| attributes and requirements | 404 (94.4%) | 405 (94.6%) | 428 |
| block, parry and active defence | 14 (2.9%) | 16 (3.3%) | 478 |
| damage taken, reflect and thorns | 437 (55.7%) | 439 (55.9%) | 785 |
| all | 9234 (31.99%) | 9239 (32.01%) | 28867 |

Balanced 26.84% to 26.85%. Partial 1437 to 1443, declared 237 to 241.
