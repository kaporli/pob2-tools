# Ailments, damage over time and Decay (#315, opt-in)

Parent #80, #23. The score had no ailment, damage over time (DoT) or Decay model. With the opt-in
`ClientScorer.score_ailments(build, enemy, scenario)` the hit score gains the damage per second of ignite, bleed and poison, of the own DoT
of skills (Contagion, Soul Extraction and the other stat sets with `base_<type>_damage_to_deal_per_minute`) and of the chaos damage that
Decay consuming skills deal. `score()`, `score_uptime()`, the defences and every pinned digest are unchanged: the snapshots below are extra
pins that exist only when given to `from_client(..., hashes={..., "ailments": H, "skill_dot": H2})` (or `ClientScorer(..., ailments=,
skill_dot=)`). Rule id `client-score/1+ailments`. Evidence: `docs/evidence/ailments/`. What remains is at the end.

The full stat vocabulary, supports and Withered from hits are in `docs/specs/dot-rules.md` (`score_dot`). It also corrects one line below: the
base of 1 poison is a client value (0x2763da0), not a model choice.

`score_ailments` also reads the 34 stats of that vocabulary that need no kind of skill, condition or count (#388): more magnitude, chance and
duration, each ailment's own chance and faster damage, `ailment_effect_+%`, `poison_chance_+%`. Before, it left them unread (listed in the
community score's unread stats): 50 percent increased and 30 percent more poison magnitude gave x 1.5, the client gives x 1.95 (0x28147d0). A
skill's own damage over time and Decay damage take the dot multipliers and the more damage of that vocabulary too: 100 a second with 50 percent
increased and 30 percent more is 195, not 150. The limited ones are listed in `skipped` as "read by score_dot only". The stats of supports, and the main skill's own
stats among the new ones (`active_skill_poison_effect_+%_final` and the like), are read by `score_dot` only; `score_ailments` does not list the
skill's own.

## What is client data

| Item | Source |
|---|---|
| Percent of the pre-mitigation hit per minute: ignite 1200, bleeding 1800, poison 1200 (20, 30, 20 percent a second) | GameConstants `IgniteHitDamagePercentPerMinute`, `BleedingHitDamagePercentPerMinute`, `PoisonHitDamagePercentPerMinute`; the Ignite, Bleeding and Poison popups state the same percents (parsed; a mismatch refuses the snapshot) |
| Source damage: ignite fire; bleed physical; poison physical and chaos | KeywordPopups Ignite, Bleeding, Poison |
| Magnitude is not changed by modifiers to the damage dealt | the same popups |
| Default duration: ignite 5 s, poison 4 s, bleeding 8 s (5 s on players) | GameConstants `BaseIgniteDuration`, `BasePoisonDuration`, `BaseBleedingDuration(Player)`; popup text |
| Ignite chance: 1 percent per 5 percent of the Ailment Threshold dealt as fire damage (`IgniteChanceMultiplier` 20); each hit's Flammability lasts 8 s and stacks up to 100 percent | Flammability popup, GameConstants `BaseFlammabilityDuration` |
| Ailment Threshold per monster level | DefaultMonsterStats `AilmentThreshold` (level 82: 71303) |
| Bleed and poison have no inherent chance | Bleeding and Poison popups |
| Of several copies of a debuff only the strongest applies, unless a text states otherwise | Debuff popup (parsed with its qualifier; the snapshot is refused without it) |
| Each Bleeding and each Ignite is aggravated "independently of other ... on the target", so several instances can coexist | Aggravate and AggravateIgnite popups |
| Bleeding deals an extra 100 percent while the target moves | Bleeding popup |
| Withered: 5 percent increased damage over time taken per stack, 10 stacks | Withered popup, BuffDefinitions `withered` (`BuffLimit` 10) |
| Stacking stats: `bleeding_stacks_up_to_x_times` ("up to X times"), `number_of_additional_poison_stacks` and its `_while_dual_wielding` and `_if_you_have_at_least_100_tribute` forms ("Targets can be affected by +N of your Poisons at the same time"), `number_of_additional_ignites_allowed` ("an additional Ignite"), `double_number_of_poison_you_can_inflict`, `chance_to_poison_on_hit_can_apply_multiple_stacks` ("Hits can apply Poison more than once"), the necrotic stats (`poisons_you_inflict_can_stack_infintely`, `generic_...`, `poisons_inflicted_with_melee_hits_can_stack_infinitely`, `local_hits_with_this_weapon_ignore_poison_limit`) | stat texts; NecroticPoison popup: it is not counted for the limit, and any number can be held |
| Decay inflicted by a skill per minute (`base_decay_to_inflict_per_minute`: "Inflicts N Decay per second") and increased/more Decay inflicted (`decay_inflicted_+%`, `support_decay_decay_inflicted_+%_final`) | stat sets, stat texts |
| Decay consumed by a skill per minute (`base_decay_to_consume_per_minute`: "Removes N Decay from targets per second") and the chaos damage it deals while the target has Decay (`base_chaos_damage_to_deal_per_minute_if_target_has_decay`: "Deals N chaos damage per second if target has Decay") | stat sets (Soulrend part 2, Soul Extraction); the buffs `soulrend` and `blight_degen` carry `base_chaos_damage_taken_per_minute_if_has_decay` and `base_decay_lost_per_minute` |
| Decay per hit of non-Herald attacks (`skill_grants_apply_X_decay_on_hit_with_non_herald_attacks`, 4 at level 1 to 108 at 20), the Decay at which a target is shown fully Decayed (`skill_show_decay_indicator_when_enemies_have_X_decay`, 41 to 1076), "Deals N chaos damage per Decay consumed" (`skill_deal_X_chaos_damage_per_decay_consumed`, 1) | Herald of Chayula stat sets |
| Decay popup: a skill that removes Decay deals more damage while Decay is left; fully Decayed means at least 3 seconds of such a skill | KeywordPopups Decay |
| A skill's own DoT per minute and the flag that lets spell damage modifiers apply | stat sets: `base_<type>_damage_to_deal_per_minute`, `spell_damage_modifiers_apply_to_skill_dot` |
| The stat ids read (70, each present in the Stats table, English text kept), the buff rows and a count of buffs per merge mode | `catalog.ailments/1` |

Snapshots (Steam build 27491293): `catalog.ailments/1` (`python -m pob2opt.catalog.ailments --install $game --tools $tools`) and
`catalog.skill_dot/2` (`python -m pob2opt.catalog.skill_dot ...`, 1320 rows: the stat ids and values of every stat set that carries an
ailment, DoT or Decay stat). Digests are in `docs/evidence/ailments/README.md`.

## What the build gives

The stats are read from the raw stat rows of the allocated nodes, worn items and jewels (`ClientScorer.raw_stats`), from the stat set of the
main skill (source `skill:<effect id>`, from `catalog.skill_dot`) and from `Scenario.stats` (rows on no node or item: a support, a unique
effect), with an engine vocabulary (`catalog.ailments.VOCAB`). A weapon stat (`local_*`) applies to an attack with the worn weapon, a melee
stat to a Melee skill, and a stat with a condition (dual wielding, 100 Tribute) only when `Scenario.conditions` declares it. Conditional
stats (while, vs, per) are not in the vocabulary, so they stay in the score's unread lists. The ailment stats of the build's supports are not
read: `skipped` and `not_modelled` name each one, and `score_dot` reads them.

## Stacking: the base number of instances and the merge modes

The client does not state a base number of instances. Searched without finding one: GameConstants (all 257 rows), `Character.ot` and
`Monster.ot`, the BuffDefinitions rows of `ignited`, `poison`, `stacking_poison`, `bleeding` (BuffLimit 0, no Maximum_Stat), the keyword
popups (Ailments, Ignite, Bleeding, Poison, Flammability, Aggravate, AggravateIgnite, NecroticPoison, CorruptedBlood, NonStackingEffect, Debuff),
the stat texts of every stacking stat above and the stat sets of 28 skills with such stats. The text gives two facts: the strongest applies
"unless otherwise stated", and the stats above add to a number or lift it ("an additional Ignite", "+N of your Poisons", "up to X times",
Necrotic is not counted towards the maximum).

The buff `MergeMode` is a number whose names are not in the readable tables (`BuffMergeModes` has no readable rows; the enumeration has no
names). From the buffs whose behaviour the text states: mode 4 is the charges and counted stacks with a maximum stat (`Maximum_Stat`,
BuffLimit); mode 1 buffs say "each stack" with BuffLimit (Withered, limit 10); mode 11 holds `poison`, `stacking_poison` (necrotic) and
`corrupted_blood`, the three that carry a count stat of their own (`num_regular_poisons`, `num_necrotic_poisons`,
`current_corrupted_blood_stacks`); mode 13 holds `ignited`, `chilled`, `frozen`, `shocked` and the leeches, the buffs the Debuff popup
describes as strongest-only; mode 3 is the default of 2194 buffs and holds `bleeding`. This groups the three ailments differently (ignite
13, poison 11, bleeding 3) but does not give a number. So the base number is an **engine model choice, 1 instance for each ailment**, not a
client value: for ignite and bleeding the texts add to it ("an additional Ignite", "up to X times"); for poison the text only says a maximum
exists and that stats add or double it. The counts per mode and the examples are in the snapshot (`merge_modes`).

Applied: ignite = 1 + `number_of_additional_ignites_allowed`; poison = (1 + the additional stacks of the stats that hold) doubled by
`double_number_of_poison_you_can_inflict`; bleeding = X of `bleeding_stacks_up_to_x_times`; a declared `Scenario.stack_limits` entry
replaces the number (labelled). Necrotic poison has no limit: every instance counts. "Hits can apply Poison more than once" lifts the 100
percent cap of the poison chance (engine model choice: a chance of 250 percent applies 2.5 poisons per hit in expectation; the client does not say
how many).

## Model choices (for #135)

1. **Expected value.** A hit lands with the hit chance and crits with the crit chance of the hit model; chance per hit = chance on a
   normal hit x (1 - crit) + chance on a crit x crit. Bleeding and poison chance are cut to a whole percent after the increases and again
   after the "more" factors, as the client does (0x27b7760, 0x27b88d0, 0x27b7ac0, 0x27b8c30).
2. **Stacking** as above: the base of 1 is a model choice; the stats are the client's.
3. **The strongest of several.** Hits come at a steady pace, so an instance lasts for `rate x duration` hits. Each hit inflicts an instance
   with its chance, a crit with its own, and the value is uniform over the hit range (times the crit multiplier). Of the instances that
   last, the `m` strongest deal damage, whether a crit inflicted them or not. The expected sum is the integral over `v` of
   E[min(m, instances stronger than v)] (`combat.ailments.strongest`; 48 point Gauss-Legendre per piece, 13 digits; exact when no more than
   `m` can last). A higher chance, value, limit or duration never lowers it. Checked against a simulation in `tests/unit/test_dot_rules.py`.
   An expected value, not a client rule: the client only says that the strongest applies.
4. **Ignite chance.** Flammability per hit = source average / threshold x 20 percent, plus the build's base chance, times the increased
   chance. Flammability of earlier hits (8 s each) adds `mean x max(hits per second x hit chance x 8 - 1, 0)`: nothing carries until more than
   one hit lands in the window. The chance is capped at 100. The average hit is used, not the roll range.
5. **Duration** = base x (1 + the increases) / (1 + damage taken faster); the damage per second is multiplied by the same `faster` factor.
6. **Magnitude** = percent per second x (1 + the magnitude increases). Damage-dealt modifiers do not reach an ailment, as the popups say. Bleed adds the popup's
   100 percent when `Scenario.moving` (default: stationary).
7. **Enemy.** Multiplier = (1 - resistance) x (1 + increased damage taken over time). Resistance of the ailment's type (fire for ignite, chaos
   for poison, chaos DoT and Decay damage), lowered by exposure and capped by the monster maximum; physical has none. Penetration and hit-only
   modifiers do not apply (popups). Taken over time = `Scenario.dot_taken` (declared, labelled) and Withered stacks (5 percent each).
