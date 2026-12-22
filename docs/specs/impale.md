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
| Darkness cap 50 a second | `MaximumDarknessPerSecondFromImpale` 5000, read in hundredths. The row has no unit. The capture tries per second as is (5000), per minute (5000 / 60) and hundredths (5000 / 100) against the popup's "up to 50 times per second": only hundredths matches, and a capture where it does not refuses. The other `*PerMinute` GameConstants rows are raw counts per minute and no other `*PerSecond` row has a popup, so the popup is the only check. This is the one reader of the row (`catalog/impale.py`); the Eclipse replay takes it through `EclipseParams.impale_cap_per_s` = `impale.eclipse_cap(rules)` |
| Electrocute build-up of the Electrified explosion | `ElectrifiedImpaleAOEMoreElectrocutionBuildup` 800: captured and reported, Electrocute is not modelled |
| Impale stat wording and the impale stats of each skill stat set (29 sets, e.g. Whirling Blades 1 Impale and 200% more magnitude, Ethereal Knives 100% more, Shrapnel Trap 150% more and 3 to 7 Impales by level) | `stat_descriptions.csd`, `GrantedEffectStatSets`, `GrantedEffectStatSetsPerLevel` |

`catalog/impale.py` (schema `catalog.impale/1`) checks each constant against the number in its popup and refuses a capture where they
differ. Steam build 27491293, digest `f7806d3cf5f4306a21edd4bb0d035cf294a976e681130b586c8368fd13e949b8` (same on Python 3.10 and 3.12).
The snapshot is kept in `docs/evidence/P09-IMPALE/snapshot.json`.

The client has no base Impale duration. Searched: GameConstants, BuffDefinitions (`impaled_debuff` has no stats), BuffTemplates, the keyword
popups, the stat descriptions, ActiveSkills (Description, ShortDescription, WebsiteDescription), GemEffects (SupportText), ClientStrings,
the stat sets of every skill and the stats of every mod. `impale_lasts_X_ms_instead` is a stat with no wording, on no skill and no mod; it
is applied when a build gives it (through `stats`), otherwise the duration is declared. There is also no Impale chance stat.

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

1. Expected values. A stack has a weight: floor(w) certain Impales and one that exists with the fractional part. Extraction takes
   min(N, budget) Impales, strongest first, with N the number present (Poisson binomial over the possible Impales), so partial stacks
   give E[min(N, budget)] and not min(E[N], budget): two Impales that exist half the time each, one extraction, give 3/4. The possible
   Impales are treated as independent. That is a bias: the Impales of one swing exist together (all or none with the hit chance), so
   the spread of N is understated and extraction slightly overstated at low hit chance. The cap (choice 7) is applied to the expected
   count, not to the distribution.
2. Application: a landed Hit that can impale does. The only chance is the hit chance (and the crit chance for
   `inflict_impale_X_times_on_critical_hit`). `Source.chance_pct` below 100 is a declared input.
3. Every Impale stores the full share of its Hit (five Impales store five stacks of that value). `inflict_impale_X_times_on_hit` and
   `local_hits_with_this_weapon_inflict_X_impales` add; `local_impaling_hits_impales_inflicted_+` adds when the Hit impales.
4. Stored value = 30% x Physical of the landed Hit before mitigation x (1 + sum of `impale_magnitude_+%` and the conditional ones
   that hold) x product of (1 + more). More stat: `active_skill_impale_magnitude_+%_final`, each a separate factor. The crit
   multiplier is part of the Hit's pre-mitigation damage and is averaged over the landed Hit's crit chance. Conditional increased
   stats: Spell, Two Handed and Pinned by scenario flags; "on non-impaled enemies" applies in proportion to the probability that the
   target holds no Impale, the product of (1 - p) over the possible Impales.
   Cold counts as Physical for the stored value with `cold_damage_can_impale`.
