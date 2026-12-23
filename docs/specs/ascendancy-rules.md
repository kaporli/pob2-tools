# Ascendancy and keystone rules (#381)

One-off rules of ascendancy notables and keystones that change how another model works. Opt-in: `from_client(..., hashes={"ascendancy": <sha>})`
loads a `catalog.ascendancy_rules/1` snapshot, the rule id gains `+ascendancy`. Without it nothing changes. (`ascendancy.md` is another topic:
which ascendancy nodes a build may allocate.)

Code: `pob2opt/catalog/ascendancy_rules.py` (snapshot), `pob2opt/combat/ascendancy.py` (rules). Evidence, the list of every notable and
keystone stat with its status and owner, and the ablation run: `docs/evidence/ASCENDANCY-RULES/`.

## How it plugs in

`ClientScorer` builds one `ascendancy.Plan` per scored build from the client stats of its nodes, items, jewels and socketed augments. The plan
has no damage or survival model of its own:

| Model | What the plan gives it |
|---|---|
| hit (`damage_replay`) | extra rows, an addition to the base critical chance, inevitable critical hits, more multipliers |
| defence totals (`defences(asc=)`) | per armour piece, inherent attribute bonuses, base Life, pools from Life, resistances and their maxima |
| enemy hit and mitigation (`incoming`) | a changed enemy hit, and the caps, ratings and factors of `MitigatedDefences` |
| survival | `MitigatedDefences.order`, a `PoolOrder`: which pool pays first, and damage taken later |

Every stat the plan reads counts once as applied in the score's coverage; the rows it adds are marked `ascendancy:` and are not counted. A stat
whose condition does not hold (body armour grants without a Normal body armour) stays unread. `survival["ascendancy"]` lists the stats used, the numbers the rules made and,
under `assumptions`, each value taken because the build did not declare it.

## Each rule once

* A stat the stat lexicon also reads: when its condition holds or its count is known (declared, from the equipment counts #352, or the uptime
  score), the hit and the defences apply the row and the plan leaves that stat of that source out.
