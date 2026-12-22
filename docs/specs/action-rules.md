# Action rules: projectile flight, skill timing, crowd control (#361, #353, #345)

Opt-in rules taken from the game client's own functions (Steam build 27491293, static analysis). The first models stay the default of their methods:
the class of the scenario picks the rules.

| Method | Scenario | Module | Rule suffix |
|---|---|---|---|
| `score_delivery` | `combat.projectile_flight.Scenario` | `combat/projectile_flight.py` | `+delivery+flight` |
| `score_timing` | `combat.action_timing.Scenario` | `combat/action_timing.py` | `+timing+client` |
| `score_stun` | `combat.crowd_control.Scenario` | `combat/crowd_control.py` | `+stun+control` |

All three need the hash `actions` in `from_client`: the snapshot `catalog.action_stats/1` holds the flight, timing and crowd control stats of
skills and supports, and the numbers of the client's popups (Blind, Maim, Intimidate, Pinned, Culling Strike, Recently). `score()` and every
digest stay as they were.

The rules, each with its function, are in the module docstrings, with the model choices apart. Evidence, searches and open items:
[docs/evidence/action-rules](../evidence/action-rules/README.md).

## Projectile flight

* A use's projectiles share one hit record unless `projectiles_can_shotgun` is set; the record keeps the way out and the return apart.
* On a hit the first that applies of split, pierce, fork, chain, return is taken. At the end of its travel a projectile only returns.
* Pierce, fork and chain chances are rolled once per use. The third projectile of a fork is rolled at each fork.
* A projectile returns once.

## Skill timing

* Cooldown: base and modifiers, `unique_cooldown_modifier_ms` down to 100 ms, then the recovery of the kinds of skill that apply.
* Stored uses, durations and channel times as in the module. Nothing but the cooldown and the uses changes a score number.
* Cost: a use is truncated, a cost per minute is rounded half away from zero (`client_cost=False` keeps the replay's rounding). `score()` rounds both
  down and stays so.

## Crowd control

* Heavy Stun and Pin buildup: the increases add (immobilisation counts for both), the finals multiply.
* The damage that pins follows from the build's flags. A pinned enemy evades nothing; a pacified one deals no damage.
* Blind, Maim and Intimidate hold for 1 - exp(-chance x landing hits per second x duration) of the time and enter as averages.
* The player's threshold adds the amounts per attribute, and the "recently" increases by the share of time they hold.
* A Culling Strike removes the last share of the enemy's life from the damage needed.

## Counting

Every stat these rules add is `partial`. A flight stat is read only for projectile skills. A timing stat is read for a kind of skill or reported only; a kind
of skill that never scores (warcry, grenade, trap thrower, mark, guard, curse, persistent, command) is not claimed. A crowd control number applies to
every skill, but needs a second opt-in on top of the stun model (the `actions` snapshot and the scenario). What the first models claim keeps its status.
Blind, Maim and Intimidate are read here but claimed by the debuff model (#378).
