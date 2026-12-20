# Ailments and damage over time (#315, opt-in)

Parent #80, #23. The score had no ailment or damage over time (DoT) model. With the opt-in
`ClientScorer.score_ailments(build, enemy, scenario)` the hit score gains the damage per second of ignite, bleed and poison and of the
own DoT of skills (generic chaos DoT: Contagion, Soul Extraction and the other stat sets that carry `base_<type>_damage_to_deal_per_minute`).
`score()`, `score_uptime()`, the defences and every pinned digest are unchanged: the snapshots below are extra pins that exist only when
given to `from_client(..., hashes={..., "ailments": H, "skill_dot": H2})` (or `ClientScorer(..., ailments=, skill_dot=)`). Rule id:
`client-score/1+ailments`. Evidence: `docs/evidence/ailments/`. What remains is at the end.

## What is client data

| Item | Source |
|---|---|
| Percent of the pre-mitigation hit per minute: ignite 1200, bleeding 1800, poison 1200 (20, 30, 20 percent a second) | GameConstants `IgniteHitDamagePercentPerMinute`, `BleedingHitDamagePercentPerMinute`, `PoisonHitDamagePercentPerMinute`; the Ignite, Bleeding and Poison popups state the same percents (parsed; a mismatch refuses the snapshot) |
| Source damage: ignite fire; bleed physical; poison physical and chaos | KeywordPopups Ignite, Bleeding, Poison |
| Magnitude is not changed by modifiers to the damage dealt | the same popups |
| Default duration: ignite 5 s, poison 4 s, bleeding 8 s (5 s on players) | GameConstants `BaseIgniteDuration`, `BasePoisonDuration`, `BaseBleedingDuration(Player)`; popup text |
| Ignite chance: 1 percent per 5 percent of the Ailment Threshold dealt as fire damage (`IgniteChanceMultiplier` 20), Flammability of each hit lasts 8 s (`BaseFlammabilityDuration`) and stacks up to 100 percent | Flammability popup, GameConstants |
| Ailment Threshold per monster level | DefaultMonsterStats `AilmentThreshold` (level 82: 71303) |
| Bleed and poison have no inherent chance | Bleeding and Poison popups |
| Debuffs of one type do not stack: only the strongest applies | Debuff popup |
| Bleeding deals an extra 100 percent while the target moves | Bleeding popup |
| Withered: 5 percent increased damage over time taken per stack, 10 stacks | Withered popup, BuffDefinitions `withered` (`BuffLimit` 10) |
| A skill's own DoT per minute, its Decay per minute and the flag that lets spell damage modifiers apply | stat sets: `base_<type>_damage_to_deal_per_minute`, `base_decay_to_inflict_per_minute`, `spell_damage_modifiers_apply_to_skill_dot` (`catalog.skill_dot/1`) |
| The stat ids read (49, each present in the Stats table, English text kept) | `catalog.ailments/1` |

Snapshots (Steam build 27491293): `catalog.ailments/1` (`python -m pob2opt.catalog.ailments --install $game --tools $tools`) and
`catalog.skill_dot/1` (`python -m pob2opt.catalog.skill_dot ...`, 680 rows). Digests are in `docs/evidence/ailments/README.md`.

## What the build gives

The stats are read from the raw stat rows of the allocated nodes and worn items (`combat.mana_model.raw_stats`) with an engine vocabulary
(`catalog.ailments.VOCAB`): base chance of poison, bleed and ignite on hit; increased chance to inflict ailments (it also scales
Flammability, as the Ailment Application popup says); increased magnitude of each ailment and of damaging ailments; duration; damage
taken faster; bleeding stacks; damage types that also contribute (`all_damage_can_ignite`, `cold_damage_can_ignite`,
`base_fire_damage_can_poison`, `elemental_damage_can_inflict_bleeding` and the like); increased damage over time per type and the damage
increases that reach a DoT. A weapon stat (`local_*`) applies to an attack with the worn weapon. Conditional stats (while, vs, per) are not in
the vocabulary, so they stay in the score's unread lists. `Scenario.stats` adds stat rows of the build that are on no node or item (a skill,
a support, a unique effect), each labelled by its source.

