# Charges and resource economy evidence (#363)

Spec: `docs/specs/charges-economy.md`. Steam build 27491293. Snapshot `catalog.charge_sources/4`
`f2cc9b11c4191e4374695c071c02b0b481af7498ede64479f7da14f74e756f7f` (captured from the client; not committed).

| File | What it is |
|---|---|
| `check-real-client.json` | `scripts/check_charges_economy.py`: a Monk (level 80) with Mace Strike and a one hand mace on the real client snapshots, 15 rows, 0 failures |
| `rage-pob-outputs.json` | PoB 0.26.0 (2e216b1) outputs for `scripts/check_rage_pob.py` (oracle input) |
| `rage-pob-check.json` | the comparison: maximum Rage, effective Rage and the dps ratio at a configured Rage, 8 of 8 rows agree |

## Real client rows

Each row scores Mace Strike with `ClientScorer.score_uptime`. The Rage rows derive the kill rate; the charge rows declare 2 kills per second and
wear an amulet with "5% increased Damage per Frenzy Charge" (`ChargeBonusDamagePerFrenzyCharge`). Community dps 7.7197 in every row.

| Row | Weighted dps | Average Rage or Frenzy Charges | Check |
|---|---|---|---|
| rage_none | 7.7197 | | |
| rage_support (Rage support, 3 Rage on Melee Hit) | 10.0355 | 29.9988 | > rage_none |
| rage_support_max_plus_10 | 10.8075 | 39.9988 | > rage_support |
| rage_support_no_loss | 10.0356 | 30 | > rage_support |
| rage_support_slower_start (2 s later) | 10.0356 | 30.0000 | >= rage_support |
| rage_when_hit (5 Rage when Hit) | 10.0346 | 29.9869 | > rage_none |
| rage_support_effect_50 | 11.1934 | 29.9988 | > rage_support |
| frenzy_no_source | 7.7197 | 0 | |
| frenzy_on_kill (50%) | 8.8776 | 3.0000 | > frenzy_no_source |
| frenzy_on_kill_max_plus_1 | 9.2635 | 3.9997 | > frenzy_on_kill |
| frenzy_on_kill_duration_50 | 8.8776 | 3.0000 | > frenzy_on_kill |
| frenzy_on_kill_additional_50 | 8.8776 | 3.0000 | > frenzy_on_kill |
| frenzy_on_kill_cannot_gain | 7.7197 | 0 | == frenzy_no_source |
| random_charge_on_kill (100%, a third each) | 8.8764 | 2.9967 | < frenzy_on_kill_full |
| frenzy_on_kill_full (100%) | 8.8776 | 3.0000 | > frenzy_on_kill |

At two kills per second the Frenzy count sits at its maximum, so duration and the additional charge chance move the dps only in the
fifth digit; the maximum moves it by a charge.

## PoB oracle (Rage)

PoB 0.26.0 run through the pob2-mcp engine class (never the MCP server). Mace Strike with "Gain 3 Rage on Melee Hit" and a large added fire
hit on an amulet, Rage configured. All 8 rows agree on the maximum (30, 40, 55), the effective Rage (with 50% increased Rage effect: 15 at
10 Rage, 10 at 7) and the dps ratio within 1e-4. PoB's loss numbers (2 s delay, 10 Rage per second) are older than the client's
GameConstants (4 s, 300 per minute) and are not compared; PoB computes no Rage generation, so the distribution has no oracle.

## Reproduce

```
PYTHONPATH="pob2-optimizer;scripts" python scripts/check_charges_economy.py --install <game> --tools <tools> --json check-real-client.json
PYTHONPATH="pob2-optimizer;scripts" python scripts/check_rage_pob.py --snapshot <charge_sources/4 JSON> --pob-results rage-pob-outputs.json --json rage-pob-check.json
```
