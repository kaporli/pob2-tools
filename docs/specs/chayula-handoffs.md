# CH-00 offline handoffs v1

Run `python -m pytest tests/unit/test_chayula.py -q` from the repository root
in the offline CI environment. No PoB, network or character files are needed.
See the [comparison protocol](chayula-protocol.md) for the separate run settings.

[contracts.py](../../pob2-optimizer/pob2opt/chayula/contracts.py) owns the
wire records below. The [fixtures](../../tests/chayula_fixtures.py)
exercise a single synthetic equipment choice and one DPS column through the
[existing interfaces](interfaces.md). These are transport examples. No
simulation, multi-candidate ranking, real legal build or patch coverage is claimed.

Each row requires `version` equal to `chayula.<row>/1`, a local `id` and every
listed field. IDs use lowercase ASCII starting with a letter, then letters,
digits, underscores, dots or hyphens, at most 64 characters. References are
scoped to the run digest. A local ID alone is never a cache key. Reject stale
or extra fields and mismatched references. Add a new version for incompatible
shapes. Keep persisted domain schemas and their migration rules unchanged.

| Row | Domain owner and interface | Required payload |
|---|---|---|
| input | domain RunRequest and RunManifest, #147 | build ID, release, catalog_id, split, seed, objective(metric, unit) both dps, limits(max_items count, max_cost, cost_unit exalted) |
| catalog | catalog CatalogProvider, #148 | matching release, entries(id, slot, name) |
| candidate | domain BuildSpec and CandidateGenerator | input_id, catalog_id, resolved, items(slot, entry_id or null for unknown) |
| deficits | evaluation LegalityValidator | input_id, candidate_id, items(id, stat, unit flat count or pct percentage points, required, actual, status met/short/unknown) |
| timeline | combat and ScenarioSpec, #158 | input_id, candidate_id, unit ms, ordered events(id, t from start, duration, kind, ref to equipped entry or null for no reference) |
| outcome | evaluation Evaluator | input_id, candidate_id, deficits_id, timeline_id, status, dps, unit dps |
| frontier | Ranker.aggregate, #162 | input_id, unit dps, points(outcome_id, dps, cost, cost_unit exalted), excluded outcome IDs |
| report | report consumer, #165 | input_id, frontier_id, status, best_outcome_id, best_dps, unit dps, unresolved outcome IDs |

Use integer milliseconds and counts, finite numeric DPS (damage per second)
and Exalted equivalents. Transport values without rounding. Unknown actuals
must be null. A known shortfall remains measurable, including negative actuals.
Either condition blocks a score. Outcomes and reports are resolved or unresolved.
An unresolved outcome carries null DPS, appears only in exclusions and yields
null best ID and score. Never infer a zero, item or missing reference.

Decode with `validate`, serialize with `domain.codec.to_jsonable`, and compute
`digest` after representing integral floats as integers, using domain canonical JSON (sorted keys, ordered arrays, compact UTF-8,
SHA-256). The synthetic run fixtures have the following identities.

| Fixture | Report | Digest |
|---|---|---|
| example(False), cand_1 | out_1, 1500 DPS | de9aa3867deaad8402ae5f015e02e14b469d3a717d1225dd81f2c17a0c8f9529 |
| example(True), cand_partial | out_partial excluded, null DPS | f5f0eb1ef222a0ed7d544825809cb8c0c694eefad8747e58058ffd882dcb0cf5 |

Only the verifier loads whole fixtures. The `development` decoder accepts just
input and catalog matching the pinned synthetic source hash and a development seed. The subprocess regression
uses an empty directory, isolated interpreter, stdin and a read-denial probe.
This detects accidental access by the synthetic consumer. It cannot certify
an OS sandbox, the provenance of arbitrary strings or a future search engine.
#147 and #158 must seal actual inputs, and #163 must demonstrate containment
with the real generator before #168. Bind real runs to immutable source,
patch, rules, scenario, policy and market hashes under the existing RunManifest.
