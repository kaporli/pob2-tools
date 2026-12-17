# Continuous encounter diagnostics (#161)

From 73c6381 with pob2-optimizer on PYTHONPATH run
`python -m pytest -q tests/unit/test_chayula_encounter.py`.
The matrix helper in that test uses every development JSON and declared seed.
Synthetic build and policy digest 14a3f850c23c4a9cb947a5e2e66fb1a6a011bdef2f00fd39cb8145948ffbaed0.

## Independent checks

In trace_two_pack with build(), 30 + 40 + 30 m at 10 m/s plus five 500 ms attacks predicts 12,500 ms. Observed kills at 4,000 and 9,500, cleanup 3,000, total 12,500. Phase hits at 3,379 and 7,643 take 1,000 to 980 then 960. With 40 starting life the second hit kills, 41 survives. One extra setup lock takes total to 13,000. Incoming hits win ties. A 30-second mana stall produces no clear time.

In route_dev with diagnostic(), transfer saves 500 ms on the first dense pack and zero on the following scattered leg. Killing a boss ends the window. Surviving to timeout with damage records window DPS and no kill time. Damage is capped at remaining HP. The failed-seed regression reports 1/3 failures, median 13,000 and nearest-rank p90 13,500 on two successful routes. All-failure times are undefined.

## Public matrix

Times in ms. T reads stored amount before consumption. C reads it afterwards.
Each cell lists seed, outcome and clear time. SHA256 uses LF source bytes.

| Input | Order | Seed results | Failures | Median | p90 |
|---|---|---|---|---:|---:|
| moving_boss_dev | T | 11 success 54500, 23 success 54500, 47 success 54500 | 0/3 | 54500 | 54500 |
| moving_boss_dev | C | 11 success 54500, 23 success 54500, 47 success 54500 | 0/3 | 54500 | 54500 |
| route_dev | T | 11 success 77500, 23 success 77500, 47 success 77500 | 0/3 | 77500 | 77500 |
| route_dev | C | 11 success 79000, 23 success 79000, 47 success 79000 | 0/3 | 79000 | 79000 |
| stationary_boss_dev | T | 11 success 41000, 23 success 41000, 47 success 41000 | 0/3 | 41000 | 41000 |
| stationary_boss_dev | C | 11 success 41000, 23 success 41000, 47 success 41000 | 0/3 | 41000 | 41000 |
| trace_blocked_dash | T | 11 success 2000, 23 success 2000, 47 success 2000 | 0/3 | 2000 | 2000 |
| trace_blocked_dash | C | 11 success 2000, 23 success 2000, 47 success 2000 | 0/3 | 2000 | 2000 |
| trace_line_100m | T | 11 success 10000, 23 success 10000, 47 success 10000 | 0/3 | 10000 | 10000 |
| trace_line_100m | C | 11 success 10000, 23 success 10000, 47 success 10000 | 0/3 | 10000 | 10000 |
| trace_rare_solo | T | 11 success 8500, 23 success 8500, 47 success 8500 | 0/3 | 8500 | 8500 |
| trace_rare_solo | C | 11 success 8500, 23 success 8500, 47 success 8500 | 0/3 | 8500 | 8500 |
| trace_straggler | T | 11 success 13000, 23 success 13000, 47 success 13000 | 0/3 | 13000 | 13000 |
| trace_straggler | C | 11 success 13000, 23 success 13000, 47 success 13000 | 0/3 | 13000 | 13000 |
| trace_two_pack | T | 11 success 11500, 23 success 11500, 47 success 11500 | 0/3 | 11500 | 11500 |
| trace_two_pack | C | 11 success 11500, 23 success 11500, 47 success 11500 | 0/3 | 11500 | 11500 |

- moving_boss_dev fa9197f2bbb70b2cfce5914a852ed54418c16283209cce3bd481652e98164a5b
- route_dev 0e07a1e50ca01f2e51e1955b89089ed0c8f91a5728193e4907385a69bbbe88df
- stationary_boss_dev 1323d7be8a5eb8c5160bfa53f3376ba47e1916e78d67666f6c4ce39da74482db
- trace_blocked_dash f0e34a93f929a98847499ccf3321b99ce948b0b8acd9689d24338d4f560f4bc4
- trace_line_100m 41b321d1e365309c85c778e7228fa201eb81ca3dd02396c828701a7a743afe2d
- trace_rare_solo 4f7638120dacf1e6b2fb2a5c51de7e6d5ed12f7d0373f932315e3cea6a284ded
- trace_straggler ed9d0f65d829c3dc3cd29c74a83b3eb65884287fbbe84d548f5b297ce26c5856
- trace_two_pack aa2dca599f535f5d1eaf7de92c2ed58d79bdd344e9e8db60b56eaaaeb17f3616

## Validation interface

Public synthetic seed 10161 was used for obstacle regression. After development the same digest was replayed on a fresh synthetic bundle generated with sealed_bundle(27161, "check", set()). Real custodian layouts remain sealed.

- route transfer_then_consume success at 77000 ms, clear 77000, kills 43
- route consume_then_transfer success at 78000 ms, clear 78000, kills 43
- stationary_boss transfer_then_consume success at 44500 ms, clear 44500, kills 1
- stationary_boss consume_then_transfer success at 44500 ms, clear 44500, kills 1
- moving_boss transfer_then_consume window at 60000 ms, clear None, kills 0
- moving_boss consume_then_transfer window at 60000 ms, clear None, kills 0

## Limits and #163 handoff

The scenario supplies starting life unless the candidate overrides it and caps starting mana. Carry cooldowns, charges, timed buffs and mana through all movement and cleanup. Time triggers use scheduled times. Check proximity at decision boundaries. The walker samples the current destination, uses visible corners and spends a full movement lock. Focus follows pack and entity ID order. A tail spans first to final kill per completed pack. Model physical direct hits, uniform incoming mitigation, capped continuous recovery and pack-local chains. Transfer contributes to subsequent blasts or pop damage within expiry. Only direct applications qualify for a pop. No live resistance, geometry, contact or death-order validation.

Preserve order, input and policy identity through caching. Aggregate only comparable runs, retain failed seeds, and use observation for unsupported frontier inputs. Lock each candidate on all development scenarios and both orders before validation. Keep support disabled pending evidence.