8. **DoT skill.** Damage per second = `per_minute / 60` x (1 + increases) x enemy multiplier. Increases add: `damage_over_time_+%` and the type's
   own, `damage_+%` and the type's damage increase, and `spell_damage_+%` when the stat set carries the spell flag and the skill is a spell. It
   is always applied (no chance, no duration).
9. **Decay.** Inflow = per-minute Decay of the skills in `Scenario.dot_skills` / 60 + Decay per hit of non-Herald attacks (Herald row, attack skills)
   x hits that land per second, times (1 + increased Decay inflicted) x each more. Each consuming skill (a row with both consume and damage-if-Decay
   stats) removes up to `consume / 60` Decay a second for its declared share of time (`Scenario.consumer_uptime`, default 1) and deals `damage / consume`
   chaos damage per Decay it removes (Soul Extraction level 1: 1.0, level 20: 0.568). Decay consumed = min(inflow, capacity); damage per second =
   consumed x damage per Decay x (1 + the DoT increases of chaos) x the enemy multiplier. Engine model choices: Decay has no lifetime and no cap
   (the client states none; the `base_decay_lost_per_minute` of the buffs is the consumer's own removal, the same flow as its consume stat); what
   exceeds the capacity stays on the target (`stock_growth_per_second`); a fully Decayed target is reported as 3 x the consumer's rate (the popup's
   3 seconds) and the Herald's indicator value as stated. `consumers_busy_share` = inflow / capacity (at most 1) is the share of the consumer's time
   that Decay supports.
