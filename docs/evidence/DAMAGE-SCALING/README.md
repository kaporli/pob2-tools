# Flat added damage (#402)

Client build 27491293. Question: 428 open units said `no consumer for <Type>Min/Max`. Does the hit read them?

Yes. The lexicon marks these rows, but typed-hit/6 and later adds them to the base (`modifiers._flat_consumed`). The coverage map stopped
at the mark. It now asks the hit.

## The client's rule

| What | Function |
|---|---|
| added damage of a hand: attack, spell-and-attack and global sources add up | `0x2674a50` and siblings |
| added damage of a spell: spell, spell-and-attack and global sources | `0x266f3e0` and siblings |
| global sources, per charge and "blocked Recently" included | `0x266af80` and siblings |
| (added x added-damage multiplier + base) x increased x more | `0x2690c10`, `0x267fd50` and siblings |
| the added-damage multiplier | `0x26aceb0` |

The added-damage multiplier is 1 for a player hit in this build. Searched in the dump for its three player inputs
(`added_damage_+%_final`, `active_skill_added_damage_+%_final`, `active_skill_gem_added_damage_effectiveness_+%_final`): each has its
`Stats` row, the first two a description, and no other table row grants one. The executable only reads them, in `0x26aceb0`.
The gem level multiplier of an attack scales base and added damage (see #388).

## Check

`python scripts/check_flat_added_score.py --install <game> --tools <tools> --json flat-added.json` scores real carriers with
`ClientScorer.score` and compares with the hand rule in the head of the script. Result in `flat-added.json`: 3762 comparisons, 0 differ.

* 32 stats, every mod, passive node and socketed core that carries one, at both ends of each roll. An attack stat never moves a spell, a spell
  stat never an attack.
* All 161 skills that score at level 1 on a bare build (108 attacks, 53 spells) with each stat pair.
* The added type: an enemy with 50% resistance to it halves the added part only.
* Dual wield: both hands get it.
* 32 stats with a condition (charges, attributes, ailments on the enemy, block, shield): declared, not declared and by `score_uptime`.

## Two stats the lexicon misread

`spell_and_attack_*_added_cold_damage` became a spell row with a condition nobody can meet, and `spell_*_added_cold_damage_per_power_charge` was refused.
Both have rows in the opt-in lexicon now (`stat_lexicon_r3.json`, keyed by a hash of the client text). The default lexicon is unchanged and still
leaves them out.

## Not modeled

* A unique jewel with flat damage (2 units): the hit refuses unique jewels (#380). `partial`.
* Conditions nothing evaluates (136 units, now `conditional`): allies in presence and minions (#389), unarmed, counterattacks, Bestial Minion, Avian's Might,
  block chance per 1%, Shocked enemies killed Recently.
* Skills the hit refuses for another reason (Crossbow, Talisman and unarmed attacks among them) do not get any modifier. As for every other modifier of the
  map, that is counted on the skill, not on the stat.
* The explosion of `score_dreamers_wrath` takes no flat damage, by its own rule (`docs/specs/dreamers-wrath.md`).
