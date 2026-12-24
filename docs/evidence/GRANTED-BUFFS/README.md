# Buffs that hand on a stat, stand before a hit, or ramp (#351)

Spec: [granted-buffs.md](../../specs/granted-buffs.md). Build 27615557, standard mode.

    python scripts/check_granted_buffs.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/GRANTED-BUFFS/proof.json
    python scripts/check_granted_buffs.py --install <PoE2 Steam dir> --tools <client tools> --sweep docs/evidence/GRANTED-BUFFS/sweep.json

The first takes three minutes and exits 1 when a claimed stat moves nothing. The second takes about 25 minutes (`--only <skill>` for a part) and exits 1 at a fall without a reason a second run proves, or when
the quality of a skill that has one changes nothing.

* `claims`: every skill stat the coverage map takes from these models, halved in the snapshot on a build that uses the skill, and the first number that moved.
* `notables`: the three passive stats that change these skills, set or changed on the build.
* `beside`: each skill beside the same build without it.
* `falls`: each of the 21 skills, and Demon Form together with Encase in Jade and with Self Sacrifice, with the level, quality, duration, cooldown recovery, effect of buffs, aura
  magnitude, cast and attack speed, regeneration, Life, damage and the skill's own amount raised step by step, against hits of 1/32 to 8 times the full one: the largest kills after 0.9 s, the
  smallest never. The pairs take every second step. A case is listed when the damage dealt up to the death, or at equal damage the time of death, falls. `changes no score`: what never moved a number.

A score is (dps, effective pool, hits, second of death, Life left, Energy Shield left, seconds of Mana) per size of the enemy's hit.

## Coverage

On the collection of main 143823f9 with the claims of main 0b91c0d4, 28979 units:

| | modeled | declared | partial | missing |
|---|---|---|---|---|
| before | 12359 | 1405 | 4517 | 9387 |
| after | 12372 | 1421 | 4538 | 9337 |

51 units move, each with its run in `proof.json`: 13 from missing to modeled, 15 to declared, 22 to partial, and one of Berserk from partial to declared. None falls.
Partial because an assumption of the spec carries the number: Self Sacrifice, Sorcery Ward, Siren's Scales, Feast of Flesh. Partial because the uses are chosen from a grid, and
`score_mana` pays for these uses or for none: Encase in Jade, Stone Ward, Demon Form with its two notables.

## The notables' stats

