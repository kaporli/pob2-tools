# Primary skill cost catalog

Use the [pinned offline tools](chayula-client.md) from the Windows Python
environment. The command reads the Steam installation and prints aggregate
counts and SHA-256 digests. Repeat with unchanged inputs to verify the result.

```powershell
$env:PYTHONPATH = "$PWD/pob2-optimizer;$PWD/pob2-mcp"
python -m pob2opt.catalog.skill_costs --install $steamGameDirectory --tools $toolsDirectory
python -m pytest -q tests/unit/test_skill_costs.py
```

For engine code, call `pob2opt.catalog.skill_costs.capture(install, tools)`
with absolute Paths. Keep the returned snapshot private. Its schema is
`catalog.skill_costs/1`. The snapshot digest covers build, bundle and logical
file hashes, tool versions, DAT schema digest, links and projected levels.
The level digest covers only the ordered rows, including source indices.

Each (effect_id, level) has one entry for all gem variants sharing that
primary effect. Join links to levels by effect_row in the same capture.
level_row locates GrantedEffectsPerLevel. Each component pairs CostAmounts
with the corresponding GrantedEffects.CostTypes entry. type_row identifies
CostTypes, which supplies the type_id and divisor. Retain the original
integer amount and divisor. A zero amount differs from an empty list.
Neither certifies that a skill is free in the simulation.

This projection has no character, skill allowlist or progression filter.
It covers primary gem effects only. A periodic component may coexist with
an upfront payment. Preserve both until a versioned resource rule specifies
when to pay, how to scale percentages, and how to round. The extraction
cannot establish final supported costs, triggered skill behavior, eligibility
or patch parity. Do not feed a raw rate into the encounter's flat cast cost.

## Base mana replay under #80

Use `combat.catalog_replay.CatalogReplay(snapshot, expected_hash)` once per
pinned snapshot. Supply the previously reviewed snapshot digest from the
catalog command. The immutable index detaches the payment amounts from later
changes to the input. The one-shot `replay` API reports unsupported snapshots
as gaps. Direct construction raises on invalid snapshots.

```python
from pob2opt.combat.catalog_replay import CatalogReplay
from pob2opt.combat.encounter import Actor, Action, Target

engine = CatalogReplay(snapshot, expected_hash)
actor = Actor(10, mana_max=20, mana_reserved=5, mana_regen_per_s=2)
requests = [(Action(t, effect_id, "target", 1, 100_000), level)
            for t in (0, 500_000, 1_000_000)]
report = engine.run(actor, [Target("target", 100)], requests, 2_000_000)
```

The example supplies synthetic timing and damage. Rule `base-flat-mana/1`
uses exact primary non-support IDs and levels. It checks every request before
simulation. It accepts a single explicit Mana amount with divisor 1, including
an explicit zero. Missing, mixed, percentage and per-minute components,
support effects and caller-supplied nonzero costs stop the entire script.
The returned bindings follow request order. The trace records actual spending
in event order. An unaffordable attempt skips without payment. A later
decision may try again. Payment occurs once at cast start. Travel, impact
and periodic ticks never repeat the payment.

Regeneration uses an integer rate per second, carrying millionths of a point
through every decision. The pool caps at maximum less the fixed reservation.
Supply maximum mana whenever using these options. Recovery ends at last
target death or the duration limit.

The pinned [PoB exporter](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/ce566eac45ea8a86477f513c7ee65a1ebe60014e/src/Export/Scripts/skills.lua#L246-L248)
pairs amounts with resources. [CalcOffence](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/ce566eac45ea8a86477f513c7ee65a1ebe60014e/src/Modules/CalcOffence.lua#L2219-L2223)
also processes modifiers and conversions. This base-only model excludes those,
support multipliers, dynamic reservation, charge consumption, trigger rules and
eligibility. A modeled result cannot certify a build or change ranking coverage.

### Offline verification

```powershell
python -m pytest -q tests/unit/test_catalog_replay.py tests/unit/test_encounter_recovery.py tests/unit/test_encounter.py tests/unit/test_skill_costs.py
python scripts/check_catalog_replay.py --install $steamGameDirectory --tools $toolsDirectory --expected-hash $expectedHash
```

The checker reads the client twice and compares each payment to its source
row. It also checks that one point below every positive amount prevents casting.
After a patch, review the new snapshot and rerun these checks before changing
the pin. Preserve prior reports and hashes.

## Companion timing catalog

Run the following twice against the same installation. Compare snapshot hashes
and check that cost_snapshot_sha256 equals the skill_costs snapshot digest.

```powershell
python -m pob2opt.catalog.skill_timing --install $steamGameDirectory --tools $toolsDirectory
python -m pytest -q tests/unit/test_skill_timing.py tests/unit/test_skill_costs.py
```

The timing reader adds fields to a private mechanics read. Calling
`pob2opt.catalog.skill_timing.capture(install, tools)` produces
`catalog.skill_timing/1` with the same primary effect and level keys as
the cost catalog. Verify the cost snapshot digest before joining. Source
row indices are local to the same capture. The CLI reports aggregate
counts only. Revisit the projection after patch, tool or schema changes.

The [pinned exporter](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/ce566eac45ea8a86477f513c7ee65a1ebe60014e/src/Export/Scripts/skills.lua#L270-L283)
divides Cooldown by 1,000 for seconds and does the same for
[CastTime](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/ce566eac45ea8a86477f513c7ee65a1ebe60014e/src/Export/Scripts/skills.lua#L432).
We convert both from integer milliseconds to microseconds. AttackTime,
AttackSpeedMultiplier, cooldown group and bypass values retain their raw
encoding. Stored uses and the flag for paused cooldown recovery are preserved.

This catalog provides base inputs only. Never infer a zero-duration action
from zero CastTime, use a raw attack multiplier as an action rate, or ignore
stored uses and cooldown exceptions. Resolution of animation, weapon speed,
triggers and modifiers remains separate. These fields do not certify
eligibility, final timings or patch compatibility.
