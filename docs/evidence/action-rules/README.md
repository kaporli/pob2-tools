# Action rules evidence (#345, #353, #361)

Spec: [docs/specs/action-rules.md](../../specs/action-rules.md). Client build 27491293. Static analysis only; no client code or content is kept here.

| File | What | Made by |
|---|---|---|
| `cost-rule.json` | costs that move under the client's rounding | `scripts/check_cost_rule.py` |
| `paid-pools.json` | Level 20 Arc with each passive and support that pays Life or Energy Shield: cost, recovery and the survival timeline with the mana and leech options. The three supports are refused | `scripts/check_paid_pools.py` |
| `real-score.json` | level 20 skills scored with the first model and the client rules of each method, on the live client | `scripts/check_action_rules.py` |

```
python scripts/check_cost_rule.py --install <game> --tools <client tools> --json docs/evidence/action-rules/cost-rule.json
python scripts/check_paid_pools.py --install <game> --tools <client tools> --json docs/evidence/action-rules/paid-pools.json
python scripts/check_action_rules.py --install <game> --tools <client tools> --json docs/evidence/action-rules/real-score.json
```

## Support cost multiplier

The rounding half away from zero the client uses here belongs to the product of two multipliers in parts per ten thousand, not to a cost. The client
truncates the cost of a use and rounds the cost per minute half away (functions cited in `combat/action_timing.py`). The default replay floors both.

| Rule | Uses that move (of 39932) | Rates that move (of 4000) | Recorded rows that move (of 26) |
|---|---|---|---|
| client: use truncated, per minute half away | 0 | 1352 | 0 |
| half away for both | 13966 | 1352 | 3: `cost_cc1` 10 to 11, `cost_cc2` 10 to 11, `cost_two_supports` 11 to 12 |

The sweep takes every skill level with a cost and each cost multiplier of catalog v4, one support at a time.

## Kinds of skill that score

`real-score.json`, "kinds": of the player skills of each kind a stat names, how many the community score takes with some weapon (level 20, no other item).
The coverage map reads these counts: such a stat is partial with "scored for n of m", modeled once all score, and not claimed while none does.
"open" are the skills that score only with the open skills snapshot. "left_out" are the skills a count may not hold: those no player can get and the
ammunition skills (which only load a shot) in no kind, those with an empty cost list not for costs, those whose every stat set deals no damage not for leech.

## Searches

`scripts/exe_stat_loads.py` with the stat ids and the client's popup texts. The addresses are kept local.

| Subject | Result |
|---|---|
| Knockback | the popups give a distance and no damage or defence number. Not modelled: a distance changes no score |
| Combined support cost multiplier | read by one client function, calculated by none, and named by no table row besides its own. Where its value comes from is unverified |
| Stun duration on an enemy | the general and the weapon stat are read. Which enemy stun they lengthen is not settled: not modelled |
| Stun modifiers applied to Freeze instead | its client text limits it to Parry, which has no score: not read |
| Always Light Stun | no function loads it. An enemy Light Stun is an interrupt without a number: not modelled |
| Stun threshold while performing an action | its client text names Heavy Stuns: not applied to the Light Stun threshold |
| Chance to avoid a cooldown | one mod has it: not modelled |
| Projectile modifiers applied to splitting | a build with it is refused |
| Combined projectile count as a share | read by the count functions, not here |

## Rules corrected on the first models (#388)

* `base_skill_cost_efficiency_+%` counts for every skill: a cost of 100 with 20% is 83 (was 100).
* Eldritch Battery is a final multiplier of the Mana cost: base 15 with +10% is 32 (was 33).
* A duration is rounded to a millisecond, without a tick. 4000 ms, 10% increased, 20% more is 5280.
* The threshold's share of the Energy Shield is rounded, and taken of the Mana with the keystone.
* The arrow pierce counts give one target in all; every mod and passive grants 1, so only a build with several sources moves.
* Not read: the stealth cooldown recovery of one skill, the cooldown recovery of allies in presence (3 item mods, an aura), and the flat total cost
  stats (on no mod, node, skill or support). The maximum channel time is not read, nor is the action speed term of the minimum.

## Open

* How the cost multipliers of several supports are joined and rounded into one (unverified, above). The product rounded once is a model choice.
* Skills of the kinds that do not score: grenades, traps, warcries, marks, guard skills and curses need a damage or effect model first.
* Conditional crowd control stats: close range, shapeshifted recently, empowered attacks, per Darkness spent, against constructs.
* Knockback, player Heavy Stun (shield raise, parry, sprint), enemy Light Stun, effects of on-stun triggers.
* Skill stats of movement, melee step and range, animation and channel phases: they place the character and change no score number.
