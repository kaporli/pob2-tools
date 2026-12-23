# Support stats in the opt-in models (#379)

Client build 27491293. Spec: `docs/specs/support-effects.md`. Snapshot `catalog.support_effects/1`, hash
`9b58aa01acac6d51048b3b692c184e35198fabbe0e4514f311923b967bd5f9f3`.

`ablation.json` is the output of `scripts/check_support_effects.py` on the real client, in eight parts by support name, merged: for each
claimed (support, stat) the skill that showed a change, how the stat was changed (left out, zero, no limit, halved, doubled) and the
outputs that moved. A change is a relative difference above 1e-8 in dps, kill dps, delivered dps, hits survived or time to death; a changed report does not
count. The check adds the partner a stat needs (a chance to poison or bleed, damage of each element, an Aftershock chance) and, for recovery, enemies that hit
4 to 14 times weaker. 7 pairs (Life Leech, Vitality, Herbalism) move only `died_at_s`, the time of death in the timeline with recovery
(`survival["recovery"]["timeline"]`): the headline `time_to_death` and `total_hits` have no recovery in them and do not move. Stats the hit support catalog applies itself are not in the file.

| | pairs | move an output |
|---|---|---|
| `modeled` | 211 | 211 |
| `modeled_declared` | 26 | 26 |
| `partial` | 28 | 9 |

The check shows that a stat reaches the score. It does not show that the size of the change is right: that rests on the rules and model
choices of the spec. 99 supports are refused: 58 for triggers, proxies, usage conditions and weapon classes, 41 for a drawback that no model counts.

Coverage on one collection, this branch without and with `support_effects`, 1548 (support, stat) units:

| | modeled | declared | partial | missing |
|---|---|---|---|---|
| before | 241 (15.57%) | 14 | 193 | 996 |
| after | 384 (24.81%) | 34 | 190 | 862 |

Overall 11786 to 11929 of 28867 (40.83% to 41.32%). The code before this branch is `engine/refused-skills` (#410) and `engine/gems-supports` (#414).

## Growing each stat (`--sweep`)

No helpful stat lowers the dps when it grows (left out, half, as it is, double, four times). Four outputs go both ways:

* Arcane Surge threshold and Vampiric interval: leaving the stat out removes the buff, and with it a lower number is better.
* Withered duration: leaving it out gives the client's default of 4 seconds, half of the gem's value is less than that.
* Lightning Inhibition: the time to death dips by 0.7% before it rises, because Heavy Stun and Freeze need whole hits.

The outputs that fall belong to stats that cost something: less damage, speed or duration, "cannot", more uses between two boosts, a longer seal interval.

Real client, level 20 skills, Withering Touch on Essence Drain (level 20 enemy, damage over time part declared), chance per 100% of the threshold 0, 87, 175,
350: 650.8, 726.8, 803.7, 878.2 dps. Cadence on Killing Palm at 100, 110, 130, 150% speed: 5.64 dps each (paced under the limit), without it 4.74, 5.21,
6.16, 7.10. Six uses begun within four seconds lock the skill for ten, so the best pace is five in four seconds (1.25 per second). The first version
counted a use at its end and allowed 1.5 per second.

With the `damage_conversion` snapshot (#403) enabled, the gain and penetration supports the hit catalog does not read change the hit by the same factor as
without it: each stat is applied once.

Search for the stats the client does not use: `scripts/check_support_stats_exe.py` on the stat index of #374 (by stat id and index). 41 of the first 171
vocabulary stats have no load, registration or list. The output holds client addresses and is not committed.

The eight parts are `--only` with `^Support[AB]`, `^SupportC`, `^Support[D-E]`, `^Support[F-H]`, `^Support[I-O]`, `^Support[P-R]`, `^SupportS` and
`^(?!Support[A-S])`. The committed file joins their `rows`, takes each claim from `support_effects.claim` and keeps the skill, the change and the outputs.
