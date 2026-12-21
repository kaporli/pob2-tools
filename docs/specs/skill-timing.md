# Skill timing: cooldown recovery, stored uses, skill effect duration and cost (#353, opt-in)

Parent #80, #23; coverage-map package of #324 (#317). With the opt-in `ClientScorer.score_timing(build, enemy, scenario)` (`scenario` is a
`combat.skill_timing_mods.Scenario`: declared `(source, stat id, value)` rows added to the nodes, items and jewels of the build) the timed replay
gets the build's cooldown recovery and added cooldown uses, and the score reports the skill effect duration and the cost of one use. `score()` and
every pinned digest are unchanged: `Build.recovery_pct` (default 100) and `Build.stored_add` (default 0) reach the replay only from this path. The
duration needs the snapshot `catalog.skill_durations/1`, given to `from_client(..., hashes={..., "durations": H})`. Rule id `client-score/1+timing`.
Evidence: `docs/evidence/skill-timing/`. Model choices for #135 are tagged below. Code: `combat/skill_timing_mods.py`, `catalog/skill_durations.py`,
`evaluation/client_score.py`.

## What is client data

| Item | Source |
|---|---|
| Cooldown, stored uses, cast and attack time of a skill level | `catalog.skill_timing` (GrantedEffects, GrantedEffectsPerLevel), unchanged |
| Mana cost of a skill level, and the supports' cost multipliers | `catalog.skill_costs`, `cost_pct` of the support catalog v4, unchanged |
| Base skill effect duration: `base_skill_effect_duration`, `base_secondary_skill_effect_duration`, in milliseconds | `catalog.skill_durations`: the constant stats and the per-level stats of each stat set of an effect (GrantedEffectStatSets, GrantedEffectStatSetsPerLevel). 866 effects at build 27491293 |
| The modifier stat ids and their texts ("increased Cooldown Recovery Rate", "reduced Mana Cost", "Cost Efficiency of Attacks", and so on) | `Stats` and the stat descriptions; the vocabulary is `VOCAB` in `combat/skill_timing_mods.py` |
| The tick (33 ms) the cooldown is rounded up to | `combat.timing` (existing) |
| Speed (attack, cast, skill speed families) | read by the hit model of every score (`Speed` rows): 38 `skill_speed_+%` units and the attack and cast speed units are already modeled; nothing is repeated here |

## What the model reads

By stat id, from the allocated nodes, worn items, jewels and the declared rows. Only stats whose text has no condition are read.

| Role | Stat ids | Applies to |
|---|---|---|
| Cooldown recovery (sum of increases) | `base_cooldown_speed_+%`, `base_spell_cooldown_speed_+%` | every skill, casts only |
| Added cooldown uses | `added_cooldown_count_if_not_instant` | a skill with a cooldown |
| Skill effect duration (sum of increases) | `skill_effect_duration_+%` | every skill with a duration stat in the snapshot |
| Mana cost increase | `base_mana_cost_-%` (a reduction: the value is negated), `attack_mana_cost_+%` (attacks), `movement_skills_mana_cost_+%` (Movement skills) | |
| Life cost increase | `base_life_cost_+%` | the Life part |
| Mana cost efficiency | `base_mana_cost_efficiency_+%`, `base_spell_mana_cost_efficiency_+%` (casts), `base_mana_cost_efficiency_+%_of_channelling_skills` (Channel) | the Mana part |
| Life cost efficiency | `base_life_cost_efficiency_+%` | the Life part |
| Cost efficiency of every resource | `base_attack_skill_cost_efficiency_+%` | attacks |
| Cost as Life | `spells_cost_life_instead_of_mana_%` (casts), the Blood Magic keystone flag `no_mana`, `skill_cost_base_life_equal_to_base_mana` | |
| No Mana cost | `attacks_do_not_cost_mana` | attacks |

A stat that is read but has nothing to act on (a cooldown stat on a skill with no cooldown, a duration stat on a skill with no duration, a cost
stat on a skill with no cost) is listed in `skipped` and not counted as read.

## Model choices (tag for #135)

The client states the stats and their texts, not the arithmetic below. Each choice was compared with PoB 0.26.0 (`oracle-rows.json`); where PoB
agrees the choice is matched to it, which is not a client rule.

1. Cooldown recovery: percent = 100 + the sum of the increases; the base cooldown divided by it, and for a skill with one stored use rounded up to
   the tick (the existing `combat.timing` rule). Compared: 5 rows, all agree. More cooldown recovery is a support stat and is not read.
2. Added uses: added to the client count; with more than one stored use the cooldown is not tick-rounded (existing rule); the steady rate stays one
   use per cooldown, so the added uses change the rate only through the rounding. No PoB row (PoB does not read the line).
3. Skill effect duration: base ms x (100 + the sum of the increases) / 100, rounded up to the 33 ms tick. Compared: 4 rows, all agree. Reported only:
   the duration does not change the damage per second of a hit skill.
4. Cost: Mana x (1 + the cost increases), divided by (1 + the efficiencies), once, with no rounding between (a reduction and an efficiency together
   give 60.75, so 61, as in the oracle). A converted share moves to Life, where the Life increases and efficiencies apply. A Mana part is rounded
   down when a share is converted and half up otherwise; a Life part half up (the tie 40.5 gives 40 and 41 in both). Compared: 13 rows, 12 agree.
5. The Life cost "equal to the base Mana cost" is the unmodified Mana cost, with the Life modifiers; the Mana cost stays. Agrees on one row.
6. Cost per second = the whole cost x uses per second (the drain of a rate cost is reported as it is and is not modified). Reported, never a refusal.

Differs from PoB, by the client text: `base_spell_mana_cost_efficiency_+%` ("increased Mana Cost Efficiency of Spells"). PoB does not read that wording;
the client states the stat, so the engine applies it.

Searched for rules the client states: the dump (tables, text files, keyword popups) has the stat texts and no formula for cost rounding, cooldown
rounding beyond the tick, or how efficiency combines with increases. The executable strings only name cooldown functions. The code was not traced:
the rounding rules are unverified against the client.

## Not read (stays missing)

* Stats that need a skill type the scorer cannot score yet: grenade, trap, warcry, mark, banner, link, offering, shapeshift and minion command
  cooldown, duration and count stats, and the trap and grenade cooldown use counts (`grenade_skill_cooldown_count_+`, `trap_skill_added_cooldown_count`).
* Stats that need a state nothing evaluates (while on Low Mana, per Devotion, if you have no Energy Shield) and the flat added costs.
* Support stats (`support_double_number_of_cooldown_uses`, `base_cooldown_speed_+%_final`, the duration more multipliers): the supports of a build
  carry no stat rows in the support catalog.
* `unique_cooldown_modifier_ms`, `base_chance_to_avoid_cooldown_%`, the channel time stats, the repeat interval of a skill, `debuff_time_passed_+%`
  (debuffs on you) and the movement stats while performing an action.
* Reservation efficiency (the aura family), and costs other than Mana (the replay refuses a skill that costs Life, Energy Shield, Ward or Rage).

## Coverage

A stat is `modeled` when `score_timing` consumes it: the 16 vocabulary stats of mods and passive nodes, and `base_skill_effect_duration` and
`base_secondary_skill_effect_duration` of a hit skill (the stat is in a stat set of the effect in the snapshot, checked for every unit). The cooldown
recovery stats sit in the family "leech, regeneration and recovery" because the family regex matches "recovery"; the families were not reordered, so the
before and after numbers compare like for like. The numbers are in `docs/evidence/COVERAGE-MAP/README.md`.
