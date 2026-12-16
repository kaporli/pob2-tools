# Chayula comparison protocol v1

[Editable settings](../../benchmarks/chayula/protocol.json) govern #145.
Freeze this revision for comparisons. Change a default in a copy with a new
protocol ID and record the reason, diff and affected reruns on #145 before
measurement. Never pool revisions. The four-hour #143 comparison stays separate.

## Parents

* **A** uses the saved level 31 character, 38 regular passives and zero trade spend.
* **B** adds the owned Enfolding Dawn option (100 Spirit, zero acquisition cost)
  and a five Exalted Orb trade cap.

Verify patch, inventory, stocks, sockets, quest state, refund order, gem access,
prices and acquisition legality. Preserve the owned option separately from the
save. Missing evidence makes affected claims inconclusive. Apply
[D08](../decisions/D08-model-based-evidence.md) to critical unknowns.

## Encounter and survival

Use a ten-pack route with continuous movement, setup and resource carryover,
plus separate stationary and scripted moving boss encounters. Freeze start
states, windows, death, stall and timeout rules under #158. Keep every failure.
A balanced pick requires legal, supported play, survival and completion on
every route and survival through both boss windows or an earlier kill on each seed.

## Balanced ranking

1. Take eligible candidates. Let T be the top eligible median stationary DPS.
2. Keep candidates with median stationary DPS >= 0.90 × T.
3. Order by median clear time, p90 clear time, spend and canonical ID, ascending.

Parse JSON fractions as decimals from their original text. Use one result per scenario seed, arithmetic midpoint median, nearest-rank p90
and lexicographic canonical IDs. Compare unrounded decimal values, zero epsilon,
inclusive thresholds and exact ties. Use half-even display rounding only, with
precision from the settings. Missing metrics cannot win. Return no balanced pick
if none qualifies. Separately show highest stationary DPS and fastest complete
clear within each legal, supported case even when fragile, alongside failures,
mobile DPS, setup, survival and sensitivity. No fast partial route counts as
a complete clear. Report conditional picks if plausible rules reverse rankings.

## Tiny oracle

For shared paths, conditional links and enabling gear, independently enumerate
each finite domain. Exact mode must recover every legal ID, tied winner and
nondominated ID with zero illegal outputs. Incomplete enumeration fails.
For bounded mode allow 10,000 expansions or 60 seconds per method, case and
seed (11, 23, 47). Require on each run at least 90% recall (intersection of
canonical frontier IDs divided by reference frontier size) and at most 5%
regret separately for maximum stationary DPS and minimum median clear time.
Divide absolute gap by absolute reference value. Zero requires exact match.
Fail empty, failed or illegal output. Detect an intentionally omitted enabling pair.

## Full runs

Use seeds 11, 23 and 47 for imported, greedy, hand-built and search methods.
Per method, seed and case allow 10,000 expansions or 60 seconds of development
policy tuning, then 100,000 expansions or 1,800 seconds of comparison.
Stop at the first cap. Charge each proposed state before deduplication,
pruning or cache lookup. Include evaluation time. Use identical hardware,
worker count, empty starting caches and monotonic wall time. Record actual
counts, elapsed time, stop reason and archive hash. Never transfer unused
budget. Label full results best observed. Check repeatability separately at
fixed expansion count with caches on and off.

## Splits and sealing

Before tuning, #158 commits hashes for disjoint development and sealed route
and boss geometries and a private list of ten distinct sealed seed IDs outside
the development set. Hash canonical JSON with a private random nonce to prevent
guessing. An independent custodian checks disjointness. Freeze patch, input,
market, rules, scenarios, toggles, baseline and protocol hashes in the manifest.
Keep sealed inputs, expected answers, benchmark notes and challenger panels
outside the generator environment. Stage only reviewed code and validated
development data in a clean offline worker with no access to the source checkout,
private stores or audit credentials. Lock finalist IDs, policies and the pick
before separate audit-only replay. No regeneration or tuning after disclosure.

## Blind audit

For each of A and B require a legal supported balanced completion on every
sealed seed. Compare against the imported baseline with the same encounters.
Require median clear time <= 99% of imported time and stationary DPS >= 90%
of imported DPS. If import fails a route, require full completion instead of
the time comparison. Retain the DPS floor where comparable. Preregister a
minimal legal repair for an illegal import. Missing comparator evidence makes
the audit inconclusive. Preserve stronger missed challengers. Require both
cases to pass. Browser and PoB replay are separate from #167 Maxroll fidelity.

The supervising reviewer checks the worker submissions and a fresh reviewer
challenges the integrated revision. Code-owner approval remains independent.
