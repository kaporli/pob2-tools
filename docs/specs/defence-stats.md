# Defence stats in the survival model (#316)

Opt-in. Without it `combat.defences`, `combat.incoming`, `combat.survival_run` and every pinned digest give what they gave before.
Parent #80, #23. Evidence: `docs/evidence/defence-taken-316/` (reference runs, the family table, the check output).

## What was unread

Before this work the defence totals read pools, attributes and resistances (`combat/defences.py`), `incoming.py` read only the fields of
`Defences` and `Hit`, `survival_run.py` read only `incoming.Defences`, and the recovery model read life regeneration and energy shield
recharge. Every other defensive stat of the client was a row without a consumer or a refused stat. The full table (every stat of the
passive tree and the rollable mods that looks defensive, its family, node and mod counts, and who reads it) is
`docs/evidence/defence-taken-316/families.md`; regenerate it with `scripts/defence_families.py`.

## Switches

* Stat lexicon version 5 (`stat_lexicon_defence.json`, version 2 plus eight stat rows the base lexicon refuses: recoup as life and mana, block
  effect, deflect effect, maximum block override, life, mana and energy shield gained on block). `DamageReplay(..., round3=True,
  defence_stats=True)`.
* Client constants `/3` (`client_constants.capture(..., defence=True)`): `/2` plus the base percent of damage a deflected hit prevents
  (GameConstants `BasePercentDamageDeflected`, 40). The base maximum block (Character.ot `object_inherent_base_maximum_block_%_from_ot`,
  50) is in every snapshot. The `/1` snapshot and its hash (`6eb8b1b7...`) are unchanged.
* `defences(..., defence_stats=True, rules=<constants /3>)` adds `result["mitigation"] = {"fields", "sums"}`; `ClientScorer` passes the
  fields to `incoming.Defences`, adds `+defence` to the rule id and `survival["mitigation"]` (block and deflect chance, damage chance,
  recoup rows). `from_client(..., defence_stats=True)`; `hashes["constants"]` is then the `/3` hash.
* `incoming.Defences` gains defaulted fields (`taken`, `taken_as`, `reduction`, `block`, `block_effect`, `deflection`, `deflect_effect`,
  `block_gain`, `tracked`), `Hit` gains `source`, `Incoming` and `Survival` gain defaulted result fields. A `Defences` built without them
  gives the old results (`test_defaults_leave_every_result_unchanged`).

## Modeled (checked against the reference)

| Family | Client stats read | Model |
|---|---|---|
| Damage taken | `DamageTaken`, `PhysicalDamageTaken`, fire, lightning, elemental damage taken (increased and more) | per type multiplier `max((1 + increased) x more, 0)` after resistance and armour; conditional rows count only when the condition is supplied |
| Damage taken as | `X damage from Hits taken as Y` (physical, fire, cold, lightning, chaos, elemental sources) | the share moves to the target type before resistance and armour; the source keeps `max(1 - total, 0)`; shares are not capped in total |
| Physical reduction | `PhysicalDamageReductionAdditional` | added to the armour reduction under the physical cap |
| Block | `BlockChance` (base, increased, more), `BlockChanceMax` (+ and override), projectile block, `BlockEffect` | `round(base x (1 + inc) x more)` up to the maximum (client 50 + rows, or the override, at most 90); four sources (melee, projectile, spell, spell projectile), the default hit meets their mean |
| Deflection | deflection from evasion and armour, increased deflection rating, deflect effect | rating, chance (see choices), effect `client 40 + rows`, 0 to 100 |
| Gain on block | life, mana, energy shield gained on block (also `recover X life on block`) | the average gain per hit (amount x block chance) is added to the pools after every hit in the hits-to-die search |
| Recoup | recoup as life, mana, energy shield (all damage, per type, elemental) | reported rows: percent, total, per second (max and average); not part of the hit count |
| Maximum hit | the damage taken multiplier, physical reduction | the pool is divided by the multiplier; damage taken as raises ValueError |

