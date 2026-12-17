# Scripted route clock for #160

[clock.py](../../pob2-optimizer/pob2opt/chayula/clock.py) advances scripted
actions on a single millisecond clock. Load a public #158 scenario, call
new_state once, then carry the returned state across run calls. At a script
boundary pass the next segment. If interrupted with until_ms, pass the same
script to resume. Never reset state at pack boundaries.

The current time is elapsed time. Interval records can overlap. Travel
locks out other scripted actions, while scheduled kills, cooldowns, existing
flask effects and regeneration continue. A movement interval is emitted
once on completion. Positions at partial cuts use path length. Single
integer-coordinate walks use #158 travel_ms. Other paths use Euclidean
length rounded up to whole milliseconds. Use a blocked-dash fallback walk
only if the scenario allows walking.

Setup checks pack trigger eligibility at the scripted time. Leader index
zero and pack.index IDs follow #158. Setup and cleanup can have durations.
An attack checks target existence, optional range and payment at start,
then resolves damage at completion. Pending kills at the same instant resolve
first. Scripts supply damage and resource policy. No actual combat or enemy
AI is inferred. finish checks a route, including every spawned survivor.
For #161 apply scenario-specific boss and stall rules separately.

## Reproduction

Run python -m pytest tests/unit/test_chayula_clock.py -q with pob2-optimizer
on PYTHONPATH. All 35 tests passed on Python 3.10 and 3.12. Public scenario
IDs and hashes are pinned by benchmarks/chayula/scenarios/manifest.json.

| Case | Expected and observed |
|---|---|
| trace_line_100m | 20000 ms at 5 m/s and 10000 ms at 10 m/s |
| trace_blocked_dash | 2000 ms walk, 300 ms dash when unobstructed |
| trace_two_pack | 15000 ms total, 10000 walking, 86 mana, cooldown ready at 23000 |
| trace_rare_solo | Leader retained, survivor blocks success |
| Synthetic A and B | All split points tested reproduce concatenated state and ordered events |
| Synthetic overlap | Kill at 3000 ms inside 10000 ms walk, elapsed 10000 ms |
| Exhausted flask | No reuse after travel, overlapping effect charged no extra time |