* Doubled attribute bonuses, the 50% limit on evading beside doubled armour, and Glancing Blows are not rules of this module: `combat/client_rules.py`
  and the block model (#407) apply them. With this opt-in the evade limit is read, because the doubled armour of the same node is.
* The pools stay the real ones. Only the hits-to-die count (`incoming.survival`) reads the `PoolOrder`. The timelines of flasks, leech, recovery (#398)
  and damage over time (#408) run on the real pools and read their own stats for bypass and Mana before Life, so no pool counts twice.
* Damage taken as another type: a source the opt-in defence stats (#316) already read is left to them.
* One side of a node is not scored alone: the bypass of node 33570 stays unread, because its Mana regeneration from Life has no reader.

## Sources

Build 27491293. "Exe" is the RVA of the code that reads the stat, found statically. "Text" is the client's stat description or keyword
popup: the wording gives the rule. For 15 of the stats the stat index of the executable (#374) has no reference: no code reads them by name;
the others marked text are read by code that only shows or tests them. `scripts/ascendancy_stat_reads.py` lists every stat with its index,
status and functions.

### Defence totals

| Rule | Source |
|---|---|
| Stats a Normal body armour grants (fire resistance, Strength, Life, critical damage taken, physical taken as fire, armour to elements and chaos) | exe 0x2aceb93 to 0x2acee9e, only while the body armour's rarity is Normal |
| Flat Armour of a node | exe 0x2729052 |
| Armour of the body armour, more | exe 0x272c571 |
| Evasion of helmet, gloves and boots doubled, of the body armour halved | exe 0x27278df, 0x272791b |
| Life from the Energy Shield of the body armour | exe 0x26457de |
| Energy Shield per X maximum Life, Mana per X maximum Life | exe 0x26486ee, 0x264a73e, whole points |
| Share of Life reserved by these nodes | exe 0x27f99ec: the shares of these nodes add up |
| Chaos resistance doubled | exe 0x2723523 |
| Fire resistance modifiers also to cold and lightning, at a share | exe 0x2720544 to 0x27206a6 |
| Maximum fire resistance modifiers also to cold and lightning | exe 0x271e7ed |
| Maximum resistance per X socketed supports of a colour | exe 0x271dfdc: whole division of the count |
| Elemental resistance per socketed augment that is not an Idol | exe 0x2723bc1 |
| Increased effect of the Focus | exe 0x264b310: added to the increases of Energy Shield, on the Focus alone (0x2648ee0) |
| Increased effect of Small Passives, of rings and amulets | text, not read by name |
| Increased effect of the jewel in the node's socket | text; read at 0x22c62a0 |

### The enemy hit

| Rule | Source |
|---|---|
| Armour counts twice; physical reduction at most 50% | exe 0x27da1c7, 0x27da247 |
| Evasion also reduces physical damage; elemental damage reduced from Evasion | exe 0x27581a1, 0x2821285: the armour formula with the rating |
| Current Energy Shield as Armour | exe 0x2758500 |
| Accuracy of enemies falls with distance | exe 0x2314f7e: nothing to 2 m, 90% less at 12 m |
| Damage taken is unlucky; critical chance against you is unlucky | exe 0x277bed9 for damage, 0x27ac690 tests the other; "Unlucky" popup: rolled twice, the worse result used |
| Damage of one type taken as another | text and the existing `taken_as` model |
| Elemental damage taken per matching Adaptation | exe 0x2774689: one factor of value x count; maximum exe 0x272d9c0; "Adaptation" popup |
| Jade | exe 0x273a210: percent x stacks joins the other additional physical damage reduction; "Jade" popup |
| Critical damage bonus against you: Pain Attunement, no bonus while red supports are the most | popup and text; the latter tested at 0x27ac690 |

### Pools and time

| Rule | Source |
|---|---|
| Damage taken from Mana before Life, for all or only elemental damage | exe 0x2780ce1, 0x2780845 |
| Damage taken from Mana while Mana is higher than Life | text |
| Damage bypasses Energy Shield; Life cannot change while there is Energy Shield | text; exe 0x281e2ab |
| Less damage taken now, a share of the hit 4 s later | exe 0x277083c for the less; text for the rest |
| A share of Life loss spread over 4 s | text |

### The hit

| Rule | Source |
|---|---|
| Damage, skill speed and critical chance per linked support of a colour | text; colour from `SkillGems.GemColour`, which agrees with the requirement columns |
| Physical damage from the accuracy of the weapon | exe 0x2674174 |
| Critical chance from hit chance above 100% | exe 0x2744cf5: (hit chance - 100) x the stat is added to the base chance, so increases apply |
| Base critical chance of spells replaced | exe 0x2741b25 |
| Hits always end up critical, with less bonus per failed roll | "InevitableCriticalHits" popup; tested at 0x27449d0, off when a hit cannot crit or be rerolled |
| Physical damage is lucky | text, "Lucky" popup |
| Tailwind on skill use, Arcane Surge always on | popups; exe 0x2643016 for Arcane Surge |
| More damage as the target loses Concentration | text of the three stats |
| Pain Attunement, Wildsurge Incantation | popups; exe 0x2769b70 (20%) |

## Model choices

1. A body armour is Normal when the item says `"rarity": "Normal"`, or has no `rarity` and no modifiers.
2. An increased effect adds `trunc(v x (100 + p) / 100) - v` to each whole number stat. Flags and more multipliers are not scaled.
3. Current Energy Shield as Armour uses the mean over the whole pool: it falls evenly to 0 and is 0 while Life, and Mana taken before it, is lost.
4. A Mana share is weighted by the damage types of the enemy hit after mitigation. Mana while it is higher than Life: both pools are empty at
   death, so they add up. If the Mana model of a keystone already takes damage from Mana, these rules stay out.
5. Bypassing damage that would kill first limits the Energy Shield that counts. With "Life cannot change while you have Energy Shield" the
   bypassing share is lost, and the hit that empties the shield does not reach Life.
6. Damage later is a constant rate, not single hits: `t (1 - share) + max(t - 4, 0) share`. The spread form uses the matching ramp, for
   the Life part of the pool only: Energy Shield is not Life.
   The share of the 4 s delay is of the full hit, before the "less". Recovery timelines do not know the delay.
7. Jade: `Build.counts["Jade"]` declares the stacks. Without it they are at their maximum and the score says so: Jade builds up once a second and
   its popup names no loss on hit. Its build up time is not in the score.
8. Adaptations are at their steady state for the type the enemy deals most of: the mean count, hits landed per second x their duration, up to the
   maximum. More hits give more Adaptations, so a higher chance to evade can lower the time to death of a build that lives by them. That is the rule.
9. Tailwind is the mean number of whole stacks between two enemy hits that land, rounded down (a floor); it gives skill speed and Evasion. Its movement
   speed and its deflection part, and the Mana regeneration of Arcane Surge, are not read, so both stats are partial.
10. Unlucky damage uses the damage spread of monsters, 20% either side of the mean for most `MonsterTypes`: the mean falls to 0.9333.
    Unlucky critical chance is p squared. Lucky physical damage is the mean of the higher of two rolls of a uniform range.
11. Concentration: `Build.counts["Hits to Kill"]` declares how many equal hits kill the target; without it the stats are not read. Each hit is raised by
    the Concentration the hits before it removed, so one hit gains nothing. With 30% of maximum Life as Concentration and 40% more damage at zero
    two hits gain 20%. The build keeps hitting, so Concentration never comes back.
12. Inevitable critical hits: chance 100%, bonus x p / (1 - (1 - p) q), q = 1 - the less per failed roll.
13. Supports socketed in other skills are unknown to a one skill score. `Build.counts["Red Support Gem Socketed"]` (Green, Blue) declares them;
    else only the skill's own supports count.
14. Enemy accuracy falls only with a declared `Build.distance`. Pain Attunement's damage (20% in the popup and at exe
    0x2769b70) needs a declared Low Life condition and takes the enemy to hit at least every 8 s; its critical damage part is always on.
15. The node that lets the Bonded lines of augments apply is read by the opt-in socketables path, not by a plan.

16. Rules for damage taken that also cover damage over time (bypass, less elemental damage taken, Adaptations, the less of the Chronomancer, Life
    that cannot change, spread Life loss) are read for hits only. They are partial, also where #408 reads the other half: no score reads both.

## Open points

* Reserved Life of these nodes multiplies with the reservation of auras. Unverified.
* With "Life cannot change while you have Energy Shield" the bypassing share is lost, so the pool grows without limit up to 99% and drops back at 100%.
* Inevitable critical hits: that the less per failed roll compounds is read from the popup. Unverified in the executable.
* The audit wears every item mod on a ring, also the mods of unique items.

## Not modeled

Each is listed with its owner in `docs/evidence/ASCENDANCY-RULES/units.md`. Open in this family: stone skin stacks, the kill threshold of Pitiless Killer,
Decimating Strike, spells that sacrifice Energy Shield (their cost against recovery), Arcane Surge effect from missing Mana, the return of
Concentration, Rage maximum and cost. Mana from maximum Life is partial: Mana changes a score only when damage is taken from it.
