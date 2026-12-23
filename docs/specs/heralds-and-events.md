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
| Herald of Ash (and the unique's) | a kill by a non-Herald Attack whose Overkill is at least 20% of the enemy's maximum Life | an Ignite as of a fire hit of a percent of the Overkill | description, stat texts |
| Elemental, Chaotic and Gemini Surge | a projectile of a non-Melee Projectile Attack that takes a Surge | stat set of the type | description; 0x1d07710 (random type by count), 0x1d10000 (one per use) |
| Byrnaba's tornados | every 6 s, less with recovery | spell, every 200 ms for 6 s | texts; 0x27952e0, 0x1e548b0, 0x1e55220 |
| Decompose (Corpsewade), Release Toxins | every 12 units travelled; a Trap that triggers. Only the clouds a Detonator sets off | stat set 2 | texts, descriptions |
| Fiery Death, Plague Burst, Tawhoa's Vengeance, Battershout | death of an Ignited or Poisoned enemy, of a Totem, a Warcry that consumes broken Armour | base damage as a percent of the amount | stat texts |
| Haemocrystals, Bloodmoon Crystals | a hit on a Bleeding (and Frozen) target | a percent of the Bleeding damage left | stat texts |

The heralds' stats have no reader in the executable by name: the texts and ids are the source.

## Inputs (`TriggeredScenario`)

* `events`: the kill rate (or `derive_kills`) and, per second, `trap`, `armour_break`, `totem_death`, `units_travelled`, `reload`, `charge_spent` (else the sum of
  the three charge types).
* `amounts`, each the mean over the events that count: `overkill` and `monster_life`, `blood_loss`, `corpse_life`, `totem_life`, `plague`, `armour_broken`, `bleed_left`.
  `projectiles` a use fires, for a Surge; without it the delivery model counts them.
* `state_uptime`: Frozen, Shocked, Ignited, Bleeding and Poisoned come from the source's own models for the scored target unless declared. `detonated` (the share
  of clouds a Detonator hits) has no model and must be declared.

A missing input leaves that skill out: `TriggeredScore.reasons` names it, and the source and the other skills keep their score.

## Model choices

1. The scored target stands near the enemy that dies, so the explosion hits it. Which kills are Frozen, Shocked, Ignited or Poisoned is the uptime on the scored target.
   A Unique is rarely Frozen, so declare `state_uptime` for a fight with weaker enemies around it.
2. Herald of Thunder: a new kill readies N hits again and does not add to those left (**inferred**: nothing in the client shows a stack). With k kills and h landed
   hits per second the rate is h x (1 - exp(-k x N / h)): never more than the hits.
3. "Unscalable" damage takes no modifier of the build and does not crit (**inferred**). The target's armour applies to it on its own, not on the sum with the rest of the
   hit, which is a lower bound.
4. Herald of Ash's Ignite always applies, does not crit, and takes the build's Ignite modifiers. It counts with the other Ignites of triggered skills: only the strongest.
5. A use takes one Surge per projectile and one projectile lands on the target, so more projectiles spend Surges faster and can lower the score. Types are as frequent as their
   supply. What the limit on stored Surges loses in a burst is not counted. The chance not to consume is rolled once a use.
6. The scored target stays in a tornado for all its hits. The client lets it chase for the first second only, so a moving target takes fewer.
7. Several crystals, projectiles or fragments of one trigger count as one hit, as in `triggered-skills.md`.

## Not covered yet

* Two weapons (`Build.hands`), a charge method or a totem as the source: the whole triggered score is refused, the source's own score stays.
* Modifiers of a herald by name (`herald_of_ice_damage_+%` and the like, crit and area passives of heralds) and herald buffs. The index finds no reader for the damage ones;
  `herald_of_ash_burning_damage_+%_final` has one (0x26d0c10) and is on no skill of this dump.
* Named in the notes of a scored skill: the Bleeding bonus of Herald of Blood, the Poison of both clouds, the base crit chance of Plague Burst and Battershout, Plague Burst's cap and
  growing area, more than one crystal on the target, the Royal Queen's quality.
* Delivery to a layout: skills with only unscalable damage and Herald of Ash hit the primary target only; Elemental and Gemini Surge and the two clouds have no radius
  in the delivery model for the stat set that deals the damage.
* Herald of Plague (spreads Poison) and Herald of Chayula have no event model. Bone Shrapnel: the percent of the slain enemy's Life was not found in its stat sets, its support or the dump's stat names (searched: shrapnel, pinned enemy). Ice Fragments of the Wolf attack.
* Energy gems with an unsettled unit (Melee Kill, Melee Stun, Damage Taken, When Stunned), Cast on Death, Feral and Dark Invocation: `trigger-skills.md`.