Reference: 84 rows (29 cases against two enemies), every compared value equal (counts and floats to 1e-9): `EvadeChance`,
`PhysicalDamageReduction`, `EffectiveAverageBlockChance`, `DeflectChance`, `DeflectionRating`, `DeflectEffect`, `ConfiguredDamageChance`,
`TotalEHP`, `NumberOfDamagingHits`, `NumberOfMitigatedDamagingHits`, `TotalNumberOfHits`, `EHPSurvivalTime`, the five `MaximumHitTaken`
(72 rows each; the 60 rows with damage taken as refuse), `Total{Life,Mana,EnergyShield}RecoupRecovery`, `LifeRecoup`,
`LifeRecoupRecoveryMax` and `LifeRecoupRecoveryAvg`. Output: `check.txt`. Offline test: `test_the_reference_rows_match`.

    python docs/evidence/defence-taken-316/run.py <PoB checkout at 2e216b1> docs/evidence/defence-taken-316   # writes pob_taken.json (needs pob2-mcp on PYTHONPATH)
    python scripts/check_defence_taken.py --raw docs/evidence/defence-taken-316/pob_taken.json --install $game --tools $tools --constants-hash 3dcda96f04749ab7e0f21346c4401ca4ebc9b262ef026aad31301375f7d464b4

## Model choices (for #135)

1. Block and deflection are an expected share of every hit, not a roll: the hit still lands, `damage chance = (1 - block x effect) x
   (1 - deflect x effect)`. The hit count scales the damage of each hit by it.
2. The default hit source is the mean of four block chances. Spell block equals block and spell projectile block equals projectile block
   (no row raises them apart). `Hit.source` picks one.
3. The deflect chance has no client source: `100 - round(accuracy / (accuracy + rating x 0.12) x 150 - 50)`, at most 95 (declared in
   `catalog.engine_constants`). The maximum block cap 90 is declared there too. The client gives the base maximum block, the base deflect
   effect and nothing else.
4. Increased and more deflection rating scale the rating gained from evasion and armour, not a flat rating. The client text ("increased
   Deflection Rating") does not say; the reference does it this way and the engine follows it (case `deflect_inc`).
5. Recoup takes 8 seconds (the default wording has no duration; the 4 second wording is a separate stat, not read). `per_s_avg` divides by
   the survival time plus the recoup time. A build that never dies has no damage to recoup: no rows. The recovery rate of each resource is
   a caller input (`rate_mod`, default 1).
6. Recoup and gain on block are tracked, which makes the hits-to-die search batch 4 hits at a time instead of 8.
7. A shield's base block chance is not in the armour bases snapshot, so block counts the rows only (increased block scales nothing without
   a base row).
8. Damage taken as is refused in `max_hit`: the maximum hit of a converted type is an approximation across several pools.

## Refused, with the reason

| Family | Reason |
|---|---|
| Block from the shield base, local block mods (item-local, 52 mods), `cannot block`, `local_attacks_cannot_be_blocked` | the armour bases snapshot has no base block chance |
| Attack-only block (`BlockAttackChance`, block while dual wielding), block chance with a condition nobody supplies | the reference has no separate attack block; conditional rows follow the existing condition rule |
| Recoup speed, prevented-damage recoup (`physical damage prevented recouped`), recoup from deflected or blocked hits, recoup per rage | no duration or no tracking of prevented damage in the model |
| Flat damage taken (`physical_damage_taken_+`, `physical_attack_damage_taken_+`), damage taken per hit source (melee, projectile, spell), over time | needs hit sources and flat taken per type; no row is read |
| Taken as a random element, bleed taken as fire, `all damage taken as fire` | no random or per-ailment conversion in the model |
| Stun threshold, ailment threshold, ailment and stun avoidance, duration on you (202 nodes) | survival has no stun or ailment model; the ailments worker owns that model |
| Life, mana, energy shield on kill or on hit, leech, flasks, charms | survival has no kill, hit or flask model |
| Lucky or always deflect, deflect from missing armour or energy shield, deflect cap overrides | not in the reference scenarios |
| Max block modifiers applied to maximum resistances | not in the reference scenarios |

Rows of the modeled families that cannot count (tag, weapon class, a condition nobody supplied, a kind the module does not read) are listed
in `result["ignored"]` with the reason.

## Remaining

Shield base block (needs the armour bases snapshot extended, which changes its pinned digest), hit-source specific damage taken and flat
damage taken, the ailment and stun models, kill, hit and flask recovery, deflect and block variants with flags, damage taken as in the maximum
hit.