## Model choices (for #135)

1. **Expected value.** A hit lands with the hit chance and crits with the crit chance of the hit model; chance per hit = chance on a
   normal hit x (1 - crit) + chance on a crit x crit. Instances held = hit chance x chance per hit x attempts per second x duration. The
   damage per second is the expected damage of the instances held (an instance that is only sometimes present counts by its probability).
2. **Stacking.** The client says the strongest debuff applies, so the default is one instance: the damage is that of the strongest of the
   instances held. The number of instances the target holds rises only with `bleeding_stacks_up_to_x_times` or a declared
   `Scenario.stack_limits` entry (labelled). The client also holds the poison buff with a count stat `num_regular_poisons` and the stat
   `damage_+%_per_poison_stack`, which suggests instance-counting poison, but no rule that says poison stacks by default: the engine keeps
   the strongest-only reading for all three and lists this as open. The buff merge modes are numbers with no readable names
   (`BuffMergeModes` is not in the readable tables: ignited 13, poison 11, bleeding 3, withered 1 with limit 10).
3. **The strongest of several.** When more than one instance is held the damage is the expected strongest of `n` uniform rolls of
   the hit range, `n / (n + 1)` of the way from the minimum to the maximum (for `m` instances held, the mean of the top `m`:
   `(n - (m - 1) / 2) / (n + 1)`). With at most one held, the middle of the range. This is an estimate, not a client rule. The chance that
   the strongest comes from a crit is `1 - (1 - crit)^n`.
4. **Ignite chance.** Flammability per hit = source average / threshold x 20 percent, plus the build's base chance, times the increased
   chance. Flammability of earlier hits (8 s each) adds `mean x max(hits per second x hit chance x 8 - 1, 0)`. Chance is capped at 100. The
   average hit is used, not the roll range (as the client text for the first hit gives no distribution).
5. **Duration** = base x (1 + sum of the increases) / (1 + damage taken faster); the damage per second is multiplied by the same
   `faster` factor, so a faster ailment deals the same total in less time.
6. **Magnitude** = percent per second x (1 + sum of the magnitude increases). Damage-dealt modifiers (`damage_over_time_+%` and the damage
   increases) do not reach an ailment, as the popups say. Bleed adds the popup's 100 percent when `Scenario.moving` (default: stationary).
7. **Enemy.** Multiplier = (1 - resistance) x (1 + increased damage taken over time). Resistance of the ailment's type (fire for ignite,
   chaos for poison and chaos DoT) from the enemy profile, lowered by exposure and capped by the monster maximum; physical has none. Penetration
   and hit-only modifiers do not apply (popups). Taken over time = `Scenario.dot_taken` (declared, labelled) and Withered stacks (5 percent each).
   Armour does not reduce bleed (the source is the pre-mitigation hit).
8. **DoT skill.** Damage per second = `per_minute / 60` x (1 + increases) x enemy multiplier. Increases add: `damage_over_time_+%` and the
   type's own, `damage_+%` and the type's damage increase, and `spell_damage_+%` only when the stat set carries the spell flag and the skill
   is a spell. It is always applied (no chance, no duration): the score is the damage per second while the DoT is on the target.
9. **One hit per use** (`rate x strikes` attempts a second), as the hit score. Multi-hit and projectile skills count one hit.
10. **Sum.** `AilmentScore.dps = hit dps + ailment dps + DoT dps`. Ailment and DoT damage can be counted by a build that has no hit at
    all only through a hit skill: a DoT-only main skill is refused today (the community score refuses it).
