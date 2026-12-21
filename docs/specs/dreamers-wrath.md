# Dreamer's Wrath and the Decay the explosion consumes (#338, opt-in)

Parent #80, #23. `ClientScorer.score_dreamers_wrath(build, enemy, scenario)` scores a rotation of the build's main attack and Dreamer's Wrath
(the additional effect `HeraldOfChayulaActivePlayer` of the Herald of Chayula gem). The main attack inflicts Decay (the Herald's level stat,
the Decay layer of `score_ailments`, #328), Dreamer's Wrath makes the Herald explode on the Decayed target, and the explosion deals the
client's chaos damage per Decay consumed as a hit. The level of the Herald is the granted level (`combat.granted`, #323); the rows of the
additional effect are the links2 snapshots. `score()`, `score_ailments()` and every pinned digest are unchanged: the score exists only when the
scorer is given the Dreamer's Wrath and granted skills snapshots, and its rule id is `<rule>+dreamers-wrath`. Code: `catalog/dreamers_wrath.py`
(snapshot `catalog.dreamers_wrath/1`), `combat/dreamers_wrath.py` (rotation, claims), `evaluation/dreamers_wrath_score.py`, and two opt-in
additions to the hit model (`HitRequest.base_damage`, `DamageReplay.unweighted_hit`, `DamageReplay.use_time_us`). Tests:
`tests/unit/test_dreamers_wrath_score.py`. Evidence: `docs/evidence/P-338/README.md`.

## What is client data

| Item | Source |
|---|---|
| The explosion deals 1 chaos damage per Decay consumed | stat `skill_deal_X_chaos_damage_per_decay_consumed`, constant 1 of the Herald's second stat set (`HeraldOfChayulaExplosionPlayer`); text "Deals {0} [Chaos] damage per [Decay] [Consume\|Consumed]" (`herald_of_chayula.csd`) |
| Decay per hit of a non-Herald attack, by gem level (4 at 1, 85 at 18, 95 at 19, 108 at 20) | per-level float stat `skill_grants_apply_X_decay_on_hit_with_non_herald_attacks` of the Herald's buff set (the same row the Decay layer reads) |
| Killing Blows on Decayed targets explode; the damage is not based on the weapon | `skill_specific_stat_description_mode` text of `herald_of_chayula.csd`; buff `herald_of_chayula` ("Slain Enemies with Decay explode dealing Chaos Attack Damage") |
| Dreamer's Wrath "Causes Herald of Chayula to Explode on Decayed target"; explosions cause further explosions on Decayed targets hit, up to 20 times | `herald_of_chayula_active.csd`, stat `herald_of_chayula_active_maximum_proliferation_depth` (20). Not modelled (below) |
| Consuming a Debuff removes it and the enemy is immune to that Debuff for 1 second; Decay is a Debuff | KeywordPopups `Consume` and `Decay` (parsed; a changed wording refuses the snapshot) |
| The explosion always hits, inflicts no Decay, is area damage; Dreamer's Wrath and the Herald deal no damage of their own | implicit stats `global_always_hit`, `cannot_inflict_decay`, `is_area_damage`, `base_deal_no_damage` of the three stat sets |
| Explosion crit chance 14 percent | `AttackCritChance` 700 on the explosion set, read by the hit model as an offset to the primary set's 700 (as for every later stat set) |
| Skill types of the explosion: Attack, Chaos, Area, Hit, NonWeaponAttack | `ActiveSkills` row `herald_of_chayula` |
| Dreamer's Wrath use time 600 ms, no cost, no cooldown | `GrantedEffectsPerLevel.AttackTime` 600, no cost, cooldown 0 (`skill_timing/2`) |
| Level of the Herald and of Dreamer's Wrath | `combat.granted` (the additional effect takes the gem's level) |

## Decay consumed per explosion: where it is in the client

Searched, with no per-explosion amount found: the 134 stat ids that name Decay, Chayula, Dreamer, proliferation or snap (`Stats`) and which stat
sets, buffs, nodes and mods use them; the three stat sets of the gem (`HeraldOfChayulaPlayer` buff set 559, `HeraldOfChayulaExplosionPlayer` 562,
`HeraldOfChayulaActivePlayer` 561: constants, implicit, ignored and per-level stats at every level, all with the rows read above); the buffs
`herald_of_chayula`, `decay_tracker` (count stat `current_decay`), `decay_gain`, `soulrend`, `blight_degen`; the descriptions of every Decay
stat in `stat_descriptions`, `skill_stat_descriptions` and the specific files of the Herald; the popups Decay, Consume, Herald, Killing
Blow. Soul Extraction and Soulrend state a Decay removal per second (`base_decay_to_consume_per_minute`); the explosion has no such stat.

