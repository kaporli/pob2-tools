# TRIGGERED: skills triggered by items, passives and supports (#329)

Spec: `docs/specs/triggered-skills.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-oracle.json` | PoB outputs of 9 plain builds with a triggered skill (`scripts/triggered_oracle.py`) |
| `check.json` | `scripts/check_triggered_skills.py`: the 9 rows compared, all 156 skills scored or refused with the reason, and every claimed number changed to see that the dps moves |
| `exe-stat-index.json` | the stat index (`scripts/exe_stat_index.py`, #374) for every trigger stat: status and the functions that read it |

* Parity: trigger rate, damage per trigger and source rate agree on 8 of 9 rows. `crater-sunder` has no trigger on either side: Sunder does not
  leap, which the support needs.
* 71 of 156 skills score. The spec gives the cause of each refusal.
* Executable: of the 75 stats the rules read, 65 have no reference in the code and 10 are read: 8 as on or off switches,
  `base_number_of_runic_aftershocks_allowed` as a limit and the interval of Lundara's Gale as a number. "No reference found" means the static index finds no code that names the stat, not proof that the client never uses it.
* 119 claimed numbers. A trigger flag that only switches an event on is counted as a number, because the dps is gone without it.

## Repeat

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'; $tools = "$env:LOCALAPPDATA/pob2-chayula-audit/client-v1"
python -m pob2opt.catalog.triggered_effects --install $game --tools $tools   # 156 effects, 8c7f1435523e8fd1c1aa193ade191770c1de1e394aed1994d6f02d278a32f2e8
python scripts/triggered_oracle.py --pob-root <PoB 2e216b1 checkout> --mcp <pob2-mcp checkout> --out <absolute path>/pob-oracle.json
python scripts/check_triggered_skills.py --install $game --tools $tools --json docs/evidence/TRIGGERED/check.json --empowering-json docs/evidence/EMPOWERING/check.json
```

The functions cited in the spec, and any trigger stat:

```powershell
python scripts/exe_stat_index.py stat "cast_on_damage_taken_%"
python scripts/exe_stat_index.py func 0x2795500 0x2795720 0x27dc180 0x27ee7a0 0x2761a50 0x2793f50
```
