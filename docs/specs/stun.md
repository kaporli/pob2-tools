# Stun, heavy stun, poise, daze and pin (#345, opt-in)

This page describes the first model. With the action stats snapshot, which `from_client` loads with the stun hash, `score_stun` runs [the client
rules](action-rules.md) (`+stun+control`): they reuse the parts below, and which damage pins and what happened recently follow from the build.

Parent #80, #23, coverage package #324. The score had no crowd control. With the opt-in `ClientScorer(stun=).score_stun(build, enemy,
scenario)` the community score gains the Heavy Stun the build deals (the share of time the enemy cannot act) and the Light Stun the
build takes (the share of time the player cannot act or block). `score()`, `score_uptime()`, `score_ailments()` and every pinned digest
are unchanged: the snapshot is an extra pin that exists only when given to `from_client(..., hashes={..., "stun": H})`. Rule id
`<scorer rule>+stun`. Evidence: `docs/evidence/stun/`. Code: `catalog/stun.py`, `combat/stun.py`, `ClientScorer.score_stun`.

## What is client data

| Item | Source |
|---|---|
| Heavy Stun buildup per hit: damage times `HeavyStunDamageScale` (0.58) over the enemy's poise threshold | GameConstants; DefaultMonsterStats `PoiseThreshold` per level (82: 236905) |
| Poise threshold of a variety: percent of the level row (100 on 1125 of 3465 varieties) | MonsterVarieties `PoiseThreshold` (stored in `catalog.stun/1` by variety id; `catalog.monster_varieties/1` is not changed) |
| Poise threshold by rarity: magic +26, rare +125, unique +500 percent (more) | Mods `MonsterMagic2`, `MonsterRare2`, `MonsterUnique2`, stat `poise_threshold_+%_final_from_rarity` |
| Primed for Stun: 40 percent of the bar (magic 50, rare 60, unique 70) | KeywordPopups PrimedStun |
| Physical and Melee each cause 50 percent more Heavy Stun buildup (player), multiplied; Cold cannot build Heavy Stun | KeywordPopups HeavyStun, Stun, Cold; Character.ot `physical_hit_damage_stun_multiplier_+%_final_from_ot` 50 and `melee_...` 50 (popup and file are cross-checked) |
| Monster hits: Physical 100 percent more, Melee 33 percent more | KeywordPopups Stun; Monster.ot 100 and 33 |
| Heavy Stun lasts 2 s on monsters | Monster.ot `base_heavy_stun_duration_ms` |
| After a Heavy Stun the threshold is +500 percent for 16.5 s | GameConstants `HeavyStunThresholdModifier`, `HeavyStunModifierDuration`; the HeavyStun popup ("harder to Heavy Stun them again for a short time afterwards") |
| Poise decay: delay 8 s, 5 percent a second (player 2 s, 50 percent) | Monster.ot, Character.ot `poise_decay_delay_ms`, `poise_decay_%_per_second` |
| Pin: scale 4.2, 3 s (2 s on players), +500 percent threshold for 13 s | GameConstants `PinDamageScale`, `PinDuration(Player)`, `PinThresholdModifier`, `PinModifierDuration`; Pinned popup (duration cross-checked) |
| Daze: 8 s, a Dazed enemy takes 50 percent more stun buildup | KeywordPopups Daze |
| Player stun threshold is maximum Life; a Light Stun chance under 15 percent counts as 0 (the StunThreshold popup says 10) | KeywordPopups StunThreshold, LightStun, Stun; GameConstants `LightStunMinimumChancePlayer` 15 |
| A Light Stun lasts 500 ms | Character.ot `stun_base_duration_override_ms` |
| A Pinned enemy is Light Stunned when it becomes Pinned; Block still takes the stun of a blocked hit; a stunned player cannot Block | KeywordPopups Pinned, Block |
| Light Stun repeat rule on the player: each stun in the past 4000 ms adds 50 percent to the threshold, linearly (final) | Character.ot `light_stun_threshold_+%_final_per_number_of_times_stunned_in_past_duration_from_ot` 50, `x_ms_for_number_of_times_stunned_in_past_duration_from_ot` 4000; the executable multiplies `(100 + 50 N) / 100` (below) |
| The stat ids read (25, each present in the Stats table, English text kept) | `catalog.stun/1` |

Snapshot (Steam build 27491293): `python -m pob2opt.catalog.stun --install $game --tools $tools --out stun.json`; digest
`32ac52414240e4d5fd4a1741a04ec6979ab4cd3bed1fb26ee59da5cf5003e469` (identical on Python 3.10 and 3.12). A popup whose numbers no longer
parse, or that differ from the files or constants, refuses the snapshot.

## The executable (build 27491293)

The executable review (`docs/specs/client-executable.md`, #341) searched it for these rules; the addresses are RVAs from that review and
were not re-checked here. What it gives:

* Poise threshold: function 0x2643be0 takes the maximum Life as the base for players, minions and grandminions and the stat
  `virtual_base_poise_threshold` for everything else, times the rarity final (`poise_threshold_+%_final_from_rarity`); the monster base
  is function 0x282b9b0. `poise_threshold` follows it: the level row of `DefaultMonsterStats` times the variety percent,
  truncated, times the rarity final, rounded (#388). The flat `base_poise_threshold` has no source. That `virtual_base_poise_threshold` is that table's row is not read from the executable: the reference rows agree.
* Player stun threshold: functions 0x27df4d0 and 0x27e0c50 (the flat parts), then `virtual_stun_threshold_+%_final` in function
  0x27e1490, which multiplies `(100 + a) / 100`, `(100 + b) / 100` and `(100 + 50 N) / 100`; N is
  `number_of_times_stunned_in_past_duration_from_ot` over the 4000 ms of `x_ms_for_number_of_times_stunned_in_past_duration_from_ot`
  (referenced at 0x2b14a43). The ramp is linear, not compounding. The model applies it (below).
* `LightStunRatioScale`, `LightStunRatioScalePlayer`, `HeavyStunDamageScale`, `HeavyStunDamageScalePlayer` and
  `HeavyStunThresholdModifier` are copied by the loader and never read in `.text`: their role is unresolved, not client-side. The
  Heavy Stun buildup formula uses `HeavyStunDamageScale` because it is the client's row of that name and the reference rows agree; the
  `HeavyStunThresholdModifier` (500) and `HeavyStunModifierDuration` (16.5 s) are read as a threshold factor 6 for 16.5 s (choice 2).
* The player rows are read with "Player" as the victim (unverified): `HeavyStunDamageScalePlayer` 65, `HeavyStunThresholdModifierPlayer`
  100, `HeavyStunModifierDurationPlayer` 10000 ms (10 s). They belong to the player's Heavy Stun, which is not modelled.
* Daze enters the threshold as a final permyriad: `dazed_stun_threshold_+permyriad_final`, read at 0x27e0948. Its value is unresolved
  (the buff row has none, the popup says 50 percent more buildup). The model uses the popup's 50 percent as the client's statement and
  takes the stat when the build sets it (a threshold change of `v` permyriad is a buildup of `10000 / (10000 + v) - 1`, so -3333 is 50
  percent more).

Not found anywhere (dump search, GameConstants, popups, stat texts, object files, Stats table, executable): what the Light Stun ratio
scales mean; a rule that gives a Heavy Stun duration other than the file's 2 s.

## What the build gives

Stats are read from the raw rows of allocated nodes and worn items (`combat.mana_model.raw_stats`) and `Scenario.stats` (rows on no node or
item), with the vocabulary `catalog.stun.VOCAB`. Dealt: increased buildup (`hit_damage_stun_multiplier_+%`, the local weapon one, the
melee, projectile, mace and quarterstaff ones when the skill or the main hand fits), Daze chance, magnitude and duration, Pin buildup and
duration. Taken: stun threshold (increased, flat, from maximum Energy Shield, based on Energy Shield instead of Life), avoidance, cannot
be stunned, cannot be Light Stunned, stun recovery and duration on you. A stat that names a condition (`full_life`,
`not_stunned_recently`, `channelling`) applies only when `Scenario.conditions` has it. A stat whose part did not run (a Pin stat
without `Scenario.pins`) is listed in `skipped` and is not counted read.

## The model

Dealt (`stun.dealt`, `stun.cycle`). The hit is the scorer's own: per-type average and crit average after the enemy's armour and
resistances (`mitigate`), crit chance, hit chance, attempts a second. Per landing hit, in percent of the bar:
`buildup = sum(type damage, no Cold, Physical x1.5) x (Melee x1.5) x 0.58 / poise x 100 x (1 + increased) x (1 + daze uptime x 0.5 x (1 + magnitude))`.
The bar fills at the landing hit rate, less decay: each gap between hits longer than 8 s loses 5 percent a second of the gap beyond the
delay. When it is full the enemy is stunned for 2 s and the bar is empty; for 16.5 s from the stun's start every hit builds a sixth
(threshold +500 percent). Steady state of stun after stun gives the fill time, the cycle, the downtime (stun over cycle) and the primed
uptime (time at or above the primed share, plus the stun). Pin is the same machine with scale 4.2, physical damage, `Scenario.pins`
and its own duration, and reports its uptime.

Taken (`stun.taken`). The hit the survival model uses, after armour and resistances and before block (`incoming.taken_per_hit`), gives
the chance of a Light Stun: damage (Physical x2, Melee x1.33 when the enemy hit is a strike or `Scenario.enemy_melee`) over the
threshold, at most 1, 0 under 15 percent, times one minus avoidance. The threshold rises by 50 percent of itself for each stun in the
past 4 s (the repeat rule, linear). In steady state the count N is 4 s times the stun rate and the rate depends on N, so N solves
`0.5 N^2 + N = 4 x rate x raw chance`; a chance the ramp pushes under 15 percent is no stun, so the count then rests where the chance
equals 15 percent and the stuns come often enough to hold it there. Stuns a second are the enemy hit rate times the landing share times
the chance; a stun lasts 0.5 s scaled by duration on you over recovery; the stunned share is `l*d / (1 + l*d)`. `taken` reports
`recent_stuns` and `threshold_final_multiplier`; the stunned share is no longer an upper bound.

Bonuses against enemy states (`ClientScorer._state_weighting`). A hit row whose only unmet condition is `against Heavy Stunned Enemies`,
`against Stunned Enemies`, `against Dazed Enemies` or `against Pinned Enemies` (the lexicon's words, matched verbatim) is applied in the
combinations of the states it needs: each combination is scored with its words as conditions and weighted by its probability, with the
states independent. Heavy Stunned and Stunned share a state (uptime = the downtime), Dazed uses the Daze uptime, Pinned the Pin uptime
(`Scenario.pins`). A state with no uptime is not used; a state the caller already holds in `Build.conditions` is not weighted again. The
rows that then apply count as read in the coverage. Stats claimed: `damage_+%_vs_dazed_enemies`, `hit_damage_+%_against_pinned_enemies`,
`critical_strike_multiplier_+_vs_stunned_enemies`, `projectile_damage_+%_against_heavy_stunned_enemies` and
`passive_tree_mace_damage_+%_final_vs_heavy_stunned_enemies`. Not read: `melee_damage_+%_vs_heavy_stunned_enemies` (the lexicon refuses it:
several different descriptions), `active_skill_damage_+%_final_against_heavy_stunned_enemies` and
`damage_+%_final_per_5%_heavy_stun_threshold_buildup` (no description text), the gain-as, lucky, always-crit, evade and armour rows, and
`pinned_enemies_have_damage_+%` (its wording, "for Enemies Pinned by you", does not say whose damage).

Consumption (`ClientScorer.score_stun`): the player's dps is the state-weighted community dps times one minus the stunned share; the survival is run
again with the enemy's hit rate times one minus its downtime and the player's block chance times one minus the stunned share
(`StunScore.survival`; `community.survival` is the same without). The stats read count toward the coverage as applied.

## Model choices (for #135)

1. The enemy's bar empties on a stun and does not build while the enemy is stunned. The client states neither.
2. The +500 percent threshold after a stun is read as a threshold multiplier of 6 for 16.5 s counted from the stun's start. The popup says
   "harder ... for a short time"; the constants have no unit text.
3. Decay is taken off each gap between hits (5 percent a second of the bar, after the 8 s delay), without a floor at an empty bar. The
   client gives delay and rate only.
4. The hit builds stun from the damage after the enemy's mitigation (the popup says "damage dealt"; the reference agrees). Heavy Stun
   from every type but Cold; Pin from physical only (a model choice: the client names no types for Pin).
5. Daze: the popup's 50 percent is the extra buildup; `daze_magnitude_+%` scales it; uptime is `1 - exp(-chance x landing hits x duration)`.
   Dazed buildup is a mix over time, not per hit.
6. Heavy Stun duration is the file's 2 s. Stun duration and recovery stats are not applied to it (the client names the Light Stun).
7. The player's Light Stun chance is the popup's linear damage over threshold, using one mean hit (no roll spread). The 15 percent
   minimum is the constants' (the StunThreshold popup says 10). `LightStunRatioScale(Player)` is read and not used (unresolved in the
   executable). The repeat ramp is the executable's `(100 + 50 N) / 100` with N the steady-state count (the stun rate is taken as
   constant over the 4 s window; the minimum cuts the chance, and the count then rests at the minimum).
8. The stunned player cannot act and cannot block for the stun, so dps and block fall by the stunned share. Evasion lowers the stun rate;
   a blocked hit still stuns. A hit that lands during a stun does not restart it (the share is `l*d / (1 + l*d)`): the client has a
   `cannot_be_stunned_while_stunned` mod stat but does not state the default, so this is a choice.
9. Pin does not stop the enemy attacking (the popup says moving, being moved, evading). This model only reports it; with the action stats
   snapshot a pinned enemy cannot evade and the dps rises (docs/specs/action-rules.md).
10. Melee bonus. The LightStun and HeavyStun popups say that monster Melee Damage gets no bonus (only player Melee does); the Stun
    popup and `Monster.ot` (`melee_hit_damage_stun_multiplier_+%_final_from_ot` 33) say monster Melee gets 33 percent more. The model
    applies the 33 for a monster's melee hit on the player: the popup and the object file that carries the value agree, and the two
    popups that disagree describe the same bonus in prose without a number. The player's Melee 50 percent on the Heavy Stun it deals is
    stated in all three places.
11. Daze uses the popup's 50 percent more buildup (scaled by `daze_magnitude_+%`) unless the build sets
    `dazed_stun_threshold_+permyriad_final`, which then replaces it.
12. Bonuses against enemy states are weighted by the state's uptime with the states independent (Daze and Heavy Stun are not).
    A Stunned enemy is a Heavy Stunned one.
13. A Daze chance, a Pin declaration, the enemy level and its rarity are scenario inputs: the client holds which skill dazes or pins in
    stat sets the model does not read.

## Reference rows (PoB 0.26.0, test oracle only)

`scripts/check_stun_pob.py`; rows in `docs/evidence/stun/oracle-rows.json`, 24 compared values: 21 equal, 3 known differences, 0 different.
PoB gets the stun mods on an amulet (Fireball level 20, enemy configured); the engine gets PoB's own per-type hit and crit averages, crit
chance, hit chance and speed, so the stun layer is compared, not the hit. Equal to 1e-9 relative: Heavy Stun buildup per hit for fire,
physical, added cold (excluded), lightning and chaos, all types, 40 and 150 percent increased buildup, enemy levels 1, 30, 60 and 85
(this checks the poise table of the client); the player's stun threshold with 30 percent increased, +100 flat and both; avoidance.
Known differences, not compared: the configured enemy level 100 (PoB reads 85, the client table has 100 rows); the Heavy Stun duration
(PoB's 0.35 s is a Light Stun, the client gives 2 s); the player's stun duration (0.528 s after PoB's rounding, the client 500 ms).
No PoB row for: the melee bonus (a spell is used), Daze, Pin, the cycle, decay and the survival effects: unit tests state those values
from the client rows. PoB also halves avoidance while Energy Shield exceeds the hit; the client does not say that, so it is not modelled.

## Not modelled

* Bonuses against stunned, dazed and pinned enemies other than the five stats above (see "Bonuses against enemy states").
* Player Heavy Stun (shield raised, parry, mounts, sprint, `HeavyStunPlayer`): the duration is 3000 ms (`Character.ot`
  `base_heavy_stun_duration_ms`), its constants are listed above, and the bar and its decay (`Character.ot`: 2 s delay, 50 percent a second)
  are not modelled. Also Fortified, enemy Light Stun and enemy stun by minions.
* Stun triggers and effects (Cast when Stunned, on Heavy Stun skills, `armour_break_%_of_armour_on_heavy_stunning`, culling),
  `crowd_control_effects_are_triggered_at_%_poise_threshold_instead`, `hits_consume_stun_build_up_to_pin`, `poise_threshold_+%_final_per_additional_player`.
* Stun threshold from attributes (`stun_threshold_+_per_strength`), the keystones Unwavering Stance and Indomitable Will.
* The skill stat sets that daze or pin (declared in the scenario); freeze and electrocute buildup (same machine, other packages).

## Coverage

`scripts/coverage_map.py` counts a mod or passive stat as modeled when `combat.stun.claims()` names it: the stats `score_stun` consumes.
The Pin stats and the stats that need a declared condition are `partial` with the reason; the five stats of bonuses against enemy states are modeled. Skill and support stats are unchanged. Overall
20.16 to 21.21 percent, mods 27.11 to 28.25, passives 20.24 to 22.57, balanced 16.81 to 17.68 (`docs/evidence/COVERAGE-MAP/README.md`).
