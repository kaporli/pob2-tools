# Buffs that hand on a stat, stand before a hit, or ramp (#351)

21 buff skills of `Build.buffs` that had no effect. They are in the standard mode; there is no new option. Code: `catalog/held_buffs.py` (values, texts),
`combat/granted_buffs.py`, `combat/guard_buffs.py`, `combat/ramped_buffs.py` (rules), `evaluation/guard_buffs_score.py`, `evaluation/ramped_buffs_score.py`.
Tests: `tests/unit/test_granted_buffs.py`. Evidence: `docs/evidence/GRANTED-BUFFS/README.md`. Addresses are of build 27491293; `docs/evidence/CLIENT-DIFF-388`
has those of 27615557, where every function named here has the same rule.

Reservation, attributes and the effect of buffs on the character are those of the buff layer: a buff the build cannot reserve is refused.

## Buffs that hand on a stat

The rows join `ClientScorer.raw_stats`, so every score that reads the stat has them, `score` included. A declared uptime scales the value.

| Skill | Stat of the build | Read by |
|---|---|---|
| Warmth | damage taken recouped as Life and as Mana, recoup speed | survival timeline |
| Transience | cooldown recovery | cooldowns |
| Alchemist's Boon | charges a minute for any flask | flasks |
| Eternal Rage, Berserk | Rage regeneration; effect of Rage | `score_uptime` |
| Magma Barrier | increased Block chance | `score_block` |
| Siren's Scales | flat Physical and Cold damage taken; Mana drained | `score_hit_taken`; Mana sustain, `score_dot_taken` |
| Overwhelming Presence | enemies in the Presence: Stun Threshold, Ailment Threshold | `score_stun`, `score_elemental` |
| Heart of Ice | enemies in the Presence: Freeze Threshold | `score_elemental` |

* An Aura grants its value x (100 + aura magnitude) / 100, half away from zero (0x2819ae0, 0x2819e00, 0x2819f90, 0x281a120; on enemies 0x281a2b0, 0x281a440).
  The effect of buffs on the character multiplies too. It reaches neither enemies nor what a buff costs.
* The enemy's threshold modifiers are final and multiply: Stun 0x27e07b0 (read by 0x27e11b0), Ailment 0x2643970. The Ailment one also scales the Freeze and
  Electrocute thresholds (0x27e8830, 0x27e8bf0). The enemy stands in the Presence unless `Build.distance` is larger than the build's radius, as for Malice.
* Berserk's Life loss per Rage and Siren's drain were read already. The drain was read as 1, the factor of the level, in place of its value; that is fixed.

## Buffers against hits

`score_held_buffs`, except Sorcery Ward, which every survival timeline has. Guard: hits only, one buff at a time, the larger stays, at most 200% of maximum Life.

| Skill | Amount | When |
|---|---|---|
| Encase in Jade | per Jade consumed: maximum Life x percent / 100, half away from zero (0x27c9680) | Jade comes one per interval of the build, at most 10 or the build's maximum; none while Guard holds |
| Stone Ward | a percent of the Physical damage prevented from hits, up to its cap | stored only while its Guard is gone |
| Cloak of Darkness | Guard per Darkness consumed | declared `darkness_consumed` a second; `darkness` (30) a use |
| Barkskin | a percent of the Energy Shield enemy hits remove, as base Armour, at most the Armour of the worn items (0x27284d0, 0x2728590) | mean of the stacks over the fight |
| Self Sacrifice | loses a percent of maximum Life, gives a percent of that as Energy Shield | at most once per recovery duration |
| Sorcery Ward | percent x Armour + percent x Evasion, each half away from zero, x strength, at most the skill's cap and 32000 (0x27dcc50) | Elemental damage of hits; whole again after its delay without a hit on it. Ceremonial Ablution: Physical and Chaos too |

A use costs its cast time. The player uses Encase in Jade, Stone Ward, Self Sacrifice, Feast of Flesh and Demon Form at the size and as often as deals the most damage up to
the death or the end of the fight, and not at all when that is without it (`left_out` says so). Jade that is spent is not held: the count of the build falls to
the mean between two uses.

## Buffs that ramp or hold for a part of the time

| Skill | Effect | Time |
|---|---|---|
| Demon Form | Cast Speed (increase); more Spell damage per Demonflame (0x26c1790); Life lost per Demonflame | one Demonflame a second, at most 10 or the notable's maximum, none with Mastered Darkness. The cooldown does not run while it holds |
| Leylines | more damage (0x26b76a0) | takes Runic Ward per second, none recovers (0x282c750); then the respawn time. `on_path` |
| Oaksworn Flame | damage gained as Fire | lifetime / (lifetime + respawn). `on_path` |
| Jagged Edge | flat Physical damage of Melee Attacks per shard | a shard per Impale extracted (`impale_extracted`), up to the maximum |
| Bastion of Light | Life regeneration | charges while `stationary` |
| Feast of Flesh | Life and Mana per corpse, over its duration | `corpse` events; at most its number of corpses a use |

Demon Form is cast on half seconds and held for whole seconds the Life pays for: within one form the Life does not reach the end, and over the fight the forms take no more than the Life at
the start and what comes back. A form that does not end or come back before the fight ends counts over the fight alone. Of those the player takes the time that deals the most damage up to the death, the enemy's hits included, or no form.

## Named defaults and assumptions

Defaults of `held_buffs.Scenario`: `darkness` 30, `on_path` 1, `stationary` 1. The three events have none: without a declared rate the buff is left out.

* The order of the Sorcery Ward barrier and Guard is not stated by the client's texts, and the server computes it. The barrier is taken first. Its units are `partial`.
* What a use of Self Sacrifice takes and gives, and the Life a form takes, is spread evenly over the time from one to the next. Their units are `partial`.
* Barkskin's Armour is the mean of its stacks over the fight, from the mean Energy Shield the hits remove. Its units are `partial`.
* A Leyline or path is where the player stands for the declared share. How many there are is not modelled. The Ward a build starts with is not counted as extra.
* The client has one source of Jade. A build with two is refused as not covered yet.

A larger Guard can end later than a smaller one that is used up, and Jade and the store of Stone Ward wait for that. That is the client's rule.

## Not modelled

* Magma Barrier: its interval and the Endurance Charge. Heart of Ice: its own Chill. Bastion of Light: its Consecrated Ground.
* Leylines, Oaksworn Flame: density, distance, radius. Power Leylines: the charges are held as declared.
* Hollow Shell, Iron Ward's nova, Refutation, Runic Reprieve, and buffs with hits or objects of their own (Midnight Star, Hollow Focus, Queen's Procession).