10. **One hit per use** (`rate x strikes` attempts a second), as the hit score. Multi-hit and projectile skills count one hit.
11. **Sum.** `AilmentScore.dps` = hit + ailments + DoT + Decay damage. A DoT-only main skill is refused today (the community score refuses it).
12. **Coverage.** A stat the model read, whose ailment is inflicted (or whose DoT skill or Decay is present), counts as applied: an unread unit
    `(source, stat)` or an unapplied row of the same source and value with a name from `combat.ailments.ROW_NAMES` moves to applied. A stat that
    feeds something that did not apply stays as it was and is listed in `skipped`.

## Result

`AilmentScore`: `community` (the unchanged `Score`), `status`, `dps`, `hit_dps`, `ailment_dps`, `dot_dps`, `decay_dps`, `ailments` (per ailment:
source types, chance on hit and on crit, chance per hit, duration, instances held and active, the number allowed and its basis, magnitude, enemy multiplier,
damage per second), `dots`, `decay` (inflow by source, consumers, consumed, stock growth, notes), `consumed`, `skipped`, `moved`, `coverage`,
`ranked`, `not_modelled`, `reasons`, `digest`. A refused community score, ignite with a source and no enemy level, an unknown skill row, a
consumer uptime outside 0..1, or too many Withered stacks refuse with the reason.

