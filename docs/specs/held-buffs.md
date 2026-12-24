# Held buffs: Archon, timed, stacking and staged buffs (#351, opt-in)

Guard skills, Demon Form, Leylines and the buffs that hand on a stat: `granted-buffs.md`.

Buffs whose value depends on how long, how often or how strongly the player holds them: the Archon buffs, 23 buff and persistent skills, and
the supports that give the player a buff on an event. Auras that always hold are in `docs/specs/skill-buffs.md` and
`docs/specs/aura-effects.md`. Parent #351.

Opt-in: `from_client(..., hashes={..., "held_buffs": DIGEST})` (snapshot `catalog.held_buffs/1`), then
`ClientScorer.score_held_buffs(build, enemy, scenario)`. The rule id gains `+held-buffs`. `score()` does not read the snapshot; the default
digest is unchanged. Rules: `combat.held_buffs`. Rows, states and mixing: `evaluation.held_buffs_score`.

## What it reads

| Group | Read |
|---|---|
| Archon buffs (flame, ice, lightning, elemental, nature, undeath, Chayula) | duration, recovery period, percent and conversion from the keyword texts; `archon_duration_+%`, `archon_effect_on_you_+%` and its final form, `archon_delay_expires_x%_faster`, `archon_no_recovery_period`, the crit and resistance an Archon grants, the stats that give Elemental Archon |
| Skills in `Build.buffs` | Archmage, Pyromantic Pact, Trinity, Elemental Conflux, Pinnacle of Power, Unbound Avatar, Charge Regulation, Attrition, Blessing of Lunaris, Archon of Chayula, Charged Staff, Shock and Awe, Wind Dancer, Arctic Tomb, Time of Need, and those under Reserved buffs |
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
   (duration + recovery + wait). The wait is 1 / rate for a chance per hit and 0 for a declared Archon without a source rate. Several sources:
   the mean time to the first of them, so one more source never lowers the uptime (tested over all combinations). A buff that needs Glory
   gathers it during the recovery.
   **Mana spent.** The wait is the whole time to spend the maximum, counted from the end of the recovery. The client has no code for this
   counter: the three gain stats of this kind have no reference in the stat index of the executable, and the Mana trackers it does hold
   (`total_mana_spent_recently`, `mana_spent_per_minute`) are read by other stats. A counter that runs all the time would give more. The lower
   reading is used.
2. **Refreshed buffs.** A chance per hit holds the buff with `1 - (1 - chance) ^ (hits in its duration)`; a periodic event for
   `min(1, duration / period)`.
3. **Use.** A buff the player uses is used again when it has ended and is ready. Its use time is taken off the main skill. A use that lowers
   the damage per second is not made. An Archon that lowers it is left out. Archon buffs exclude each other: the best one is taken.
4. **Affinity** is a chain over the hits: the hit adds the gain to its highest elemental type and takes the loss off the others. The type is
   the largest of independent uniform rolls. The three counts are taken as independent. The unit test compares the chain with a simulation
   (mean count within 1 of 100, mean step within 0.15 of 10).
5. **Stages** are read at the moment of an enemy hit. Hits are a Poisson stream: stage n is held with `exp(-hit rate x n x interval)`.
6. **Charges** are held at their maximum unless `Scenario.charges` says otherwise; more than the maximum is refused. Pinnacle of Power is not
   used below maximum Power Charges (its skill text). Consumed charges are back in time unless
   `Scenario.charge_rates` gives their rate.
7. **States are independent.** The dps is the expectation over the joint states. What a buff gives the defences enters at its expected value.
8. **An attack removes** a flame, ice, lightning or elemental Archon at once (keyword text), so an attack build gets nothing from it.
9. **Archon of Undeath** raises the minion damage the caller declares (`Scenario.minion_dps`).
10. **Damage the Archon forbids** is dropped after conversion (`HitRequest.only_types`, set by this score only). The hit model still refuses a
    multiplier of -100 percent.
11. **Refused.** A build that declares the condition "for Archon Buffs" (the granted crit and resistance would apply twice), a declared
    uptime, rate or count of a buff this model derives, and the same support twice, two tiers of one support included.

Choices 1, 6, 8 and 10 follow the client's texts. The no-stacking of Archon buffs and choices 2 to 5, 7 and 9 are assumptions about play or
simplifications: the client states no rule for them. Where a client number enters, it is under Executable rules.

