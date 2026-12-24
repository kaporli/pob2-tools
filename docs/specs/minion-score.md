# The score of a build's minions (#330, opt-in)

`ClientScorer.score_minions(build, enemy, scenario)` (`evaluation/minion_score.py`) scores the minions of one skill with the build's own
hit. It needs the `minions`, `minion_model`, `minion_monsters`, `minion_skills`, `ailments`, `elemental` and `stun` hashes in `from_client`. `score()`, its digest and every
other opt-in are unchanged. `combat/minions.py` (docs/specs/minions.md) keeps the base numbers, the basic attack rule and the client's stat map;
`combat/minion_mods.py` reads the other modifiers. Every value is from the client; Path of Building is only a check.

## Scenario

The summon skill and gem level, its supports, the variety when the client names none, the number of minions (default: the limit, else what a
use summons; choice 24), the states and counts that hold (`minion_mods.CONDITIONS`, `COUNTS`), the command skills, the enemy level and an
optional shade skill. `kept_mods` are the modifiers a tamed beast or bound undead kept from the rare monster it was, `equipment` the stat totals of the gear and the
socketed gems of the Squire or the mercenary companion (its strength from gems as `base_strength`). A stat that names an undeclared state or count is skipped with that reason. A support the client does not have, or one
listed twice, is refused, as are kept modifiers and equipment the skill's minion cannot have; one with no stat the score reads is named in `notes`. A state of the player (a companion or ally in presence) that
`Build.conditions` also declares counts once, in the ordinary score.

The client names the variety of 46 of the 62 summon skills (docs/specs/minions.md). Every one of the 49 kinds a player can get is scored, three of them with something declared
beyond the monster or the gems: the Water Djinn a command, the Corpse Beetles the corpses a minute, the Hydra an enemy with an elemental ailment.
A skill whose monster is a choice takes only a monster the client allows (`Scenario.variety`): Summon Spectre one of 1711, Summon Beast one of 429, Soul Crystal one of 316,
Ancestral Spirits one of 4; Dead Ringer only the one of the class. Any other skill takes a player summoned variety only. Without a variety the result still holds the damage, attack
speed and life factors, the revive time, the limit, the duration, the shades and the player's part.
A minion that uses the player's gems takes them in `Scenario.sockets` (`combat.deployables.Socketed`: skill, level, supports, part), the Squire and the mercenary companion their
weapon in `Scenario.worn`. `Scenario.clerics` is a second scenario: Skeletal Clerics beside these minions (choice 35).

## Result

| Number | Meaning |
|---|---|
| `dps` | the player's hit, what every minion does alone, the strongest ignite, bleed and poison of their hits and the commands, with the shock and electrocution the hits cause |
| `minion.survival` | hits and seconds one minion lasts when the enemy's hits all go to it, with regeneration, recoup and self inflicted burn |
| `dps_attacked` | `dps` while the enemy kills the minions one after the other |
| `player.time_to_death` | with the share a companion takes first, and with shades |
| `limit`, `count`, `duration_s`, `damage_per_summon`, `revive_s`, `spirit`, `factors` | as named |

## Snapshot

`catalog.minion_model/3` (`catalog/minion_model.py`, `docs/evidence/MINION-SCORE/snapshot.json`, build 27491293), digest
`db962dae85373784aa8fe1fae83d1787b0b7dec9cfbafd398bdae90d39c295ce`: Character.ot revive times and presence radius, the numbers of eight
popups, the shade constants, the base damage of the minions' spells, the command skills of each summon gem, the minions without an AI, the timing rows of the minions' own effects and of the command skills, and the minion and duration stats of 40 supports and the ids of all supports.

`catalog.minion_monsters/2` (`catalog/minion_monsters.py`, `docs/evidence/MINION-MONSTERS/snapshot.json`), digest
`002e41474b8460c8a671ad50cd16d7a5bfa6b1a9046e6ad774c136b738b24911`: the monsters above with their life, defences and own stats, the modifiers a captured monster can keep.

`catalog.minion_skills/3` (`catalog/minion_skills.py`, `catalog/minion_triggers.py`, `docs/evidence/MINION-SKILLS/snapshot.json`): the effects of the chosen monsters with their timing, spell values and own
modifiers, the damage over time of area effects, the heal rows of the Clerics, the lengths of the animations that stand for a use time, which action of a monster sets
off an effect it does not use itself, cooldown groups, and which gems each gem minion takes.

