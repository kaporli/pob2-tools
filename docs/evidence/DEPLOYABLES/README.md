# Deployables evidence (#333)

Kind: independently measured on the client files and executable (build 27491293), compared with PoB 0.26.0 (check only). Spec:
`docs/specs/deployables.md`.

* `parity.json`: 279 scenarios (15 deployers x levels 1, 10, 20 x mod and support variants), 159 compared, 120 without an oracle row (reason
  in each row and in the spec); 900 compared fields, 0 differences. Rounding: half a point of average damage.
* `socketed.json`: every player skill the totems with a socketed skill admit, scored or refused, by whom and why, and the counts
  the coverage claims name (`scripts/deployables_socketed_survey.py`).
* `claims.json`: every stat the model claims, scored with and without it (`scripts/check_deployables_claims.py`) on eight deployers, four of them
  with a socketed skill; the ones a stat cannot change are named with the client rule; and War Banner per enemy rarity.
* `exe-stat-reads.json`: the functions of the executable that read each stat of the first version (#394), from the stat index of #374. The stats
  added since are looked up with the command below; the functions are named in the rules table of the spec.
* `trap-rearm.json`: the length of the rearm animation of every player trap model and of the model of traps with legs
  (`scripts/trap_rearm_animation.mjs`, needs the game files).
* `mines.json`: the mine search of the snapshot.

Snapshot digests of the opt-in inputs (`catalog.deployables.captures`): `cost` `aad87e09...`, `timing` `5455ef35...`, `profile`
`44b7d9be...`, `damage` `8093d144...`, `conversions` `e03249d4...`, `deployables` `7134dbf1...` (full values in `parity.json`); `buffs` and
`resources` for the banner rows `635f993d59f4eff61b729397ee4a521e2b8c1ea50c53a88ce0acb73a7f7d62d8` and
`36fb232b70e511620087474d40968f0b2e2317e1407abd36de20e026242c49e6`.

Reproduce (PowerShell, from the repository root):

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = "$env:LOCALAPPDATA\pob2-chayula-audit\client-v1"
$pins = '--pin cost=<h> --pin timing=<h> --pin profile=<h> --pin damage=<h> --pin conversions=<h> --pin deployables=<h>'.Split(' ')
python scripts/check_deployables_pob.py --pob-root <PoB 2e216b1 checkout> --save-pob pob.json
python scripts/check_deployables_pob.py --install $game --tools $tools --pob-results pob.json --json parity.json @pins
python scripts/check_deployables_claims.py --install $game --tools $tools --json claims.json @pins --pin buffs=<h> --pin resources=<h>
python scripts/deployables_socketed_survey.py --install $game --tools $tools --json socketed.json @pins
```

## Searches behind "no code reads it"

`python scripts/exe_stat_index.py stat <id>` (executable) and `python scripts/client_dump.py search <id>` (all tables and files), build 27491293:

| Stat | Executable | Dump, apart from the row of the stat |
|---|---|---|
| `spell_totem_damage_+%_final_per_power_charge_consumed`, `spell_totem_maximum_life_+%_final_per_endurance_charge_consumed`, `spell_totem_totem_duration_+%_final_per_endurance_charge_consumed` | no reference found | constants of Spell Totem, character panel, description of the gem |
| `totem_skill_gem_level_+` | no reference found | a gem tag, one soul core stat, description |
| `alt_attack_container_main_hand_*` (17 stats) | no reference found | the ten damage stats and the crit chance of the weapon: `StatConvertAltAttackContainer` and descriptions only, no skill |
| `totem_damage_+%_if_havent_summoned_totem_in_past_2_seconds` | read (0x26ae760, 0x27a3140) | description only: no mod, passive or skill gives it |

"No reference found" is the reach of the index: a stat read through a table is not seen by it.

## Worked examples (level 10, normal enemy of level 50 unless said)

* Totem: a Firebolt hits for 95.58 at 10/9 casts per second. In a Spell Totem paid with 3 Power Charges: 95.58 x 1.6 = 152.928, rate 10/9 x 0.75 = 5/6,
  one totem: 127.44 dps, for 3 Power Charges per 8 s. With Ancestral Bond it asks for no charges: 2 x 95.58 x 5/6 = 159.30. Dark Effigy: 26.215 a hit, one a second, one totem; with 40% increased totem damage and one more totem 26.215 x 1.4 x 2 = 73.402.
* Strike: Boneshatter in an Ancestral Warrior Totem deals the damage of the same skill alone, at two thirds of its rate (one use per 150% of the use time).
* Placement and duration: Dark Effigy takes 1 s to place. With a limit of 41 and 90% less duration (0.8 s) 0.8 totems stand: 20.97 dps. 50% faster
  placement: 0.8 / 0.667 = 1.2 totems, 31.46 dps.
* Gem levels (`score_gems`) and conversion (`damage_conversion`) with real mods: +1 to all skills and +1 to Chaos spells make Dark Effigy level 12, 35.31 dps.
  15% of Fire damage converted to Chaos against 50% Fire Resistance is x 1.15 on Firebolt, alone and in the Spell Totem.
* Trap: Fire Trap 17.9025 a trigger, one throw per 6 s: 2.984 dps. With 30% increased trap damage and 50% cooldown recovery: 23.273 / 4 s = 5.818.
* Izaro's Prototype with that trap: a pulse per 2.5 s sets off 5 traps, 2 triggers per second x 17.9025 x 0.7 = 25.06 dps.
* Banner: Earthquake lands one hit per 1.033 s on a rare monster, 5 Glory each: 4.840 a second, 6.050 under War Banner. The banner stands 10 s and takes
  0.5 s to place. 100 Glory take 16.53 s under the banner, 0.5 s of placing gives none: 6.53 s are left when it ends, 6.53 x 6.050 / 4.840 = 8.16 s
  without it. The model gives 8.19 s, because hits come at random. Uptime 10 / 18.69 = 53.5%; dps 15.898 x 0.535 + 10.175 x (0.973 - 0.535) = 12.97.
* Mine: none. No player gem has a mine skill in this build (`mines.json`).

## Coverage

One collection of the live client, scored with main at f2c5ba31 (equal to its committed record) and with this change:

| | Before | After |
|---|---|---|
| overall modeled | 12354 / 28867 (42.80%) | 12449 (43.13%) |
| overall modeled, input declared | 882 | 947 |
| overall partial | 4162 | 4027 |
| overall missing | 10760 | 10735 |
| totems, ballistae and banners: modeled, declared, partial, missing of 673 | 16, 2, 164, 465 | 76, 59, 72, 440 |
| traps and mines: modeled, declared, partial, missing of 637 | 11, 4, 50, 562 | the same |

The scorer reads all 9 totems a player can have, 3 of them ballistae (the bow totem is marked unused), so the 65 units #394 made partial are modeled again: `totem_damage_+%` 29,
`summon_totem_cast_speed_+%` 27, `number_of_additional_totems_allowed` 6, `totem_duration_+%` 3. The other new modeled units are totem and ballista
stats that were partial for the same reason, and the own stats of the totems with a socketed skill. The attack, cast and ballista attack speed of a totem's skill name a kind of gem inside it and
are partial while some of those gems are refused. Trap stats stay partial: 7 of 9 traps are scored.
Most units of the traps family are grenades and other skills on a fuse, which the map files there; no player gem has a mine.
