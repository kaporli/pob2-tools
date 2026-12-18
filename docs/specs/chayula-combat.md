# Conditional combat comparison

This extends [grant and dagger diagnostics](chayula-mechanics.md). The modules
under `pob2opt.chayula` use the public development pack and stationary boss
fixtures. All file inputs, local runtime logs and outputs stay private.

## Run

1. Prepare feasible XML copies and an original native spend budget with
   [snapshot screening](chayula-live.md). Restrict passive exchanges to the
   connected pairs, preserve observed gem and equipment quantities, and keep
   a separate baseline. Only compare configurations with the same three
   attack identities. Removing a weapon can change the default attack.
2. In an unmodified disposable session call
   `combat_native.capture(session, xml_bytes, budget)`. It replays each
   attack separately and checks linked effects, allocation, spend, slot IDs,
   requirements and Spirit. Each native Spirit value describes the whole
   configuration. These checks do not certify every game rule.
3. Separately use `live_mechanics.probe` on a compatible copy, closing its
   session afterwards. For each skill take the smallest and largest count
   keys in its volley cases. Verify the input metadata again if equipment,
   quality or supports could change these values. Supply one reconciled
   Herald amount. Exclude cases with unsupported inputs.
4. Assemble one entry per candidate. For example, with synthetic count bounds

```python
from pob2opt.chayula.combat import optimize

options = {"baseline": dict(skills=rows, counts={"fan": (5, 6), "spin": (8, 9)},
                            chance=10, decay=12)}
result = optimize(options, [("fan",), ("stab",), ("fan", "spin")])
```

## Interpretation

- 64 paired cases cross two fixtures, two range/radius/phase triples,
  lower and upper projectile counts, contact cap on or off, per-use or
  per-contact Decay and lethal inclusion. These cases are sensitivities.
  They have no empirical probabilities.
- Rays hit the nearest circle. The standard fan uses a 60 degree spread.
  The spiral is approximated by a 360 degree volley. Each action recenters
  on a surviving target. The doubling accumulator starts at zero and advances
  once per projectile action. No chain, projectile travel, movement lock beyond
  the native cycle, spending of Darkness or enemy motion is inferred.
- Mean native hit damage already reflects accuracy. Target resistance slot zero
  scales that proxy. Hit recovery and application amounts use accuracy once.
  A direct kill consumes the stored amount in a simultaneous two-metre
  chaos burst with no transfer, expiry or recursive trigger. No manual pop.
- Mana is paid at action start, regenerates during locks and stalls, and caps
  at the starting pool. The plans describe uninterrupted demand for the full
  window. The actual damage ledger ends on death, clear or timeout. Packs run
  back to back with zero travel. Times describe combat alone.
- Each living enemy starts halfway through its fixture interval. Incoming
  events rotate through unmitigated physical, fire, cold and lightning in
  chronological order. The model uses native elemental resistances, a fixed
  evasion accumulator, shield recharge, life regen, timed leech, hit and
  kill gains. Incoming damage wins ties. Leech ends at full life. No armour
  formula, flasks, slow, interrupted actions or extra support procs.
- The ranker maximizes the worst normalized scenario score, then the mean.
  Within a case, damage dealt, survival credit and inverse clear time carry
  equal weight when applicable. Surviving through a clear or the time limit
  earns full survival credit. Failed clears earn zero clear credit if anyone
  clears. A leading score can still represent failure. Check death_ms and
  clear_ms, report tied choices, and rerank within each contact assumption
  before drawing conclusions. A changed winner needs gameplay validation.
