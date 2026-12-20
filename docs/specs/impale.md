# Impale with extraction (#314, opt-in)

Hits Impale a target, later Attack Hits extract the stored damage. Opt-in and outside the plain score: `ClientScorer.score` and every
pinned digest are unchanged; `evaluation.impale_score.score_impale` reports the Impale result next to the plain `Score`. Parent
#80, #23. The older stacking Impale of the legacy reference is not a model for this: extraction has no reference there, so
everything below is from client text, with each choice stated.

## What is client data

| Item | Source |
|---|---|
| Stored share 30%, at most 20 Impales | GameConstants `ImpalePercentage` 30/100, `ImpaleMaximumStacks` 20; popup `Impale` |
| Extraction: Attack Hits, one Impale per Hit, strongest first, added to the pre-mitigation damage as unscalable Physical | popup `Impale` |
| "Hits that can inflict Impale cannot Extract Impale" | popup `Impale` |
| Poison eruption 20% of stored, Physical | `PoisonImpaleAoEDamagePercentage` 20/100; popup `Impale` |
| Spectral (Chaos, explosion 60%), Electrified (Lightning, explosion 40%), radius 1.5 m | `SpectralImpaleAoEDamagePercentage`, `ElectrifiedImpaleAoEDamagePercentage`, `BaseImpaleAOERadius` 15 (tenths of a metre); popups |
| Surpassing chance (215% is twice, then 15%) | popup `Surpassing` |
| 1 Darkness per Impale inflicted on an Engulfed target | `DarknessPerInflictedImpaleOnEngulfedInDarknessEnemies` 1; popup `EngulfedInDarkness` |
| Darkness cap 50 a second | `MaximumDarknessPerSecondFromImpale` 5000, read in hundredths: the popup says "up to 50 times per second". Inference |
| Impale stat wording and the impale stats of each skill stat set (29 sets, e.g. Whirling Blades 1 Impale and 200% more magnitude, Ethereal Knives 100% more, Shrapnel Trap 150% more and 3 to 7 Impales by level) | `stat_descriptions.csd`, `GrantedEffectStatSets`, `GrantedEffectStatSetsPerLevel` |

`catalog/impale.py` (schema `catalog.impale/1`) checks each constant against the number in its popup and refuses a capture where they
differ. Steam build 27491293, digest `f14c873c0c80368f70cf45686ce8d11443481608029074d809dfca3a2d37cee3` (same on Python 3.10 and 3.12).
The snapshot is kept in `docs/evidence/P09-IMPALE/snapshot.json`.

The client has no base Impale duration (searched: GameConstants, BuffDefinitions `impaled_debuff` which has no stats, BuffTemplates,
popups, stat descriptions; `impale_lasts_X_ms_instead` is a stat with no wording and no base) and no Impale chance stat.

## Use

```python
snap = catalog.impale.load(catalog.impale.capture(install, tools), DIGEST)
out = impale_score.score_impale(scorer, build, enemy, impale.Scenario(window_s=60, duration_s=8), snap,
                                stat_set="WhirlingBladesPlayer", stats=extra_rows)
```

The skill's stats come from its stat set (default: the build's skill id) at the build's skill level. Node and item stats are read raw
(`mana_model.raw_stats`); `stats` adds rows of a support (for example `SupportExcisionPlayer` through `impale_score.skill_rows`).
`Scenario.sources` are declared companion `impale.Source` streams (a second skill that impales or extracts), as one skill never
extracts its own Impales. Output: extra damage per second over the window and over its last half, expected stacks, per source
Impales inflicted and extracted, explosion damage per other enemy, whole-number Impales per second for Darkness.

## Model choices

1. Expected values. A stack has a weight, the probability it exists. Extraction removes weight from the strongest stacks first (the
   client's order). This is the expected stack count, not a distribution of counts.
2. Application: a landed Hit that can impale does. The only chance is the hit chance (and the crit chance for
   `inflict_impale_X_times_on_critical_hit`). `Source.chance_pct` below 100 is a declared input.
3. Every Impale stores the full share of its Hit (five Impales store five stacks of that value). `inflict_impale_X_times_on_hit` and
   `local_hits_with_this_weapon_inflict_X_impales` add; `local_impaling_hits_impales_inflicted_+` adds when the Hit impales.
4. Stored value = 30% x Physical of the landed Hit before mitigation x (1 + sum of `impale_magnitude_+%` and the conditional ones
   that hold) x product of (1 + more). More stat: `active_skill_impale_magnitude_+%_final`, each a separate factor. The crit
   multiplier is part of the Hit's pre-mitigation damage and is averaged over the landed Hit's crit chance. Conditional increased
   stats: Spell, Two Handed and Pinned by scenario flags; "on non-impaled enemies" applies in proportion to the weight not held.
   Cold counts as Physical for the stored value with `cold_damage_can_impale`.
5. Extraction: one Impale, plus `extract_up_to_X_additional_impale_stacks_on_hit`, plus the surpassing chance as its expected value
   (1 + 2.15). `chance_to_extract_all_impale_stacks_instead_%` mixes "all" and the normal count. A Hit extracts only if it is an
   Attack (or a Spell with `spells_can_extract_impale`), cannot impale, and does not have `cannot_extract_impale`. With
   `critical_hits_cannot_extract_impale` the crit share of landed Hits does not extract.
6. Extracted damage is not scaled by the extractor's modifiers or crit multiplier. It is added before mitigation: Physical goes
   through armour together with the Hit's own Physical (marginal reduction), other types through resistance. The Hit's physical
   size for armour is its average before crit.
7. Cap: 20 plus `number_of_additional_maximum_impale_stacks`; at the cap the weakest stack is dropped, stored or new. The client does
   not say.
8. Duration is declared (`Scenario.duration_s`, None: until extracted). A stack expires that long after it is inflicted.
9. Spectral and Electrified swap the damage type and add an explosion of 60% and 40% of the extracted value to the target and to
   each other enemy in the radius (`Scenario.others`, assumed to mitigate like the target). Poison eruption (20%, Physical) when
   `Scenario.target_poisoned`. Explosions are mitigated as their own damage.
10. Time: Hits of a source are regular (hit k at k / rate) and sources are processed in the order given at equal times. The score adds
    the last half of the window to the plain dps, which leaves out the ramp-up; the whole-window value is reported too.
11. Darkness: Impales inflicted (before the cap) on an Engulfed target (`Scenario.engulfed`) are counted per second in whole numbers
    by cumulative rounding, at most 50 a second, 1 Darkness each. `impale.eclipse_events` makes `combat.eclipse` trace events; the
    Eclipse replay keeps its own 50 a second cap, which equals the client constant (tested), and is not edited here.

## Not modelled (listed in the result as `unmodelled` when the build has the stat)

Festering Wounds from the eruption, Electrocute build-up, life recovery and no-recovery on extraction, Maim on extraction, damage
after extracting recently, per-Impale scaling of other effects (Bleeding, Poison, Curse magnitude), Impales against Frozen enemies
and from Empowered Attacks, projectile modifiers applied to Impale count, Impales taken by the player, and the Impale support gem's
own damage stat. Supports that carry impale text are still refused by the hit model (`catalog/hit_supports.py`, unchanged).
`virtual_*`, main hand and off hand forms of the stats are totals of the stats read and are not added again.

## Tests

`tests/unit/test_impale.py`: values stated in the tests (1000 Physical gives 300; 200% more gives 900; +50% increased and 200% more
gives 1350; the 21st stack; surpassing 215% extracts 3.15; armour marginal 3150/13; 70 Impales a second give 50 Darkness).
