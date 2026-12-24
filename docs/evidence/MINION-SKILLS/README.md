# What the minions' monsters and gems do (#330)

| File | What | Script |
|---|---|---|
| `snapshot.json` | `catalog.minion_skills/3`, client build 27615557: the damaging effects of 1780 monsters, timing, cooldown group and spell values of 1702 effects, 443 animation lengths, damage over time of 93 effects, for 130 monsters the action that sets an effect off, the heal rows of the Clerics, the gem rules of 7 summon skills, the monster damage per level, the limit of the raven flock. Only the skill types and constants the score reads, stat ids once (424 KB) | `python -m pob2opt.catalog.minion_skills --install GAME --tools TOOLS --out ...` (about 90 s) |
| `survey.json` | every monster and every gem a minion kind can have, scored or with the reason it is not | `scripts/minion_kinds_survey.py` |
| `moves.json` | one run per minion stat and kind the coverage map counts as scored: the first scenario in which the stat changes a number | `scripts/check_minion_moves.py` (`--part k/n` for a share; this is three of them joined). 3729 pairs, each moves a number. A chosen monster stands for its kind by up to three monsters, a gem minion by one gem of the sort |
| `parity.json` | hit, uses a second and critical chance against Path of Building 0.26.0 | `scripts/check_minion_skills_pob.py` |

## The proof runs

The value of a stat in `moves.json` is one a build can have: the smallest or the largest a single modifier, passive, soul core or skill gem of the client states for it, or three times the largest (1, 5 and
50 where none states a value). `with` names what the build has besides: `rich` (resistances, regeneration, life, a gain), `capped` (resistances over the maximum, where a higher maximum counts), `raised` (a higher maximum), `cold`.
`stands` is for a minion that does not come back: it is worth all or nothing, so the stat moves the largest share of the preset hit it can stand for good; the two numbers are that share without and with the stat.
`factor` changes a stat of the summon skill itself.

`ways` has a spectre for each way a chosen monster comes to its damage (the four ties, damage over time, a drain, once a life, a declared rate, a shared cooldown, no attack time) with the stats that
must move that one: 27 rows, each moves a number. The Watcher has no row for life, as no hit can damage it.

`held` lists 42 pairs no such value moves, by reason. The coverage map does not count them, and the script fails when one moves after all.

| Reason | Pairs |
|---|---|
| its commands wait for their cooldown, not for their use time (Sand and Water Djinn, Supporting Fire, the raven dive) | 40 |
| every hit of it poisons already (Ravenous Swarm) | 1 |
| its minions go after their casts, before their duration ends (Wardbound casters) | 1 |

Before this, 494 pairs only moved at a negative or a huge value: 144 maximum resistances (now with resistances over it), 156 regeneration, recovery and recoup and 108 resistances and
reductions (now with the enemy a minion can just stand), 33 speeds and cooldowns, 40 life, shield, evasion and damage taken as, 13 others. The held pairs are what is left of them.

## The limit of the raven flock

`BuffDefinitions` states a `BuffLimit` of 30 for the buff `tangmazu_raven`, and its `Maximum_Stat`, the column that names a stat for the maximum of other buffs, is empty. Searched for a stat that raises it (build
27615557): every stat id with raven, flock, tangmazu or conspir in it (23, `scripts/client_dump.py search`), none is a maximum of the flock; the executable names neither the buff nor such a limit. The server
is not visible.

## Effects an action sets off

`catalog/minion_triggers.py` ties an effect without an animation to the action that sets it off. Pairs of a monster and an effect:

| Tie | Pairs | Basis |
|---|---|---|
| the numbers of two trigger stats agree | 7 | client |
| the geometry trigger's row names the effect | 20 | client |
| both are projectiles, one such action | 117 | assumption, named in the notes |
| the monster has nothing else that could | 23 | assumption, named in the notes |

A tie by the names of the rows was tried and left out: in a first, wider set of 249 pairs the action with the closest name was the tied one for 139 only. The executable shows no load of the two trigger stats
(`scripts/exe_stat_loads.py`, build 27615557: indices 6345 and 6346, none; `base_skill_effect_duration` as a control, 17), and the monsters' object, animation and action files do not name the effects. What is left without a tie is listed per monster by `combat.minion_effects.left_out`.

## Survey

| Kind | Monsters | Scored | No damage in the client | Refused, reason named |
|---|---|---|---|---|
| Summon Spectre | 1711 | 1617 | 94 | 0 |
| Summon Beast | 429 | 424 | 5 | 0 |
| Soul Crystal | 316 | 308 | 8 | 0 |
| Ancestral Spirits | 4 | 4 | 0 | 0 |

| Kind | Attack gems scored of taken | Spell gems scored of taken |
|---|---|---|
| ChayulaClone | 21 of 34 | 0 of 1 |
| DeadRinger | none | 52 of 115 |
| DemonMagus | none | 52 of 115 |
| Hydra | none | 43 of 98 |
| SpiritVessel | 11 of 16 | 0 of 3 |
| SquireCompanion | 87 of 113 | 0 of 11 |
| SummonMercenaryCompanion | 144 of 220 | none |

Two spectres (the Watcher, the head of the Vaal monkey construct) are scored with a declared count of uses; the survey declares 60 a minute.
Searched for a rate of theirs (build 27615557): each has one damaging effect, without an animation, a cooldown or a tie; no other monster, geometry trigger or modifier names it; no stat id with watcher or
monkey in it is about one; the executable's strings hold neither effect.

No gem is refused in a minion that scores alone: what is left is the hit model's.

## Against Path of Building

339 effects: the first one PoB 0.26.0 lists for 151 spectres and 187 beasts, and that of the Wardbound casters. Monster level 38, no enemy armour. The sample is every n-th scored monster PoB knows, so it
changes with the number of scored monsters: 237 of the 383 of the sample before are in it. Of those, 9 changed: a quill crab's or another monster's part without a known action, which had a hit on request and is now
not scored.

| Effects | Result |
|---|---|
| 1 | equal hit (Wardbound, 191.798) |
| 305 | the engine's hit is 0.2 to 2.2% higher: PoB rounds the base hit once per end, the client drops the fraction at every step |
| 9 | spells. PoB multiplies them by the ratio of the client's two damage columns (2.16 at this level) and the client's code reads that column for attacks only. Divided by it, PoB's hit is the engine's within that rounding |
| 1 | differs, 539.1 against 472.5 (Serpent Clan caster): PoB's hit is 1.15 times the one it gives a monster with the same base. The monster has a curse with 30% increased physical damage taken; that PoB counts it at half is a guess. The engine does not read curses of monsters |
| 21 | not scored: 11 are parts without a known action, 10 are actions without damage or the default attack of a monster that has none in the client; the reason is in the row |
| 2 | PoB has no hit |

Every critical chance is equal. The uses a second differ for 6: PoB gives 1 or 30.3 where the client's files give a cast time, an animation or a cooldown.
PoB 0.26.0 has no minions that use the player's gems, so those have no outside check.
