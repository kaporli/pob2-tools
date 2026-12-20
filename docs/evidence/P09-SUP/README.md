# Support catalog v4: Close Combat II, Hit and Run, declared conditions (#305)

Part of #305. Steam build 27491293, PoB 0.26.0 at 2e216b1 as the oracle (dev only). Spec: `docs/specs/client-score.md` (Support catalog v4).
Code: `pob2opt/catalog/hit_supports.py`, `combat/modifiers.py`, `combat/damage_replay.py`, `combat/timed_replay.py`. Commands run from the repository root:

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = "$env:LOCALAPPDATA\pob2-chayula-audit\client-v1"
```

## Verdicts

* Close Combat II: admitted in catalog v4 (refused in v3). Two blockers lifted: the cost multiplier 120 goes through the cost path
  (`TimedRequest.cost_pct`), and the distance-scaled MORE damage reads the client text (`within 1 metre ... no bonus at 3.5 metres`) with a
  declared distance. Close Combat I (same stat, value 20) follows.
* Hit and Run: admitted in v4. Its usage condition is a declared condition, `after you have moved 10 metres` (client words, value 100 in
  tenths of a metre). Declared, its 40 percent MORE Speed applies; not declared, the row is unapplied. Never assumed.
* v3 is unchanged: damage hash `890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f`, no other pinned digest moves. v4 damage
  hash `338d173415fc746502441df7199896d265612649110f09daf875ef7e55b225f5` (43 supports against 24).

Model choices (for #135):

1. Distance ramp: straight line between the client's full value at 1 metre and none at 3.5 metres, rounded half up to a whole percent. The client
   text says only "scaling down". The distance is a caller input; undeclared leaves the row unapplied (reason `distance not declared`).
2. Cost multiplier: product of the supports' percents applied to the paid Mana (and Mana per minute), rounded down.
3. MORE Speed of supports: `round((1 + inc/100) * more, 2)` as a whole percent; only `support:` rows, only in v4.
4. Hit and Run's "unusable again after use" is not tracked: the caller declares the movement condition per request.
5. v4 admits 17 more supports whose only blocker was the cost multiplier: ChainReaction, ElementalArmament (I to III), ElementalPenetration,
   Excoriate, HeightenedAccuracy, Pursuit (I to III), Retreat (I to III), TempestuousTempo, VarashtasBlessing, Zenith. Only Elemental
   Penetration and Heightened Accuracy have a ManaCost oracle row (below).

## PoB oracle (`oracle-rows.json`, `pob_support_conditions.json`)

`scripts/check_support_conditions_pob.py`, variants on `mace_strike_bare_club` (damage and speed) and `boneshatter_phys_aspd` (Mana cost).
Replay without PoB, exit 0 with 17 rows (16 `ok`, 1 `undeclared`):

```powershell
$H = (Get-Content docs/evidence/P07/keystones-2e216b1/README.md)[12] -replace ".* = '","" -replace "'$","" -replace "--damage-hash [0-9a-f]*",""
$E = 'docs/evidence/P07'; $D = 'docs/evidence/P09-SUP'
python scripts/check_support_conditions_pob.py --install $game --tools $tools $H.Split(' ') `
  --set $E/pob-scenarios-2e216b1/pob_hits.json $E/defence-2e216b1/pob_def_raw.json $E/pob-scenarios-2e216b1/scenarios_in.json `
  --pob-results $D/pob_support_conditions.json --json $D/oracle-rows.json
```

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout> --save-pob $D/pob_support_conditions.json` (the pob2-mcp engine class, not the MCP server).

| Variant | PoB | Engine |
|---|---|---|
| base AverageHit / Speed | 17.85 / 1.45 | 17.724 / 1.4493 |
| Close Combat II at 1.0 m | 22.575 | 23.041 |
| at 1.2 m | 22.575 | 22.687 |
| at 1.5 m | 22.05 | 21.978 |
| at 2.0 m | 21 | 20.914 |
| Close Combat I at 2.0 m | 19.95 | 19.851 |
| Hit and Run, condition declared (Speed) | 2.03 | 2.029 |
| Hit and Run, not declared (Speed) | 2.03 | 1.4493 (row unapplied by design) |
| Close Combat II 2.0 m + Hit and Run | 21 / 2.03 | 20.914 / 2.029 |

Hit fields agree within the `check_client_score` tolerances (the base differs by the same rounding of PoB's whole hit ends). PoB gives the same
value at 1.0 m and 1.2 m (22.575); the engine's ramp differs by 2.1 percent at 1.0 m. Cause unverified. ManaCost, exact: Boneshatter 9 without a
support, 10 with Close Combat II (9 x 1.2 = 10.8 rounds down) and with Close Combat I, 18, 31 and 48 at skill levels 5, 10 and 15 with Close
Combat II, 9 with Heightened Accuracy I, 10 with Elemental Penetration; engine equal in all.

## Declared conditions of the reference rows (`condition-rows.json`)

`scripts/check_reference_conditions.py` reads the client passives and checks each row applies when its wording is declared and not otherwise.
Matching was already correct (verbatim `requires`); no engine fix needed. The wordings to declare (which of them a reference assumes is a
protocol and owner decision, not made here):

| Tree node | Row | Declare |
|---|---|---|
| 28835, 56847 | 12 percent increased Damage | `while affected by a Herald` |
| 28044 | 40 percent increased Lightning / Cold / Fire Damage | `while affected by Herald of Thunder` / `of Ice` / `of Ash` |
| 56453 | 40 percent increased Attack Damage | `while on Full Life` (the 60 percent row of the node is `while on Low Life`) |
| 3336, 30615, 36231 | 20 percent increased Critical Damage Bonus | `if you've consumed a Power Charge in the past 8 seconds` |
| 17548 | 40 percent increased Critical Damage Bonus | `if you haven't dealt a Critical Hit Recently` |
| Hit and Run | 40 percent more Speed | `after you have moved 10 metres` |

A specific Herald wording does not satisfy `while affected by a Herald`. Declare both when both apply.

## Supports ceiling (`ceiling-v3.json`, `ceiling-v4.json`)

`python scripts/supports_ceiling.py --catalog v4 --install $game --tools $tools`. Of 785 supports: modeled 24 (v3) and 43 (v4); stat
reachable 264 and 266; reachable with no structural blocker 157 and 241 (the 88 cost or reservation multiplier blockers of v3 become 0 in v4).

## Tests

`tests/unit/test_support_conditions.py` (gate wording, v3 refusal and v4 admission, usage marker, speed composition, ramp values, reservation
refusal, the reference condition rows). The unit suite passes on Python 3.12 and 3.10.
