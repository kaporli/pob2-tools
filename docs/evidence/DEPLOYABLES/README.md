# Deployables evidence (#333)

Kind: independently measured on the client files and executable (build 27491293), compared with PoB 0.26.0 (check only). Spec:
`docs/specs/deployables.md`.

* `parity.json`: 225 scenarios (12 deployers x levels 1, 10, 20 x mod and support variants), 123 compared, 102 without an oracle row (reason
  in each row and in the spec); 684 compared fields, 0 differences. Rounding: half a point of average damage.
* `claims.json`: every stat the model claims, scored with and without it (`scripts/check_deployables_claims.py`), and War Banner per enemy
  rarity.
* `exe-stat-reads.json`: the functions of the executable that read each stat, from the stat index of #374.
* `mines.json`: the mine search of the snapshot.

Snapshot digests of the opt-in inputs (`catalog.deployables.captures`): `cost` `aad87e09...`, `timing` `5455ef35...`, `profile`
`44b7d9be...`, `damage` `8093d144...`, `conversions` `e03249d4...`, `deployables` `44dcb8a2...` (full values in `parity.json`); `buffs` for
the banner rows `635f993d59f4eff61b729397ee4a521e2b8c1ea50c53a88ce0acb73a7f7d62d8`.

Reproduce (PowerShell, from the repository root):

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = "$env:LOCALAPPDATA\pob2-chayula-audit\client-v1"
$pins = '--pin cost=<h> --pin timing=<h> --pin profile=<h> --pin damage=<h> --pin conversions=<h> --pin deployables=<h>'.Split(' ')
python scripts/check_deployables_pob.py --pob-root <PoB 2e216b1 checkout> --save-pob pob.json
python scripts/check_deployables_pob.py --install $game --tools $tools --pob-results pob.json --json parity.json @pins
python scripts/check_deployables_claims.py --install $game --tools $tools --json claims.json @pins --pin buffs=<h>
```

## Coverage

One cached collection of the live client, scored with main at 1c38afe and with this change (the first equals the committed record):

| | Before | After |
|---|---|---|
| overall modeled | 9092 / 28867 (31.50%) | 9024 (31.26%) |
| overall partial | 1325 | 1604 |
| overall missing | 17701 | 17521 |
| totems, ballistae and banners: modeled, partial of 682 | 45, 1 | 10, 165 of 672 |
| traps and mines: modeled, partial of 637 | 2, 0 | 2, 49 |

Modeled falls because a stat scoped to one skill kind counts as partial: 69 units counted before move to partial (`totem_damage_+%` 29,
`summon_totem_cast_speed_+%` 27, `number_of_additional_totems_allowed` 6, `base_totem_duration` 4, `totem_duration_+%` 3) and one becomes
modeled. If a stat counted when its whole scope is a kind that is scored and it changes a default score, 156 of the partial units would be
modeled: 9180 (31.80%). 10 units change family because a conditional unit is filed by its open condition and a partial one by its stat.
