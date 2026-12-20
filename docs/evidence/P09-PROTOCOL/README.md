# P09 protocol v2 and reporting tiers: evidence (#132, #89)

Run from the repository root with `PYTHONPATH=pob2-optimizer;scripts`. Offline: no client install, no PoB checkout, no network.

```
python scripts/p09_protocol_v2.py --write        # rewrites benchmarks/p09-flicker-v2/suite.json
python scripts/p09_protocol_v2.py --verify       # prints: ok p09-flicker-v2 ac625109b59c479c493ea5c3810cdcd2592282eaa86e7e774ba2cc8934eab89d
python scripts/generate_schemas.py --check
python -m pytest tests/unit/test_acceptance_tiers.py tests/unit/test_p09_protocol_v2.py -q
python -m pytest tests/unit -q                   # offline-py312.txt, offline-py310.txt
```

| File | SHA-256 |
|---|---|
| `benchmarks/p09-flicker-v2/suite.json` (suite_hash `ac625109b59c479c493ea5c3810cdcd2592282eaa86e7e774ba2cc8934eab89d`) | `8e49407929f6aff6fcd611c8abf3f29d6f102d69e2bf30032267bbad06c55544` |
| `benchmarks/p09-flicker-v2/protocol.md` | `91af43b263f667a5f947985902a22a95de48f1f82b00deffe8f3be7006e47dca` |
| `pob2-optimizer/pob2opt/schemas/v1/evaluation_result.json` | `537cd1d2dde7818b2e26afbdc461737985c1b2b3c5c0c5f51892e22e56665260` |

`offline-py312.txt` and `offline-py310.txt`: `5844 passed, 1 xfailed` on CPython 3.12 and 3.10. The engine lane is not part of this change and was not run.
The v1 bundle (`benchmarks/p09-flicker-v1/`, suite hash `c1652b4c...a260d`) and the pinned workload digests are unchanged.
