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
