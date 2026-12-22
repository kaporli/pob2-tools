# Action rules evidence (#345, #353, #361)

Spec: [docs/specs/action-rules.md](../../specs/action-rules.md). Client build 27491293. Static analysis only; no client code or content is kept here.

| File | What | Made by |
|---|---|---|
| `exe-loads.json` | 61 (function, stat) pairs of the rules: every stat is loaded in the function the rule cites | `scripts/exe_action_rules.py` |
| `cost-rule.json` | costs that move under the client's rounding | `scripts/check_cost_rule.py` |
| `real-score.json` | level 20 skills scored with the first and the new scenario of each method, on the live client | `scripts/check_action_rules.py` |

```
python scripts/exe_action_rules.py --exe <game>/PathOfExileSteam.exe --stats <dump>/tables/Stats.jsonl --json docs/evidence/action-rules/exe-loads.json
python scripts/check_cost_rule.py --install <game> --tools <client tools> --json docs/evidence/action-rules/cost-rule.json
python scripts/check_action_rules.py --install <game> --tools <client tools> --json docs/evidence/action-rules/real-score.json
```

## Support cost multiplier

The rounding half away from zero at 0x27cf32e belongs to the product of two multipliers in parts per ten thousand, not to a cost. The client
truncates the cost of a use (0x27cf400, Life 0x27cf920) and rounds the cost per minute half away (0x27cf730). The default replay floors both.

| Rule | Uses that move (of 39932) | Rates that move (of 4000) | Recorded rows that move (of 26) |
|---|---|---|---|
| client: use truncated, per minute half away | 0 | 1352 | 0 |
| half away for both (0x27cf32e taken as a cost) | 13966 | 1352 | 3: `cost_cc1` 10 to 11, `cost_cc2` 10 to 11, `cost_two_supports` 11 to 12 |

The sweep takes every skill level with a cost and each cost multiplier of catalog v4, one support at a time.

## Kinds of skill that score

`real-score.json`, "kinds": of the skills with a type a timing stat names, how many the community score takes with some weapon (level 20, no other item).

| Kind | Scored | Kind | Scored |
|---|---|---|---|
| Channel | 13 of 50 | Movement | 3 of 15 |
| Chaos | 19 of 51 | Plant | 4 of 7 |
| CreatesFissure | 9 of 15 | Travel | 4 of 21 |
| Projectile | 37 of 93 | Warcry, Grenade, ThrowsTrap, Mark, Guard, AppliesCurse, Persistent, CommandableMinion | 0 of 9, 9, 9, 6, 1, 10, 196, 13 |

The rules cover the kinds in the last cell, but no build reaches them, so their stats are not claimed in the coverage map.

## Searches

`python scripts/exe_stat_loads.py` with the stat ids, and the popup rows of `tables/KeywordPopups.jsonl` in the client dump.

| Subject | Result |
|---|---|
| Knockback | Popups 27 and 451 describe the distance and state no damage or defence number. `global_knockback`, `base_knockback_distance` and `base_global_chance_to_knockback_%` are loaded. Not modelled: a distance changes no score |
| `base_combined_support_cost_multiplier_permyriad` | index 10748: read by the function at 0x27cf2c0 only, registered as an input of the combined stat, calculated by no client function. In the whole client dump the id stands in the `Stats` table only (no granted effect, stat set, mod or description names it). Where its value comes from is unverified: the server, or an index only known at run time |
| Stun duration on an enemy | `base_stun_duration_+%` feeds `stun_duration_+%` (0x27e16b0). `local_base_stun_duration_+%` joins per hand through its aliases (0x27e1850, 0x27e1a10). `chance_to_double_stun_duration_%` has no reference by name. Which enemy stun they lengthen is not settled: not modelled |
| `modifiers_to_stun_buildup_instead_apply_to_freeze` | drops the stun modifiers in 0x27e2d60; its client text limits it to Parry, which has no score: not read |
| `always_light_stun` | index 20894, one byte match, no `mov edx` load and no reference in the stat index. An enemy Light Stun is not modelled: Popup 58 states an interrupt and no number |
| `stun_threshold_+%_final_while_performing_action` | loaded at 0x27e08d9 in the threshold finals (0x27e07b0); its client text names Heavy Stuns, so it is not applied to the Light Stun threshold |
| `base_chance_to_avoid_cooldown_%` | the chance is read in 0x27959c0 (100 with `skill_avoids_cooldown`); one mod has it: not modelled |
| `modifiers_to_number_of_projectiles_instead_apply_to_splitting` | loaded in the split count (0x278ee88, 0x278ef86): a build with it is refused |
| `combined_projectile_count_+permyriad_final` | loaded in the count functions around 0x278f9f0: not read |

Blind, Maim and Intimidate stats are not claimed here: the debuff model (#378) owns them.

## Open

* How the cost multipliers of several supports are joined and rounded into one (unverified, above). The product rounded once is a model choice.
* Skills of the kinds that do not score: grenades, traps, warcries, marks, guard skills and curses need a damage or effect model first.
* Conditional crowd control stats: close range, shapeshifted recently, empowered attacks, per Darkness spent, against constructs.
* Knockback, player Heavy Stun (shield raise, parry, sprint), enemy Light Stun, effects of on-stun triggers.
* Skill stats of movement, melee step and range, animation and channel phases: they place the character and change no score number.
