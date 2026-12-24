# Buffs that hand on a stat, stand before a hit, or ramp (#351)

21 buff skills of `Build.buffs` that had no effect. They are in the standard mode; there is no new option. Code: `catalog/held_buffs.py` (values, texts),
`combat/granted_buffs.py`, `combat/guard_buffs.py`, `combat/ramped_buffs.py` (rules), `combat/player_line.py` (the uses in a fight), `evaluation/guard_buffs_score.py`, `evaluation/ramped_buffs_score.py`.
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
* The client keeps each value of Overwhelming Presence at -90 or more (0x281a2b0, 0x281a440). No reader of Heart of Ice's stat is known, so no floor is applied.
* Siren's Scales takes Mana per second. What the client does when the Mana is empty was not found: its texts, stats and buff rows say nothing, while those of other
  drains do. In the executable its drain stat has one reader, the sum of what drains per minute (0x27c8dd0); no stat named after the skill or after an empty Mana pool has a reader that ends a buff. The reduction is taken to hold. Its units are `partial` and the result names it (`not_modelled`).
* Berserk's Life loss per Rage and Siren's drain were read already. The drain was read as 1, the factor of the level, in place of its value; that is fixed.

## Buffers against hits

`score_held_buffs`, except Sorcery Ward, which every survival timeline has. Guard: hits only, one buff at a time, the larger stays, at most 200% of maximum Life.

| Skill | Amount | When |
|---|---|---|
| Encase in Jade | per Jade consumed: maximum Life x percent / 100, half away from zero (0x27c9680) | Jade comes one per interval of the build, at most 10 and the build's maximum; none while Guard holds |
| Stone Ward | a percent of the Physical damage prevented from hits, up to its cap | stored only while its Guard is gone |
| Cloak of Darkness | Guard per Darkness consumed | declared `darkness_consumed` a second; `darkness` (30) a use |
| Barkskin | a percent of the Energy Shield enemy hits remove, as base Armour, at most the Armour of the worn items (0x27284d0, 0x2728590) | a stack per hit, each for the duration |
| Self Sacrifice | loses a percent of maximum Life, gives a percent of that as Energy Shield | the Life at the end of the cast, the Energy Shield over the recovery duration; not again before that ends |
| Sorcery Ward | percent x Armour + percent x Evasion, each half away from zero, x strength, at most the skill's cap and 32000 (0x27dcc50) | Elemental damage of hits; whole again after its delay without a hit on it. Ceremonial Ablution: Physical and Chaos too |

Barkskin's percent is of the Energy Shield that is gone, so Chaos damage counts twice. Jade that is spent is not held: the count of the build falls to the mean between two uses.

## Buffs that ramp or hold for a part of the time

| Skill | Effect | Time |
|---|---|---|
| Demon Form | Cast Speed (increase); more Spell damage per Demonflame (0x26c1790); Life lost per Demonflame | one Demonflame a second, at most 10 or the notable's maximum, none with Mastered Darkness. The cooldown does not run while it holds |
| Leylines | more damage (0x26b76a0) | takes Runic Ward per second, none recovers (0x282c750): all of it at the start of the fight, then what the respawn time brings back. `on_path` |
| Oaksworn Flame | damage gained as Fire | lifetime / (lifetime + respawn time) of every second: the fight can begin at any moment of the cycle. `on_path` |
| Jagged Edge | flat Physical damage of Melee Attacks per shard | a shard per Impale extracted (`impale_extracted`), up to the maximum |
| Bastion of Light | Life regeneration | charges while `stationary`, first ready after one charge |
| Feast of Flesh | Life and Mana per corpse, over its duration | `corpse` events since the last use; at most its number of corpses a use. No cooldown |

## The fight

The uses run inside the survival timeline, second by second, beside the enemy's hits (`player_line.Line`).

* One cast at a time. The player deals no damage during it, and nothing the use gives is there before it ends. A buff whose cast ends after the death gives nothing.
* The damage is added up along the timeline to the death, or to the end of the fight. The dps shown is that over the seconds lived.
* A use pays its cost when the cast starts and waits while Life or Energy Shield cannot spare it. Costs in the client: Encase in Jade 15 and Demon Form 65 Mana at level 20.
  Feast of Flesh's is 0 and the other 18 have no cost row. The build's cost modifiers count. `HeldBuffScore.mana["uses"]` has the cost per second, and `score_mana` pays it.
  A faster cast in Demon Form makes the skill itself cost more per second: `rate_ratio`.
  `score_mana` makes those uses, or none when the Mana pays for more damage up to the death without them. Uses in between are not searched, and the result says so. The survival takes it from the Mana where Mana takes damage. The older Pinnacle of Power and Shock and Awe cost Mana too; that is not paid yet.
