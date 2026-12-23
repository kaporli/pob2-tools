# Held buffs: Archon, timed, stacking and staged buffs (#351, opt-in)

Buffs whose value depends on how long, how often or how strongly the player holds them: the Archon buffs, 15 buff and persistent skills, and
the supports that give the player a buff on an event. Auras that always hold are in `docs/specs/skill-buffs.md` and
`docs/specs/aura-effects.md`. Parent #351.

Opt-in: `from_client(..., hashes={..., "held_buffs": DIGEST})` (snapshot `catalog.held_buffs/1`), then
`ClientScorer.score_held_buffs(build, enemy, scenario)`. The rule id gains `+held-buffs`. `score()` does not read the snapshot; the default
digest is unchanged. Rules: `combat.held_buffs`. Rows, states and mixing: `evaluation.held_buffs_score`.

## What it reads

| Group | Read |
|---|---|
| Archon buffs (flame, ice, lightning, elemental, nature, undeath, Chayula) | duration, recovery period, percent and conversion from the keyword texts; `archon_duration_+%`, `archon_effect_on_you_+%` and its final form, `archon_delay_expires_x%_faster`, `archon_no_recovery_period`, the crit and resistance an Archon grants, the stats that give Elemental Archon |
| Skills in `Build.buffs` | Archmage, Pyromantic Pact, Trinity, Elemental Conflux, Pinnacle of Power, Unbound Avatar, Charge Regulation, Attrition, Blessing of Lunaris, Archon of Chayula, Charged Staff, Shock and Awe, Wind Dancer, Arctic Tomb, Time of Need |
| Event supports | Ice Bite, Innervate, Overpowering Fury, Combustion, Thrill of the Kill, Practical Magic, Arcane Surge; Arbiter's Ignition for its Archon |

The numbers of skills and supports are their stat sets at the gem level. Every other constant comes from a client text or table, listed under
`sources` in the snapshot. A changed keyword text refuses the capture.

## Executable rules

Static analysis of the client at build 27491293; the RVAs are function starts. The list is in the docstring of `combat.held_buffs`. In short:

* **Expiry speed** (0x230b5d0): `max(0.25, 1 + (T + C + A) / 100)`. T is `buff_time_passed_+%`, C `buff_time_passed_+%_only_buff_category`
  for BuffCategory 1, 7, 13 or 16, A `archon_delay_expires_x%_faster` for the Archon recovery only. Every buff of this model has category 1.
* **Duration** (0x27334b0): the rule of `combat.curses.duration_ms` without the curse stats. Each event support has its own function with the
  same rule; Overpowering Fury and Combustion leave the buff duration increases out, Ice Bite has a factor against Unique enemies.
* **Trinity** (0x26cd3c0): `trunc((fire + cold + lightning Affinity) / 30)` times the percent.
* **Archmage** (0x281dee0, 0x281df90) and **Pyromantic Pact** (0x281e090, 0x281e160): whole hundreds of maximum or current Mana times the
  percent; the extra cost is a permyriad of maximum Mana, rounded half away; the Pact doubles both on High Mana.
* **Nature's Archon** (0x26b0100): its `plant_skill_damage_+%` is added with the increases. The keyword text says more; the engine follows the
  executable.
* The Archon effect, duration, no recovery, granted crit and resistance, and gain stats have no reference in the executable. Searched: the stat
  index of the executable (`Stats` rows 23053 to 23059, 24316 to 24318, 24470, 26175, 26332) and the 4317 formulas by stat id. The server
  applies them; the rule is their stat text. The percents an Archon ends in (`*_final_from_archon_buff`) and the recovery timer are in the
  executable.

## Model choices (for #135)

1. **Archon cycle.** Gained, held for its duration, then the recovery period, then the wait for the next gaining event. Uptime is duration /
   (duration + recovery + wait). The wait is 1 / rate for a chance per hit, half a period for an event with a fixed period, and 0 for a
   declared Archon without a source rate. A buff that needs Glory gathers it during the recovery.
2. **Refreshed buffs.** A chance per hit holds the buff with `1 - (1 - chance) ^ (hits in its duration)`; a periodic event for
   `min(1, duration / period)`.
3. **Use.** A buff the player uses is used again when it has ended and is ready. Its use time is taken off the main skill. A use that lowers
   the damage per second is not made. An Archon that lowers it is left out. Archon buffs exclude each other: the best one is taken.
4. **Affinity** is a chain over the hits: the hit adds the gain to its highest elemental type and takes the loss off the others. The type is
   the largest of independent uniform rolls. The three counts are taken as independent. The unit test compares the chain with a simulation
   (mean count within 1 of 100, mean step within 0.15 of 10).
5. **Stages** are read at the moment of an enemy hit. Hits are a Poisson stream: stage n is held with `exp(-hit rate x n x interval)`.
6. **Charges** are held at their maximum unless `Scenario.charges` says otherwise. Consumed charges are back in time unless
   `Scenario.charge_rates` gives their rate.
7. **States are independent.** The dps is the expectation over the joint states. What a buff gives the defences enters at its expected value.
8. **An attack removes** a flame, ice, lightning or elemental Archon at once (keyword text), so an attack build gets nothing from it.
9. **Archon of Undeath** raises the minion damage the caller declares (`Scenario.minion_dps`).
10. **Damage the Archon forbids** is a multiplier of -100 percent. The hit model refused exactly -100 before; it now accepts it.

11. **Refused.** A build that declares the condition "for Archon Buffs" (the granted crit and resistance would apply twice), a declared
    uptime, rate or count of a buff this model derives, and the same support twice, two tiers of one support included.

Choices 1, 6, 8 and 10 follow the client's texts. The no-stacking of Archon buffs and choices 2 to 5, 7 and 9 are assumptions about play or
simplifications: the client states no rule for them. Where a client number enters, it is under Executable rules.

## Events

Shock, Chill, Ignite, Freeze, Electrocute and Heavy Stun come from the build's own elemental, stun and ailment scores when those snapshots are
loaded. Kills, the start of Energy Shield recharge and overgrown plants are declared in `Scenario.events`. A buff whose event has no rate is
listed with the reason and adds nothing.

## Limits

* The hit model reads none of the event supports, so they reach the score only through `Scenario.supports`. Their stats count as partial.
* The extra Mana cost of Archmage and Pyromantic Pact is reported (`mana`) and raises the rate of a buff gained by spending Mana. The score
  has no Mana limit. These two stats count as partial.
* More maximum Mana, or a lower Mana cost, can lower this score. Arcane Surge and one Elemental Archon count the Mana spent against the
  maximum, so both then come later (`mana` rows in the evidence). No other helpful stat of the sweeps lowers it.
* Only Elemental Archon and the Archon of Chayula have a source this model derives. The other kinds are declared (`Scenario.archon`).
* `HeldBuffScore.not_modelled` lists the parts that are not read: ailment bonuses of the Archon buffs, Pinnacle of Power and the Unbound buff,
  the tornado of the Archon of Chayula, Culling Strike of Attrition, the skills Wind Dancer and Arctic Tomb trigger.
* `buff_time_passed_+%_only_buff_category` is not read for Onslaught, flasks and other timed buffs: partial.
* The server applies and removes buffs. That a gain during the recovery period is lost is keyword text, not executable code.
