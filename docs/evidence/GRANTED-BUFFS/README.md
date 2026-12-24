# Buffs that hand on a stat, stand before a hit, or ramp (#351)

Spec: [granted-buffs.md](../../specs/granted-buffs.md). Build 27615557, standard mode.

`proof.json` is the output of (about three minutes; exits 1 when a claimed stat moves nothing or a raised helpful stat lowers a score):

    python scripts/check_granted_buffs.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/GRANTED-BUFFS/proof.json

* `claims`: every skill stat the coverage map takes from these models, halved in the snapshot on a build that uses the skill, and the first number that moved.
* `notables`: the three passive stats that change these skills, set or changed on the build.
* `beside`: each skill beside the same build without it. `raised`: helpful stats raised in seven steps up to 160%, the scores at both ends. 5 of them change no
  score there because a maximum, the end of the fight or a used up Guard comes first.

A score is (dps, effective pool, hits, second of death, Life left, Energy Shield left, seconds of Mana) per size of the enemy's hit.

## Coverage

On the collection of main 143823f9, 28979 units:

| | modeled | declared | partial | missing |
|---|---|---|---|---|
| before | 12336 | 1382 | 4551 | 9399 |
| after | 12354 | 1402 | 4563 | 9349 |

52 units move, each with its run in `proof.json`. None falls: 17 go from missing to modeled, 19 to declared, 14 to partial, and 2 from partial to
modeled or declared. Partial because an assumption of the spec carries the number: Demon Form, Self Sacrifice, Barkskin, Sorcery Ward.

## The notables' stats

The client's stat descriptions, searched by stat id and by key word, say: Demonflame has no maximum (Mastered Darkness), the skill shows a maximum Demonflame of a
number (so the notable's stat is the maximum itself, not an addition), and the Sorcery Ward's barrier also takes Physical and Chaos damage of hits. The index of
the executable has no reader of the three stats, so the rule is the text's.

## Main against this change

* `check_client_score.py`: both record digests are the same, 28 of 45 and 27 of 45 ranked.
* The skill census: 2399 runs of every skill, stat set and weapon class. No number changes.
* 1356 runs with one buff skill each (two builds, `score` and `score_held_buffs`), against a full hit and a quarter of it. 21 change:
  * Demon Form (spell), Oaksworn Flame, Stone Ward and Self Sacrifice in `score_held_buffs`: more damage, or a later death.
  * Bastion of Light in `score_held_buffs`, Warmth and Sorcery Ward in both: Life, Energy Shield or a later death.
  * Siren's Scales in both: only the Mana sustain, which has the skill's whole drain now, 17.05 a second more.
* `check_held_buffs_score.py`: the 123 older rows are the same.
* `units.json` of the standard mode: only the pin and the digest change.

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

PoB rounds the Sorcery Ward up; the engine rounds as the client does (0x27dcc50). PoB asks for the number of Demonflames and takes the form as always on. The engine derives both.
