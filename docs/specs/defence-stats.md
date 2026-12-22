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

* Stat lexicon version 4 (`stat_lexicon_defence.json`, version 2 plus nine stat rows the base lexicon refuses: recoup as life and mana, block
  effect, deflect effect, flat deflection rating, maximum block override, life, mana and energy shield gained on block). `DamageReplay(..., round3=True,
  defence_stats=True)`.
* Client constants `/3` (`client_constants.capture(..., defence=True)`): `/2` plus the base percent of damage a deflected hit prevents
  (GameConstants `BasePercentDamageDeflected`, 40). The base maximum block (Character.ot `object_inherent_base_maximum_block_%_from_ot`,
  50) is in every snapshot. `/3` also keeps the KeywordPopups `Recoup` definition and the seconds read from it (8). The `/1` and `/2` snapshots
  and their hashes (`6eb8b1b7...`, `1d02804d...`) are unchanged; the `/3` hash is `41e1a361aaa90b342614f8576396838ee0290f8fd8dac27f78941f5d025161da`.
* `defences(..., defence_stats=True, rules=<constants /3>)` adds `result["mitigation"] = {"fields", "sums"}`; `ClientScorer` passes the
  fields to `incoming.Defences`, adds `+defence` to the rule id and `survival["mitigation"]` (block and deflect chance, damage chance,
  recoup rows). `from_client(..., defence_stats=True)`; `hashes["constants"]` is then the `/3` hash.
* `incoming.MitigatedDefences` (a subclass of `Defences`, so a plain `Defences` and every hash of it stay as they were) holds `taken`,
  `taken_as`, `reduction`, `block`, `block_effect`, `deflection`, `deflect_effect`, `block_gain`, `tracked`; `incoming.SourcedHit` (a `Hit`) declares
  the kind of the hit (`source`, `blockable`); `Incoming` and `Survival` gain defaulted result fields. A `Defences` built without them
  gives the old results (`test_defaults_leave_every_result_unchanged`).

## Modeled (checked against the reference)

| Family | Client stats read | Model |
|---|---|---|
| Damage taken | `DamageTaken`, `PhysicalDamageTaken`, fire, lightning, elemental damage taken (increased and more) | per type multiplier `max((1 + increased) x more, 0)` after resistance and armour; conditional rows count only when the condition is supplied |
| Damage taken as | `X damage from Hits taken as Y` (physical, fire, cold, lightning, chaos, elemental sources) | the share moves to the target type before resistance and armour; the source keeps `max(1 - total, 0)`; shares are not capped in total |
| Physical reduction | `PhysicalDamageReductionAdditional` | added to the armour reduction under the physical cap |
| Block | `BlockChance` (base, increased, more), `BlockChanceMax` (+ and override), projectile block, `BlockEffect` | `round(base x (1 + inc) x more)` up to the maximum (client 50 + rows, or the override, at most 90); it applies to Strikes and Projectiles that can be blocked (below) |
| Deflection | `additional_deflection_rating` (+N), deflection from evasion and armour, increased deflection rating, deflect effect | one rating pool `(flat + gained) x (1 + inc) x more`, chance (see choices), effect `client 40 + rows`, 0 to 100; attacks only, not spells |
| Gain on block | life, mana, energy shield gained on block (also `recover X life on block`) | the average gain per hit (amount x block chance) is added to the pools after every hit in the hits-to-die search |
| Recoup | recoup as life, mana, energy shield (all damage, per type, elemental) | reported rows: percent, total, per second (max and average); not part of the hit count |
| Maximum hit | the damage taken multiplier, physical reduction | the pool is divided by the multiplier; damage taken as raises ValueError |

