# P12 client inventory and row lineage (#133)

## Reproduction on Windows

Use the Python offline environment and the exact Node, DAT, WASM and schema
pins in [CH-03](chayula-client.md). The reader rejects another schema digest.
Use two clean checkouts of PathOfBuildingCommunity/PathOfBuilding-PoE2.
Set $pin to ce566eac45ea8a86477f513c7ee65a1ebe60014e (tree 0_5)
and $upstream to 2e216b11fc941eb494bbd5ac59c4d72723766a0d (tree 1_0).
Only the pin runs in the separate CH-03 comparison. The inventory reads both
as files. Select an existing private directory outside the checkouts and install.

```powershell
$env:PYTHONPATH = "$PWD/pob2-optimizer;$PWD/pob2-mcp"
$inputs = @('--install', $steamGameDirectory, '--tools', $toolsDirectory, '--pob', $pin)
$extra = @('--upstream', $upstream, '--out', "$private/report.json")
python -m pob2opt.chayula.p12 refresh @inputs @extra
python -m pob2opt.chayula.p12 verify @inputs @extra
python -m pob2opt.chayula.client refresh @inputs --out "$private/catalog"
python -m pob2opt.chayula.client verify @inputs --out "$private/catalog"
python -m pytest -q tests/unit -k p12
$env:POB2_ROOT = $pin
python -m pytest -q tests/engine/test_chayula_native.py tests/engine/test_p02_t02_catalog_engine.py
```

Refresh creates a fresh report. Verify repeats extraction and compares all
canonical UTF-8 bytes. The printed SHA-256 covers code bytes too, so preserve
checkout line endings. Check the two match flags separately. Repeatability
alone allows a stable disagreement. Keep all raw and generated data private.
No game launch, account, gameplay recording or installation change is involved.

## Observation and scope

Steam app 2694490, StateFlags 4, build 27491293 on 2026-12-18.
The chayula.inventory/1 sources object binds the build, tool versions, schema
and extractor digests, both Git revisions, 17 physical paths with byte counts
and SHA-256 (two executables, index and 14 consumed bundles), and 15 logical
file hashes (14 DAT tables and the passive graph). Inventory scope is the
inputs consumed here. Every consumed bundle digest is checked after reading.
The Steam build alone cannot identify server rules. patch_verified stays false.

Follow [PoB export guidance](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/ce566eac45ea8a86477f513c7ee65a1ebe60014e/CONTRIBUTING.md)
and [skills.lua](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/ce566eac45ea8a86477f513c7ee65a1ebe60014e/src/Export/Scripts/skills.lua#L139-L163).
Resolve foreign keys as zero-based row indices within this capture using
[DAT schema](https://github.com/poe-tool-dev/dat-schema) names and PoE 2
validity. Preserve unknown columns as unknown. Compare stable IDs across builds.

* gem_links records 1,492 primary links. SkillGems[35].BaseItemType points
  to BaseItemTypes[498].Id (Metadata/Items/Gems/SkillGemFlickerStrike).
  GemEffects[36] gives FlickerStrike and GrantedEffect 37 gives
  FlickerStrikePlayer with IsSupport false. samples.gem checks the three IDs
  and active attack classification against src/Data/Gems.lua lines 646–669.
  AdditionalGrantedEffects and triggered damage ownership are outside this join.
* Strength1 records Mods[0].Stat1 to Stats[563].Id additional_strength
  and Stat1Value [5,8]. samples.mod checks the display range in
  src/Data/ModItem.lua line 5. This says nothing about item eligibility.
* changed_files maps selected relative paths to old/new SHA-256 or null
  for absence. Normalize UTF-8 BOM and CRLF in Lua and text. The 185 changes
  cover selected exports, data, trees, classes and modules. This is a review
  list for #117. No code update or compatibility decision follows from it.

## Seed questions and remaining evidence

| Question | Offline sources | Unresolved |
|---|---|---|
| Level, slots and supports | SkillGems.MinLevelReq, ItemExperiencePerLevel, GrantedEffects allowed/excluded active skill types, PoB ItemSlotHelper and CalcSetup | Progression and conditional support predicates (#129), including Trinity and Living Lightning |
| Costs and resource uptime | GrantedEffectsPerLevel.CostAmounts, CostTypes.Divisor, stat sets and PoB ConfigOptions | Activation frequency, buff uptime and Rage assumptions (#126) |
| Hit and ailment ownership | GrantedEffects.StatSet and AdditionalStatSets, GrantedEffectStatSetsPerLevel, PoB CalcOffence and CalcTriggers | Flicker, Charged Staff buff versus shockwave, Whirling Assault and Herald event order (#127) |
| Stonefist | PassiveSkills[7333] graph ID 39595 links Stats[25770] ascendancy_hand_wraps and Stats[26752] ignore_attribute_requirements_for_gloves, both 1 | Glove base substitution, explicit modifier handling and requirement checks (#134) |

The two sample joins require no binary analysis. Before any targeted offline
analysis, check data-driven mappings and upstream implementation. Only a
remaining client-side transformation without a table or PoB definition is
a candidate under #134. Client files cannot establish authoritative server
hit scheduling. Keep plausible alternatives explicit and rankings conditional.
No rule promotion under #135 or gameplay validation is claimed.
