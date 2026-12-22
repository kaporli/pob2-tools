# Support stats in the opt-in models (#379)

Client build 27491293. Spec: `docs/specs/support-effects.md`. Snapshot `catalog.support_effects/1`, hash
`1d5ddbe1f547ae01c29ad0b6c28fb365990e2aeb7c98a11607f90692144fb90e`.

`ablation.json` is the output of `scripts/check_support_effects.py` on the real client, in eight parts by support name, merged: for each
claimed (support, stat) the skill that showed a change, how the stat was changed (left out, zero, no limit, halved, doubled) and the
outputs that moved. A pair without a skill moved nothing in the skills and scenarios tried; all of those are claimed `partial`.

| | pairs | move an output |
|---|---|---|
| `modeled` | 223 | 223 |
| `modeled_declared` | 14 | 14 |
| `partial` | 32 | 10 |

The check shows that a stat reaches the score. It does not show that the size of the change is right: that rests on the rules and model
choices of the spec. 58 supports are refused (triggers, proxies, usage conditions, weapon classes).

Coverage on a cached collection of main before the merge of this branch, 1548 (support, stat) units:

| | modeled | declared | partial |
|---|---|---|---|
| before | 163 (10.5%) | 0 | 27 |
| after | 383 (24.7%) | 14 | 59 |

Overall 9086 to 9306 of 28867 (31.5% to 32.2%).

Search for the stats the client does not use: `scripts/check_support_stats_exe.py` on the stat index of #374 (by stat id and index). 41 of 171
vocabulary stats have no load, registration or list. The output holds client addresses and is not committed.
