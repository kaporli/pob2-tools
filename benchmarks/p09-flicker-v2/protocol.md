# Measurement protocol, suite `p09-flicker-v2`

Version 2 of the P09 protocol (#132 items 3 and 4, #89 items 2 to 4). It supersedes `p09-flicker-v1` and does not change it:
`benchmarks/p09-flicker-v1/` stays as it was, and `suite.json` here records the SHA-256 of each of its four files and its suite hash.
A result bound to the v1 suite hash is not a v2 result.

This is a model protocol. Its tier is G3M (`validation: model_estimate`, `gameplay_validated: false`). Nothing in it is an actual map
completion time or independently gameplay-validated (tier G3, which needs Observation records from an independent source).

## What changed from v1

| Topic | v1 | v2 |
|---|---|---|
| Clear and boss workloads | Four scenarios named by owner answer Q11 and owner recordings | The four client-derived workloads of `benchmarks/p09-model-v1/workloads.json` (set hash in `suite.json`); no map, boss or recording is named or needed |
| Recordings | Optional validation, listed as the way to close gaps | Not a prerequisite for anything, and not a route to tier G3 unless an independent party took them |
| Benchmark `flicker_sustained_v1` | D07 definition | Same definition, same definition hash |
| Gaps | 21 open | The Q11 and recording gaps get a model-tier reading (assumption keys named); every other gap is carried open unchanged |
| Reference slots | null | Explicit statuses and hashes (below) |

| v2 workload | Replaces v1 scenario |
|---|---|
| `p09-model-clear-dense` | `p09-flk-clear-dense` |
| `p09-model-clear-spread` | `p09-flk-clear-spread` |
| `p09-model-boss-open` | `p09-flk-boss-short` |
| `p09-model-boss-phased` | `p09-flk-boss-sustained` |

The v1 map modifier "increased ailment threshold" of the dense scenario and the PoB boss tiers are not carried: the workloads do not model
map modifiers or PoB enemy presets.

## Kept unchanged (D07)

* Objective `flicker_sustained_dps` v1: sustained window `[0, 120)` s and burst window `[0, 5)` s, the same initial conditions for both.
* Method `pob-community-v2` (D07 amendment 2026-10-18 (2)): charges assumed as PoB applies them, Charged Staff as the owner's rotation.
  The method applies to `flicker_sustained_v1` only. It is not extended to the model workloads or to any other condition; another
  condition needs its own reviewed decision.
* Critical unknown mechanics still block comparable scores. The carried gaps below block exactly the scope that depends on them
  (the benchmark objective, or a build that uses the mechanic). Missing empirical observations alone block nothing at tier G3M.

## Workloads: exact initial states

`suite.json` `workloads[*].initial_state` resolves each workload against the two pinned client captures
(`docs/evidence/P09-MODEL/`, monster stats `896307cb...e723`, varieties `ae7841af...229d`): the pinned variety row, level, target life,
attack interval, resistances, target positions and, for the phased boss, the absolute targetable windows. At route clock 0 the player is at the route
start with full pools of the scored build, no buffs and no charges; every target is alive. The values that the client files do not state
(rarity, resistance tier, route, layout counts, windows, thresholds) are assumptions with a basis and alternatives in the workload definition
(`docs/specs/workloads.md`).

## Thresholds, timeout, completion

A build passes a workload when it completes the clear, is alive at the last kill, keeps life above the stated floor, finishes within
`threshold_timeout_s` and within `hit_horizon_s`. A timeout is a failed evaluation, not an operational error. Completion: the last pack
target (clear) or the boss (boss) dies. The values are in `suite.json` per workload. The model is deterministic, so no minimum fraction of
trials applies at tier G3M.

## References

* Benchmark `flicker_sustained_v1`: reference status `candidate_owner_approval_pending`. The seed was imported (`scripts/p09_seed_import.py`),
  scored with Flicker Strike and its mapped supports through `client_score` under `ChargeMethod("pob-community-v2", 5)` (the
  charge count of the protocol: the build maximum), and run through the 120 s sustained and first-5 s burst windows
  (`scripts/p09_flicker_benchmark.py`, the engine's timed replay, benchmark enemy of v1). Build hash `3ec1932b...c463`, result hash
  `e0b282ae...b8ea`, sustained 14003 DPS, burst 14003 DPS (one use lands inside 5 s). Evidence: `docs/evidence/P09-REF/reference.json`.
  The score is **unranked**: coverage 71/118 (0.6017) is below the 0.9 threshold, so this is a candidate, not an approved reference.
  The use takes 4.8 s because three seed speed rows are unmapped (weapon local attack speed 33 percent, Mageblood 42 percent increased, Hit and Run 40 percent more); mapped, it would be about 2.0 s as in PoB, so the DPS is understated about 2.4 times (`docs/evidence/P09-REF/timing-gap.json`).
  The model is Flicker Strike alone, back to back; Whirling Assault, Charged Staff and its buff are not modelled (not the D07 rotation);
  mana is unlimited (the engine refuses the mana report with a charge method); uses land at action end. Diagnostic file of v1:
  `docs/evidence/P07-T01/seed-evaluation.json` stays blocked and not eligible.
* Model-tier diagnostics: the same build in contact mode on the four workloads, labelled not `p09-flicker-v2` results (`suite.json`
  `reference_attempt.model_tier_workload_diagnostics`). The seed runs Chaos Inoculation (life 1), so both clear workloads fail.
  `gap-p09-t011-reference-result` stays open: owner approval and the coverage shortfall.
* Workloads: each carries the build hash and result hash of an invented software fixture (`tests/workload_fixtures.py`) and the hash of
  `docs/evidence/P09-MODEL/strong-results.json`. They show that the protocol runs end to end. They are not a reference build under
  `docs/specs/scenarios.md`: a reference needs the seed (or another approved build) scored on each workload.

## Gaps after v1 and after #22

`suite.json` `gaps` lists all 30 v1 gap ids. The twelve Q11 and recording gaps (encounter selection, enemy health and defenses, density,
spatial unit, movement, incoming damage, boss windows, duration limit, success fraction, survival threshold, initial resources) have a model-tier reading
naming the assumption keys that carry them; each stays open for tier G3. Three are only partly addressed: enemy defenses (monster armour and evasion are not applied), movement model (speed has no client unit and is an
assumption) and survival threshold (a life floor exists, an energy shield fraction does not). The nine others are carried open unchanged (reference result, attribution rules, charge-cycle rules, Charged Staff shared
charges, Flicker Strike timing, Hit and Run movement, config conditions, patch profile, variant exports); #22 removed one cause of
`gap-p09-t011-patch-profile` (the slot-accepted-base-categories gap), and the other cause remains. The nine resolved v1 gaps stay resolved.
No gap record of v1 is edited.

## Invalidated evaluations

Evidence files bound to the v1 suite hash, a v1 definition hash or a v1 scenario id are listed in `suite.json` `invalidates` with their SHA-256.
Under v2 they are `stale`, with no tier. They are kept unchanged as history. Re-running them under v2 produces new records.

## Repeat offline

```
python scripts/p09_protocol_v2.py --verify
python -m pytest tests/unit/test_p09_protocol_v2.py tests/unit/test_acceptance_tiers.py -q
```

No client install, no PoB checkout, no network. `--write` regenerates `suite.json` from the files named in it.

## What this protocol refuses

* Calling a model proxy time an actual map completion time.
* Labelling a model score or PoB parity `gameplay_validated`.
* Filling a reference slot with an invented fixture or a blocked evaluation.
* Extending `pob-community-v2` beyond `flicker_sustained_v1`.
* Weakening a legality or unsupported-mechanic gap because an observation is missing.
