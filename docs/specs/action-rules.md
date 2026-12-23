# Action rules: projectile flight, skill timing, crowd control (#361, #353, #345)

Rules taken from the game client's own functions (Steam build 27491293, static analysis). They are the rules of three opt-in methods:

| Method | Module | Rule suffix | Hash of `from_client` |
|---|---|---|---|
| `score_delivery`, a contact use of a projectile skill | `combat/projectile_flight.py` | `+delivery+flight` | `delivery` (with `skill_geometry`) |
| `score_timing` | `combat/action_timing.py` | `+timing+client` | `durations` |
| `score_stun` | `combat/crowd_control.py` | `+stun+control` | `stun` |

Each reads the snapshot `catalog.action_stats/1` (`ClientScorer.actions`): the flight, timing and crowd control stats of skills and supports, and the
numbers of the client's popups (Pinned, Culling Strike, Recently). `from_client` captures it with any of the three hashes. A hash `actions` is optional:
given, it is checked and pinned; else the pins of the score do not change. A scorer built without the snapshot runs the first models
(`combat/delivery.py`, `skill_timing_mods.py`, `stun.py`), which also keep area uses and declared paths. `score()` and every default digest stay as they were.

The plain scenarios of the first models work; the module's own `Scenario` adds inputs (`connecting`, `tribute`, `rage`). A row carries its source: a stat a
scenario declares for `support:<id>` or `skill:<id>` is not added again from the snapshot.

The rules, each with its function, are in the module docstrings, with the model choices apart. Evidence, searches and open items:
[docs/evidence/action-rules](../evidence/action-rules/README.md).

## Projectile flight

* A use's projectiles share one hit record unless `projectiles_can_shotgun` is set; the record keeps the way out and the return apart.
* On a hit the first that applies of split, pierce, fork, chain, return is taken. At the end of its travel a projectile only returns.
* Pierce, fork and chain chances are rolled once per use. The third projectile of a fork is rolled at each fork.
* A use with more than 40 projectiles is refused.
* A projectile returns once. One whose targets its siblings already hit flies over them and can still return over them.

## Skill timing

* Cooldown: base and modifiers, `unique_cooldown_modifier_ms` down to 100 ms, then the recovery of the kinds of skill that apply.
* Stored uses, durations and channel times as in the module. Nothing but the cooldown and the uses changes a score number.
* Cost: a use is truncated, a cost per minute is rounded half away from zero (`client_cost=False` keeps the replay's rounding). `score()` rounds both
  down and stays so. The snapshot also holds the stats by which a skill or support pays in Life or Energy Shield; the pace, the report and the survival
  read them from here ([skill timing](skill-timing.md#life-and-energy-shield-paid)). The three supports that carry one are refused by the hit model.

## Crowd control

* Heavy Stun and Pin buildup: the increases add (immobilisation counts for both), the finals multiply.
* The damage that pins follows from the build's flags. A pinned enemy evades nothing; a pacified one deals no damage.
* Blind, Maim and Intimidate are the debuff model's (#378): not read here.
* The player's threshold adds the amounts per attribute, and the "recently" increases by the share of time they hold. The stun rate and the threshold depend on each other: the lowest rate that
  the threshold it causes gives back is used, and where the chance crosses the client's minimum the average of both sides.
* A Culling Strike removes the last share of the enemy's life from the damage needed. `culling_strike_vs_rare_or_unique_enemy` (supports) needs a rare or unique enemy.

## Counting

`modeled`: a crowd control number or rule flag, read for every build, and a cooldown or stored use stat of every skill. `tests/unit/test_crowd_control.py` and
`test_action_timing.py` show them move the dps or the survival; the pin flags per element and the doubled weapon buildup are tested at the read only. The stat of a support counts only when the hit model reads that support, since
another cannot be in `Build.supports`. `modeled_declared`: Rage, full life, shapeshifting and Tribute, states and choices of the player. `partial`: flight stats
(projectile skills on a declared layout), a stat that names a kind of skill (attack type, spell, channelling, movement, travel, not instant), with "scored for
n of m" from the recorded counts (`docs/evidence/action-rules/real-score.json`), and stats that are only reported (durations, channel times, costs). A
kind also counts the skills that score only with `open_skills` (`open` in the evidence). A kind of skill that never scores (warcry, grenade,
trap thrower, mark, guard, curse, persistent, command) is not claimed.
