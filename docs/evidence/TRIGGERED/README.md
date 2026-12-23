# TRIGGERED: skills triggered by items, passives and supports (#329)

Specs: `docs/specs/triggered-skills.md`, `docs/specs/heralds-and-events.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-oracle.json` | PoB outputs of 9 plain builds with a triggered skill (`scripts/triggered_oracle.py`) |
| `check.json` | `scripts/check_triggered_skills.py`: the 9 rows compared, the damage of one explosion compared with the second oracle file, all skills scored or refused with the reason, and every claimed number changed to see that the dps moves |
| `event-oracle.json` | PoB outputs for the heralds, Surges, storms and Release Toxins on 12 plain builds (`scripts/event_oracle.py`): the damage of one hit only, it has no kill rate |

* Parity: trigger rate, damage per trigger and source rate agree on 8 of 9 rows. `crater-sunder` has no trigger on either side: Sunder does not
  leap, which the support needs.
* @@SCORED. The spec gives the cause of each refusal.
* Damage of one explosion: 11 of 12 agree (whole-number rounding of a hit's range aside). Herald of Ash is not compared: PoB gives no damage without an Overkill amount.
* What should help never lowers the dps of the new skills (`helpful`): events, amounts, state shares, quality, use speed, damage, recovery, duration, the chance to keep Surges,
  faster Ignites for Herald of Ash. Faster Ignites do lower Fiery Death: the enemy is Ignited for less time when it dies.
* Executable, first part: of the 75 stats the rules read, 65 have no reference in the code and 10 are read: 8 as on or off switches,
  `base_number_of_runic_aftershocks_allowed` as a limit and the interval of Lundara's Gale as a number. "No reference found" means the static index finds no code that names the stat, not proof that the client never uses it.
* @@CLAIMED claimed numbers, every one moves the dps. The 43 flags (a stat that only switches a trigger on or names its event) are not claimed.

## Repeat

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'; $tools = "$env:LOCALAPPDATA/pob2-chayula-audit/client-v1"
python -m pob2opt.catalog.triggered_effects --install $game --tools $tools   # 156 effects, 8c7f1435523e8fd1c1aa193ade191770c1de1e394aed1994d6f02d278a32f2e8
python scripts/triggered_oracle.py --pob-root <PoB 2e216b1 checkout> --mcp <pob2-mcp checkout> --out <absolute path>/pob-oracle.json
python -m pob2opt.catalog.event_effects --install $game --tools $tools
python scripts/event_oracle.py --pob-root <PoB 2e216b1 checkout> --mcp <pob2-mcp checkout>
python scripts/check_triggered_skills.py --install $game --tools $tools --json docs/evidence/TRIGGERED/check.json --empowering-json docs/evidence/EMPOWERING/check.json
```

The functions cited in the spec, and any trigger stat:

```powershell
python scripts/exe_stat_index.py stat "cast_on_damage_taken_%"
python scripts/exe_stat_index.py func 0x2795500 0x2795720 0x27dc180 0x27ee7a0 0x2761a50 0x2793f50
```