What the client does say is the Consume rule: a Consumed Debuff is removed (the popup speaks of one "actually being removed" only after
"being Consumed enough times", and no effect of the Herald states several), so the explosion consumes the Decay on its target, and the
explosion's damage is that much times 1 chaos. **Decay consumed per explosion = all the Decay on the target.** The immunity of 1 second after a
consumption is read from the same popup and applied below.

## Model (choices for #135)

Every choice here is the engine's; the client states none of it.

1. **Rotation.** The caller declares `attacks_per_use`: that many main attacks, then one Dreamer's Wrath, repeated. The period is
   `attacks x attack time + use time`. The attack time is the main attack's (the community score); the use time is 600 ms scaled by the
   attack speed rows of the explosion's types (server tick rounding as the timing rules do).
2. **When Decay lands and is consumed.** An attack lands at the end of its use and adds the expected Decay of the Decay layer (the Herald level
   amount x increased and more Decay inflicted x hit chance x hits per use, not rounded). The explosion lands at the end of the use of
   Dreamer's Wrath and consumes the whole stock. This follows the diagnostic `combat/dreamer.py`.
3. **Immunity.** For 1 second after the consumption (Consume popup) the target takes no Decay: an attack that lands inside that window adds
   nothing (`attacks_in_immunity`). Decay per second (Contagion and other skills of `dot_skills`) accrues from the end of the window.
4. **Damage.** The explosion is a Hit of the Herald's types with the base damage of the Decay consumed (chaos, 1 per Decay): the modifiers of those
   types apply (chaos, area, attack, general damage, crit), the weapon, its local stats and flat added damage do not (the text says it is not
   based on the weapon), it always hits, crits at 14 percent with the build's crit multiplier, and meets the enemy as a hit (resistance and
   penetration). Damage per Decay after the enemy is `explosion.damage_per_decay_after_enemy`.
5. **DPS.** `explosion_dps` = damage per use / period. `main_dps` = the community dps x the share of the period spent on the main attack
   (`attack_share`). `total_dps` is their sum. The stock is the whole Decay of one target, one explosion per use.
6. **Level.** `granted.for_build` on the scenario's source (default `node/34817`, Herald of the Dreamer): the build must allocate the node. Gem
   level stats of the build and the Herald's supports (`Scenario.supports`, Chaos Mastery +1) count; the explosion request carries the final level
   and round 3 does not add gem level rows again.
7. **Coverage.** The community coverage with (a) the Decay stats the layer read (increased Decay inflicted of nodes and items) counted as applied,
   as `score_ailments` does, and (b) the rows the explosion hit applied moved from unapplied to applied (an area damage node, which the main
   attack, a Melee strike, does not use). Only stats a path of the scorer consumes move: `combat.dreamers_wrath.CLAIMS` lists the skill stats
   (the chaos per Decay, the Decay per hit, `global_always_hit`, `cannot_inflict_decay`, `base_deal_no_damage`) and `scripts/coverage_map.py`
   counts exactly those for the Herald and Dreamer's Wrath. The Decay indicator value, the proliferation, the radius and the snap delays are
   reported or left unread and not counted. The committed map (`docs/evidence/COVERAGE-MAP/`) was produced before these claims and is not
   regenerated here: a rerun should move the Herald and Dreamer's Wrath from missing to partial (unverified).
   Both opt-in paths move the `DecayInflicted` rows of increased Decay inflicted (`ailments.ROW_NAMES` names them; `decay_nodes`: coverage 1/3 to 1).
8. **Effectiveness is not applied to the 1 chaos per Decay.** The explosion set has `BaseEffectiveness` 1 and `IncrementalEffectiveness` 0.2735.
   Evidence (layout-inferred, not read from the executable): the 1 is a constant stat (`ConstantStatsValues`), and the set has no per-level
   stat at all; effectiveness is the column that generates per-level resolved values (`BaseResolvedValues`, the damage stats of
   `typed_damage`), which are already in the client rows the engine reads. 9670 stat sets carry a `BaseEffectiveness` (1 is the default) and 6668 of them
   have no per-level stat; other flat per-X constants sit unscaled in sets with `BaseEffectiveness` 1 (`off_hand_minimum_added_physical_damage_per_5_shield_armour`
   3, `detonating_arrow_all_damage_%_to_gain_as_fire_per_stage` 120), and the text "Deals {0} [Chaos] damage per [Decay] [Consume|Consumed]" has no
   handler that scales {0}. So the base damage is 1 per Decay at every gem level. Whether the game scales it by the actor level is unverified;
   if it did, the explosion damage would grow with the level (a factor of `1 + 0.2735 x (actor level - 1)`), which no client text states.