11. **Coverage.** A stat the model read, whose ailment is inflicted (or whose DoT skill is present), counts as applied: an unread unit
    `(source, stat)` or an unapplied row of the same source and value with a name from `combat.ailments.ROW_NAMES` moves to applied. A stat
    that feeds an ailment that is not inflicted stays as it was and is listed in `skipped`.

## Result

`AilmentScore`: `community` (the unchanged `Score`), `status`, `dps`, `hit_dps`, `ailment_dps`, `dot_dps`, `ailments` (per ailment: source
types, chance on hit and on crit, chance per hit, duration, instances held, stack limit and its basis, roll, magnitude, enemy multiplier,
damage per second), `dots`, `consumed`, `skipped`, `moved`, `coverage`, `ranked`, `not_modelled`, `reasons`, `digest`. A refused community
score, ignite with a source and no enemy level, an unknown DoT row, or too many Withered stacks refuse with the reason.

## Oracle

PoB 0.26.0 at 2e216b1 (oracle only; `scripts/check_ailments_pob.py`, `docs/evidence/ailments/`). PoB runs Fireball and Contagion at level 20
with mod lines on an amulet and the enemy pinned (level 82, no boss, explicit resistances). The engine is fed PoB's own hit (per-type
minimum and maximum before the enemy, crit multiplier, crit chance, hit chance, speed) and the client snapshots. Compared per row: chance
per hit, duration, stack potential, damage per second and the enemy multiplier. 28 of 28 rows agree to 1e-9 relative: 7 ignite rows (base,
magnitude, duration, chance increase, faster, fire resistance, all together), 4 rows where cold, chaos or fire also contributes to ignite or poison, 4 bleed rows (chance,
magnitude and duration, damaging-ailment magnitude, all-ailment duration), poison (chaos, chaos and physical, duration with chaos resistance),
2 rows with overlapping instances and 8 DoT rows (base, damage over time, chaos DoT, damage, chaos damage, spell damage, resistance, all).
Both sides use the same estimate for overlapping instances (choice 3), so those two rows check the arithmetic only.
PoB 0.26.0 does not read the client wording of the "also contributes" stats or of the bleeding stacks line (it reads the stacks line as another
mod and keeps one bleed), so those rows use PoB's own phrasing for the same flag ("Your Cold damage can Ignite"); `docs/evidence/ailments/oracle-rows.json`
records for each line whether it is the client wording. No PoB row for: bleed stacks, bleed from other types, Withered and `dot_taken` (no PoB
configuration), Decay, poison stacking. `tests/unit/test_ailments.py` states their expected values.

## Not done

* **Decay.** The client gives what a skill inflicts (`base_decay_to_inflict_per_minute`, 2817 a minute for Contagion at level 20) and the
  popup says a DoT skill can remove it to deal more, but not the lifetime, the cap, the order a killing hit adds and consumes, the recipient
  of a transfer, or the extra damage per Decay. Decay is reported by the stat set and never scored. See `docs/specs/chayula-rules.md`.
* **Withered completion.** Only the DoT taken part (5 percent a stack, ten stacks) is modelled, as a declared count; per-stack chaos and fire
  hit damage and the Withering Presence timing are not.
* Poison stacking by default, and the merge modes (names unreadable); other stacking sources beyond `bleeding_stacks_up_to_x_times`.
* Conditional ailment stats (while, vs, per, on crit, with a weapon class), `critical_hit_damaging_ailment_effect_+%`, `chance_to_ignite_is_doubled`,
  aggravate, ailments on you, ignite spread and burning ground, Blackflame and Threads of Chaos (#315 follow-up: they need the build's skill
  stat sets), `damage_taken_over_time` stats of the enemy beyond the declared values.
* A DoT skill as the main skill (the hit score refuses a skill without a hit), a skill's own chance to inflict from its stat set (declare it in
  `Scenario.stats`), and the DoT of a skill that has both a hit and a DoT part.
* The 35791394 per-second DoT cap of the oracle is not applied.
* Uptime weighting with ailments (`score_uptime` does not see them), and the damage per second window: ailments are steady state.
