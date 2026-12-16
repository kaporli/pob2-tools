# CH-16 frontier v1

[frontier.py](../../pob2-optimizer/pob2opt/chayula/frontier.py) implements the
[comparison protocol](chayula-protocol.md). Run
`python -m pytest tests/unit/test_chayula_frontier.py -q` from the repository root.
Tests use synthetic scores. No encounter fidelity is implied.

Use `Settings.from_protocol(text, case)` with the frozen JSON for each comparison.
The convenience default uses B's five Exalted cap. A permits zero spend.
Pass `compare(candidates, required_seeds, settings)` a unique canonical ID per
candidate, its spend and one Obs per required seed, including both bosses.
Callers must attest legality, support and correct evaluation of each result.
Mark evaluation failures with ok=False. Record a measured death or timeout
through the corresponding survival and completion flags. A boss passes if
the player survives the entire window or kills it early.

| Axis | Unit | Preferred direction |
|---|---|---|
| Route completions while alive | fraction of required seeds | higher |
| Survival across route and both bosses | fraction of required seeds | higher |
| Median stationary damage | damage per second | higher |
| Median and nearest-rank p90 complete clear | seconds | lower for each |
| Median manual setup | seconds | lower |
| Spend | Exalted equivalents | lower |

Clear already includes movement and setup. No separate movement bonus or
minimum life applies. Keep mobile DPS separate. Use exact fractions with
decimal input text. Only display rounding is half-even. Pareto dominance
requires no worse on every axis and strictly better on at least one.
Keep all tied IDs. A measured failed route has no complete clear time and
ranks behind any known time on that axis. Missing seeds, failed evaluations,
unknown spend or absent required axis measurements cannot produce a winner.
Retain diagnostic reasons and absolute damage leaders including fragile builds.
Missing mobile DPS blocks the balanced choice but leaves measured axes visible.

Among fully eligible candidates, require every route and both bosses on every
seed. Keep at least 90% of the top eligible stationary median by default.
Break ties by median clear, p90, spend and canonical ID. No eligible build
yields null. Report all unrestricted leader ties within budget, signed and
relative frontier differences against the pick (otherwise first DPS leader),
and null ratios for zero references. Reuse aggregates with `balanced` for
tolerance changes. The report separates tolerance sensitivity from alternative
tie rules. Use `order_sensitivity` on the same IDs and seeds for alternate
mechanic resolutions. It returns labeled conditional picks only on disagreement.

#163 supplies observations and #165 consumes results. This boundary cannot
prove acquisition legality, score support or scenario completeness beyond
the supplied IDs, flags and measurements.