* Demon Form takes its Life second by second and ends at 1 Life. Its cooldown starts then.
* A skill that is no Spell ends Demon Form at the start of its cast: Stone Ward and Self Sacrifice. Encase in Jade and Feast of Flesh are Spells. Beside an older
  buff with a use that is no Spell, whose uses are not on this clock, Demon Form is left out as not covered yet.
* The fight starts with full Life, Energy Shield and Runic Ward, every skill ready, and nothing gathered: no Jade, stored damage, corpses, shards, Demonflames or charge of the Bastion.
* Leylines, Oaksworn Flame and Jagged Edge run by themselves on the same clock.

The player chooses when and how often to use Encase in Jade, Stone Ward, Self Sacrifice, Feast of Flesh and Demon Form, or not at all:

1. A build that lives through the fight without the buff is never killed by it. Only uses it lives through count. `left_out` gives the time of death of the best use that kills.
2. A build that dies anyway takes the use that deals the most damage up to its death, also when it dies sooner. `dies_sooner` has both times.
3. A death at the last moment is a death.
4. When one buff keeps the build alive, no other buff may end in its death.
5. Two buffs are chosen together, over every pair of their uses: a Guard can carry a longer Demon Form. Three or more are chosen pair by pair until nothing serves better.

A score can fall when more Life or a better Guard makes a build live: rule 1 then forbids a use that dealt more damage and killed.

The choices lie on a fixed grid: tenths, halves and whole seconds between two uses; whole seconds of the form. A shorter cooldown or cast adds choices and takes none away. The first use starts at once or so that it is ready on a half
second up to its cast time. So the numbers are of a play that can be done, and a better one between the choices can exist: 5% more damage in one case of two buffs, with starts on every quarter second up to three.
The units of Encase in Jade, Stone Ward and Demon Form are `partial` for that, and because `score_mana` pays for these uses or for none.

## Duration

Duration modifiers reach only skills of the client type Duration: Encase in Jade, Barkskin, Jagged Edge, Bastion of Light. Of the client's player skills, all 273 with a base
effect duration have the type, but for one modifier of monsters. Stone Ward's Guard, Cloak of Darkness and Feast of Flesh have neither, so only the expiry speed of buffs
changes them. The life and respawn of the ground of Leylines and Oaksworn Flame, and the recovery of Self Sacrifice, are not scaled: their skills have no type Duration and the
executable has no reader of those stats.

Feast of Flesh can be used again while the last recovery runs, and that one runs on beside the new one. The client's text names no wait. The buff's row has the merge mode of
Demonflame, the shards of Jagged Edge and Barkskin's stacks, whose texts say they add up. The mode has no name in the client, so this is evidence and not a rule: its units are `partial`.

## Quality

`BuffSkill.quality` adds trunc(permille x quality / 1000) of the client's quality row to the skill's stat, for the 21 skills here. Overwhelming Presence's is aura magnitude. Cloak of Darkness
has none. Heart of Ice's is Chill effect, which is not modelled. For any other buff skill a quality above 0 is refused as not covered yet. Alternate quality is not read.

## Named defaults and assumptions

Defaults of `held_buffs.Scenario`: `darkness` 30, `on_path` 1, `stationary` 1. The three events have none: without a declared rate the buff is left out.

* The order of the Sorcery Ward barrier and Guard is not stated by the client's texts, and the server computes it. The barrier is taken first. Its units are `partial`.
* Self Sacrifice is not used again while the Energy Shield of the last use comes back: the client does not say what a second use does to it. Its units are `partial`.
* A Leyline or path is where the player stands for the declared share. How many there are is not modelled.
* The client has one source of Jade. A build with two is refused as not covered yet.

A larger Guard can end later than a smaller one that is used up, and Jade and the store of Stone Ward wait for that. That is the client's rule.

## Not modelled

* Magma Barrier: its interval and the Endurance Charge. Heart of Ice: its own Chill. Bastion of Light: its Consecrated Ground.
* Minions (`score_minions`): of these buffs only Transience reaches them, once, through the player's cooldown recovery on the interval of Beetle Swarm and Corpse Beetles.
  Its aura on the minions' own cooldowns, Warmth on minions, and the lower thresholds of Overwhelming Presence and Heart of Ice for the hits of minions are not counted.
* Leylines, Oaksworn Flame: density, distance, radius. Power Leylines: the charges are held as declared.
* Hollow Shell, Iron Ward's nova, Refutation, Runic Reprieve, and buffs with hits or objects of their own (Midnight Star, Hollow Focus, Queen's Procession).
