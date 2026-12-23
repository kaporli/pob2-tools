# Hits taken by state and kind, and Thorns (#316)

Opt-in: `ClientScorer.score_hit_taken(build, enemy)`. Code: `combat/hit_taken.py`, `combat/thorns.py`, `evaluation/hit_taken_score.py`.
`score()` does not change. The enemy profile's hit gives the kind with `incoming.sourced(hit, "strike")`; without a kind, stats that name one are
skipped and listed. The stats are read from nodes, item mods, jewels and socketed cores
(Bonded lines behind their gate).

## Damage taken

| Rule | Source |
|---|---|
| Armour share per type: a sum with no maximum; the armour times the share meets the hit | 0x27d73f0, 0x27d7500, 0x27d7610, 0x27d7a70, 0x27d7740, 0x2758bd0 |
| Additional physical damage reduction adds to the armour reduction under one maximum | 0x273a210, 0x2b94cd0 |
| Increased damage taken: one sum per type | 0x276ec80, 0x2772580, 0x2773350, 0x2773e60, 0x2774bd0, 0x2775a80, 0x2776350 |
| More damage taken: a product, each factor at least 0 | 0x276fb00, 0x2771bd0, 0x2773a30 |
| Declared by the build (`Build.conditions`, `Build.counts`): moving, stationary, Cursed, Shapeshifted, Totem, flask effect, Herald of Purity; Rage and charge counts | the same functions |
| Damage taken as | 0x27ba760 to 0x27bb910, 0x2781830, 0x26e8c80 |
| Critical damage bonus of hits against you: percent of the enemy's bonus | 0x2707fb0 |
| Energy Shield bypass: 0 to 100, more below half Energy Shield | 0x2791bb0, 0x27920a0, 0x2792300 to 0x2792820 |
| Resistance terms, no resistance | 0x2721610, 0x271f1b0, 0x271f8f0, 0x2723420 |
| Low Life 35%, Recently 4 s, Savage Hit 15%, Runic Influx | KeywordPopups |

The hits are counted one by one, with equal hits taken together: Low Life starts when Life is at most 35% of the maximum, full Energy Shield
holds until the first hit that takes some, "not hit Recently" holds for the first hit and then for the share of hits whose past 4 seconds were
all evaded. With none of these stats every hit is counted, as one hit at a time gives (tested on random pools).
The community search takes hits in batches and counts too few: 8.714 hits on a live build where this count gives 9.268 (6.4% more), and up to 13% too
few on random pools. In the review of #416, 12% of 3000 pools differed by over 5%. `score()` keeps its search (#388).

## Thorns

| Rule | Source |
|---|---|
| Base damage per type, with the shares of maximum Life and Mana | 0x267e0b0 to 0x267ee20 |
| (base + added) x (1 + increased of the type, of Thorns, of hits, of all) , rounded half away from zero | 0x26a4b00 to 0x26aac30, 0x26c8f20 |
| Critical chance and bonus | 0x27430f0, 0x274bb70, 0x274cf00 |
| Chance on hit: every hit, and melee attack hits | 0x282c5a0 |
| Hit damage, not attack or spell; answers Melee Attack hits, or all hits with the stat | KeywordPopups Thorns, RetaliateAgainstAll |

The dps is the community's plus: enemy hits that land per second x one Thorns hit, plus the player's hits x the chance to deal it.

## Model choices

* Order of one hit: critical strikes, damage taken as, armour, resistance, flat damage taken, increased and more, block and deflection. The
  client's order is server side; only the panel estimates (0x2758640, 0x2758bd0) are in the executable.
* Flat damage taken counts after mitigation, only on a type the hit deals, and never below 0.
* The armour reduction is rounded to a whole percent as in `incoming` (the client's helper does not round).
* Random element: a third to each element.
* Runic Influx: the mean of its cycle, 25% less damage from hits.
* "Melee" is a hit of kind `strike`. `other_attack` is not counted as melee.
* Thorns cannot be evaded by the enemy and meet its armour and resistances. A blocked or deflected hit still causes Thorns; an evaded one does not, so
  more evasion lowers the Thorns dps while it raises the hits survived.
* Flat damage returned to melee attackers is not scaled and has no critical strikes.
* The hits are counted without recovery between them. `survives` keeps the community's answer, which knows the recovery, only when the build takes at
  least as many hits as without these stats.

## With the other defence models

Each rule counts once, whichever options are on.

| Rule | Who applies it |
|---|---|
| Evade cap, unlucky or lucky evade and deflect | `combat.client_rules`, read from the pools |
| Damage taken, taken as, physical reduction, armour shares | this model, from the stats; what `defence_stats=True` put in the pools from the same stats is taken out |
| Doubled armour, evasion and Energy Shield as armour, the 50% physical cap, Jade, adaptations | `combat.ascendancy`, read from the pools |
| Grants of the body armour (damage taken as fire, armour shares, critical bonus) | `combat.ascendancy` gives the number, it adds to the stat it grants |
| Energy Shield bypass | this model |
| Eternal Life, Mana before Life, Mana while higher | the ascendancy pool order, counted hit by hit |
| Delayed and spread damage | the ascendancy pool order, on the time to death |
| Flask and charm resistances, reduction and armour | `combat.flasks`, read from the pools |
| Block and deflection | `defence_stats=True`, as an expected share of each hit. `score_block` is a score of its own |
| Damage over time taken | `score_dot_taken` |
| "Fire and Lightning", "Cold and Lightning" Resistances | rows of the round 3 stat lexicon, so `score()` reads them |

A damage taken row of a source that is no stat of the build (an aura) is refused.

## Stats without a reader in the executable

`docs/evidence/DEFENCE3/README.md` holds the search. Their text alone gives the rule.
