# P09 protocol v2 and reporting tiers: evidence (#132, #89)

Run from the repository root with `PYTHONPATH=pob2-optimizer;scripts`. Offline: no client install, no PoB checkout, no network.

```
python scripts/p09_protocol_v2.py --write        # rewrites benchmarks/p09-flicker-v2/suite.json
python scripts/p09_protocol_v2.py --verify       # prints: ok p09-flicker-v2 23269c3159d370fb870665f32b233043e9b48260f0b9a4f070e8d9964e6a7d98
python scripts/generate_schemas.py --check
python -m pytest tests/unit/test_acceptance_tiers.py tests/unit/test_p09_protocol_v2.py -q
python -m pytest tests/unit -q                   # offline-py312.txt, offline-py310.txt
```

| File | SHA-256 |
|---|---|
| `benchmarks/p09-flicker-v2/suite.json` (suite_hash `23269c3159d370fb870665f32b233043e9b48260f0b9a4f070e8d9964e6a7d98`) | `377ae43b0a3459f89bb436937d7d21ca6c9ab028c2fae7fe844777dbc9937848` |
| `benchmarks/p09-flicker-v2/protocol.md` | `c91e7aa2bf8eca8cb75edbd7930527d8bd38a34a3bf32f5a2d9f97bb770bea82` |
| `pob2-optimizer/pob2opt/schemas/v1/evaluation_result.json` | `537cd1d2dde7818b2e26afbdc461737985c1b2b3c5c0c5f51892e22e56665260` |

`offline-py312.txt` and `offline-py310.txt`: `5855 passed, 1 xfailed` on CPython 3.12 and 3.10. The engine lane is not part of this change and was not run.
The v1 bundle (`benchmarks/p09-flicker-v1/`, suite hash `c1652b4c...a260d`) and the pinned workload digests are unchanged.