The client's stat descriptions, searched by stat id and by key word, say: Demonflame has no maximum (Mastered Darkness), the skill shows a maximum Demonflame of a
number (so the notable's stat is the maximum itself, not an addition), and the Sorcery Ward's barrier also takes Physical and Chaos damage of hits. The index of
the executable has no reader of the three stats, so the rule is the text's.

## Main against this change

* `check_client_score.py`: both record digests are the same, 28 of 45 and 27 of 45 ranked.
* The skill census: 2399 runs of every skill, stat set and weapon class. No number changes.
* `check_held_buffs_score.py`: the 123 older rows are the same.
* `units.json` of the standard mode: only the pin and the digest change.
* 1356 runs with one buff skill each (two builds, `score` and `score_held_buffs`) that die to the first hits (1.4 s): 6 change. Oaksworn Flame 296.5 to 346.0 dps and 1.23 to 2.03,
  Siren's Scales only in its Mana sustain (4 runs), which has the whole drain now: 17.05 a second more.
* The same with Life, Energy Shield and recovery, against a quarter of the hit and the whole hit: 21 change, all with one of these skills.
* 3392 runs of the ascendancy notables: one changes without these skills. `AscendancyRanger3Notable5` pays 120 Life a second; against a quarter of the hit the timeline dies at 15.42 s and
  the score said it survived. `survives` follows the timeline now.

| Spell build | a quarter of the hit | the whole hit | four times the hit |
|---|---|---|---|
| without a buff | 296.5 dps, 1268 Life left | 296.5 dps, dead at 6.53 s | 296.5 dps, dead at 1.87 s |
| Demon Form | 353.1 dps, 249 Life left | 335.5 dps, dead at 6.53 s | not used |
| Encase in Jade, a Jade a second up to ten | not used | 285.9 dps, dead at 8.40 s | not used |
| both | 421.2 dps, 266 Life left | 340.1 dps, dead at 8.40 s | not used |
| Oaksworn Flame | 346.0 dps | 346.0 dps | 346.0 dps |
| Self Sacrifice | not used | 232.9 dps, dead at 14.00 s | not used |
| Stone Ward | not used | 284.6 dps, dead at 7.47 s | not used |
| Bastion of Light | 1542 Life left | the same | the same |
| Warmth | 2693 Life left | dead at 8.40 s | the same |
| Sorcery Ward | 4176 Life left | dead at 9.33 s | dead at 2.80 s |
| Cloak of Darkness, declared Darkness | 4347 Life and 971 Energy Shield left | dead at 8.40 s | the same |
| Siren's Scales | Mana sustain | Mana sustain | Mana sustain |

At six times the hit the build dies at 0.93 s, before a cast of one second ends: Demon Form gives nothing. By hand: 11 s of the form in 20 s are 353.0, 12 s are 362.3, a full
ramp and nine more seconds 427.1 (427.3 here, where the damage of a hit is a whole number); +13% up to 6.53 s.

`score_mana` of the same build pays for 46% of its uses: 135.8 dps. With Demon Form at a quarter of the hit 143.7 (3.25 Mana a second for the form and 1.09 times the uses). At the whole hit
the form costs 9.95 a second and is not made; Encase in Jade costs 1.79 a second there and gives 132.9 dps for 8.40 s in place of 6.53 s.

A cast costs time, so a buff that buys time lowers the dps. It is used because the damage dealt up to the death is larger with it: 232.9 x 14.0 against 296.5 x 6.53.

## Raising a stat

`sweep.json` has 130 falls. The rules of the client explain 99:

| Skill | Raised | Falls | At most | Why |
|---|---|---|---|---|
| Leylines | level | 69 | 4.2% | the client raises the Ward it takes per second with the level |
| Demon Form, alone and with Encase in Jade or Self Sacrifice | level | 30 | 13.5% | the client raises the Life it takes per Demonflame with the level |

With the cost of the lower level none of them falls. The other 31 are limits of the model:

| Skill | Raised | Falls | At most | Why |
|---|---|---|---|---|
| Demon Form with Encase in Jade, `score_mana` | level, cast speed | 30 | 17.5% | it pays for the uses that serve best at the full rate or for none, and nothing in between. Never less than without the buffs |
| Stone Ward against large hits | Life | 1 | 1.5% | the recovery timeline counts whole hits, and its clock moves against the counted time to death. Main does the same without the buff |

One more is between two steps of the pairs: Demon Form with Self Sacrifice, 20% to 40% cast speed, 361.8 to 360.0 dps. The first use starts at one of few moments; with every half second
up to three it is 371.0 to 374.6.

Feast of Flesh no longer falls with its duration: 236.8 dps and dead at 19.36 s at 0, 50 and 100%, against half the hit (without it 296.5 and 12.83 s).

## With the minions of #445

After joining main 0b91c0d4: both digests, the skill census and the 1356 runs give the same as before the join. 46 summon skills, chosen monsters, gem minions and Clerics among them, up to
three scenarios each, with none and each of the 21 buffs, against two enemies: 3740 runs on main and here, 3212 of them scored, the rest refused on both. Two change: Beetle Swarm with Transience, 0.833 to 0.975 beetles a second, 17%
once, on whole milliseconds. The other buffs change no minion number.

## PoB 0.26.0

A check, not a source. Level 20, Arc 305.2 dps in both.

| | PoB | Engine |
|---|---|---|
| Demon Form, 4 Demonflames | 12% more damage, cast rate x 1.25, 74.13 Life a second | the same |
| Eternal Rage | 5 Rage a second | 5 |
| Magma Barrier, a shield of 26% | Block 26% to 33% | 26% to 33% |
| Sorcery Ward, 1000 Armour, 7 or 340 Evasion | 303, 402 | 302, 402 |
| Sorcery Ward, 1777 Armour, 7 or 340 Evasion | 536, 636 | 535, 635 |
| Overwhelming Presence, Warmth, Alchemist's Boon | no number changes | the enemy's thresholds; recoup; flask charges |
| Siren's Scales, Encase in Jade, Stone Ward, Cloak of Darkness, Barkskin, Self Sacrifice, Oaksworn Flame, Jagged Edge, Bastion of Light, Feast of Flesh, Heart of Ice | stats not mapped | modelled |

Magma Barrier's 33% is used in both places: the chance goes from 26 to 33 and the effective pool grows by 33% x 99.3%, the share of the time the build can block.
Sorcery Ward differs by 1 in three of the four: PoB's values fit a sum rounded up, the engine rounds each part to nearest (0x27dcc50). PoB asks for the number of Demonflames and takes the form as always on. The engine derives both.
