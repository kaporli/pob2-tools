# Skill timing: cooldown recovery, stored uses, skill effect duration and cost (#353, opt-in)

Parent #80, #23; coverage-map package of #324 (#317). This page describes the first model. With the action stats snapshot `score_timing` runs
[the client rules](action-rules.md) (`+timing+client`). With the opt-in `ClientScorer.score_timing(build, enemy, scenario)` (`scenario` is a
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
| Cost as Life | `spells_cost_life_instead_of_mana_%` (casts), `base_skill_cost_life_instead_of_mana_%`, the Blood Magic keystone flag `no_mana`, `skill_cost_base_life_equal_to_base_mana` | |
| A Life or Energy Shield cost beside the Mana cost | `base_skill_gain_life_cost_%_of_mana_cost`, `base_skill_gain_es_cost_%_of_mana_cost` | |
| Final Life cost | `blood_magic_skill_life_cost_+%_final` (a support's own stat, with the action stats snapshot) | the Life part |
| No Mana cost | `attacks_do_not_cost_mana` | attacks |

A dual wield build (`Build.hands`) is refused: the strikes of the hands are scored apart and give no single use timing.

A stat that is read but has nothing to act on (a cooldown stat on a skill with no cooldown, a duration stat on a skill with no duration, a cost
stat on a skill with no cost) is listed in `skipped` and not counted as read.

## Executable rules (static analysis, build 27491293)

The client computes the cost and the cooldown shown on the skill tooltip, so the arithmetic is in `PathOfExileSteam.exe`. Stats are found by Stats
row + 1 (`docs/specs/client-executable.md`). RVAs are function starts. No code is kept in the repository.

| Step | Rule | RVA |
|---|---|---|
| Mana cost | B = `total_base_mana_cost`. B1 = B + trunc((`mana_cost_+%` + `cost_+%`) x B / 100), then x `mana_cost_+%_final`, then x `cost_+%_final`, each as B1 + trunc(B1 x p / 100). Divisor D = 100 + `combined_cost_efficiency_+%` + `combined_mana_cost_efficiency_+%`; D of 0 or less gives the largest cost. X = round half away from zero of B1 x 100 / D, in single precision. Then the flat `virtual_skill_total_mana_cost_+`. Paid = max(0, trunc((100 - P) x X / 100)) | 0x27d17a5 |
| Combined Mana efficiency | a sum of `base_mana_cost_efficiency_+%` and the conditional efficiency stats; registered as `combined_mana_cost_efficiency_+%` (and `combined_life_cost_efficiency_+%` at 0xeaf00) | 0x2766900, 0xeae50 |
| Converted share P | the sum of `spells_cost_life_instead_of_mana_%` (for a spell), `base_skill_cost_life_instead_of_mana_%`, the life-flask and corrupted-gem terms, clamped 0 to 100 | 0x27ecea6 |
| Life cost | L0 = `total_base_life_cost` + round half away (B x `skill_gain_life_cost_%_of_mana_cost` / 100): the share is of the BASE Mana cost, not the increased one. Then the same three truncating steps with `life_cost_+%` + `cost_+%`, `life_cost_+%_final`, `cost_+%_final`; divisor 100 + `combined_cost_efficiency_+%` + `combined_life_cost_efficiency_+%`; round half away; plus `virtual_skill_total_life_cost_+`; at least 0. `skill_gain_life_cost_%_of_mana_cost` is derived from `scaled_skill_cost_life_instead_of_mana_%` | 0x27d2223, 0x114620, 0x114500 |
| Energy Shield cost | round half away (B x its percent / 100), the truncating steps and the efficiency of every resource only | 0x27d2d00, 0x27ed640 |
| Costs per minute | the same percents and modifiers without the truncating steps, rounded half away at the end. For Life and Energy Shield the share of the Mana cost is rounded half away before them too | 0x27d1bc0, 0x27d2750, 0x27d30b0 |
| Cooldown time | f = max(0, (`virtual_cooldown_speed_+%` + 100) / 100) in single precision; 0 when f is 0; else `skill_cooldown_time_ms` / f rounded half away to a whole millisecond. The base time is `base_cooldown_time_ms` + `virtual_cooldown_modifier_ms` (at least 0, and not below 100 ms with the reduce-to-100 stat) | 0x2795bf0, 0x2795af8 |
| Stored uses | max(1, (max(`base_cooldown_count`, 1 if the cooldown modifier is positive) + `virtual_added_cooldown_count`) x k), k = 3 with `support_triple_number_of_cooldown_uses`, 2 with `support_double_number_of_cooldown_uses`, else 1; 0 without a cooldown. New client: down to 0 (client-build-rules.md) | 0x2793cc0 |
| Support cost multiplier | `base_combined_support_cost_multiplier_permyriad`, times a second multiplier when the skill has one, that product rounded half away from zero. The cost of a use is then truncated, a cost per minute rounded half away | 0x27cf2c0, 0x27cf400, 0x27cf730 |

The engine now follows these rules in `combat/skill_timing_mods.py`: one `cost` function, used by the timing report and by the opt-in mana sustain check
(`ClientScorer(mana=True)` also reports the Life cost per use and per second). The old sustain arithmetic (floor, then a second rounding) is gone from that path.
The oracle agrees on 17 of 22 rows with this arithmetic (4 differ by its duration tick, 1 by a wording it does not read), including the 40.5 tie (the client's Life part rounds half away, its Mana part truncates).

## Life and Energy Shield paid

With the mana and the leech options of `ClientScorer` (`mana=True`, `leech=` or `sustain=`) the Life and Energy Shield a skill pays come off the recovery
timeline (`combat/paid_pools.py`). `survival["mana"]` reports the cost per use and per second, `survival["recovery"]` the recovery before the cost and
`life_sustain` / `energy_shield_sustain`. Evidence: `docs/evidence/action-rules/paid-pools.json`. Model choices:

* The character uses the skill at the rate of the score, or at the paced rate of `score_mana`.
* A cost never kills: a net loss stops at 1 Life and at 0 Energy Shield, and the next hit then kills. A use the pool cannot pay is only held back by `score_mana`.
* Energy Shield that goes down restarts its recharge delay whatever took it (0x21ed6b0, 0x21ed780), so the recharge runs for the part of each use interval left
  after the delay and never under a cost per minute. Life paid does the same to Life Recharge (the same function). The stat by which spending Energy Shield does not
  interrupt the recharge has no mod, passive, skill or support and no input.
* With one of the two options alone the survival is as before.

## Model choices that remain (tag for #135)

Searched: stat ids `base_mana_cost_-%`, `base_mana_cost_efficiency_+%`, `base_life_cost_efficiency_+%`, `spells_cost_life_instead_of_mana_%`,
`base_cooldown_speed_+%`, `added_cooldown_count_if_not_instant` and the derived stats above, through the immediate loads and the registrars (RVAs above).
These steps were not found and stay model choices:

1. The 33 ms tick: the use time keeps the existing `combat.timing` rule (the cooldown is rounded up to the tick for a skill with one stored use). The
   cooldown function at 0x2795bf0 rounds to a millisecond only; the tick rule is agreed by the oracle (5 rows) but not located in the client.
2. How P (the conversion share) and the Life gain percent reach the Mana function as arguments (the callers are virtual), and that
   `skill_cost_base_life_equal_to_base_mana` adds 100 to that percent. The model adds it.
3. That the Instant skill type removes `added_cooldown_count_if_not_instant` (the stat name says it; the check was not traced). The model skips it for a skill of the Instant type.
4. The base cost B is the replay's cost: the supports' multiplier is floored there, as the client truncates the cost of a use (0x27cf400). A cost per minute it rounds half away (0x27cf730): see docs/specs/action-rules.md.
5. The skill effect duration follows 0x272e9a0: rounded half away to a millisecond, no tick (the oracle rounds up to its tick, so 4 rows differ by under 33 ms).
   The added time and the "more" terms are read by `combat.action_timing` only.
6. The flat added costs are not read: no mod, passive, skill or support of the client's tables grants one. Eldritch Battery doubles after the increases (0x2765e00). The other `_final` multipliers are not read.

Differs from PoB, by the client text: `base_spell_mana_cost_efficiency_+%` ("increased Mana Cost Efficiency of Spells"). PoB does not read that wording.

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

Modeled means a `ClientScorer` path uses the stat as a number that changes the score: cooldown recovery (rate and dps) and added cooldown uses (cooldown
rounding and stored uses). The skill effect duration, the cost stats and the base duration stats of hit skills only fill report fields (the cost also feeds the
opt-in mana sustain check, and as Life or Energy Shield the survival with the mana and leech options): they are `partial` in the coverage map, and `TimingScore.consumed` and its coverage count only the modeled ones (`reported` holds the
others). The cooldown recovery stats are in the skill timing family (the leech family regex no longer matches "Cooldown Recovery"). The numbers are in
`docs/evidence/COVERAGE-MAP/README.md`.