5. Extraction: one Impale, plus `extract_up_to_X_additional_impale_stacks_on_hit`, plus the surpassing chance as its expected value
   (1 + 2.15). `chance_to_extract_all_impale_stacks_instead_%` mixes "all" and the normal count. A Hit extracts only if it is an
   Attack (or a Spell with `spells_can_extract_impale`), cannot impale, and does not have `cannot_extract_impale`. With
   `critical_hits_cannot_extract_impale` the crit share of landed Hits does not extract. The popup's "Hits that can inflict Impale cannot
   Extract" is read per source: a source that impales only on a crit (`inflict_impale_X_times_on_critical_hit`) can impale, so none of
   its Hits extract, the non-crit ones included. Splitting it by crit is possible but is not done.
6. Extracted damage is not scaled by the extractor's modifiers or crit multiplier. It is added before mitigation: Physical goes
   through armour together with the Hit's own Physical (marginal reduction), other types through resistance. The Hit's physical
   size for armour is its average before crit.
7. Cap: 20 plus the largest `number_of_additional_maximum_impale_stacks` over the sources that apply Impale to the target (not the
   last applier's). At the cap the weakest stack is dropped, stored or new. The client does not say.
8. Duration: `impale_lasts_X_ms_instead` of the applying source when it has one, else the declared `Scenario.duration_s` (None: until
   extracted). A stack expires that long after it is inflicted.
9. Spectral and Electrified swap the damage type and add an explosion of 60% and 40% of the extracted value to the target and to
   each other enemy in the radius (`Scenario.others`, assumed to mitigate like the target). Poison eruption (20%, Physical) when
   `Scenario.target_poisoned`. Explosions are mitigated as their own damage.
10. Time: Hits of a source are regular (hit k at k / rate) and sources are processed in the order given at equal times. The score adds
    the last half of the window to the plain dps, which leaves out the ramp-up; the whole-window value is reported too.
11. Darkness: Impales inflicted (before the cap) on an Engulfed target (`Scenario.engulfed`) are counted per second in whole numbers
    by cumulative rounding, at most 50 a second, 1 Darkness each. `impale.eclipse_events` makes `combat.eclipse` trace events; the
    Eclipse replay's cap is a parameter (`impale_cap_per_s`, default 50, the client value); `impale.eclipse_cap(rules)` gives it from
    the snapshot so there is one reader.
12. `impale_magnitude_+%_per_impale_extracted_last_8_seconds_up_to_40%` (#388) adds min(n x value, 40) to the increased magnitude, as the
    executable does (function 0x27b9980, build 27491293). The term is the expectation of that minimum over the number n extracted in the past
    8 seconds: the numbers each simulated Hit extracted, taken as independent, are convolved up to the cap (E[min(4n, 40)] is 36.5 for 20 even chances).

## Not modelled (listed in the result as `unmodelled` when the build has the stat)

Popups kept in the snapshot (`extra_keywords`) and not modelled: `BlackVenomImpale` (Spectral Impales, which `impales_are_spectral` covers, and
Necrotic Poison from area damage on extraction), `LichSkeletalBuff` (Skeletal Reavers: 20% increased Impale magnitude from Umbral
Souls) and `DeathsChords` (the 2nd Chord of Death's Harp makes Hits Impale). The Engulfed in Darkness buff (`engulfed_in_darkness`: "will
explode under certain conditions") can be Consumed 1 more time from Rares and 2 more from Uniques before it is removed: the explosion
and the Consume are not modelled, so an Engulfed target stays Engulfed for the whole window.


Festering Wounds from the eruption, Electrocute build-up (800% more, captured), life recovery and no-recovery on extraction, Maim on extraction, damage
after extracting recently, per-Impale scaling of other effects (Bleeding, Poison, Curse magnitude), Impales against Frozen enemies
and from Empowered Attacks, projectile modifiers applied to Impale count, Impales taken by the player, and the Impale support gem's
own damage stat. Supports that carry impale text are still refused by the hit model (`catalog/hit_supports.py`, unchanged).
`virtual_*`, main hand and off hand forms of the stats are totals of the stats read and are not added again.

## Tests

`tests/unit/test_impale.py`: values stated in the tests (1000 Physical gives 300; 200% more gives 900; +50% increased and 200% more
gives 1350; the 21st stack; surpassing 215% extracts 3.15; armour marginal 3150/13; 70 Impales a second give 50 Darkness).
