# Deployables evidence (#333)

Kind: independently measured on the client files (build 27491293), compared with PoB 0.26.0 (oracle only). Spec:
`docs/specs/deployables.md`.

Result: 120 scenarios (9 deployers x levels 1, 10, 20 x variants: base, totem damage, +1 totem, placement speed, totem duration, trap
damage, Urgent Totems I), 84 compared, 36 without an oracle row (reasons in the spec); 444 compared fields, 0 mismatches. Rows:
`parity.json` (sorted keys, LF). `mines.json`: the mine search of the snapshot.

Snapshot digests of the opt-in inputs (`catalog.deployables.captures`): `cost` `aad87e09...`, `timing` `5455ef35...`, `profile`
`44b7d9be...`, `damage` `8093d144...`, `conversions` `e03249d4...`, `deployables` `c7d7e07b...` (full values in `parity.json`).

Reproduce (PowerShell, from the repository root):

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = "$env:LOCALAPPDATA\pob2-chayula-audit\client-v1"
python scripts/check_deployables_pob.py --pob-root <PoB 2e216b1 checkout> --save-pob pob.json
python scripts/check_deployables_pob.py --install $game --tools $tools --pob-results pob.json --json parity.json `
  --pin cost=<h> --pin timing=<h> --pin profile=<h> --pin damage=<h> --pin conversions=<h> --pin deployables=<h>
python scripts/coverage_map.py --install $game --tools $tools --cache <dir> --json docs/evidence/COVERAGE-MAP/coverage-map.json `
  --md docs/evidence/COVERAGE-MAP/coverage-map.md
```

Coverage map: `docs/evidence/COVERAGE-MAP/` rerun, overall 18.86% to 19.12%.