## Oracle

PoB 0.26.0 at 2e216b1 is a test oracle only (`scripts/check_ailments_pob.py`, `docs/evidence/ailments/`). It runs Fireball and Contagion at
level 20 with mod lines on an amulet and the enemy pinned (level 82 unless a row says otherwise, no boss, explicit resistances). The oracle
checks the ailment layer on PoB's own hit: the engine is fed PoB's per-type minimum and maximum before the enemy, crit multiplier, crit chance, hit
chance and speed, plus the client snapshots, so the hit itself is not compared. Compared per row: chance per hit, duration, instances allowed,
stack potential, damage per second of one instance and the enemy multiplier (for DoT rows: damage per second and Decay inflicted). 33 of 33 rows
agree to 1e-9 relative: 7 ignite rows, 4 rows where cold, chaos or fire also contributes to ignite or poison, 4 bleed rows, 3 poison rows, 2 poison rows with
additional stacks (3 allowed; 4 with the doubling), 4 rows with overlapping instances (bleed, poison, and ignite with and without an additional
ignite) and 9 DoT rows (base, damage over time, chaos DoT, damage, chaos damage, spell damage, resistance, increased Decay inflicted, all together).
The damage per second of an ailment is recorded but not required to agree: PoB counts the expected number of instances up to the limit, the
engine the strongest of those that last (choice 3). With PoB's hits the engine gives 0.73 to 1.0 of PoB's value. In the 4 overlapping rows the
one-instance damage is not compared either, because PoB's estimate mixes the roll and the crits into it.

PoB 0.26.0 does not read the client wording of the "also contributes" stats, so 4 of the mod lines use PoB's own phrasing for the same flag
("Your Cold damage can Ignite"); `oracle-rows.json` records for each line whether it is the client wording. No PoB row for: bleeding "up to X times" (PoB reads
the line as another effect), the necrotic stats, poison above 100 percent chance, bleed from other types, Withered and `dot_taken` (no PoB
configuration), Decay consumption (PoB models Decay inflicted only). `tests/unit/test_ailments.py` states their expected values.

## Not done

* **Decay not stated by the client:** a Decay lifetime or cap (none stated), how much Decay one Dreamer's Wrath hit consumes (its 1 chaos per
  Decay is read; the amount is the Consume rule, the whole stock, and the explosion is scored by `score_dreamers_wrath`, #338,
  `docs/specs/dreamers-wrath.md`, not by this layer), Decay transferred from killed targets (`inflict_%_of_killed_targets_decay_to_another_target`,
  needs a kill rate), `decay_inflicted_+%_per_100_max_life` (needs the maximum Life), the order a killing hit adds and consumes, and the recipient
  of a transfer. See `docs/specs/chayula-rules.md`. Decay supports are read only as stat rows (`Scenario.stats`); no support stat set is read.
* **Base number of instances:** an engine model choice (above), not a client value; the merge mode names are not readable.
* **Withered completion.** Only the DoT taken part (5 percent a stack, ten stacks) is modelled, as a declared count; per-stack chaos and fire hit
  damage and the Withering Presence timing are not.
* Conditional ailment stats (while, vs, per, on crit, with a weapon class), `critical_hit_damaging_ailment_effect_+%`, `chance_to_ignite_is_doubled`,
  aggravate, ailments on you, ignite spread and burning ground, Blackflame and Threads of Chaos (they need the build's support stat sets).
* A DoT skill as the main skill (the hit score refuses a skill without a hit), and the DoT of a skill that has both a hit and a DoT part.
* The 35791394 per-second DoT cap of the oracle is not applied.
* Uptime weighting with ailments (`score_uptime` does not see them); ailments are steady state.
* Shock, chill, freeze and electrocute are modelled apart, see `docs/specs/elemental-ailments.md` (#344).