12. **Spells gain too.** The buffs of Ice Bite, Innervate and Thrill of the Kill grant `non_skill_base_all_damage_%_to_gain_as_<type>`
    (`BuffDefinitions`), and the gain sum adds it for every hit (cold: 0x2660b20). The supports' own stat ids say attack damage, but no code
    reads them, their skill type rules admit any Hit, and the client has separate stats for Attacks only. Combustion's buff holds such ones and
    raises Attacks only.
13. **Whose hits.** The build's own hits feed an event support only when its skill type rules admit the skill. Otherwise another skill of the
    player carries it, and the event's rate is declared.

## Reserved buffs

Rules: `combat.standing_buffs`. Axes: `evaluation.standing_buffs_score`. The numbers are the skills' own stats and four texts of the client:
KeywordPopups CriticalWeakness (percent and limit of a stack), CorruptedBlood (Life lost is doubled), Recently (4 seconds), and the
description of Scavenged Plating (stacks by the enemy's rarity).

| Skill | Rule | Hand example |
|---|---|---|
| Malice | mean stacks = min(10, duration / interval); each adds 1 percent to the total crit chance | 4 s at one per 0.51 s: 7.84 percent |
| Withering Presence (`score_dot`) | duration / interval stacks beside those of the hits, at most 10 in all | 6 s at one per 1.42 s: 4.23 stacks |
| Life Remnants | one per interval + mean time between hits, times the Life of one | 3 s and one hit a second: 0.25 a second |
| Ghost Dance | 2 percent of Evasion as Energy Shield per second, for 4 s after each Shroud lost | one Shroud per 10 s: 40 percent of the time |
| Scavenged Plating | stacks of the rarity per Fully Broken Armour, each with its own 8 s, at most 10 | 10 stacks every 16 s: 5 stacks, 20 percent more Armour |
| Blood Sacrifice | adds min(dps, Corrupted Blood per second); loses the sacrificed Life and the use time once per duration | 1000 Life: 250 sacrificed, 10 s, 1300 a second |

Choices:

14. **Debuffs of an aura** run out one by one. Their duration takes the skill duration increases, not those of buffs on the player.
15. **Presence.** The enemy stands in it unless `Build.distance` is larger than the build's Presence radius. This holds for Malice, Blood
    Sacrifice, Attrition and Withering Presence. A declared distance needs the `auras` snapshot, which holds the radius.
16. **Life Remnants** are picked up unless `Scenario.remnants` gives a smaller share. Those of kills are not counted.
17. **Ghost Dance** loses Shrouds as fast as they come or hits land, whichever is slower. The Shrouds held at the start are not counted.
    The Evasion is that of the build with its other held buffs (`evasion` in the row).
18. **Scavenged Plating** takes the armour break cycle of the debuff model, or a declared rate of `armour_broken`.
19. **Blood Sacrifice.** Corrupted Blood is a steady rate. The client doubles all Life lost to damage and lets an enemy carry Corrupted Blood
    up to half its maximum Life. The model doubles the hit damage only and applies no such limit, so the skill's stats are partial. The Life
    sacrificed is a loss per second in the survival timeline and `life_per_s` in the buff's row. The score decides on damage alone.
20. **Two sources of Withering Presence** count once, the larger.

The client's rules for these are the stat texts and keyword texts. The server applies the debuffs, the Remnants and the Shrouds.

## Buffs that grow

Rules: `combat.gathered_buffs`. Axes: `evaluation.gathered_buffs_score`. The numbers are the skills' own stats; gem level 20 in the table. A change of the snapshot: `catalog.held_buffs/2` adds the supports of the Sigils and the attribute percents of the gems.

| Skill | Rule | Hand example |
|---|---|---|
| Sigil of Power | 14 percent more spell damage per Stage; a Stage per 50 percent of the maximum Mana spent, at most 4 | a Stage a second for 10 s: 3 Stages on average |
| Rite of Restoration (client id SacredGroundPlayer) | 14 percent more Armour, Evasion and Energy Shield and 1300 Life a minute per Stage; a Stage per 35 percent | 3 Stages: 42 percent, 65 Life a second |
| Virtuous Barrier | a Mote every 1.525 s, a hit takes one; per Mote 2 percent Life, or 5 percent Armour, Evasion and Energy Shield | two Strength gems and one of Dexterity and Intelligence: at most 7, 4 and 4 |

Choices:

21. **A Sigil** starts without a Stage, gains at most one a second (0x27dc830, 0x27cd6a0), and is made again when it ends. The player stands in it, so its stats count as declared.
    It is a thing on the ground: neither buff duration nor the expiry speed of buffs reaches its duration (unverified). Sigil of Power is made only when it raises the damage per second.
    **Cheaper skills and more maximum Mana lower its value.** That is the client's rule: a Stage takes a share of the maximum Mana, spent. The report of the buff says so.
    Supports: the most Stages less `skill_X_fewer_maximum_stages`, at least 1 (0x27cd6a0); `skill_X_minimum_stages` holds from the start, and the first Stage gained is one it already had
    (0x1db9320 raises the count to the minimum in the same way for another skill). Duration, cast speed and cooldown recovery of a support count. Every other stat of a support is listed under
    `not_covered_yet`. A support the client does not have, or that cannot support the skill, is refused.
22. **One Sigil at a time.** Sigil of Power and Rite of Restoration hold the same limit stat, `base_number_of_sigil_of_power_allowed` 1, and are the same client action (CircleOfPower). The
    keyword text Limit says that skills with the same type of Limit count together and that a new effect removes the oldest. The code that removes it is not in the client. So Sigil of Power
    stands when it raises the damage per second, else the Rite. `virtual_total_limit_+` and doubled Limits are not read: a player gets no second Sigil from this score.
    **Rite of Restoration** raises no damage. A Rite in the build is always made and its use time paid: no rate weighs damage against survival, so the build decides by having it or not. A rule
    that made it only when needed would drop it, and its survival, as soon as a little more Life is enough.
23. **Virtuous Barrier.** A Mote's type is random; one of a type the build already holds the most of is lost. A hit that is not evaded takes one held Mote at random. The most of a type is
    `base_maximum_number_of_gemling_barrier_stacks` of the passive (3) plus twice the attribute percents of the skill gems over 100, rounded (0x272df10, 0x272dfd0, 0x272e090). The percents are
    those of SkillGems, and the sum over the gems is what the skill's text says: one for each skill that requires the attribute, two for a skill with a single attribute. No client function that
    fills the ratio stats was found. The score counts the build's skill, `buffs` and `reservations`, and the gems declared in `Scenario.skill_gems`; without that input the Motes are a lower
    bound. A skill counts once, supports do not count. The hits are those of the enemy against the build without the Motes.
24. The Life and Mana regeneration rate of its blue Motes needs the recovery model and is not read.

## Events

Shock, Chill, Ignite, Freeze, Electrocute and Heavy Stun come from the build's own elemental, stun and ailment scores when those snapshots are
loaded, and Fully Broken Armour from the debuff score. Kills, the start of Energy Shield recharge, overgrown plants, commands to minions and
offerings are declared in `Scenario.events`. A buff whose event has no rate is
listed with the reason and adds nothing.

## Limits

* The hit model refuses a build that wears one of the event supports, so they reach the score only through `Scenario.supports`. Their stats
  count as partial.
* Counted as declared, not modeled: Pyromantic Pact (current Mana), Charge Regulation, Charged Staff and Pinnacle of Power (held charges),
  Attrition (enemy rarity) and Life Remnants (the share picked up). Counted as partial: Shock and Awe and Unbound Avatar (they need the
  elemental ailment snapshot or a declared rate) and Scavenged Plating (the debuffs snapshot or a declared rate).
* The seven stats that change every Archon count as partial, and so do the two gain stats of the Archon of Undeath: it scales only the declared
  `minion_dps`, not the dps, and `score_minions` does not take it. The coverage map lists the kinds a stat of the client can give
  (`held_buffs.archon_kinds`): Elemental, Nature and Chayula reach the score, Undeath does not.
* Life from Time of Need and Life Remnants, Energy Shield from Ghost Dance and the Life Blood Sacrifice takes go into the scorer's own
  survival timeline, whichever recovery models are loaded (flasks, leech, sustain).
* The extra Mana cost of Archmage and Pyromantic Pact is reported (`mana`) and raises the rate of a buff gained by spending Mana. The score
  has no Mana limit. These two stats count as partial.
* More maximum Mana, or a lower Mana cost, can lower this score. Arcane Surge and one Elemental Archon count the Mana spent against the
  maximum, so both then come later (`mana` rows in the evidence). No other helpful stat of the sweeps lowers it.
* Only Elemental Archon and the Archon of Chayula have a rate this model derives. Flame, ice and lightning have gain stats nobody holds; they
  are declared (`Scenario.archon`).
* `HeldBuffScore.not_modelled` lists the parts that are not read: ailment bonuses of the Archon buffs, Pinnacle of Power and the Unbound buff,
  the tornado of the Archon of Chayula, Culling Strike of Attrition, the skills Wind Dancer and Arctic Tomb trigger.
* `buff_time_passed_+%_only_buff_category` is not read for Onslaught, flasks and other timed buffs: partial.
* The server applies and removes buffs. That a gain during the recovery period is lost is keyword text, not executable code.
