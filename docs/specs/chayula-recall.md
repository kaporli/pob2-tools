# Finite recall audit (#164)

Base 90741a8. Use PYTHONPATH=pob2-optimizer from the root and run
`python -m pob2opt.chayula.recall` and
`python -m pytest -q tests/unit/test_chayula_recall.py`.
[Predeclared domains and limits](https://github.com/kaporli/pob2-tools/issues/164#issuecomment-7807785610).
LF SHA256 f54f30f4b3ff27691b358d9be5a083a84c9cbfc55d4bc8ded80f88f0cd416f38.
One worker and empty caches, 10,000 proposals and 60 s per bounded run. Charge before deduplication. No run approached either cap. Timings are local observations.

Oracle enumerates parent-closed subsets and independent Cartesian products with equip permutations. Physics is shared. Compare stationary DPS, median route seconds and spend. Hold other frontier axes fixed. Recall divides the canonical frontier intersection by reference size. Each regret divides the absolute gap by that extreme’s absolute reference value. Zero requires equality. Thresholds are 90% recall and 5% per regret per trial.

| Case | Mode | Seed | Proposals | Legal | Seconds | Recall | Boss regret | Clear regret | Misses |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| gear | exact | 11 | 7 | 3 | 0.714 | 100% | 0 | 0 | 0 |
| gear | bounded | 11 | 7 | 3 | 0.724 | 100% | 0 | 0 | 0 |
| gear | bounded | 23 | 6 | 3 | 0.728 | 100% | 0 | 0 | 0 |
| gear | bounded | 47 | 5 | 3 | 0.723 | 100% | 0 | 0 | 0 |
| links | exact | 11 | 9 | 6 | 1.399 | 100% | 0 | 0 | 0 |
| links | bounded | 11 | 9 | 6 | 1.429 | 100% | 0 | 0 | 0 |
| links | bounded | 23 | 11 | 6 | 1.364 | 100% | 0 | 0 | 0 |
| links | bounded | 47 | 15 | 6 | 1.468 | 100% | 0 | 0 | 0 |
| paths | exact | 11 | 6 | 5 | 1.242 | 100% | 0 | 0 | 0 |
| paths | bounded | 11 | 6 | 5 | 1.232 | 100% | 0 | 0 | 0 |
| paths | bounded | 23 | 6 | 5 | 1.251 | 100% | 0 | 0 | 0 |
| paths | bounded | 47 | 6 | 5 | 1.273 | 100% | 0 | 0 | 0 |

Both unresolved orders produced the same table. All legal identities, winner ties and frontier IDs matched with no illegal outputs. The gear domain has four assignments, including one rejected before scoring. Removing the enabling pair reduced frontier recall to 1/2 and caused DPS regret of 12/41, with clear regret of 11/144 for transfer first and 11/147 for consumption first. Both controls failed as required.

These domains fit inside the bounded budgets. This measures exact recovery on tiny inputs only. Larger spaces remain best observed. No private validation, live evidence, #143 four-hour comparison or supported recommendation follows. #168 must still gate real inputs and independent baselines.
