# EMPOWERING: skills that Empower other skills (#329)

Spec: `docs/specs/empowering.md`. Steam build 27491293. No oracle rows: the rules are the client's and the arithmetic is checked by hand
in `tests/unit/test_empowering.py`.

`check.json`: every rule scored on a plain build, and every claimed number changed to see that the dps moves.
`chance_for_exerted_attacks_to_not_reduce_count_%` is on no passive, so only a unit test covers it.

## Repeat

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'; $tools = "$env:LOCALAPPDATA/pob2-chayula-audit/client-v1"
python scripts/check_empowering.py --install $game --tools $tools --json docs/evidence/EMPOWERING/check.json
```
