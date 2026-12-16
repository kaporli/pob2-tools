# Dreamer's Wrath benchmark

An Acolyte of Chayula repeatedly uses Whirling Blades to build Decay on one boss and manually detonates it with Dreamer's Wrath. This is a second, diagnostic-only benchmark beside Flicker. It uses the same event queue, mana accounting and flask policy. The build score remains null because the conversion, overlap and timings need gameplay calibration.

## Level 31 Enfolding Dawn comparison

The starting point is the previous Apostle setup. Only the difference in equipment prices counts against the upgrade budget. The owned Enfolding Dawn is a zero-cost candidate with 100 Spirit. Its example roll has 17% elemental resistance. The Act 1 reward supplies 30 more Spirit. Withering Presence, Clarity II and Precision II reserve 70. [Attrition](https://poe2db.tw/us/Attrition) and [War Banner](https://poe2db.tw/us/War_Banner) reserve 30 each. The two level 9 gems require 32 Strength and Dexterity. Despair needs 57 Intelligence.

Putting on Dawn and Rondel of Fragility together leaves 12 Strength and 46 Intelligence. The available Dexterity passives cannot cover both deficits. The search found three completions costing two exalts in total. The strongest uses a Linen Belt with 67 mana, 17 Strength, 34% flask mana recovery and 0.33 charges per second. It changes three Dexterity nodes to Intelligence and one to Strength. Wondertrap or rare attribute boots also make the combination feasible. Adding Wondertrap to the belt and amulet gives 44 Strength, 54 Dexterity and 61 Intelligence without changing the prior tree.

The staged runs compared chest, amulet, belt and boots across manual and automated curse profiles, then checked gloves, Withering Touch and cheaper reservation sets. They did not enumerate every possible cross-product. At 120 seconds the final setup delivered 53.1% more modeled Decay damage than the starting setup, and 4.1% more than the strongest tested alternative with the original chest. The latter uses Attrition and Precision I without War Banner or Clarity. With no flask the rare boots were stronger than Wondertrap. These ratios assume a continuously present boss, a one-metre distance, Blind off, a single potential contact per attack and the best of one through eight uses per detonation. The damage estimate excludes War Banner uptime, culling, changes in Wither stacks and direct attack damage.

The simulation casts manual Despair before the first pop and refreshes it when it would expire by the next pop. It pays the PoB mana and action time, assumes immediate curse application on cast completion, and treats [Blasphemy](https://poe2db.tw/us/Blasphemy) as a persistent reservation. Attrition adds one percent per two seconds of continuous presence up to the cap read from PoB. Clear any static enemy presence duration before measuring. Local flask data is adjusted for global mana recovery, recovery rate, charges used and passive generation.

## Earlier level 31 damage comparison

The highest modeled contribution from consumed Decay used **Apostle of Decay**, the three 13% Chaos Damage nodes, Crown of the Victor, two 40% Ming's Hearts and the revised skill links. The apostle route reallocates the original four Blind points and the four points ending at The Soul Meridian. Total spending remains 38 regular and two ascendancy points. At Herald level 11, Apostle alone takes expected Decay per hit from 51.34 to 65.28 before rounding.

The rerun crossed two skill panels (imported and revised), two trees (decay and apostle), two second rings (Ming's Heart and Empyrean Finger) and two Blind states. The rest of the equipment was fixed. Each state tested eight cadences. With Blind off, a one-metre distance, one potential contact per use, a mana flask and a 120-second window, the leader had 347 life. Replacing the second Ming's Heart with Empyrean Finger gave 486 life and 12.2% less modeled damage. The top cadence was six uses per detonation. The model assumes curse coverage and omits the time and mana to reapply it. The comparison cannot establish global best gear or in-game DPS.

* Herald of Chayula uses Chaos Mastery and Close Combat II. Whirling Blades uses Rapid Attacks II, Efficiency II and Ricochet II. Actual terrain bounces remain unmeasured. PoB 0.26.0 left Decay Support inactive in both groups.
* Withering Presence uses Clarity II and Precision II. Despair uses Heightened Curse and Efficiency II. Shroud uses Conceal and Rapid Attacks I.
* The revised profile uses 70 of 72 Spirit, including 30 from the Act 1 reward. It has exactly 57 Intelligence for Despair. The original character capture had a Spirit deficit. The historical comparison below predates the reservation check.

## Historical two-slot comparison

The input was a saved Monk with 38 ordinary passives, no Eclipse, one linked Herald and a duplicate bare tree grant. The experiment used PoB 0.26.0 [3d6df1a](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/tree/3d6df1a6600976d50131baa5698e606f31e51db5) in a separate checkout. The repository's default pin lacks these skills. The market sample was 10 amulets and 3 helmets listed at one Exalted Orb each in softcore Conquerors of Wraeclast on December 16, 2026. Treat names as examples for stat searches. No trades were made.

Move the four points from the branch ending at **Distracted Target** (32721, 11836, 53471, 11871) into attribute 14446 off Dexterity 47976 and three 17% Decay passives (53756, 21377, 45922). Choose Dexterity unless the equipment needs Strength. Keep Chaos Mastery. Removing it in isolation drops the supported Herald from level 10 to 9 and base Decay per hit from 29 to 25. This initial search omitted Apostle of Decay and its life and ES penalties.

**Blind matters.** With owned gear, the Decay path raised expected Decay-derived damage per potential contact from 45.16 to 68.98 with Blind off, a 52.7% gain. With Blind continuously active it raised it from 65.81 to 72.90, a 10.8% gain. [Engulf blinds](https://poe2db.tw/Engulfed_In_Darkness), so the second comparison matters for a build maintaining Engulf. In the same test the alternative three 13% Chaos nodes (58022, 5186, 6800) beat the saved allocation only when Blind was off.

| Window | Best one-exalt example | Best pair up to two exalts | Life with pair | Attacks before detonation |
|---|---|---|---:|---|
| 5 s burst | Rift Heart | Rift Heart + Rage Guardian | 574 | 5 |
| 120 s, equipped flask | Brood Medallion | Rift Heart + Horror Visage | 576 | 4 and 8 tied |
| 120 s, no flask | Brood Medallion | Brood Medallion + Horror Visage | 607 | 1 |

Every winner uses the Decay route. All three pair choices survived the Blind sensitivity check. The comparison assumes the saved supports, one potential contact per Whirling Blades use, no kills and no defensive minimum. It compares windows from full mana. The horizon can favor landing a last pop just before time runs out. Try four uses for the sustained flask case and adjust based on actual hits. Avoid treating the cadence as a universal optimum.

* **Brood Medallion** has 78 accuracy, 72 total life, 67 mana and 22% fire resistance. It improves sustain while restoring critical damage compared with Ungil's Harmony. **Rift Heart** has 112 accuracy, 37 life, 12 Strength, 17% increased crit chance and 28% increased mana regeneration rate.
* **Horror Visage** has 121 accuracy, 93 life, 19 mana and 24% lightning resistance. It requires 22 Strength. With Brood Medallion, reassign 722 and 14446 to Strength to reach exactly 22. **Rage Guardian** has 165 accuracy, 91 life and 20% lightning resistance.
* Both helmets lose the old helmet's 10% fire resistance. The sustained flask pair has −37% fire resistance in the saved configuration. Check actual campaign penalties and quest rewards. This damage-only comparison leaves room for a safer choice.
* The captured Dense Colossal Mana Flask gives 165 mana over 1.7 seconds and spends 8 of 75 charges. The automated policy allows up to nine activations with no refills. The one-exalt sustained choice is unchanged if the flask is disabled.

## What was measured

[Wrath](https://poe2db.tw/us/Dreamers_Wrath) initiates the [Herald explosion](https://poe2db.tw/us/Herald_of_Chayula). The saved main group is Dagger Stab. Selecting Wrath produces zero average damage, and the linked Herald's Explosion gives 27.75 without any specified Decay. PoB [excludes Herald from automatic Decay generation](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/3d6df1a6600976d50131baa5698e606f31e51db5/src/Modules/ConfigOptions.lua#L1774).

The capture reads the linked Herald's effective level, base Decay from its Buff table, Whirling Blades' Decay modifiers and hit chance. It estimates the response per Decay by adding 10,000 and 20,000 flat Chaos locally to the explosion stat set, subtracting the original average, checking both slopes and restoring the original. It assumes added Chaos scales like the missing one-Chaos-per-Decay conversion. This excludes the once-per-explosion flat intercept. The PoB Explosion stat set has a 14% crit entry while the gem page lists 7%. Treat crit-dependent ratios cautiously.

Each simulated attack adds expected contacts × hit probability × Decay per landed hit. Wrath consumes the accrued amount once. Both actions spend mana at start and resolve on completion, counting only impacts before the horizon. The saved inputs give 1.211 attacks/s, 27 mana/attack and 0.391 seconds for a free detonation. Direct hits, Ignite, other sources of Decay, dynamic Wither, enemy movement, misses as random events and actual overlap remain outside the model. The JSON damage and DPS fields cover only the modeled contribution from consumed Decay. They have no standing as validated game damage.

Three trees × eleven amulet choices × four helmet choices gave 132 combinations including owned gear. Initially 42 had insufficient Strength. All 42 met reported requirements after a minimal reallocation of flexible +5 Dexterity nodes and a fresh engine calculation. The search does not attempt every attribute distribution, more distant paths, or complete legality validation. Two Blind states gave 264 distinct observations. Eight fixed cadences and three windows or flask policies gave 6,336 rotation comparisons. The leading two-exalt examples and the one-exalt sustained example were exported, reloaded and remeasured.

## Reproduce the comparison workflow

The commands below show the earlier two-ring and two-tree comparison. The exact character saves and trade snapshots are private, so this is a recipe for a comparable run. It cannot regenerate the historical totals from a fresh clone alone.

From the repository root in PowerShell, point POB2_ROOT at an existing checkout or clone the specified release once. Use a fresh output filename on each run. For the revised comparison prepare `source31.xml` with the original tree and skills, revised equipment, quest Spirit and enemy distance 10. Supply `damage.xml` with the revised links and `opts.json` with the alternative rare for Ring 2. These files are local inputs.

```powershell
git clone --depth 1 --branch v0.26.0 https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2.git runs/wrath-runtime
$env:POB2_ROOT = "$PWD/runs/wrath-runtime"
$build = "runs/source31.xml"
py scripts/dreamers_wrath.py $build --routes decay apostle --skills runs/damage.xml --items runs/opts.json --out runs/observations.json
py scripts/rank_dreamer.py runs/observations.json --use-flask --seconds 120 --budget 2 --out runs/summary.json --build $build --export runs/winner.xml
py -m pytest -q (Get-ChildItem tests/unit/test_dreamer*.py).FullName
```

Omit `--items` for equipped gear only. Otherwise provide a JSON object with arrays of PoB items per slot. The supported slots are `Amulet`, `Helmet`, `Body Armour`, `Belt`, `Boots`, `Gloves`, `Weapon 1`, `Weapon 2`, `Ring 1` and `Ring 2`. Supply distinct physical items for each slot. A raw string costs one unit. An object such as `{"raw":"Rarity: Unique\nEnfolding Dawn\nPilgrim Vestments\n+100 to Spirit","id":"my Dawn","cost":0}` represents an owned alternative. Use the full item text for real comparisons. Costs are nonnegative integers in a common unit and identifiers are unique within each slot. Equipped gear stays available for zero cost. Gem and respec costs are excluded.

Use `--optional-gem "War Banner" --optional-gem "Precision II"` to try every subset of these reservations in each supplied panel. A name absent from all panels raises an error. Removing a named primary skill also removes its links. The rank report includes `revert_one_slot` for individual substitutions and `unlocks` for blocked subsets of the winner. The latter lists the cheapest measured completions under the same route, skills and encounter, including alternate solutions when no single item is indispensable. The solver moves flexible +5 nodes among all three attributes after assembling the gear and checks the resulting requirements in PoB. Percentage modifiers, item self-requirements and possible equip orders still require independent validation.

Add `--skills revised.xml` to capture a second skill panel alongside the source panel. Repeat with distinct file stems for other link sets. Only the Skills element is copied. Include `apostle` in `--routes` when starting from the original case study tree. Each profile needs Whirling Blades and a linked Herald of Chayula. Set the source quest rewards and enemy distance before capture. The ranker skips negative unreserved Spirit, unmet attributes and supports missing from the active Whirling Blades or Herald explosion effects. Old captures remain readable for offline comparisons but need recapture before export.

Add `--helmet "Horror Visage"` or `--amulet "Brood Medallion"` at capture time to force an anchor. These item anchors are independent of passive routing. The default route is `original`. The `decay`, `chaos` and `apostle` alternatives require the case study starting branch. Multiple captures from the same XML, skill panels, pools, budget and anchors can be ranked together. Personal saves and listings stay outside version control.

The separate `scripts/rank_dreamer.py` command runs offline when both export flags are omitted. Use `--blind`, `--life-floor`, `--contacts`, `--seconds` and `--use-flask` to vary assumptions. The result includes a ranked list, winning observation and action trace. Export checks the source XML hash, rebuilds the assignment and refuses an observation mismatch after reload.

## Individual reviews

1. **Gear**. Verified budget pruning against the Cartesian product, anchored items against their full cost, and minimum repair counts against brute force including a 300 Strength shortfall. Integrated reallocation and remeasurement in PoB. An infeasible combination remains in the observation file with no ranking.
2. **Rotation**. Reviewed timestamp ordering, costs, starvation and reset on detonation. Added checks for unrepresentable horizons and non-finite intermediate damage, integrated the shared flask policy, and compared the winning trace with the scalar result.
3. **Eclipse**. The first implementation used constant drain and independent Glory input. Added a level-13 profile with three seconds of grace and drain stepping through 8, 16, 24 per second, the active gain penalty and Glory conversion from penalized Darkness. A 30 Darkness start without gains gives a modeled 5.25-second window. Explicit retention outcomes are 0 or 40. Counting overflow towards Glory is an explicit scenario switch. This standalone trace does not award uptime to the level-31 benchmark.

## Evidence and next milestone

[PoE2DB's Eclipse page](https://poe2db.tw/us/Eclipse) gives the grace period, accelerating drain, 100 Glory requirement, conversion and quality effects. The profile uses unmodified level-13 drain, assumes additive steps and treats cast events as completed activations. It does not simulate swap latency, cast interruption or stochastic retention. [Engulfed in Darkness](https://poe2db.tw/Engulfed_In_Darkness) limits the Impale source to 50 Darkness triggers per second. The replay approximates this with fixed one-second bins. [Belmund's Bane](https://poe2db.tw/us/Belmunds_Bane) specifies five Impales on hits with that weapon. The [Bloodmark data](https://poe2db.tw/us/Darkness) gives the amulet and dagger conditions. Feed qualifying hits, pickups and Impales once. Five Impales do not imply five Herald hits.

Offline checks should vary assumed overlap by target size, use fixtures with one, two and ten hits followed by a detonation and test the reported Decay Support and Bloodmark interactions as separate events. Bind the resulting evidence to a patch and add a coverage gate before promoting the diagnostic to a scored objective. Connect the Eclipse resource trace to the attack timeline only for eligible gear and levels. Compare ascendancies with their own legal skill sources and rotations under common encounter, budget and survival constraints. Use the bounded search as an oracle for testing learned candidate ranking.

## Follow-up passive comparison

The level 31 Dawn configuration used a 100 Spirit chest and 30 quest Spirit. The measured profile had 44 Strength, 54 Dexterity and 61 Intelligence against requirements of 32, 32 and 57. It reserved 130 Spirit. Its 238 life and weak elemental defenses are material limitations. The reference gear used Crown of the Victor, two 40% Ming's Hearts, two fast Moon Daggers, Horror Caress gloves, Rondel of Fragility, Miracle Shackle and Wondertrap. These were example rolls rather than purchased or guaranteed listings.

The boss panel used Herald of Chayula with Chaos Mastery and Close Combat II, Whirling Blades level 7 with Rapid Attacks II, Efficiency II and Withering Touch, Withering Presence with Clarity II and Precision II, manual Despair with Heightened Curse and Efficiency II, Shroud with Conceal and Rapid Attacks I, Attrition and War Banner. Changing Ricochet II to Withering Touch reduced attack cost from 18 to 15. No terrain bounce or dynamic Wither advantage was assigned. Blasphemy with Despair alone could replace the two 30 Spirit buffs. Keeping Heightened Curse with that aura exceeded the budget by 24. Manual casting had a larger modeled curse effect. No additional damage was credited for planted banner uptime.

A follow-up manually changed only passive allocations. These are diagnostic results from the 1.0 tree, with full-life and Blind assumptions off, one possible contact per pass and a mana flask. They are separate from the fixed route dictionary in the runner. The original XML, market responses and personal planner links remain local.

> These are evaluation cases. Keep node IDs and winning combinations out of blind search inputs.

| 38-point example | Decay per hit | 120-second modeled damage from consumed Decay |
|---|---:|---:|
| Dawn reference | 65.28 | 118,543 |
| Lingering Horror branch in place of eight dagger points | 65.28 | 124,480 |
| Necrolyte branch in place of eight dagger points | 82.62 | 128,179 |
| Both complete branches | 82.62 | 145,769 |
| Lingering Horror, three small Decay nodes, one extra Chaos node | 82.62 | 152,893 |

To reconstruct the last swap, remove the nine nodes from 722 through Sharpened Storm and the three-node Killer Instinct branch. Allocate the shared path 58329, 31950, 8569, 47177, using Intelligence at 8569 and Dexterity for the others. Add 39987, 18913, 12419, 56063 for Lingering Horror, 42064, 56176, 33104 for Decay, and 32438 for Chaos. Keep Apostle of Decay. The next point can reach Pure Chaos (55149). Necrolyte (14799) is a separate option for packs. Do not copy these IDs into a generator as preferred choices.

The final example gained about 29% over the reference in that model. When full life was forced, the reference rose to 137,663 and the advantage fell to about 11%. Losing Sharpened Storm can change contacts. A 20% chance to double projectile count cannot be assumed to produce 20% more hits on the same target. Despair duration rose from 8.415 to 10.923 seconds. The model has no deaths before the boss dies, so it cannot value Necrolyte's transfer. A synthetic 100-Decay target with one survivor inside three metres gives two distinct test cases, 20 transferred before consumption or zero after it. Neither case establishes server event order.

## Eclipse hypotheses retained for later comparison

These ideas came from the initial theorycrafting handoff. They were not verified by the level 31 experiment. Preserve patch-specific evidence separately from proposed interactions.

| Candidate | Mechanism to distinguish |
|---|---|
| Acolyte of Chayula | Whirling Blades delivers Decay and Impales, Herald grants the explosion, and Dreamer's Wrath triggers it manually. Separate direct Ambush hits from Decay scaling. Check Decay Support eligibility, Wither, resistance reduction and any Benevolence Ignite independently. |
| Oracle | Forced Outcome, Grim Bargain and Cast on Critical with projectile skills could change hit frequency and Darkness generation. Charge the critical reroll penalty, resource cost and Spirit. Verify legal access to the selected damage skill. |
| Assassin or Infiltrator | Evaluate passive Darkness, critical effects, frozen Shade durations, Blind, damage redirection and Shade attacks. Compare uptime and incoming damage over the same map route. |
| Knight | Check Glory generation, Valour from actual Glory spent, Strike eligibility, Squire actions and ownership of Immobilise and Impale events. Include passive travel, Darkness cap and weapon requirements. |

For the Eclipse experiment distinguish counting attacks as from Stealth from entering Stealth. Test maximum-Darkness Ambush scaling, per-swing costs and Shade expiry separately. The proposed swap uses a 20% quality Eclipse and a mace with a maximum Runefather's Alloy roll. The hypothesis combines 25% and 75% chances to retain 40 Glory on a 100 Glory activation. Verify stacking, weapon-set restrictions, timing and the difference between retention and cost reduction.

The two proposed Bloodmarks automate Engulf on Chaos hits and grant Darkness on Chaos hits. Verify qualifying damage tags before counting either. Model Remnant drops on kill or Immobilise separately from collection and potency, and apply the active Darkness penalty once. Test Belmund's Bane and Ethereal Knives as separate Impale sources. Dark Torture expenditure and Viper Strike extraction are alternatives with different costs and damage ownership. No endgame item, automatic sustain or permanent Eclipse uptime is assumed in the campaign case.
