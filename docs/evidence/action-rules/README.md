# Action rules evidence (#345, #353, #361)

Spec: [docs/specs/action-rules.md](../../specs/action-rules.md). Client build 27491293. Static analysis only; no client code or content is kept here.

| File | What | Made by |
|---|---|---|
| `exe-loads.json` | 60 (function, stat) pairs of the rules: every stat is loaded in the function the rule cites | `scripts/exe_action_rules.py` |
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

## Searches

`python scripts/exe_stat_loads.py` with the stat ids, and the popup rows of `tables/KeywordPopups.jsonl` in the client dump.

| Subject | Result |
|---|---|
| Knockback | Popups 27 and 451 describe the distance and state no damage or defence number. `global_knockback`, `base_knockback_distance` and `base_global_chance_to_knockback_%` are loaded. Not modelled: a distance changes no score |
| `always_light_stun` | index 20894, one byte match, no `mov edx` load. An enemy Light Stun is not modelled: Popup 58 states an interrupt and no number |
| `stun_threshold_+%_final_while_performing_action` | loaded at 0x27e08d9 in the threshold finals (0x27e07b0); its client text names Heavy Stuns, so it is not applied to the Light Stun threshold |
| `base_chance_to_avoid_cooldown_%` | loaded at 0x2795a08 only (0x27959c0): not modelled |
| `modifiers_to_number_of_projectiles_instead_apply_to_splitting` | loaded in the split count (0x278ee88, 0x278ef86): a build with it is refused |
| `combined_projectile_count_+permyriad_final` | loaded in the count functions around 0x278f9f0: not read |

## Open

* How the client joins the cost multipliers of several supports (stat index 10748) was not found. The product rounded once is a model choice.
* Knockback, player Heavy Stun (shield raise, parry, sprint), enemy Light Stun, effects of on-stun triggers.
* Skill stats of movement, melee step and range, animation and channel phases: they place the character and change no score number.
* Trap, warcry and mark skills have no hit the community score takes, so their timing stats count only where a skill of the kind scores.
