# Buffs that hand on a stat, stand before a hit, or ramp (#351)

Spec: [granted-buffs.md](../../specs/granted-buffs.md). Build 27615557, standard mode.

`proof.json` is the output of (about a minute; exits 1 when a claimed stat moves nothing or a raised helpful stat lowers a score):

    python scripts/check_granted_buffs.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/GRANTED-BUFFS/proof.json

* `claims`: every skill stat the coverage map takes from these models, halved in the snapshot on a build that uses the skill, and the first number that moved.
* `notables`: the three passive stats that change these skills.
* `beside`: each skill beside the same build without it. `raised`: helpful stats raised in seven steps up to 160%, the scores at both ends. 7 of them change no
  score there because a maximum, the end of the fight or a used up Guard comes first.

A score is (dps, effective pool, hits, second of death, Life left, Energy Shield left, seconds of Mana) per size of the enemy's hit.

## Coverage

On the collection of main 143823f9, 28979 units:

| | modeled | declared | partial | missing |
|---|---|---|---|---|
| before | 12336 | 1382 | 4551 | 9399 |
| after | 12362 | 1405 | 4552 | 9349 |

53 units move, each with its run in `proof.json`. None falls.

## Main against this change

* `check_client_score.py`: both record digests are the same, 28 of 45 and 27 of 45 ranked.
* The skill census: 2399 runs of every skill, stat set and weapon class. No number changes.
* 1356 runs with one buff skill each (two builds, `score` and `score_held_buffs`), against a full hit and a quarter of it: only builds with a skill of the spec change.
* `check_held_buffs_score.py`: the 123 older rows are the same.
* `units.json` of the standard mode: only the pin and the digest change.

## PoB 0.26.0

A check, not a source. Level 20, Arc 305.2 dps in both.

| | PoB | Engine |
|---|---|---|
| Demon Form, 4 Demonflames | 12% more damage, cast rate x 1.25, 74.13 Life a second | the same |
| Eternal Rage | 5 Rage a second | 5 |
| Magma Barrier | Block 26% to 33% | 25% increased, the same stat |
| Sorcery Ward, 1000 Armour | 303 | 303 with 10 Evasion |
| Overwhelming Presence, Warmth, Alchemist's Boon | no number changes | the enemy's thresholds; recoup; flask charges |
| Siren's Scales, Encase in Jade, Stone Ward, Cloak of Darkness, Barkskin, Self Sacrifice, Oaksworn Flame, Jagged Edge, Bastion of Light, Feast of Flesh, Heart of Ice | stats not mapped | modelled |

PoB asks for the number of Demonflames and takes the form as always on. The engine derives both.