## Result

`DreamersWrathScore` (`as_dict`, `schema evaluation.dreamers_wrath_score/1`): `community` (the unchanged main attack score), `herald` (granted
level, base level, bonus rows), `decay` (per attack, per second, immunity, attacks counted and in the immunity window, the Decay consumed, the
Decay layer's gains, the client's indicator value), `explosion` (chaos per Decay, damage per Decay after the enemy, crit, speed, modifiers
applied and not), `use` (attack, Dreamer's Wrath and period seconds, attack share), `consumed`, `damage_per_use`, `explosion_dps`, `main_dps`,
`total_dps`, `coverage`, `coverage_before`, `moved`, `claimed`, `not_modelled`, `digest`. A refused community score, a build that does not
allocate the granting node, a level the client lacks, a stat set that no longer holds a stat the path relies on or an explosion the hit model
refuses returns `status` "refused" with the reason. The results of the real client rows are in `docs/evidence/P-338/score.json` (Monk, level 80,
Mace Strike, Herald level 18 from node 34817 at character level 80, enemy level 82 with the natural resistances).

## Oracle

PoB 0.26.0 at 2e216b1 is a test oracle only (`scripts/check_dreamers_wrath_pob.py`, `docs/evidence/P-338/`). PoB models the Herald's explosion
stat set (no damage of its own, a crit chance, the modifiers) and the use rate of Dreamer's Wrath; it does not model the Decay of the explosion
(no Decay per hit of the Herald, no Decay consumed). So the parity rows are: the Herald level (PoB 18 at character level 80, 20 at 100), the
explosion's crit chance and crit multiplier, the damage per added chaos damage (PoB's explosion with a known flat chaos damage as its base,
the slope of its average hit; the engine with the same amount as the base) with chaos, attack, general, area, melee (no effect) and crit damage
modifiers and all together, and the use rate. 10 builds, 40 of 50 rows agree to 1e-6 relative (the level, crit chance, crit multiplier and damage per
chaos of every build). **The 10 use-rate rows differ by one constant factor (5/3): PoB uses 1 second as the base use time of Dreamer's Wrath, the client uses
600 ms.** Attack speed scales both the same (1.06 against 1.7667 at 6 percent). The executable settles which one is the game's, client-consistent
and layout-inferred (the functions were read by address, not run): `main_hand_total_base_attack_duration_ms` (around RVA 0x27110c0) takes, in
order, `active_skill_base_attack_time_override`, the cast time if `cast_time_overrides_attack_duration`, `main_hand_base_weapon_attack_duration_ms`
(the 500 ms of the set, so only the fallback weapon duration) and finally the unarmed time, and adds `additional_weapon_base_attack_time_ms`; the
setter at 0x229f15e fills the override from `GrantedEffectsPerLevel.AttackTime` (600). The engine keeps 600 ms (`combat.timing.resolve`, as for
every skill with an `AttackTime`). PoB's 1 second is a PoB artefact (`CalcOffence.lua` 3083 to 3085: the base time is 1 / (`AttackRate` or 1), and
its `attackTime` is read at line 2779 in the off hand pass only). No PoB row exists for the Decay consumed, the damage per use, the immunity or
the rotation: they are the engine's own, and the tests state their values.

## Not modelled

* Proliferation: explosions that cause further explosions on Decayed targets hit (depth 20 with Dreamer's Wrath, 1 for the Killing Blow
  explosion, radius 2 metres from `active_skill_base_area_of_effect_radius` 20 tenths) need a target layout. One target.
* The explosion on a Killing Blow (the Herald's own trigger, `trigger_herald_of_chayula_explosion_with_skill_instance_id_on_killing_blow`)
  needs a kill rate and is a different use from Dreamer's Wrath on a living target.
* A Decay lifetime or cap (the client states none), Decay transferred from killed targets, Decay per 100 maximum Life.
* Where in the 600 ms of Dreamer's Wrath the explosion lands, and when in an attack the Decay does: the end of the use (model choice 2).
* A caller that does not declare the rotation: there is no optimal rotation here; `attacks_per_use` is an input.
* Rounding of Decay per hit (the client states none) and the hit chance of the main attack on a Decay per hit basis beyond the Decay layer.
