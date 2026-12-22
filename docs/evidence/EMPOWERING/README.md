# EMPOWERING: skills other than warcries that Empower other skills (#329)

Spec: `docs/specs/empowering.md`. Steam build 27491293. No oracle rows: the rules are the client's and the arithmetic is checked by hand
in `tests/unit/test_empowering.py`. Warcries: `docs/evidence/curses-warcries/`.

`check.json`: every rule scored on a plain build, and every claimed number changed to see that the dps moves.
The scores are forced; `worth_a_use` says whether the skill gains damage on that build.

## Repeat

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'; $tools = "$env:LOCALAPPDATA/pob2-chayula-audit/client-v1"
python scripts/check_empowering.py --install $game --tools $tools --json docs/evidence/EMPOWERING/check.json
python scripts/exe_stat_index.py func 0x1cade50 0x15f9820 0x15f9370 0x275a160 0x1dd7980 0x26b0100 0x1dba0a0
```

The last line lists the stats each function cited in the spec reads (stat index, #374); the formulas were read in the decompiled client.
