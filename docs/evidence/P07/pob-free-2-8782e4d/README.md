# #259 PR 2: engine without PoB-sourced data: evidence

Base: origin/main after #290 (4e318ae); the mana PR #284, the geometry PRs #285 and #287, the recovery PR #288 and the switchable nodes PR #290 landed before this one. Every "before" value below is a run of origin/main 8782e4d (after #287); after merging #288 and again after #290 every audit output, smoke digest and oracle result of this tree equals the earlier one, so neither moved any of them. Steam build 27491293. Python 3.12 (`.venv/pr2-validation/py312-a`) and 3.10 (`py310-a`), repo root,
`PYTHONPATH` set to `pob2-optimizer` and `scripts`. Spec: `docs/specs/pob-free-inventory.md` (section "PR 2 result").
`$game`, `$tools`, `$H`, `$V2`, `$SP`, `$E` are those of `docs/evidence/P07/coverage-gap-cfbc04d/README.md` (its `$H` now has the new conversions hash).

## Moved digests

| What | Old | New | Cause |
|---|---|---|---|
| `catalog.skill_conversions/2` snapshot | `15d773ddae09da0d4245ac9b430d3e4a21d4882236aa35e764badfc95dff2526` | `9011172d1174756786dd947b866c458e3778b5008fb43b830fba6c6b431bbbc4` | the two refusal strings reworded; all 37100 rows compared against a capture of the PR 1 tree: only `refused[].reason` differs ("conditional in PoB" to "conditional stat", "no unconditional PoB stat mapping" to "no unconditional engine stat mapping") |
| `--gear-hash` of `check_defences.py` | `e7b55cc8...` (`gear_mods/1`) | `188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8` (`gear_mods/2`) | `gear_mods/1` is retired. The defences records digests did not move |
| smoke `scores_digest` (all runs) and `ranking_digest` (runs with ranked candidates) | below | below | every score carries the conversions pin (`Score.pins`) in its digest. Top 5, counts, coverage and every other field of the output are equal to a run of the PR 1 tree |

Smoke, `scripts/smoke_search_score.py` with the commands of `coverage-gap-cfbc04d`, `coverage-3-d7aa14a` and `score-2e216b1` (Warrior, and Sorceress with `$SP`), 3.12.
"Before" is a run of origin/main 8782e4d with the old hash (59436b8, the tree before those PRs, gives the same values). 3.10 gives the same digests for warrior-uniform, warrior-readable, warrior-scorable,
sorceress-uniform and sorceress-scorable. `smoke-digests-before.json` and `smoke-digests-after.json` have the full values.

| Run | scores_digest before | scores_digest after | ranking_digest equal |
|---|---|---|---|
| warrior-uniform | `6310feac...` | `c072c515...` | yes |
| warrior-readable | `d3fec0d9...` | `a7bb9485...` | yes |
| warrior-scorable | `615cca95...` | `9e5585d3...` | no (it embeds the per-score digests, which embed the pin) |
| warrior-filtered | `c287b3b0...` | `f7196ad8...` | yes |
| warrior-r3 | `0380d037...` | `bf1e86b5...` | yes |
| warrior-r3-filtered | `121b30c8...` | `d5c66420...` | yes |
| warrior-r3-filtered-state | `93597d2c...` | `1fb06548...` | yes |
| sorceress-uniform | `3807b883...` | `5acb070d...` | yes |
| sorceress-scorable | `ede68dbb...` | `9881c9af...` | no (it embeds the per-score digests, which embed the pin) |
| sorceress-filtered | `1c26e7aa...` | `49e01528...` | yes |
| sorceress-r3 | `3c2a6643...` | `d32803d0...` | yes |
| sorceress-r3-filtered | `42acec87...` | `17098dbf...` | yes |
| sorceress-r3-filtered-state | `806edb2e...` | `d21474bb...` | yes |

