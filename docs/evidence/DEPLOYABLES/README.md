# Deployables evidence (#333)

Kind: independently measured on the client files and executable (build 27491293), compared with PoB 0.26.0 (check only). Spec:
`docs/specs/deployables.md`.

* `parity.json`: 225 scenarios (12 deployers x levels 1, 10, 20 x mod and support variants), 123 compared, 102 without an oracle row (reason
  in each row and in the spec); 684 compared fields, 0 differences. Rounding: half a point of average damage.
* `claims.json`: every stat the model claims, scored with and without it (`scripts/check_deployables_claims.py`), and War Banner per enemy
  rarity.
* `exe-stat-reads.json`: the functions of the executable that read each stat, from the stat index of #374.
* `trap-rearm.json`: the length of the rearm animation of every player trap model and of the model of traps with legs
  (`scripts/trap_rearm_animation.mjs`, needs the game files).
* `mines.json`: the mine search of the snapshot.

Snapshot digests of the opt-in inputs (`catalog.deployables.captures`): `cost` `aad87e09...`, `timing` `5455ef35...`, `profile`
`44b7d9be...`, `damage` `8093d144...`, `conversions` `e03249d4...`, `deployables` `c331f5f3...` (full values in `parity.json`); `buffs` for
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

One cached collection of the live client, scored with main at 116ce3d and with this change (the first equals the committed record):

| | Before | After |
|---|---|---|
| overall modeled | 9220 / 28867 (31.94%) | 9157 (31.72%) |
| overall partial | 1422 | 1711 |
| overall missing | 17222 | 17027 |
| totems, ballistae and banners: modeled, partial of 683 | 45, 1 | 15, 161 of 673 |
| traps and mines: modeled, partial of 637 | 2, 0 | 2, 49 of 637 |

Two units become modeled (`base_number_of_totems_allowed`, `base_totem_duration`) and 65 go from modeled to partial: `totem_damage_+%` 29,
`summon_totem_cast_speed_+%` 27, `number_of_additional_totems_allowed` 6, `totem_duration_+%` 3. What is missing for them: the scorer refuses
Spell Totem, Mortar Cannon and Ancestral Warrior Totem, whose skill is a socketed gem, and Izaro's Prototype, whose pulse has no hit. It also
refuses the bow totem with a socketed skill, whose gem the client marks unused. 10 units change family because a conditional unit is filed by
its open condition and a partial one by its stat.