## Rules read from the executable

RVAs of the registered formulas; `scripts/exe_minion_formulas.py` lists the stats each one loads (`docs/evidence/MINION-SCORE/exe-formulas.json`).

| Formula | Rule |
|---|---|
| minion damage 0x2782470, companion damage 0x27d8fa0 | one additive pool; "per N of X" counts whole steps (X divided by N, rounded down) |
| minion damage final 0x27c5690 | the finals of the summon skill, Meat Shield and Feeding Frenzy (and others) are multiplied, then rounded once to a whole percent |
| minion attack speed 0x27963d0, critical chance 0x27d8a20, critical bonus 0x27d8cf0 | additive; the "per recent attack critical hit" bonus stops at its cap stat |
| added attack damage 0x282a8f0, 0x26aceb0 | flat added attack damage times the variety's `DamageMultiplier` (zombie 75%, wolf 70%), as for the base damage; the loader 0x21f4d20 sets both from one column. Not for a monster with `disable_default_attacker_monster_stats` (Squire and Chayula clone .ot files), whose attacks are not scored. The formula also takes `minion_added_damage_+%_final_from_skill`, which no skill, support, mod or passive of the dump grants: not read |
| base spell damage 0x2b493b0, row choice 0x2b48c00 (skill loader 0x229ed00, monster creation 0x21f4d20 and 0x2b4a050) | value x 3.885209 x effectiveness x (1 + incremental x (L - 1)) x (1 + damage incremental)^(L - 1), rounded half away from zero, at least 1; L is the minion's level, the row is the last one it reaches. `scripts/check_spell_base.py` compares every value of the client that scales so with the client's own resolved value: 24410 of 24411 are equal |
| base attack damage 0x28297a0, 0x2829c60, added damage 0x282a8f0, life 0x282ad80 | a minion of the player uses the `MinionDamage` and `AllyLife` columns, a spectre or beast like every other (0x282a880 decides whether a monster counts as a minion of the player there) |
| animation length 0x1d7b0a0 | a use time that is the length of an animation is that length over the attack or cast speed |
| animation fallback 0x2234d20, 0x207f560 (build 27615557) | an animation the monster does not have is looked up under the one its `Animation` row names, and so on (`scripts/exe_animation_fallback.py`) |
| cooldown group 0x22a13f0 | when a skill of a `CooldownGroup` other than 66 starts its cooldown, every entry of the group gets the same one (docs/specs/movement.md) |
| repeat interval 0x27952e0 | the beetles' interval over the player's cooldown recovery |
| spell damage total 0x266dab0 | reads neither the variety's damage percent (only 0x28297a0, 0x2829c60 and 0x282a8f0 do) nor added attack damage; the critical chance is the stat set's |
| minion cast speed 0x27968d0 | additive, with every "attack and cast speed" stat; a stat for both counts once per use |
| cooldown recovery (stat map) | `minion_cooldown_recovery_+%` for every effect of the minion, `minion_command_skill_cooldown_speed_+%` for commands only |
| command index 0x1c7daa0, 0x1c7dfd0 | a command skill uses the n-th effect with `is_commandable_skill` of the minion, n from `command_minion_skill_index_offset` |
| minion life 0x276d610 | (base + flat) x increased x finals, the finals rounded together to a whole percent, the result rounded half up |
| monster allowed 0x21f4d20, 0x1e611a0 | a monster whose row has byte 0x2a3 set gets `cannot_be_used_as_minion`, which turns a spectre skill of it off |
| own life 0x26440a0, 0x26452d0, 0x281da90 | the minion's own flat and increased life join the pool above, with 2 life per point of strength (Dead Ringer: 1000 strength, 2000 life). A monster with `unaffected_by_life_modifiers` has its base life, else one with `base_maximum_life_is_one` has 1 |
| own armour 0x282b440, evasion 0x282b0f0 | the monster's extra strength and dexterity ratio add to its type's ratio |
| block 0x263a070, cap 0x263c8c0, share 0x27c8aa0 | the monster's chance, at most 50 (Monster.ot) plus its own maximum, for strikes and projectiles; a blocked hit deals its `base_block_%_damage_taken`. A hit whose source is not declared is not blocked, as for the player |
| damage taken 0x276fb00, pool 0x276ec80 | the finals and the tankiness are rounded together to a whole percent, then the increases multiply |
| tankiness 0x28278f0, 0x2639ea0 | a companion whose skill says so (Squire) takes 100 / (100 + T) of the damage, T its increased life, and gets no life from it |
| Squire level 0x547fe0 | the player's level less 1, at least 1; the mercenary companion's level is in its skill's level rows |
| spectre life 0x2715d40 | `base_spectre_maximum_life_+%` adds to `spectre_maximum_life_+%` |
| resummon speed 0x27b2e60 | the plain stat plus the "all active minions are companions" one |
| elemental resistance 0x2783350 | the plain stat plus 30 for the skill flag `minion_elemental_resistance_30%` |
| limits (zombies 0x275eab0 and 14 others) | (base + modifiers + `temporary_minion_limit_+`) x increased limit, rounded down; 0 stays 0 |
| shade limit 0x272e6e0, life 0x272e430, lifetime 0x272e150 | 3 plus modifiers; base x increased x finals, at least 1; the duration rule below with the skill's duration or 6 s |
| minion duration 0x276aad0 | the duration rule below with `base_minion_duration_+%`, in whole server ticks |
| skill effect duration 0x27313e0, finals 0x2732510 | (base + added) x (100 + own increased + V) / 100 x F, rounded; V is the skill effect duration, floored at -99, F the product of its finals. Read with the helpers of `combat/curses.py`. A duration of 0 leaves no minion active |