The `smoke-*.json` files of `score-2e216b1`, `coverage-gap-cfbc04d`, `coverage-3-d7aa14a` and `crit-intimidate-851cf6d` carry the new values (only the pin and
the digest lines changed; compared with a rerun). In `coverage-3-d7aa14a` the two enemy-state files recorded `122e12d8...` and `54abb2cf...`. Those reproduce at 48332da (after #281 and #282) and become `93597d2c...` and `806edb2e...` at 59436b8,
so #283 (Intimidate damage dealt; these runs pass `--intimidated 10`) moved them and its evidence did not rerun them. This PR moves them again, by the pin only (to `1fb06548...` and `d21474bb...`).

## Retired, no new value

typed-hit/4 audit `664076ca...` (its lexicon group `6b58dd84...` and conversions/1 `612515dd...`) and typed-hit/5 audit `a12ee642...faecfba1`:
they need `catalog.gear_mods/1`. `before-audit-typed4.txt` and `before-audit-typed5.txt` are their last outputs (run on 59436b8; nothing they read has changed since). The first line of the
typed-hit/6 audit still prints `a12ee642...`. `scripts/check_typed_v4.py` and `check_typed_v5.py` stay as libraries.

## Unchanged

The commands are `docs/evidence/P07/keystones-2e216b1/audit-commands.txt` (typed4 and typed5 removed, new hashes), run with `$game`, `$tools`, `$E`; the outputs here are
`audit-*.txt`. Every one is byte equal to a run of origin/main 8782e4d except `audit-defences-lexicon.txt` (below).

| Audit | Digest | Result |
|---|---|---|
| typed6 | `1a7ef8f654f0b4a4ce56180c64b19e5db39cc48a3dc05931bee7bec3dd9130c7` (first line `a12ee642...`, weapon-class `723790ed...`) | 29 ok, 7 allowed:unmapped, 1 allowed:refused, 2 skipped |
| defences 48/48 | `462c994a1447808c76e77ae7f50f16a69c3a829fce3c3932de17ed534532e8e2` | 48 ok |
| defences 39/39 | `d6f2bea7a405eaa4e23c000016e8ac276935a2cd0dbbc8c7435e29a50597fda1` | 39 ok |
| defences lexicon | `505cba5d70c832217aa36b54d8fcab4804b519957b3c07ea40f432d1fc4abe26` | as before |
| conditions | `40aeb64f34c0eb8c6deab1569fa568ce9fd9ce178bb2aab9224a0ace05e5c6f3` | as before |
| scoring parity | `cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5` | 29 of 45 ranked |

Passives `ae8a3f68...`, gear/2 `188fa6d2...`, class base `01f0657d...`, damage `6a14155b...`, constants `6eb8b1b7...`, armour `1b9e2eb9...` and the geometry snapshot
`97f02ee3...` are unchanged (every audit loads them by hash).

`audit-defences-lexicon.txt`: the defence coverage line moved from "33 applied, 143 unapplied, 19 refused" to "33 applied, 162 unapplied, 0 refused" (no digest). The 19 refusals were
the gear hand table's; the lexicon reads those item stats and the defence model does not use their rows.

## PoB oracle comparisons (saved PoB results replayed, no PoB needed)

```powershell
python scripts/check_keystones_pob.py --install $game --tools $tools $H $K --set pob ... --pob-results $E/keystones-2e216b1/pob_keystones.json   # as keystones-2e216b1/README.md
python scripts/check_jewels_pob.py   --install $game --tools $tools $H $J --set pob ... --pob-results $E/jewels-2e216b1/pob_jewels.json         # as jewels-2e216b1/README.md
python scripts/check_round3_pob.py   --install $game --tools $tools $H $V2 --set pob ... --pob-results $E/crit-intimidate-851cf6d/pob_round3.json # as crit-intimidate-851cf6d/README.md
python scripts/check_mana_pob.py     --install $game --tools $tools $H $K --set pob ... --pob-results $E/mana-2e216b1/pob_mana.json             # as mana-2e216b1/README.md
```

| Check | Result | Before |
|---|---|---|
| keystones (`oracle-keystones.txt`) | `{'ok': 193}` | 193 ok |
| jewels (`oracle-jewels.txt`) | `{'ok': 102, 'allowed:mismatch': 1}`, records `b3cf9b28888b30cb547599eb06cd4904d38d687fa7f1dee6b7e2dfd8eb26b881` | 102 + 1, same records |
| round 3 (`oracle-round3.txt`) | `{'ok': 26, 'node not in PoB tree': 2}`, records `e12b06f56bf50ef6210102661b993627f7dd6b253dd33919e97b85d4f02bd580` | 26 + 2, same records |
| mana (`oracle-mana.txt`) | `{'ok': 84}` | 84 ok |
| recovery (`oracle-recovery.txt`, `python scripts/check_recovery_pob.py`, constants hash `1d02804d...`) | `{'ok': 78}` | 78 ok |
| geometry (`python scripts/check_skill_geometry.py`, live PoB) | `/2` snapshot `97f02ee3...`: 479 compared, 478 equal, 0 different, 1 PoB omits constants, calc 49 of 49; `/3` snapshot `d0eb5a9b...`: 505 compared, 504 equal, calc 49 of 49 | both outputs identical to `geometry-2e216b1/oracle.json` and `oracle_3.json` |
| typed-hit/6 PoB scenarios, defences 48 and 39, parity | in the table above | unchanged |

All five replays exit 0.

## Tests

`python -m pytest -q tests/unit` on the merged tree (after #290): 3.12 5718 passed, 1 xfailed; 3.10 5718 passed, 1 xfailed.