Reference: 336 rows (42 cases x two enemies x four hit kinds: Melee, Projectile, Spell, Projectile Spell). 274 rows are compared and every
compared value is equal (counts and floats to 1e-9): `EvadeChance`, `PhysicalDamageReduction`, the block chance of the kind, `DeflectChance`,
`DeflectionRating`, `DeflectEffect`, `ConfiguredDamageChance`, `TotalEHP`, `NumberOfDamagingHits`, `NumberOfMitigatedDamagingHits`,
`TotalNumberOfHits`, `EHPSurvivalTime`, the five `MaximumHitTaken` (230 rows each; the 220 rows with damage taken as refuse),
`Total{Life,Mana,EnergyShield}RecoupRecovery`, `LifeRecoup`, `LifeRecoupRecoveryMax` and `LifeRecoupRecoveryAvg`.
62 rows are where the client text and the reference differ; the engine follows the client text and the check asserts that instead of comparing:
block and deflection on a spell (the reference applies both to every kind), deflection on a projectile spell, and increased deflection rating
on a flat plus gained rating (the reference scales the gained part only; the client text gives one pool). The reference rounds the deflect
chance and the client truncates it (#388): the check compares with the reference's rounding and asserts the engine's value is that or one less. Output: `check.txt`. Offline test:
`test_the_reference_rows_match`.

    python docs/evidence/defence-taken-316/run.py <PoB checkout at 2e216b1> docs/evidence/defence-taken-316   # writes pob_taken.json (needs pob2-mcp on PYTHONPATH)
    python scripts/check_defence_taken.py --raw docs/evidence/defence-taken-316/pob_taken.json --install $game --tools $tools --constants-hash 41e1a361aaa90b342614f8576396838ee0290f8fd8dac27f78941f5d025161da

## Where block and deflection apply (client text)

`CharacterPanelBlockDesc`: block is a chance to block incoming Strikes and Projectiles; "some larger and more dangerous enemy Strikes cannot be
Blocked". KeywordPopups Block: bosses have skills that cannot be blocked. A Strike is a melee attack that is not a slam; a Projectile is an
attack or a spell (KeywordPopups). `CharacterPanelDeflectDesc`: deflection applies to an Attack that hits you; "does not apply to Spells" (the
"50% less" in that string is old: KeywordPopups Deflect and GameConstants give 40). So a `SourcedHit` declares `source` (`strike`, `projectile`,
`spell_projectile`, `spell`, `other_attack`) and `blockable`; block applies to strike, projectile and spell projectile hits that are blockable,
deflection to strike, projectile and other attack hits. A plain `Hit` declares nothing and gets neither: the `ClientScorer` profile hit is plain
unless the caller builds it with `incoming.sourced`.

## Model choices (for #135)

1. Block and deflection are an expected share of every hit that meets them, not a roll: the hit still lands, `damage chance = (1 - block x
   effect) x (1 - deflect x effect)`. The hit count scales the damage of each hit by it.
2. The deflect chance formula and the two caps have no client source and are labelled engine model choices that come from the reference results
   (`catalog.engine_constants`): `100 - round(accuracy / (accuracy + rating x 0.12) x 150 - 50)` at most 95, maximum block at most 90.
   Searched without finding them: every DAT table named Block, Deflect, Evasion, Evade, Accuracy, Hit, Cap, Limit, Maximum or Constant
   (GameConstants, DefaultMonsterStats, ArmourTypes, ShieldTypes, DamageCalculationTypes, CharacterPanelStats, KeywordPopups, ClientStrings), the
   stats `chance_to_deflect_%_estimate`, `effective_chance_to_deflect_%_estimate`, `chance_to_evade_%_estimate`, `virtual_maximum_block_%` and
   `maximum_chance_to_evade_%` (Stats rows with no description or value: the game computes them at run time), Character.ot (no parent), all 845
   stat description files (the text of `additional_maximum_block_%` gives no cap) and all KeywordPopups and ClientStrings text.
3. Deflection rating is one pool: increased and more scale the flat rating and what is gained from evasion and armour alike. This follows the
   client text ("increased Deflection Rating"; a stat says Energy Shield recharge increases also apply to the Deflection Rating, which reads as
   one pool). It is a model choice: the reference scales only the gained part.
4. Recoup takes the seconds the client gives (KeywordPopups Recoup, 8; client constants /3). `per_s_avg` divides by the survival time plus the
   recoup time. A build that never dies has no damage to recoup: no rows. The recovery rate of each resource is a caller input (`rate_mod`,
   default 1). The reference's 4 second wording has no client stat and is not read.
5. Recoup and gain on block are tracked, which makes the hits-to-die search batch 4 hits at a time instead of 8.
6. Damage taken as is refused in `max_hit`: the maximum hit of a converted type is an approximation across several pools.

## Refused, with the reason

| Family | Reason |
|---|---|
| Block from the shield base, local block mods (item-local), `cannot block`, `local_attacks_cannot_be_blocked` | the client has the base in `ShieldTypes.Block`, but the armour bases snapshot does not read it yet (it would change that snapshot's pinned digest) |
| Attack-only block (`BlockAttackChance`, block while dual wielding), block chance with a condition nobody supplies | the reference has no separate attack block; conditional rows follow the existing condition rule |
| Recoup speed, prevented-damage recoup (`physical damage prevented recouped`), recoup from deflected or blocked hits, recoup per rage | no duration or no tracking of prevented damage in the model |
| Flat damage taken (`physical_damage_taken_+`, `physical_attack_damage_taken_+`), damage taken per hit source (melee, projectile, spell), over time | needs hit sources and flat taken per type; no row is read |
| Taken as a random element, bleed taken as fire, `all damage taken as fire` | no random or per-ailment conversion in the model |
| Stun threshold, ailment threshold, ailment and stun avoidance, duration on you (202 nodes) | survival has no stun or ailment model; the opt-in stun model (`score_stun`, docs/specs/stun.md) reads the stun threshold, avoidance and duration; the ailments worker owns the ailment model |
| Life, mana, energy shield on kill or on hit, leech | survival has no kill or hit model |
| Flasks, charms | the opt-in flask model (#332, `docs/specs/flasks.md`): average recovery, charm resistances and during-effect lines; the rest is refused there |
| Lucky or always deflect, deflect from missing armour or energy shield, deflect cap overrides, `cannot be deflected` | not in the reference scenarios |
| Max block modifiers applied to maximum resistances | not in the reference scenarios |

Rows of the modeled families that cannot count (tag, weapon class, a condition nobody supplied, a kind the module does not read) are listed
in `result["ignored"]` with the reason.

## Remaining

Shield base block (`ShieldTypes.Block` exists; the armour bases snapshot needs a new opt-in schema), hit-source specific damage taken and flat
damage taken, the ailment and stun models, kill, hit and flask recovery, deflect and block variants with flags, damage taken as in the maximum
hit.
