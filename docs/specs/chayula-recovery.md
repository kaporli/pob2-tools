# Decay recovery and attack screening (#192)

## Reproduction on Steam 27464856

Use [the pinned offline reader environment](chayula-client.md) in PowerShell 7.
Check Steam app 2694490, StateFlags 4 and build before and after the read.
Use a fresh private output directory. Keep all raw output local.

```powershell
$node = "$toolsDirectory/node_modules/node-win-x64/bin/node.exe"
& $node --test scripts/chayula_decay.test.mjs
& $node scripts/chayula_dat.mjs $steamGameDirectory $toolsDirectory --decay > "$privateOutput/decay.json"
python scripts/chayula_cadence.py "$privateOutput/decay.json" > "$privateOutput/screen.json"
Get-FileHash "$privateOutput/*.json"
python -m pytest -q tests/unit/test_chayula_cadence.py
```

Two extractions matched SHA-256
`5feb50de5b613db7b2966721882ec426e69355f09bc18ed4668de48db851f475`.
Screen SHA-256 on Windows was
`d35f03feb4ab36f22f300b5ce299458f6b3cb65a657a8d19ea7a1add6b12352f`.
The capture includes bundle, DAT and schema digests. The normal client refresh
and verify against experimental PoB 3d6df1a6600976d50131baa5698e606f31e51db5
matched with 112655 fields accounted and 39757 quarantined. Patch equivalence
remains unverified. Keep [the previous audit](chayula-rules.md) separate.
No changes to the runtime pin, supported rules, blind data or recommendation gate.

## What the installed tables establish

Row numbers start at zero. Inspect decay.effects by GrantedEffects.Id.
Compare against src/Data/Skills/other.lua in the experimental revision.

* HeraldOfChayulaPlayer set 559, GrantedEffectStatSetsPerLevel row 19377.
  FloatStats resolved through Stats.Id and paired with BaseResolvedValues
  give 25 Decay on eligible non-Herald attack hits and 249 for the indicator
  at skill level 9. Level 8 gives 21 and 212. Neither level is assumed owned.
  KeywordPopups 1069 describes a visual threshold tied to removal skills.
  Neither an expiry time nor a stack cap follows from that threshold.
* Set 562 has raw radius 20, one Chaos damage per Decay consumed and
  cannot_inflict_decay. Snap delay fields are 50 and 200 ms, depth 1.
  HeraldOfChayulaActivePlayer set 561 instead carries its own depth 20.
  Keep these fields separate until the calling paths are known.
* BuffDefinitions 3339 and 3340 separate DecayTracker from decay_gain.
  Merge modes 11 and 1 alone give no reliable stacking rule.
  The experimental PoB src/Modules/CalcPerform.lua lines 212–315 models
  per-second effects. ConfigOptions.lua line 1774 explicitly leaves the
  Herald contribution to manual input. It cannot validate our hit count.

## Linked buffs (#194)

Resolve BuffDefinitions.Stats against Stats.Id before interpreting names.
The first reader matched six names. Following linked stats adds three rows
and leaves the attack screen byte-identical. Inspect decay.BuffDefinitions.

* Row 3360 herald_of_chayula links stat 27653 for Decay on non-Herald attack
  hits and 28126 for the explosion trigger with a skill instance on a killing
  blow. These are separate fields. They establish neither per-strike callbacks
  nor whether the killing hit adds Decay before consumption.
* Rows 1161 soulrend and 3011 blight_degen reference 27468 for Decay lost
  per minute. Neither the Herald nor the tracker has that reference. Applying
  this rate universally as natural expiry would be unjustified.
* Legacy name matches and unrelated GameConstants remain raw leads only.
  Reject broken foreign keys. Keep transfer, stacking, lifetime and event
  order unresolved.

## Which uncertainty can change the choice?

The level-31 screen joined 2083 effect/level pairs across 242 attack effects.
All pairs exist in the independent refresh of the same installed catalog.
After filtering for manual gem hits with a weapon requirement, zero cooldown
and no fixed attack time, 153 effects remain in 25 exact requirement groups.
This excludes some useful skills. It establishes neither ownership nor
equipability. Treat speed ties at their lowest observed level as representatives.
The runner-up with two hits is a sensitivity test. Never prune the search by it.

For example, the Quarterstaff group has 14 effects. Ice Strike and Tempest
Flurry tie at 1.4 times weapon speed using CalcOffence.lua lines 3041–3042.
After screening, inspect their combo rows 272–273 and 418–420 in decay.combos
and src/Data/Skills/act_int.lua lines 13567 and 22136. Assume uninterrupted
cycles, final speed modifiers applied multiplicatively, all contacts landing,
no extra bolt and a baseline of one weapon attack per second.

| Scenario | Qualifying hits per second |
| --- | ---: |
| Ice Strike, three hits | 1.4 × 3 / (2 + 1/0.50) = 1.050 |
| Tempest Flurry, one application per use | 1.4 × 4 / (2 + 1/0.65 + 1/0.55) = 1.045 |
| Tempest Flurry, three applications on use three | 1.4 × 6 / (2 + 1/0.65 + 1/0.55) = 1.568 |

The order flips. Resolve per-hit eligibility and sequence timing before
ranking sustained Decay. Mapping also needs area contacts, kill attribution,
recipient choice and the order of consumption, transfer and death.

## Offline REA feasibility

[REA Windows provider](https://github.com/morluto/rea/blob/66c9d5a0e93385a1e6d436e5aa4b76bf5370dc1c/docs/providers/windows-ghidra-p0.md)
was assessed separately. The pinned
DAT Node 22.16.0 falls outside rea-agents 7.2.0 engine requirements.
A separate local Node 24.22.1 environment with REA 7.2.0, Ghidra 12.2
and Temurin 25.0.5.1 passed the scoped provider health check. Offline
string search timed out during import after 330 seconds, then exhausted
the default 2 GiB Java heap with a longer deadline. A 5 GiB reduced
analysis failed at the Ghidra database checkpoint with one locked buffer.
The bridge returned no search result. This says nothing about whether
the code implements the mechanic. A separate read-only local string count on
PathOfExileSteam.exe SHA-256
`56da1c396ec47d498d51139d908df72316128c760c0da226f691973699c3d679`
found one UTF-16LE DecayTracker and two decay_tracker occurrences.
Names alone establish no game logic. Next inspect offline client evidence
for contact and tracker semantics, preserving unknowns for server-only events.
The private validation set remains sealed. Maxroll stays a separate delivery
check under #167.
