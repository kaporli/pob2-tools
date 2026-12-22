# The score of a build's minions (#330, opt-in)

`ClientScorer.score_minions(build, enemy, scenario)` (`evaluation/minion_score.py`) scores the minions of one skill with the build's own
hit. It needs the `minions`, `minion_model`, `ailments`, `elemental` and `stun` hashes in `from_client`. `score()`, its digest and every
other opt-in are unchanged. `combat/minions.py` (docs/specs/minions.md) keeps the base numbers, the basic attack rule and the client's stat map;
`combat/minion_mods.py` reads the other modifiers. Every value is from the client; Path of Building is only a check.

## Scenario

The summon skill and gem level, its supports, the variety when the client names none, the number of minions (default: the limit, else what a
use summons), the states and counts that hold (`minion_mods.CONDITIONS`, `COUNTS`), an optional command effect, the enemy level and an
optional shade skill. A stat that names an undeclared state or count is skipped with that reason.

Without a variety the result still holds the damage, attack speed and life factors, the revive time, the limit, the duration, the shades and
the player's part. 59 of 62 summon skills name no variety in the client (docs/specs/minions.md, search record).

## Result

| Number | Meaning |
|---|---|
| `dps` | the player's hit, the attacks of every minion, the strongest ignite, bleed and poison of their hits and one commanded minion's command, with the shock and electrocution the hits cause |
| `minion.survival` | hits and seconds one minion lasts when the enemy's hits all go to it, with regeneration, recoup and self inflicted burn |
| `dps_attacked` | `dps` while the enemy kills the minions one after the other |
| `player.time_to_death` | with the share a companion takes first, and with shades |
| `limit`, `count`, `duration_s`, `damage_per_summon`, `revive_s`, `spirit`, `factors` | as named |

## Snapshot

`catalog.minion_model/1` (`catalog/minion_model.py`, `docs/evidence/MINION-SCORE/snapshot.json`, build 27491293), digest
`6e76c5d6c9b4f13e4b3390652580cf5778ef9d12b5302a6b7b37358d7d21fb2c`: Character.ot revive times and presence radius, the numbers of eight
popups, the shade constants, the timing rows of the minions' own effects and of the command skills, and the minion stats of 29 supports.

## Rules read from the executable

RVAs of the registered formulas; `scripts/exe_minion_formulas.py` lists the stats each one loads (`docs/evidence/MINION-SCORE/exe-formulas.json`).

| Formula | Rule |
|---|---|
| minion damage 0x2782470, companion damage 0x27d8fa0 | one additive pool; "per N of X" counts whole steps (X divided by N, rounded down) |
| minion damage final 0x27c5690 | the finals of the summon skill, Meat Shield and Feeding Frenzy (and others) are multiplied, then rounded once to a whole percent |
| minion attack speed 0x27963d0, critical chance 0x27d8a20, critical bonus 0x27d8cf0 | additive; the "per recent attack critical hit" bonus stops at its cap stat |
| added attack damage 0x282a8f0, 0x26aceb0 | flat added attack damage times the variety's `DamageMultiplier` (zombie 75%, wolf 70%), as for the base damage; the loader 0x21f4d20 sets both from one column. Not for a monster with `disable_default_attacker_monster_stats` (Squire and Chayula clone .ot files), whose attacks are not scored. The formula also takes `minion_added_damage_+%_final_from_skill`, which no skill, support, mod or passive of the dump grants: not read |
| minion life 0x276d610 | (base + flat) x increased x finals, the finals rounded together to a whole percent, the result rounded half up |
| resummon speed 0x27b2e60 | the plain stat plus the "all active minions are companions" one |
| elemental resistance 0x2783350 | the plain stat plus 30 for the skill flag `minion_elemental_resistance_30%` |
| limits (zombies 0x275eab0 and 14 others) | (base + modifiers + `temporary_minion_limit_+`) x increased limit, rounded down; 0 stays 0 |
| shade limit 0x272e6e0, life 0x272e430, lifetime 0x272e150 | 3 plus modifiers; base x increased x finals, at least 1; the skill's duration or 6 s x increased duration |

`minions.defences` rounds life down; the minion score uses the client's rounding. They differ by at most 1.

## Model choices

1. Revive time. Character.ot holds 7500 ms (companions 15000 ms); the Reviving popup says 8 seconds. No code loads either stat, so the server
   decides. The score uses the .ot values and the popup's rule: the nth death since the timer started adds 1/n of the time, all minions
   return together when it ends. Revive speed divides the time ("revive x% faster").
2. While attacked, the enemy hits one minion until it dies, then the next. A minion that does not revive is lost until its duration ends.
3. A command makes one minion use the effect whenever its cooldown allows (popup Command: one of your minions). It does not attack meanwhile, and
   the use time of the command skill, when given, is taken from the player's dps. Only weapon attacks are scored: the client gives them a
   damage multiplier. Effects with their own base damage are refused.
   Unverified: the score applies that multiplier to added damage too. The client's formula (0x2691a10) applies it to the base damage only and
   gives added damage its own factor (0x26aceb0), one part of which is `active_skill_gem_added_damage_effectiveness_+%_final`. Where that part
   is set was not found: the dump has only its `Stats` row, and in the executable only 0x26aceb0 loads it.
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
10. Conversion to cold after a revive (Crazed Minions) converts what the skill's own conversion leaves.

## Not modeled

Minion spells (own base damage, cast speed), area and several targets, movement, projectiles, accuracy (the client says minions always hit),
spectre varieties, minion block and deflection, on-death explosions, echoes of attacks by shades, minion charges, auras of minions, the
player's own share of "you and allies in your presence" stats, and defences while a companion is in presence. The open units with their
reasons are in `docs/evidence/MINION-SCORE/open-units.json`.

## Tests

`tests/unit/test_minion_score.py`: the rules above, and that every stat claimed modeled or modeled_declared moves a result of some build.
`scripts/check_minion_score_pob.py`: attack, life and resistances with the companion and ally stats against Path of Building 0.26.0.
