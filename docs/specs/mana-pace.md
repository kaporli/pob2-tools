# Mana pace: the dps a build can pay for (#316)

Opt-in: `ClientScorer.score_mana(build, enemy)`. Code: `combat/resource_pace.py`, `evaluation/mana_score.py`. `score()` does not change.

The community score uses the skill at full rate for the whole fight. Maximum Mana changes no number of it (only Mind Over Matter reads the
pool). Here the rate is what the pools can pay for over the fight window.

## Client rules (build 27491293, static analysis)

| Rule | Source |
|---|---|
| A use is refused when its Mana cost is above the current Mana, or its Life cost above the current Life | 0xe08a30 |
| Usable without enough Mana: spells, melee attacks, by their stat | 0x27cec30 |
| Such a use pays what is left | 0x21ef6f0 |
| Mana cost, Life cost | 0x27d1590, 0x27d2190 (as in `skill-timing.md`) |
| No Mana cost | 0x2764f70 |
| Share of the cost paid as Life, every skill; Life and Energy Shield costs beside the Mana cost | 0x27ece80, 0x27ed540, 0x27d2d00 |
| Maximum Mana | 0x26479d0, 0x2648770, 0x2648a40 |
| Regeneration | 0x2655170 |

## Model

`share = min(1, (pool + passive x W) / ((cost - gained) x W))`, W the window in seconds. 0 when one use costs more than the pool.

* cost: per second at the full rate, with the drain of a skill that costs per second.
* gained: leech and gain on hit. They exist only while the skill is used, so they lower the net cost.
* passive: regeneration, flasks, declared kills.
* The dps and the rate are the community's times the smallest share of Mana and Life. The Life pool is the maximum less 1.
* Life spent on the skill is taken from the community's own survival: a timeline (flasks, leech, `sustain`) gets that much less Life per second and
  the spend stops at 1 Life; without one the spend itself starts the timeline of `combat.leech.survives`. A spend near 0 gives the
  community's answer. `survives` shows it; the hits and the time to death stay the community's.
* A scorer with the mana and leech options takes that Life (and the Energy Shield) in its own timeline. The survival is then run again at the paced
  rate, with leech and recovery per use at that rate too (also when only Mana paces, down to no use at all), and nothing is taken through `Build.extra_life_per_s`: the cost counts once. What other skills
  pay (`extra_life_per_s`, Blood Sacrifice) adds to it.
* The cost is one function for the pace, the report and the survival (`mana_score.skill_cost`): the stats of the build, its cores and, with the action
  stats snapshot, of the skill and its supports.

## Model choices

* The share is the limit over whole uses. It is at most two uses away from a simulation that waits for each use (tested).
* The player starts with full pools and waits for the next use when a pool is empty.
* Mana taken by hits (Mind Over Matter) and Mana spent on skills do not lower each other's pool.
* A skill that consumes charges (`Build.charges`) pays its cost once per use, whatever its strikes.
* Not paced: Energy Shield, Rage and Ward costs, deployed skills. The stats of a support that change the cost need the action stats snapshot (its cost
  multiplier is in the cost).
* A use of a buff that costs Mana or Life (Encase in Jade, Demon Form) is paid from the same pools at the rate the player uses it (`score_held_buffs`, standard mode), and the dps is
  scaled by what those uses give and cost in time. The result has both under `mana["buff_uses"]`.
* More Mana or cost efficiency raises the pace, so a skill that also pays Life pays more of it per second: the dps rises and the survival can fall.
* The coverage map says "scored for n of m" for these stats: n are the skills the community score takes, m the player skills the stat applies to that
  are not persistent.