Base armour, evasion and the Energy Shield a type takes out of its life: `catalog/monster_base.py` (docs/specs/minions.md).
`minions.defences` rounds life down; the minion score uses the client's rounding. They differ by at most 1.

## Model choices

1. Revive time. Character.ot holds 7500 ms (companions 15000 ms); the Reviving popup says 8 seconds. No code loads either stat, so the server
   decides. The score uses the .ot values and the popup's rule: the nth death since the timer started adds 1/n of the time, all minions
   return together when it ends. Revive speed divides the time ("revive x% faster").
2. While attacked, the enemy hits one minion until it dies, then the next. A minion that does not revive is lost until the skill is used again, which the
   score puts once per duration without the player's modifiers: neither a longer nor a shorter duration changes how often the player replaces the dead. The client has no rule for it, it is the
   score's.
3. A command makes one minion use its effect whenever the cooldown allows (popup Command: one of your minions); the server picks the minion, the
   client code only names the effect. The minion does nothing else meanwhile, and the use time of the command skill, when it is named, is taken
   from the player's dps. Several commands (`Scenario.commands`) share one player and the minions' time. Each is used at the rate, from never
   to every cooldown, that gives the most dps, set in the order of damage per second of the minion's time, of the player's time and of the whole gain; the
   best of the three counts. `force_command` uses them at every cooldown. Living Bomb also stops at three bombs per 3 s, its limit and its fuse.
   Command skills have no cooldown of their own, and the effects they use share no cooldown group (`GrantedEffectsPerLevel.CooldownGroup` 66, none;
   the raven's dive has one to itself).
   A weapon attack's multiplier scales base and added damage alike: 0x229ed00 writes it to `active_skill_attack_damage_+permyriad_final_from_gem`.
4. Immobilisation buildup (popup Immobilised: frozen, pinned, heavy stunned, electrocuted) feeds the freeze, electrocute and stun models.
   The time the enemy is stopped lowers its hit rate.
5. Unholy Might, Onslaught, Soul Eater, Gigantic and Puppet Master use the popup numbers. The effect of Puppet Master is scaled per stack and
   rounded down. Its speed bonus for the command skill itself is not used.
6. Minions "ignite as though dealing x% of maximum Life": the ignite percent of that damage each second; every minion's is equal, so one applies.
7. Recoup is a constant recovery of that share of the damage taken per second.
8. Shades: the client text says enemies cannot tell them from the player, so each is hit as often as the player until its life or lifetime
   ends. They are created once. Shades have no defences but the support's resistance.
9. A companion takes its share of the damage that reaches the player (after the player's mitigation) until its life is gone, and is back after
   the revive time.
10. "Per different X" finals (Muster, the companion idol) add up per type and then multiply once: 7% with 10 types is 70% more. No client function
    loads either stat (executable index: no reference), and the text says "for each".
11. Conversion to cold after a revive (Crazed Minions) converts what the skill's own conversion leaves.
12. Which effect a minion uses is decided by the server: the client's monster table names an AI file for each, and none of the 40 files is in the
    client (`scripts/minion_ai_files.py`). A search of the executable's strings for a skill priority, weight, selection or use chance finds none. So: the default effect is the first
    of the monster's list without a cooldown that the score reads; a weapon attack of its own with a cooldown is used at the rate that gives the most
    dps, at most once per cooldown (choice 18). Effects of one cooldown group share it: a minion uses one of them per cooldown. An effect without an animation is not used by the monster itself but set
    off by another, and only counts when an action of the monster is known to do so (choice 36). Real minions may do less. An attack whose use time depends on the distance or the stance (the wolves' leap,
    the bear's slam) is left out: the score has neither.
13. A monster with the file NoAi.ais does nothing on its own. The djinn, the archers of Supporting Fire, the Corpse Beetles and the raven flock are such: they act on commands. When none is
    named the command of the summon's own gem is used, at its best rate, unless the monster has other damage the score does not read: then
    the command has to be named, and the coverage claims do not count the kind. The Fire Djinn also strikes when the player uses a damaging skill (client text of its summon skill):
    at most once per cooldown and as often as the player's scored skill is used in the time the commands leave. The strike takes the djinn's time.
14. Every use hits the target once: twenty projectiles, twelve knives, six volleys or a second stat set count as one hit, so these are lower bounds.
    Several effects that one action sets off count as one hit too: the first of the monster's list, the others are named.
    Damage against burning or immobilised enemies and per teleport in a row is left out.
15. Different kinds of hits (attack, cooldown attack, command) each cause ailments, shock, freeze and stun at their own rate. The strongest of each
    counts; the buildup of different kinds does not add up, a lower bound.
16. A cast time marked as the length of an animation is that length, read from the monster's .act, .ao and .amd files (`catalog.minion_skills`), the mean when several sequences can play. A sequence can be a view (a part) of another, and an animation the files lack falls back to the next one of the client's table. Attacks with that mark use the monster's
    attack time, and the animation only when the monster has none (0: the Fire Djinn's strike). Without a length in the files the effect is refused.
17. The Squire and the mercenary companion are `Companions/SquirePlayerSummoned`, the monster their art names. The other candidate, `SummonedMercenaryCompanionClone`, has
    a file without an AI, no usable corpse, is deleted on death and has no armour, evasion or Energy Shield, so it cannot be the companion that fights and revives.
    Without declared equipment the companion is scored bare, and the result says so.
18. The minions' time is shared by the commands, their own cooldown attacks and the djinn's strike; the default effect gets the rest. The rates are those with the most dps
    within each effect's own limit, the minions' time and the player's time: every corner of these limits is tried, and with ailments or debuffs the best
    corners are improved further. So more cooldown recovery or speed never lowers the dps. With `force_command` each command is used as often as the ones before
    it allow, in the best order; a command that gets no time is named in the notes.
19. A monster is scored without the modifier of a stance (`Mods2`, one per stance; the first changes nothing here). A later stance of 45 monsters changes damage taken, block or regeneration: the notes name it.
20. A tamed beast or bound undead keeps the modifiers the player declares, at most four (client text). Those that are a skill of the monster, an aura for others or a
    stat the survival does not have are named and not read.
21. The client's text gives totem life modifiers to the ancestral spirits. No function reads the stat that says so, so the modifiers join the minion's life pool, as
    `combat/deployables.py` reads them for a totem. Which of the four spirits comes is drawn with the weights of `TotemDefenderVarieties`: the monster is declared.
22. Left out of a monster's survival and named in the notes: life leech of its attacks (11 monsters) and chaos damage that does not count double against Energy Shield (4).
    Energy Shield recharge is not modeled for any minion, so a shield that starts empty stays empty.
    Resistances are those of the minion's rarity (`minions.rarity`, `catalog.monster_resistances`; that the four values of a row are Normal, Magic, Rare and Unique is a choice too, docs/specs/client-values.md).
    Rare: a tamed beast and a bound undead. The client's text lets their skills capture a rare monster, and these two skills alone carry `monster_no_life_es_scaling_from_rarity`, which 0x26460a0 reads to
    leave out the life of a rarity. Normal: every other minion, spectres, the mercenary and the other companions included. The client states no rarity for them
    (`scripts/monster_resistance_tiers.py`: no variety has a rarity modifier, and `summoned_monster_rarity` is on monster and chest skills and modifiers only; the object files were read by hand). 730 of the 1668 monsters that can be chosen differ over the four
    values, 109 between normal and rare, and three player summoned ones (Skyfall, Werewolf Pack, Hatching Elementals): the notes list the values of each and which is read.
    `tame_beast_can_target_unique_beasts` is not read: a unique beast would have the unique values, and the notes say so.
23. The Dead Ringer's file gives 1000 of each attribute. What its class would add (`starting_attribute_*`) is not in the monster's data: at most about 30 life of more than 2000.
24. The highest count is the client's limit stat, else what the skill allows (Dead Ringer 1, Demon Magus 1, Skyfall 12, Hatching Elementals 12), else the number one use
    makes. Minions that reserve Spirit also need free Spirit in the build, counted without the supports' multipliers. A higher declared count is refused; a default count without the Spirit is scored with a note. Without the `spirit` snapshot
    the pool is unknown, and the timed Azmerian Swarm has no stated limit: there a count above one use is named in the notes as not checked. A count of 0 scores the player alone.

## Offerings

Pain, Soul and Bone Offering in `Build.buffs` (#351) are part of the score: rules in `combat/offerings.py`, the search in `evaluation/offering_score.py`.
The rule id gains `+offerings`; a build without one gets the same result and digest as before.

| Offering | Buff at gem level 1 / 20 | Goes to |
|---|---|---|
| Pain | 20 / 58% increased damage, 20 / 29% increased attack and cast speed | the minion's own increases |
| Soul | 20 / 77% increased spell damage | the player's spell |
| Bone | hits deal 15 / 25% less; one above 5% of maximum life is absorbed and takes the shield; then 25% less for 3 s | the minion's damage taken finals (0x276fb00) and its time to death |

The values, durations (6, 6 and 8 s) and cast times (600, 1000 and 600 ms) are the client's skill rows. The spike is a minion (MonsterVarieties OfferingSpike): `offering_life_+%`
and the parent's minion life reach its life, `offering_duration_+%` its duration, `offering_spells_effect_+%` the percents of the buffs (cut off to whole percents). No client
function reads the last three; the ids and stat texts say what they do.

Choices:

25. Each offering is used once a period, and the periods are searched: never, or as often as gives the most dps, once for `dps` and once for `dps_attacked`. Bone Offering is
    therefore not cast in `dps` unless a stat asks for two offerings. `Scenario.force_offerings` makes a new one as soon as the spike is gone, Bone Offering also sooner when that
    gives more. When two different offerings are active follows from the uses, so that condition cannot be declared for a build with offerings.
26. A use takes its cast time from the player. The offerings lack the client's Spell type, so cast speed does not shorten it.
27. The offering impales one of these minions when they are reviving Skeletons. It is out of the fight while the spike stands and for its revive time (at Bone Offering: for the
    whole period and the revive time), which is a lower bound: the client does not state what becomes of the Skeleton. `Scenario.other_skeletons`: the Skeletons are those of another
    skill and cost these minions nothing. Without either the offerings are not used, and the notes say so.
28. The enemy leaves the spikes alone unless `Scenario.offerings_hit` says that its hits reach every spike too (an enemy input). A destroyed spike ends the buff.
    The spike of Bone Offering shields itself, as its description says: at 600 damage a hit it stands for 5.6 s instead of 2.8 s in the synthetic test. Whether that shield also covers
    the spikes of the other offerings is not stated, so they get none.
29. The buffs are up independently of each other. The first new shield of Bone Offering comes a whole period after the first hit.
    Its shield absorbs only a hit above 5% of the maximum life. More minion life can take a hit below that, and `dps_attacked` then falls a little (1.45% at most in the sweeps). That is
    the client's rule; the notes say so.
30. One spike of each offering. All minions are in its area. `offerings_only_buff_you` and `offerings_also_buff_you` refuse the score: who gets the buffs is then not modeled.

31. The explosion of Bone Offering is the spike's own effect (`GSBoneOfferingExplosionMinion`), so it has the spike's level and the minion modifiers that reach the spike. It goes off
    once a use, when a hit takes the shield while the spike stands: it counts in `dps_attacked` only. Its ailments count above those of the minions, the strongest of each.

`minion`, `factors`, `ailments`, `effects` and `command` in the result are those without the buffs.
Not modeled: the stun and immobilisation of Bone Offering's explosion, the second duration of Pain and Bone, more than one spike of an offering, the area, and the supports for offerings.

## Kinds with rules of their own

32. Chosen monsters. Every effect of the monster that deals damage without a command is read by the rules above; the first without a cooldown is used all the time (choice 12), further ones are named
    as not read, except one that is the same hit at the same rate, where the choice changes nothing. Every monster that deals damage has a number (choices 36 to 39); two of them need a declared rate. An effect
    that is not read says why: a part of another effect whose rate the client does not state, an effect that kills the monster, a cast time or attack time the files lack, a
    base damage of its own. The spells of a spectre have the values they have on the monster. PoB 0.26.0 raises them by the ratio of the client's minion damage and monster damage of the level (2.16 at
    monster level 38). `scripts/exe_monster_damage_table.py` looks for that factor in the executable: the table's path is written once and 30 functions use it. The minion damage is read by two of them, the
    minimum and the maximum of the unarmed base hit (0x28297a0, 0x2829c60), which only the physical damage of an attack asks for. The monster damage is read by the same two and by three formulas of the character
    sheet. Two of the 30 get their row from a helper and take the armour and the life from it (read by hand). The three spell damage formulas reach none of the 30 within three calls. So the client's code shows no
    such factor. What the scan cannot see is a call through a pointer, a row handed to another function and what the server does:
    that is not proven, so the result of such a monster names the ratio of its level, and the coverage counts these spells as not scored.
33. Minions that use the player's gems (Hydra, Demon Magus, Dead Ringer, Spirit Vessel, the clone, the Squire, the mercenary companion). The gem is scored by the ordinary hit model with the minion as the
    attacker: its level, its increases and multipliers, its speed, its critical modifiers, no modifier of the player. Spells keep their own base; attacks use the monster's base hit
    (Spirit Vessel), the client's hollow palm rows of the gem level (the clone) or the worn weapon (Squire, mercenary). Requirements are waived (the client's own stat). Gems without a cooldown are used in turn,
    those with one at their best rate. What the hit model refuses for the player it refuses here; no gem is refused in a minion that scores alone.
    `dynamic_minion_skills_used_in_8_seconds`: all declared skills count when one round of them takes at most 8 s, else one. Only the Squire and the mercenary companion wear items (the client's texts name
    equipment for these two of the seven); `Scenario.worn` for any other minion refuses the score.
34. One-shot and flying kinds (`combat/minion_kinds.py`). Beetle Swarm: one beetle per interval, each explodes once; beetles from corpses are left out. Corpse Beetles: one per declared corpse and per interval at
    most; a command makes up to the limit of them explode. The raven flock: its aura's damage over time with the declared number of `ravens`, 0 to 30: the limit of the buff that counts them, which no
    stat raises (a higher number refuses the score, none declared leaves the damage unknown). A rare or unique enemy is in presence (assumption): a raven joins per interval, and one per Power of enemies killed
    (`power_killed_per_minute`). The dive takes ten ravens, which are missing in the flock until as many have joined again (55 raven intervals per dive); it is used when that gives more, and the notes say so.
    Foul Eyes: the text gives 20% per hit of the player or of a minion on a rare or unique enemy under the Stalker's gaze, and 75% per Power of a kill, for 10 s each and 12 at most. Their number is that rate
    times the duration, with the hits of the player, the Stalker and the Eyes themselves; the note also gives it without the Eyes' own hits. A declared count is used as it is, with a note. Warded casters: each casts its stated number of times; `dps` is that of the time they act, `damage_per_summon` the whole; the Runic Ward they cost is named, not checked.
    Minions no hit can damage (the skill type `MinionsAreUndamagable` or the monster's own stat) are there all the time while the enemy attacks.
35. Skeletal Clerics (`evaluation/cleric_score.py`) deal no damage. They give the minion that is hit the regeneration of the heal row of their level and undo deaths of Skeletons as often as the revive
    spell's cooldown and cast time allow. The enemy's hits are spread over both kinds by their number (assumption). They move `dps_attacked` only. Their Spirit is checked against what the
    other minions leave. Not together with offerings: refused.
36. Effects an action sets off. Many monster skills are two rows: an action without damage (a throw, a beam, an animation) and the effect with the damage, which has no animation and no cooldown.
    The effect is used like its action: the action's use time, speed and cooldown, the effect's damage. `catalog/minion_triggers.py` ties the two when
    the client states it (the action's `generic_skill_trigger_skills_with_id` is the effect's `generic_skill_trigger_id`: 7 pairs of a monster and an effect; a geometry trigger whose row names the effect: 20), when
    both are projectiles and the monster has one such action (117), or when no action of the monster deals damage itself and all ready ones take the same time (23). The last two are assumptions: the notes name the
    effect and the action, and the coverage does not count the monster for a damage stat. The names of the rows would tie more, but agree with these ties only in part, so they are not used. The executable shows
    no load of either trigger stat (`scripts/exe_stat_loads.py`): which action sets an effect off is on the server. An effect without a tie is not read. The monster's own effects come before tied ones as the default. Six rows are both attack and
    spell without base spell damage (beams that give a buff or revive): they count as no damage (assumption), as the client asks for the spell first (use time, 0x1d85970).
37. Damage over time of a chosen monster's effect counts for its stated duration after each use, at most all the time: one at a time deals damage, however many minions use it, and the target stays in it
    (assumptions). A drain around the monster (the Procession banner) is there all the time, once. The client states it as damage taken by the target; that the minion's damage modifiers scale it is an assumption. The values are those of the row of the level, with the minion's increases and multipliers.
38. A monster that only deals damage as it dies does so once a life, as soon as it can (assumption): all of them together, then they are back when the revive timer they share ends (choice 1: the n-th death adds
    revive time / n), or with the next use of a skill whose minions do not come back. This is the Pale Walker's clone and the skitter mine. A monster with another effect does not die for this one.
39. The Watcher and the head of the Vaal monkey construct have one effect and no action, cooldown or rate: `Scenario.counts["effect_uses_per_minute"]`, the uses of one minion, says how often it goes off.
    Without it their damage is unknown.

## Coverage status

`combat/minion_reach.py` computes the status of every minion stat from the snapshots, with the rules the score itself uses
(`combat/minion_effects.py`). A kind is a skill with the client's CreatesMinion type that a player can get: 49 of the 62 summon skills (9 make shades,
2 are debuffs, 2 are left out by docs/evidence/GEM-LEVELS/reach.json). A stat is `partial`, with "scored for n of m minion kinds", while one of the
kinds it reaches is not scored, and becomes `modeled` or `modeled_declared` by itself when the last one is.

| Stat | A kind is scored when | Now |
|---|---|---|
| damage, critical hits, attack and cast speed together | it has a number for them; kinds the client gives no damage (Clerics, Pain and Soul Offering) are not reached | 42 of 46 (speed 36 of 40) |
| attack speed; cast speed | one of the effects that count is an attack; a spell; for a gem minion every gem of that sort | 24 of 32; 6 of 20 |
| cooldown recovery; command cooldown | one of those effects has a cooldown; one of its commands is read | 9 of 31; 9 of 13 |
| life, resistances, defences, recovery, damage taken by a companion first | a hit can damage it, the own stats of every monster it can be are read, and its damage is scored; the spike of an offering through its buff, the Clerics through the minions they keep alive | 36 of 36 |
| reservation efficiency | the client gives the skill a Spirit cost | all |

* The monster is the player's choice (Spectre, Beast, Soul Crystal, Ancestral Spirits): the kind counts when every monster does. One that deals no damage is fine. One with a damaging effect
  of the stat's sort that the score does not read, a second effect or a spell included, is not scored for that stat; life, limits and revival ask for any scored damage. The reason says for how many it is
  scored and what holds the others back:

  | Kind | any damage | all damage | attacks | spells |
  |---|---|---|---|---|
  | Spectre | 1617 of 1617 | 556 of 1617 | 849 of 1491 | 3 of 651 |
  | Beast | 424 of 424 | 103 of 424 | 181 of 417 | 0 of 191 |
  | Soul Crystal | 308 of 308 | 159 of 308 | 197 of 286 | 0 of 87 |
  | Ancestral Spirits | 4 of 4 | 2 of 4 | 3 of 4 | 0 of 1 |

  "Any damage" for every monster is what makes the life, limit and revival stats `modeled`, and it needs each of these: the assumed ties (choice 36; without them 1597, 419 and 306), the monsters that only deal
  damage as they die (choice 38; 2 spectres, 1 of them also a soul crystal), a declared rate for two spectres (choice 39), and the six beams that count as no damage (choice 36; 4 spectres and 3 soul crystals, all fabrications). Without one of
  them the kinds it names are partial for those stats. An attack that a spell sets off is not scored for attack speed, which does not change it.
  "Any damage" includes effects whose tie, spell factor or declared rate is an assumption (choices 32 and 36 to 39); they do not count in the other columns.
  A stat that reaches only such kinds is `modeled_declared` at most.
* The gem is the player's choice. The rule is that of the totems (docs/specs/deployables.md, Coverage claims): the kind counts for damage, critical hits and both speeds together when a gem is scored in it, for attack speed, cast speed and cooldowns only when every gem of that sort
  is. The reason says how many are (410 of 726; the rest are gaps of the hit model). `scripts/minion_kinds_survey.py` counts both.
* `scripts/check_minion_moves.py` runs every minion stat with every kind the claims count and fails when no number moves at a value a build can have (`docs/evidence/MINION-SKILLS/moves.json`).

* A kind whose number no value a build can have changes is left out of both counts, with the reason (`Reach.held`, 42 pairs in `moves.json`): the use time of commands that wait for their cooldown at least half
  of the time (Sand and Water Djinn, Supporting Fire, the raven dive), the duration of the Wardbound casters, who go after six casts, and the chance to poison of the Ravenous Swarm, whose every hit poisons.

A stat of fewer kinds is counted over those (zombie stats: 1 of 1, so modeled). A stat of a skill's own row depends on that skill's minion alone, and the index of
a command skill on the effect it selects. A number of minions is not scored for a kind that only follows commands: one of them follows each. A kind counts
as scored with its main effects; its death effects and the ones the spec lists as refused are not modeled.

## Not modeled

Parts of another effect whose rate the client does not state, effects that kill a monster that has another one (the hound's and the arsonist's command), channelled and secondary
damage commands, area and several targets, movement, projectiles, accuracy (the client says minions always hit),
minion deflection, on-death explosions, echoes of attacks by shades, minion charges, auras of minions, the
player's own share of "you and allies in your presence" stats, defences while a companion is in presence, and the gems the hit model refuses. The open units with their
reasons are in `docs/evidence/MINION-SCORE/open-units.json`.

## Tests

`tests/unit/test_minion_monsters.py`: the snapshot, the allowed monsters, every own stat, kept modifiers, the Squire and a sweep over 33 monsters.
`tests/unit/test_minion_triggers.py`: ties, times of actions, cooldown groups, damage over time, a last use, a declared rate.
`tests/unit/test_minion_kinds.py`: gem minions, chosen monsters, beetles, the flock, warded casters, the Clerics, the explosion and which kinds a stat is scored for.
`scripts/exe_monster_damage_table.py`: which functions of the executable read the monster damage table, and which columns.
`scripts/check_minion_skills_pob.py`: hit, rate and critical chance of some 380 spectres and beasts against Path of Building 0.26.0.
`tests/unit/test_minion_effects.py`: a hand calculation per new kind, commands, cooldowns, sweeps and edges.
`tests/unit/test_offerings.py`: the offerings by hand, the shield against the ordinary timeline, sweeps and refusals; `scripts/check_offerings.py` (live) and `scripts/check_offerings_pob.py`.
`tests/unit/test_minion_score.py`: the rules above, and that every stat claimed modeled or modeled_declared moves a result of some build.
`scripts/check_minion_score_pob.py`: attack, life and resistances with the companion and ally stats, the two mages' spells and a
commanded spell, and the pools of four spectres and two beasts against Path of Building 0.26.0.
