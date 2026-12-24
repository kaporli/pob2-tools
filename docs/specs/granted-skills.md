# Skills another skill of the build releases (#329)

`triggered-skills.md` covers skills an item, a passive or a support triggers. This page covers 27 more: companions an active gem releases, skills the client does
not type as Triggered, and skills whose damage is stored first. They are in the standard mode: `score_triggered(scorer, None, source, skills, enemy, scenario)`.
Code: `catalog/granted_effects.py` (snapshot `catalog.granted_effects/1`), `combat/granted_rules.py` (rules), `evaluation/granted_score.py` (what needs the
scorer). Tests: `tests/unit/test_granted_skills.py`. Evidence: `docs/evidence/TRIGGERED/README.md`.

`ClientScorer.score` does not change. Cooldowns, stored uses, hits, ailments, delivery and refusals are those of `triggered-skills.md`.

## What is scored

A share is the part of the time or of the events that counts. "1/2" is a named default, not a client value.

| Skill | One release | Share (`state_uptime`) | Damage |
|---|---|---|---|
| Apocalypse: Fire, Lightning | every 750 ms, less with frequency (0x27c1420), one of three elemental skills | `apocalypse` 1/2, and 1/3 for the pick | Fire: one hit. Lightning: a hit per pulse (0x1e3a430) and a final strike |
| Walking Calamity | the large meteor: every Nth of the small ones | `walking_calamity` 1/2 | stat set 2 |
| Blessing of Lunaris | a hit of a Cold Spell | `blessing_of_lunaris`: duration over cooldown | spell |
| Lunar Blessing (Wolf) | a hit of a Wolf Melee Attack | `lunar_blessing`: duration over cooldown, longer with declared `rage` | weapon |
| Charged Staff, Slicing Winds | a use of another Attack | `charged_staff`, `slicing_winds` 1/2 | weapon |
| Staggering Palm | a hit of another Attack | `staggering_palm` 1/2 | weapon |
| Shattering Palm | a coating of ice, at most as many as the source's dps can shatter | - | weapon |
| Shadow Assault | every third use, one stab per Shade (`shades`, default 1) | - | weapon |
| Blood Moon and Shard of Winter fragments | `cold_infusion_consumed`, at most the use rate of the source | - | spell |
| Blade Pillars | a use of Earthrend or Blade Plunge; of Rain of Steel | - | weapon, stat set 1 |
| Frostflame | every 0.5 s of an Ignite on the target | `ignited`, or the Ignite model | spell |
| Arctic Armour | an enemy Melee hit that finds a stage | `melee_hits_taken` 1/2, or the declared kind of enemy hit | spell |
| Arctic Tomb | an enemy hit that finds a stage | - | the stages spent x damage per stage (0x27cd890, 0x26703b0) |
| Harbinger of Madness | a Melee hit on a Rare or Unique enemy (the client gives a limit in time for kills only) | - | secondary Physical, more per Power of the enemy (5 and 20) |
| Serpent Bearer | `sprint_end` | - | declared `venom`, at most what the skill stores |
| Briarpatch | a Spell used, once per 8 s | - | declared `briarpatch_stored`, at most what the skill stores (0x26bf9c0) |
| Spirits of Solerai, Spirit of Ngamahu | the spirits that exist, each casts once per cast time | Ngamahu: `ancestral_boost` 1/2 | spell |
| Living Lightning (2) | bolts of the creatures a Lightning hit makes, held to their limit | - | spell |
| Flamewalker, Radiance | the target stands in it: an Ignite, no hit | `on_ignited_ground`, `in_radiance` 1/2 | Ignite as of the skill's fire damage |
| Burning Runes | `runic_inscription` | - | Ignite as of a percent of maximum Mana |

With rows of their own in `combat/event_rules.py` (`heralds-and-events.md`): Soulbreaker, Frozen Spite, Splintering Ice.
Damage over time only, through `score_dot(dot_skills=...)`: Wasting Hex and Creeping Chill. A stat their stat set holds twice counts as the sum, as the client adds repeated stats (0x2b74d50).

The same addition holds between stat sets: a later set of a skill adds its spell damage to that of the first, unless it ignores the stat. Crash Lightning's final strike has
the damage of both sets. Damage that is neither a weapon's nor a spell's own range takes no Attack damage multiplier (0x26c4b30).

## Model choices

1. What the build does not state is a named input. An event or an amount has to be declared (a missing one leaves the skill out and says so). A share has a default, and a note of the result names it.
2. The time the player spends on the skill that gives the buff is not taken off the source. The note says "not covered yet".
3. One of several projectiles, beams, fragments or blades of a release hits the target.
4. A release with a cooldown waits for the cooldown and then the mean time to the next event (Poisson). At a fixed pace a faster build would lose releases at some speeds; how the uses fall
   against the cooldown is not known.
5. **Inferred**: the client does not say how fast a spirit or a Living Lightning acts. One cast per cast time of its spell.
6. **Inferred**: Apocalypse picks its three skills equally often. The third, a hailstorm, is not covered yet (below).
   Numbers that rest on 5 or 6, or on where a large meteor falls, are `partial` in the coverage map.
7. An Ignite from a place the target stands in is always up for the declared share, does not crit, and takes the build's damage and Ignite modifiers (**inferred**). Only the strongest Ignite of the triggered skills counts.
8. Harbinger of Madness: only the apparition of a hit on the scored enemy. Those of killed enemies are not covered yet.

These numbers can be too high as well as too low: a declared share, a beam that misses or a target that walks away lowers them. None is a bound.

## Not covered yet

`score_triggered` gives these reasons (`granted_rules.MISSING`, `triggered.REFUSED`).

| Skill | What is missing |
|---|---|
| Walking Calamity, Lunar Blessing (Wolf) | the rule is there; the weapon requirement of a Talisman form is not read |
| Apocalypse: the hailstorm | its chunks fall at random points of the area, one every 50 to 300 ms (0x1e39150): how many hit one target is not modeled |
| Bone Shrapnel, Lightning Detonate Dead | the percent of the corpse's Life is not in the stat sets, the support or the stat names of the dump |
| Fulmination | it hits other Shocked enemies near the target: needs a declared layout with their states |
| Quillburst, Runic Tempering | Thorns damage: Quillburst cannot hit its source, the plate timing of Runic Tempering is not read |
| Iron Ward, Plague Bearer | the nova needs the damage stored by the buff, and its use takes time off the source |
| Seismic Cry, Arctic Howl | the player uses them: their hit takes time off the source |
| Chayula: body swap, grasp | used by the player; what the clone and the hand do is not read |
| Bitter Dead | its explosion (stat set 2); its damage over time is scored |
| Soulforged Arrows | a reservation that stores arrows for Bow skills from sacrificed Energy Shield: no buff rule. The client marks its gem unused, a unique's modifier still grants it |
| Mana Flare, the second | a use at full Mana triggers it: how often Mana is full is not modeled |

No damage of their own: Charged Mark, Heart of Ice, Hydra, Decaying Hex. No Wind skill a player uses is a Spell, so
the Spell version of Fan the Flames has nothing to support.

Not obtainable, by the gem tables: Red Queen's Visage, Caustic Cloud, From the Grave and Titanic Arrows (the client marks the item unused), Frozen Vortex, Hoarfrost and Atziri's Call (it marks the skill or the support's text unused), Playtest Spell (playtest progression), Freezing Word (no gem
holds it). Unverified: whether a player can get the support of the second Mana Flare. No uncut gem makes it, and it has no mark.
