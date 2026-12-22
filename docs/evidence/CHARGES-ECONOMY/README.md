# Charges and resource economy evidence (#363)

Spec: `docs/specs/charges-economy.md`. Steam build 27491293. Snapshot `catalog.charge_sources/4`
`f2cc9b11c4191e4374695c071c02b0b481af7498ede64479f7da14f74e756f7f` (captured from the client; not committed).

| File | What it is |
|---|---|
| `check-real-client.json` | `scripts/check_charges_economy.py`: a Monk (level 80) with Mace Strike and a one hand mace on the real client snapshots, 16 rows, 0 failures |
| `rage-simulation.json` | `scripts/check_rage_simulation.py`: the Rage model against a Monte Carlo simulation of the same rules, 6 cases, 0 failures |
| `exe-stat-loads.json` | `scripts/exe_stat_loads.py`: the `.text` scan for the stats the spec lists as server-side |
| `rage-pob-outputs.json` | PoB 0.26.0 (2e216b1) outputs for `scripts/check_rage_pob.py` (oracle input) |
| `rage-pob-check.json` | the comparison: maximum Rage, effective Rage and the dps ratio at a configured Rage, 8 of 8 rows agree |

## Real client rows

Each row scores Mace Strike with `ClientScorer.score_uptime`. The Rage rows derive the kill rate; the charge rows declare 2 kills per second
(the `slow` rows 0.1) and wear an amulet with "5% increased Damage per Frenzy Charge" (`ChargeBonusDamagePerFrenzyCharge`). Charge expiry is
the shared default (a gain refreshes every charge of the type). Community dps 7.7197 in every row.

| Row | Weighted dps | Average Rage or Frenzy Charges | Check |
|---|---|---|---|
| rage_none | 7.7197 | | |
| rage_support (Rage support, 3 Rage on Melee Hit) | 10.0356 | 29.9999 | > rage_none |
| rage_support_max_plus_10 | 10.8076 | 39.9999 | > rage_support |
| rage_support_no_loss | 10.0356 | 30 | > rage_support |
| rage_support_slower_start (2 s later) | 10.0356 | 30.0000 | >= rage_support |
| rage_when_hit (5 Rage when Hit) | 10.0344 | 29.9846 | > rage_none |
| rage_support_effect_50 | 11.1935 | 29.9999 | > rage_support |
| frenzy_no_source | 7.7197 | 0 | |
| frenzy_on_kill (50%) | 8.8776 | 3.0000 | > frenzy_no_source |
| frenzy_on_kill_max_plus_1 | 9.2636 | 4.0000 | > frenzy_on_kill |
| frenzy_slow (50%, 0.1 kills per second) | 8.0875 | 0.9529 | > frenzy_no_source |
| frenzy_slow_duration_50 | 8.2753 | 1.4395 | > frenzy_slow |
| frenzy_slow_additional_50 | 8.1737 | 1.1762 | > frenzy_slow |
| frenzy_on_kill_cannot_gain | 7.7197 | 0 | == frenzy_no_source |
| random_charge_on_kill (100%, a third each) | 8.8775 | 2.9997 | < frenzy_on_kill_full |
| frenzy_on_kill_full (100%) | 8.8776 | 3.0000 | > frenzy_on_kill |

At 2 kills per second the Frenzy count sits at its maximum; the slow rows are below it, so duration and the additional charge chance show.

## Rage simulation

4,000,000 simulated seconds per case; the largest difference of one probability is below 0.0005 (tolerance 0.002).

| Case | Simulated average | Model average |
|---|---|---|
| maximum 30, 0.3 hits per second, 3 per hit | 10.937 | 10.933 |
| the same with 0.5 hits taken per second (no Rage when hit) | 27.933 | 27.938 |
| maximum 30, 2 hits per second, 1 per hit | 29.995 | 29.995 |
| maximum 20, 0.2 hits per second, 2 per hit, 0.3 hits taken per second, 3 when hit, 2 s delay | 7.457 | 7.457 |
| maximum 10, 0.4 hits per second, 2 per hit, 20% to maximum, 0.2 hits taken per second, 600 per minute, 1 s delay | 2.192 | 2.191 |
| maximum 10, 1 hit per second, 3 per hit, lose all at maximum | 4.457 | 4.456 |

In all cases the first Rage is lost one full interval after the delay; losing it at the delay itself would give 10.06 in the first case.
The review of the PR simulated 10.81 for the first case: within the spread of a short run (20 seeds of 100,000 s: mean 10.91, standard
deviation 0.18, 10.60 to 11.21). The model before the dead time gave 9.63.

## PoB oracle (Rage)

PoB 0.26.0 run through the pob2-mcp engine class (never the MCP server). Mace Strike with "Gain 3 Rage on Melee Hit" and a large added fire
hit on an amulet, Rage configured. All 8 rows agree on the maximum (30, 40, 55), the effective Rage (with 50% increased Rage effect: 15 at
10 Rage, 10 at 7) and the dps ratio within 1e-4. PoB's loss numbers (2 s delay, 10 Rage per second) are older than the client's
GameConstants (4 s, 300 per minute) and are not compared; PoB computes no Rage generation, so the distribution has no oracle.

## Shared expiry on older evidence

`scripts/check_condition_derivations.py` and `scripts/check_conditions_357.py` were rerun with the shared default: apart from the snapshot
hashes the results equal `docs/evidence/P10-CONDITIONS/real-client.json` and `docs/evidence/CONDITIONS-357/real-client.json`. The
`P09-UPTIME` consuming rows (`flicker-rows.json`) were not rerun: the consume chain does not read the expiry setting; `oracle-rows.json`
compares maxima and durations only. The Greentusk count (`greentusk-frenzied-riposte.json`) and the worked example of
`docs/evidence/P09-UPTIME/README.md` do depend on it and were recomputed with `combat.uptime.distribution` from their recorded rates
(the "independent" reading reproduces the old numbers).

## Coverage (against main 00d4ba2)

| | Before | After |
|---|---|---|
| overall | 30.78% (8885 modeled, 1242 partial) | 31.48% (9086 modeled, 1324 partial) |
| charges and resource economy | 10.63% (108 of 1016) | 26.08% (265 of 1016) |
| mods | 38.41% | 39.28% |
| passives | 43.27% | 44.58% |
| supports | 10.53% | 10.53% |
| skills | 10.89% | 10.89% |
| balanced (mean of the four) | 25.77% | 26.32% |
| mechanic families (mean) | 25.34% | 26.12% |

Both columns use one cached collection made at a168bd1, without the client data #369 added (the record of 00d4ba2 has 8891 modeled). The
merge script regenerates the record.

`maximum_rage`, `rage_decay_speed_+%` and `no_inherent_rage_loss` are modeled under the families the grammar files them in. Partial, each with
its reason: generators on kill and the random-type one (a declared kill rate or `derive_kills`), Rage on Attack Hit and on Melee Hit, generators on Melee or Bow crits (one skill kind), generators on declared events, the Parried consumers, skip and cannot consume, the weapon-scoped Rage stats, charge stats of a
support the hit model does not read, survival rows with a Rage condition.

## Reproduce

```
PYTHONPATH="pob2-optimizer;scripts" python scripts/check_charges_economy.py --install <game> --tools <tools> --json check-real-client.json
PYTHONPATH="pob2-optimizer;scripts" python scripts/check_rage_pob.py --snapshot <charge_sources/4 JSON> --pob-results rage-pob-outputs.json --json rage-pob-check.json
PYTHONPATH="pob2-optimizer;scripts" python scripts/check_rage_simulation.py --json rage-simulation.json
```
