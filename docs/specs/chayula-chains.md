# Diagnostic chain traces for #157

The finite [resolver](../../pob2-optimizer/pob2opt/chayula/chains.py) runs
one owner and two explicit #155 hypotheses. Use from_hits with one #156
projectile bound and its parameters. Pass manual pops separately, once.
The adapter preserves source, target, impact time, post-mitigation direct
damage and individual expiry. Filter by owner before calling. The resolver
is a synthetic event model. None of the ten unknown mechanics is promoted.

## Timing and limits

Amounts and squared distances use fractions. Expiry is exclusive. A time
batch applies new stacks, manual pops and direct damage, then resolves
deaths in waves. Each wave marks all lethal targets before selecting
recipients. Nearest living target within the inclusive radius wins, with
ID as tie breaker. Transfer reads the original or empty store, depending
on order. It retains each source expiry. A death consumes the remaining
store once. Death blast damage equals the consumed amount times the
specified coefficient. Manual pop damage uses one per unit on the target.
These assumptions do not establish live rules.

This uses the expiry-first convention from combat/events.py. Batching
simultaneous deaths requires a separate wave step. The legacy dreamer.py
single-target expected-value cycle does not model these deaths. There are
at most 64 targets, 256 input events and 256 stack applications. Each target
can die once. At the wave limit, report pending targets and a failure.
Do not score an incomplete trace. Signed health includes negative overkill.
Consumption and remaining stores cannot be negative.

## Verification and handoff

Run python -m pytest tests/unit/test_chayula_chains.py tests/unit/test_chayula_hypotheses.py -q
with pob2-optimizer on PYTHONPATH. Synthetic cases and observations follow.

| Test | Expected and observed |
|---|---|
| Lethal projectile | 100 stored, transfer 1/5, recipient gains 20 or 0 |
| Boundary | Distance 10 included, 10.000001 excluded |
| Simultaneous deaths | Both donors bypass each other, all 24 target permutations agree |
| Expiry | Transferred store available at 999 ms, absent at 1000 ms |
| Secondary deaths | Three unique deaths in waves 0, 1, 2. At limit 2 the third remains pending |
| Isolated target | No transfer and no secondary damage |
| Reversal | Survivor has 10 or 30 life, changing the pick against a fixed 20-second comparator |

For #159 and #161, preserve each conditional trace. compare_orders compares
the same candidates and spend across hypotheses with the #162 frontier.
Conditional picks are diagnostics. Its ordinary reports exclude candidates
from supported ranking even if both orders agree.
