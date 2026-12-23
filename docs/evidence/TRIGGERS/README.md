# TRIGGERS: meta gems scored at their trigger rate (#329)

Spec: `docs/specs/trigger-skills.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-oracle.json` | PoB outputs for 20 plain builds: Cast on Critical (Spark source, Fireball and Spark triggered, Boundless Energy, Energy Retention, gem levels 1, 10, 20, rare and unique power, enemy levels 20, 70, 84), Fire Spell on Hit and Thundergod's Wrath (Sunder source, Wooden Club); #329 part 2: Cast on Elemental Ailment (Spark, Frostbolt and Fireball sources: Shock, Freeze and Ignite events), Elemental Invocation (Spark and Fireball sources, Energy Retention). `scripts/trigger_oracle.py` |
| `parity.json` | the engine rows beside them (`scripts/check_trigger_skills.py`): 19 of 20 ok (tolerance 1 percent; the Invocation rate cap within 1e-6), 1 known difference |
| `exe-stat-loads.json` | `scripts/exe_stat_loads.py` on `PathOfExileSteam.exe` (build 27491293): for each Energy stat, its index (Stats row + 1), the byte matches in `.text` and the `mov edx, imm32` loads. No Energy gain stat has such a load; the cost, the maximum, both maximum increases and `energy_generated_+%` have one. Counts only: the script prints the addresses |
| `build-modifiers.json` | engine run, no oracle (all oracle rows are plain builds): a node with `triggered_spell_spell_damage_+%`, `damage_+%_with_invocated_spells` or `invocation_spell_critical_strike_multiplier_+` on the triggered Fireball is an applied row of the hit model with the trigger wordings and raises its damage per cast (284.62 to 324.47, 355.78 to 409.14, 355.78 to 360.43); a node with `energy_generated_+%` on the source build raises the Energy modifier from 57 to 72 percent and the Energy per Critical Hit from 25.91 to 28.39 |

Compared per row: maximum Energy (exact), the monster Ailment Threshold of the client against the oracle's table (exact), Energy per second,
trigger rate and the DPS of the triggered spell. Cast on Critical rows agree to 1e-6 relative (the oracle prints 14 digits): Energy per event,
events per trigger (5, 2000, refund mix), trigger rate and DPS. The melee Hit rows agree within 1 percent too. PoB picks the best Energy source of all its skills: on the Unique melee rows that is the default Mace Strike, not Sunder, so the oracle records the picked source (`picked`) and the engine scores that source. The one Sunder row (rare) agrees to 0.4 percent.
The hidden support of Fire Spell on Hit adds 20 percent increased damage per gem level (400 percent at level 20) and no final modifier; Cast on
Critical's has the final -20 percent. Both are read from the client.

Part 2 rows (Shock, Freeze, Ignite, Invocations). The Shock rows (Spark source) and the Ignite rows (Fireball source) agree exactly on the trigger
rate and the DPS: the event rates come from the engine's elemental ailment model (chance to Shock per hit) and ailment model (chance to Ignite per
hit, the Ignite's damage over the Ailment Threshold). The Elemental Invocation rows agree on the trigger rate and on the cap of triggers per use over
the Invocation's cooldown (17.316 per second: 4 triggers of 120 Energy from 500 stored, one use per 0.231 s; 34.632 with Energy Retention: 8 at the
mean cost 57.75). Known difference, one row: `coea-fireball-frostbolt-rare-l20` (Freeze events). The oracle raises the Freeze threshold by
`FreezeThresholdModifier` (500 percent) for `FreezeModifierDuration` (14 s) per Freeze and gets 0.0144 Freezes per second; the engine's elemental
ailment model does not apply those constants (the client states neither their unit nor where they apply, docs/specs/elemental-ailments.md, choices 1
and 4) and gets 0.179. The trigger arithmetic on that row is the same; the check script lists the row in `KNOWN` and fails if it starts to agree.
The Freeze-fed Energy stats are counted `partial` in the coverage map until the elemental model settles freeze buildup (#344).

## Coverage map

`docs/evidence/COVERAGE-MAP/` rerun with the trigger snapshot pinned (`triggers` in the pins):

Trigger rows added on top of main (record regenerated after merging #328, #334, #336): skills partial 12, supports partial 10; modeled
units are unchanged by this change. Pooled at the merge: 18.86% (5443 modeled, 386 partial).

Opt-in scoring counted as `partial`, as the mana model does, so the modeled coverage number did not move. #329 part 2 counts the stats the trigger model
consumes as numbers as `modeled`, as the other opt-in models are counted (see `docs/evidence/COVERAGE-MAP/README.md`, "Change in #329"). Counted: three meta skills and their hidden supports, Boundless Energy and Energy Retention. The rest of the trigger package (the item and
support granted `Triggered` skills, invocations, the ailment and defence based meta gems) stays missing for the reasons in the spec.

## Repeat

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'; $tools = "$env:LOCALAPPDATA/pob2-chayula-audit/client-v1"
python -m pob2opt.catalog.trigger_skills --install $game --tools $tools   # 288 effects, 48ddb41fcaea64d67e7f93431a4789c331919df98990629451a948df219c87b6 (unchanged by part 2)
python <repo>/scripts/trigger_oracle.py --pob-root <PoB 2e216b1 checkout> --mcp <pob2-mcp checkout> --out <absolute path>/pob-oracle.json
python scripts/check_trigger_skills.py --install $game --tools $tools --json docs/evidence/TRIGGERS/parity.json
```

Defaults and pinned digests are unchanged: `ClientScorer.score`, `from_client` and every pin are untouched.
