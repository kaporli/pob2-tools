# Heralds, Surges, storms and explosions fed by an amount (#329, opt-in)

An extension of `triggered-skills.md`: the same `evaluation.triggered_score.score_triggered`, the same cooldown and hit rules. The default score and
its digest do not change. Code: `combat/event_rules.py` (rules), `evaluation/event_score.py` (what needs the scorer), `catalog/event_effects.py`
(snapshot `catalog.event_effects/1`: the heralds, the companions of a released skill, secondary base damage). `event_effects.joined(triggered, events)` puts
both snapshots in one, which is the only thing a caller has to pass. Tests: `tests/unit/test_event_triggers.py`. Evidence: `docs/evidence/TRIGGERED/README.md`.

## What is scored

| Skill | One event | Damage | Client source |
|---|---|---|---|
| Herald of Ice (and the unique's) | a kill of a Frozen enemy by a non-Herald Attack | stat set 2, weapon | description, Shatter popup |
| Herald of Thunder (and the unique's) | a kill of a Shocked enemy by a non-Herald Attack readies the next N Attack Hits; each strikes its target | stat set 2, weapon | description, text of `herald_of_thunder_storm_max_hits` |
| Herald of Blood, Herald of the Royal Queen | a kill of an enemy with Blood Loss | own weapon range (Blood only) plus a percent of the Blood Loss | description, stat text |
| Herald of Ash (and the unique's) | a kill by a non-Herald Attack whose Overkill is at least 20% of the enemy's maximum Life (declared share) | an Ignite as of an unscalable fire hit of a percent of the Overkill | description, stat texts |
| Elemental, Chaotic and Gemini Surge | a projectile of a non-Melee Projectile Attack that takes a Surge | stat set of the type | description; 0x1d07710 (random type by count, random projectile), 0x1d10000 (limit per use) |
| Byrnaba's tornados | every 6 s, less with recovery | spell, every 200 ms for 6 s, 29 times | texts; 0x27952e0, 0x1e548b0, 0x1e55220 |
| Decompose (Corpsewade), Release Toxins | every 12 units travelled; a Trap that triggers. Only the clouds a Detonator sets off | stat set 2 | texts, descriptions |
| Fiery Death, Plague Burst, Tawhoa's Vengeance, Battershout | death of an Ignited or Poisoned enemy, of a Totem, a Warcry that consumes broken Armour | base damage as a percent of the amount | stat texts |
| Haemocrystals, Bloodmoon Crystals | a hit on a Bleeding (and Frozen) target | a percent of the Bleeding damage left | stat texts |
| Frozen Spite | a kill of a Frozen enemy | a percent of its Life | stat texts |
| Soulbreaker | an enemy's Energy Shield broken (`energy_shield_broken`) | a percent of that Energy Shield | stat texts |
| Splintering Ice, Spell and Attack | an Ice Crystal lost N Life (`crystal_life_lost`, Life per second) | spell or weapon | stat text |

The heralds' stats have no reader in the executable by name: the texts and ids are the source.

## Inputs (`TriggeredScenario`)

* `events`: the kill rate (or `derive_kills`) and, per second, `trap`, `armour_break`, `totem_death`, `units_travelled`, `reload`, `energy_shield_broken`, `crystal_life_lost`, `charge_spent` (else the sum of
  the three charge types).
* `amounts`, each the mean over the events that count: `overkill`, `blood_loss`, `corpse_life`, `totem_life`, `plague`, `armour_broken`, `bleed_left`, `enemy_energy_shield`.
  `projectiles` a use fires, for a Surge; without it the delivery model counts them.
* `state_uptime`: Frozen, Shocked, Ignited, Bleeding and Poisoned come from the source's own models for the scored target unless declared. `detonated` (the share
  of clouds a Detonator hits) has no model and must be declared, and so must `overkilled`, the share of the kills whose Overkill reaches the threshold of Herald of Ash.
  `overkill` is the mean over those kills only. With `monster_life` declared too, a mean under the threshold is refused.

A missing input leaves that skill out: `TriggeredScore.reasons` names it, and the source and the other skills keep their score.

## Spirit

In the standard mode a listed skill that reserves Spirit is held to the Spirit model (`spirit-reservation.md`): the Heralds, Arctic Armour, Briarpatch, Spirits of Solerai and Wind
Dancer. The reservations of all listed ones are added to those of the build. Over the pool, each of them is refused with the reason of that model; the other listed skills keep their number.
Harbinger of Madness, Flamewalker, Radiance, Frostflame, Chargedflame and the Heralds of items have a reservation type and no amount in the data read here: a note of the result says it is not checked.

## Model choices

1. The scored target stands near the enemy that dies, so the explosion hits it. Which kills are Frozen, Shocked, Ignited or Poisoned is the uptime on the scored target.
   A Unique is rarely Frozen, so declare `state_uptime` for a fight with weaker enemies around it.
2. Herald of Thunder: a new kill readies N hits again and does not add to those left (**inferred**: nothing in the client shows a stack). With k kills and h landed
   hits per second the rate is h x (1 - exp(-k x N / h)): never more than the hits.
3. "Unscalable" damage takes no modifier of the build and does not crit (**inferred**). The target's armour applies to it on its own, not on the sum with the rest of the
   hit, which is a lower bound.
4. Herald of Ash's Ignite always applies, does not crit, and takes the build's Ignite modifiers. Fire and other damage modifiers do not scale it: the client text calls
   the damage behind it unscalable. No code reads the stat (index search by id). Several hits of one trigger add nothing. It counts with the other Ignites of triggered skills: only the strongest.
5. A use takes one Surge per projectile, or up to the skill's limit (one for Gemini Surge, 0x1d10000), and the client deals them out to the projectiles at random (0x1d07710).
   One projectile of a use lands on the target (**inferred**). With n projectiles that carry k Surges, a blast hits it k / n of the time, for all three Surges. More projectiles
   than Surges therefore lower the score. Types are as frequent as their supply. What the limit on stored Surges loses in a burst is not counted. The chance not to consume is
   rolled once a use. "Triggered a Skill Recently" counts the blasts on the target only, a lower bound.
6. The scored target stays in a tornado for all its hits (**inferred**; a note of the result says so). The client lets it chase for the first second only, so a moving target takes
   fewer. It checks the end of the tornado before the next hit (0x1e548b0), so 6 s at 200 ms are 29 hits.
7. Several crystals, projectiles or fragments of one trigger count as one hit, as in `triggered-skills.md`.
8. The heralds lack the client type Triggered, so their explosions do not count for "Triggered a Skill Recently". The client's own counter is set by the server.
9. More attack speed can lower the crystals. They have a cooldown and one stored use, and the hits that could trigger them come at whole uses of the source: a hit that
   lands while they recover is lost, and the next trigger waits for the first use after the cooldown (`triggered-skills.md`, choice 2). When a faster use just misses
   the end of the cooldown, one more use passes before the trigger. Haemocrystals from Ice Strike: 436 dps at 180% attack speed, 350 at 200%, 437 at 250%. In the
   standard mode, with the three steps of Ice Strike, the drop lies between 125% (369) and 130% (236). Every triggered skill with one use and a cooldown has these steps. The score does not
   slow the source down to avoid them.
10. Supports of a triggered skill are refused when unknown, listed twice or of other skill types. On damage outside the hit model (Herald of Ash, unscalable damage alone) the stats of
   the others are named as not covered yet.

## Not covered yet

* Two weapons (`Build.hands`), a charge method or a totem as the source: the whole triggered score is refused, the source's own score stays.
* Modifiers of a herald by name (`herald_of_ice_damage_+%` and the like, crit and area passives of heralds) and herald buffs. The index finds no reader for the damage ones;
  `herald_of_ash_burning_damage_+%_final` has one (0x26d0c10) and is on no skill of this dump.
* Named in the notes of a scored skill: the Bleeding bonus of Herald of Blood, the Poison of both clouds, the base crit chance of Plague Burst and Battershout, Plague Burst's cap and
  growing area, more than one crystal on the target, the Royal Queen's quality.
* Delivery to a layout: skills with only unscalable damage and Herald of Ash hit the primary target only, with a note; Elemental and Gemini Surge and the two clouds have no radius
  in the delivery model for the stat set that deals the damage.
* Herald of Plague (spreads Poison) and Herald of Chayula have no event model. Bone Shrapnel: the percent of the slain enemy's Life was not found in its stat sets, its support or the dump's stat names (searched: shrapnel, pinned enemy). Ice Fragments of the Wolf attack.
* Energy gems with an unsettled unit (Melee Kill, Melee Stun, Damage Taken, When Stunned), Cast on Death, Feral and Dark Invocation: `trigger-skills.md`.
