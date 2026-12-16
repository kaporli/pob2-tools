# CH-13 scenarios v1

Synthetic fixtures, hand-check helpers and sealing for #158. The
[protocol](chayula-protocol.md) sets the rules, the [handoffs](chayula-handoffs.md)
set the timeline event shape. [scenarios.py](../../pob2-optimizer/pob2opt/chayula/scenarios.py)
owns loading, validation and sealing. Fixtures are in
[benchmarks/chayula/scenarios](../../benchmarks/chayula/scenarios). Nothing here
is measured game data. It does not use the persisted `ScenarioSpec` record.

## Commands

From the repository root (PowerShell). `PYTHONPATH` makes sure the checkout is
imported, not an older editable install.

```
$env:PYTHONPATH = "$PWD\pob2-optimizer"
python -m pytest tests/unit/test_chayula_scenarios.py -q
python -m pob2opt.chayula.scenarios verify
```

Only the audit custodian runs `verify --private <sealed directory>`. For a new protocol revision use `freeze` and then `seal --out <empty directory outside all clones>`.

* `freeze` writes development hashes into `manifest.json`. It refuses to run twice.
  This revision is already frozen.
* `seal` draws ten sealed variants from `secrets`, writes them with their nonces to
  `--out`, and adds only salted commitments to the manifest. It refuses a non-empty
  directory, a directory inside this checkout, an unfrozen manifest and a manifest that
  already holds commitments. Commit the updated manifest, never the directory.
* `verify` checks fixtures, protocol hash, development hashes and commitment shape.
  With `--private` it also checks the sealed data (custodian and audit only).

## Format

JSON, integers only (floats are rejected). Version `chayula.scenario/1`, IDs follow the
handoff pattern. Units: metres, m/s, milliseconds, hp, resistance percent
(order physical, fire, cold, lightning, chaos). Unknown, extra or missing fields
are errors. Any key containing `weight`, `score`, `build`, `reference`, `winner`,
`expected` or `answer` is rejected.

| Field | Meaning |
|---|---|
| `kind` | `route`, `stationary_boss`, `moving_boss`, `trace` |
| `split`, `seeds` | `development` with 11, 23, 47, or `sealed` with one private seed |
| `start` | position, life, mana, state (`idle`) |
| `actions` | permitted: `walk`, `attack`, optional `dash` (range m, duration ms) |
| `packs` | position, member offsets, stats (life, resistances, one repeating hit), leader, spawn trigger, scripted `move` |
| `obstacles` | rectangles blocking `walk` and/or `dash` |
| `finish` | position and radius, null for bosses |
| `required` | pack IDs that must die |
| `completion` | `clear_route` or `kill_or_survive` |
| `timeout_ms`, `stall_ms` | overtime and stall limits |
| `jitter_ms` | seeded spawn jitter bound |

Spawn triggers: `start`, `proximity` (radius), `time` (at_ms), `kill` (earlier pack).
Pack kinds: `dense`, `scattered`, `magic`, `rare_adds` (leader first, then adds),
`rare_solo`, `straggler`, `boss`. A route has exactly ten packs, all required, with
at least dense, scattered, magic and rare_adds.

## Fixtures (development)

| ID | Purpose |
|---|---|
| `route_dev` | continuous ten-pack route, 440 m, one kill trigger, one timed spawn, a wall and a dash-blocking ledge |
| `stationary_boss_dev`, `moving_boss_dev` | 60 s window; the moving boss follows scripted waypoints |
| `trace_line_100m` | 100 m unobstructed line |
| `trace_blocked_dash` | dash crossing a dash-blocking ledge |
| `trace_straggler` | required pack spawned behind the player after a kill |
| `trace_rare_solo` | rare with no adds |
| `trace_two_pack` | two packs, hand-solvable |

Traces are helpers and are never sealed. Expected values are in the test file only.

## Seeds and event inputs

`event_inputs(scenario, seed)` returns player-independent events in the timeline event
shape: a `hit_phase` per pack (first hit offset inside its interval) and a `spawn` per
timed pack (`at_ms` plus up to `jitter_ms`). Values come from SHA-256 of seed and label,
so they are stable across Python versions and two loads match. A seed not listed by the
scenario is an error.

## Outcomes

`classify(scenario, run)`, first match wins. `run`: `life_min`, `elapsed_ms`,
`max_idle_ms` (longest span without a kill or progress), `killed`, `finished`.

| Outcome | Rule |
|---|---|
| `death` | `life_min <= 0` |
| `overtime` | `elapsed_ms > timeout_ms` |
| `stall` | `max_idle_ms >= stall_ms` |
| `incomplete_kill` | route: a required pack alive or finish not reached. Boss: ended before the window with the boss alive |
| `success` | route: all required dead and finish reached. Boss: killed, or alive at `timeout_ms` |

Movement helpers: `travel_ms` (straight walk, rounded up), `leg` (dash only if asked,
allowed, in range and unblocked, else walk), `position_at` (exact scripted position),
`hand_trace` (walk, kill, walk; kill time is pack life divided by DPS). These check
the fixtures by hand. They are not a simulator.

## Splits and sealing

Development and sealed variants share no geometry hash and no point (start, finish,
obstacle corner, enemy position, waypoint), and no seed. A sealed variant is a route,
a stationary boss and a moving boss built from one seed by `sealed_bundle`, so the audit
can replay it in seed draw order, excluding earlier layout hashes. Geometry is relative to the starting position. Each of the four parts per variant (route, stationary boss,
moving boss, seed) has a commitment `sha256(nonce|label|canonical JSON)` using the variant’s
256-bit nonce and a distinct label. The ten seeds also have a list commitment. The manifest also holds the
development hashes (canonical JSON of each fixture and its geometry) and the protocol
hash. Private files hold seeds, nonces and bundles. Keep them out of the generator
environment. Nothing is regenerated or retuned after disclosure.

## Assumptions and limits

* Synthetic stats, speeds and layouts. No real monster, boss or patch data.
* The development route and bosses are hand written, the sealed ones are built by code.
  They share the schema and validator but not the exact shape, so sealed layouts differ
  in positions, offsets, stats obstacle placement and pack order.
* The commitment scheme only hides the data if the nonce stays private. Disjointness is
  checked by the custodian with `verify --private`. The public check cannot see it.
* The checkout guard refuses only this checkout. Choose `--out` outside every clone.
* No score, ranking or DPS logic, and no simulator. Downstream consumers must use
  `classify` and `event_inputs` as given or version the scenario.
