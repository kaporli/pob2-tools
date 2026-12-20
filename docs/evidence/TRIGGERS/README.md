# TRIGGERS: meta gems scored at their trigger rate (#329)

Spec: `docs/specs/trigger-skills.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-oracle.json` | PoB outputs for 12 plain builds: Cast on Critical (Spark source, Fireball and Spark triggered, Boundless Energy, Energy Retention, gem levels 1, 10, 20, rare and unique power, enemy levels 20, 70, 84), Fire Spell on Hit and Thundergod's Wrath (Sunder source, Wooden Club). `scripts/trigger_oracle.py` |
| `parity.json` | the engine rows beside them (`scripts/check_trigger_skills.py`): 12 of 12 ok |

Compared per row: maximum Energy (exact), the monster Ailment Threshold of the client against the oracle's table (exact), Energy per second,
trigger rate and the DPS of the triggered spell. Cast on Critical rows agree to 1e-6 relative (the oracle prints 14 digits): Energy per event,
events per trigger (5, 2000, refund mix), trigger rate and DPS. The melee Hit rows (Fire Spell on Hit, Thundergod's Wrath) agree on the trigger
rate within 4 percent: the engine's Energy per hit is 3.7 percent above the oracle's for the Sunder source (cause not found; Sunder's own
`AverageDamage` differs from the stored hit the oracle uses). The tolerance for those rows is 5 percent.
The hidden support of Fire Spell on Hit adds 20 percent increased damage per gem level (400 percent at level 20) and no final modifier; Cast on
Critical's has the final -20 percent. Both are read from the client.

## Coverage map

`docs/evidence/COVERAGE-MAP/` rerun with the trigger snapshot pinned (`triggers` in the pins):

| | before | after |
|---|---|---|
| overall (pooled) | 16.09% (4646 modeled) | 16.19% (4674) |
| skills | 9.04% (686) | 9.24% (701) |
| supports | 9.63% (149) | 10.47% (162) |

Modelled: three meta skills and their hidden supports, Boundless Energy and Energy Retention. The rest of the trigger package (the item and
support granted `Triggered` skills, invocations, the ailment and defence based meta gems) stays missing for the reasons in the spec.

## Repeat

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'; $tools = "$env:LOCALAPPDATA/pob2-chayula-audit/client-v1"
python -m pob2opt.catalog.trigger_skills --install $game --tools $tools   # 288 effects, 48ddb41fcaea64d67e7f93431a4789c331919df98990629451a948df219c87b6
python <repo>/scripts/trigger_oracle.py --pob-root <PoB 2e216b1 checkout> --mcp <pob2-mcp checkout> --out <absolute path>/pob-oracle.json
python scripts/check_trigger_skills.py --install $game --tools $tools --json docs/evidence/TRIGGERS/parity.json
```

Defaults and pinned digests are unchanged: `ClientScorer.score`, `from_client` and every pin are untouched.
