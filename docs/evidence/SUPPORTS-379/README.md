# Support stats in the opt-in models (#379)

Client build 27491293. Spec: `docs/specs/support-effects.md`. Snapshot `catalog.support_effects/2`, hash
`0c6b1b5919380441b52890089cff6d7507fe822dcfb374d2ccfbe4be85062080`.

`ablation.json` is the output of `scripts/check_support_effects.py` on the real client, in eight parts by support name, merged: for each
claimed (support, stat) the skill that showed a change, how the stat was changed (left out, zero, no limit, halved, doubled) and the
outputs that moved. A change is a relative difference above 1e-8 in dps, kill dps, delivered dps, hits survived or time to death; a changed report does not
count. The check adds the partner a stat needs (a chance to poison or bleed, damage of each element, an Aftershock chance) and, for recovery, enemies that hit
4 to 14 times weaker. 7 pairs (Life Leech, Vitality, Herbalism) are `partial`: they move only the timeline with recovery
(`survival["recovery"]["timeline"]`), and only against those weaker enemies. Stats the hit support catalog applies itself are not in the file.

| | pairs | move an output |
|---|---|---|
| `modeled` | 230 | 230 |
| `modeled_declared` | 24 | 24 |
| `partial` | 40 | 17 |

The check shows that a stat reaches the score. It does not show that the size of the change is right: that rests on the rules and model
choices of the spec. 92 supports are refused: 50 for triggers, proxies and usage conditions, 42 for a drawback that no model counts. The claims are those of
`support_effects.claim` alone; the coverage map makes a stat that names a kind of skill partial while the scorer refuses skills of the kind.

Coverage on one collection, this branch without and with `support_effects`, 1548 (support, stat) units:

| | modeled | declared | partial | missing |
|---|---|---|---|---|
| before | 241 (15.57%) | 14 | 217 | 972 |
| after | 381 (24.61%) | 30 | 205 | 854 |

Overall 11857 to 11997 of 28867 (41.07% to 41.56%). The numbers before are those of main a420fc12.

## Ancestral Boost, Spectral Projectiles, weapon classes, conditions of a use

29 pairs were added, 25 move an output; no earlier pair changed. The four others: the three limits of Spectral Twinshot (one projectile, which fires before the next
use) and the time to stand still of Dauntless (checked, not a number of the score). 408 scores of the new supports with one drawback alone: none is above the score without.

Coverage on one collection (claims of main ee191cff), 1548 (support, stat) units:

| | modeled | declared | partial | gate | missing |
|---|---|---|---|---|---|
| before | 389 | 37 | 191 | 2 | 854 |
| after | 389 | 39 | 218 | 1 | 826 |

The boost is partial by the count of skills: scored for 16 of 29 Slams (6 of them only with the open skills snapshot), 50 of 80 Strikes (10)
and 14 of 18 fire Spells (0) its supports can support. Spectral Projectiles: 18 of 19 bow and spear skills (8).

Staggershot, Twinshot and Volley rank on Ice Shot and Lightning Arrow (coverage 1). Hit and Run on Ice Shot at 2, 5 and 10 metres per second: 1.81, 3.84,
6.15 dps for 7.07, 15.03, 24.08 mana per second; without it 11.04 dps for 43.22. On Blade Vortex (channelled) it is refused.

## Growing each stat (`--sweep`)

No helpful stat lowers the dps when it grows (left out, half, as it is, double, four times). Four outputs go both ways:

* Arcane Surge threshold and Vampiric interval: leaving the stat out removes the buff, and with it a lower number is better.
* Withered duration: leaving it out gives the client's default of 4 seconds, half of the gem's value is less than that.
* Lightning Inhibition: the time to death dips by 0.7% before it rises, because Heavy Stun and Freeze need whole hits.

The outputs that fall belong to stats that cost something: less damage, speed or duration, "cannot", more uses between two boosts, a longer seal interval.

## Drawbacks alone (`--drawbacks`)

7089 scores of a support with nothing but one drawback, against the same build without it, over the build's own cooldown recovery, speed, damage, critical
hits, Poison and Bleeding chance and Shock stats: none is above the score without the support. Bunkerbuster at 0, 50 and 288% increased cooldown recovery:
44.35, 66.53, 172.08 dps without a support, 57.66, 79.83, 185.39 with Cooldown Recovery I (30%), 26.61, 39.92, 103.34 with Second Wind II (40% less).

## Other checks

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
