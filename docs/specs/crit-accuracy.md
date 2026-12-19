# Accuracy and critical hits (#232)

Rule `typed-hit/3` on schema `catalog.typed_damage/3` turns the connected typed
hit into an expected value per hit. It keeps every `catalog.typed_damage/2`
field (including `parts`) and adds `crit` and `supports_catalog` (placeholder
`"v1"`, the support list is unchanged). `typed_damage/1` and `/2` snapshots
behave as before and refuse the new inputs ("accuracy requires a
typed_damage/3 snapshot", "enemy evasion requires a typed_damage/3 snapshot").

## Reader

`chayula_dat.mjs --typed3` is a superset of `--sets` and also selects
`GrantedEffectStatSetsPerLevel` `SpellCritChance` and `AttackCritChance` (i32,
hundredths of a percent). Other flags are unchanged. Capture with
`python -m pob2opt.catalog.typed_v3 --install $game --tools $tools`.

## Crit source

`crit` has one row per level (part 1) and per additional part:
`effect_id`, `level`, `part`, `attack_raw`, `spell_raw` (the row's own columns)
and `crit_raw`, the value PoB exports as `critChance` (x100), or null.

* `crit_raw` is the row's `AttackCritChance` when nonzero, else its
  `SpellCritChance` when nonzero, else null. PoB `skills.lua` 328 and 607 read
  only the attack column by name, but the exports follow this rule: Arc has
  attack 0, spell 900 and PoB `critChance = 9`. Parity against PoB
  `2e216b1` over all levels and parts: 18988 comparable, 0 mismatched, 80
  ambiguous (labels that cannot be matched). The earlier attack-only rule gave
  2400 mismatches, all spells.
* Later parts store offsets to the primary and the real data has negative
  values. For a part above 1 the chosen column adds the base row's value of the
  same column (`skills.lua` 607), so `attack_raw` and `spell_raw` may be
  negative there. `crit_raw` must stay nonnegative, and part 1 columns too.
* A row with both columns nonzero and different is refused ("crit source
  ambiguous"): PoB uses the attack column, the model does not guess.
* Attacks: `skillData.CritChance` replaces the weapon crit
  (`CalcOffence.lua` 2739, 2763). With a null `crit_raw` the weapon's
  `crit_raw` applies.
* Spells: the pass source is `skillData` (`CalcOffence.lua` 2790), so the base
  is `crit_raw`, or 0 when null.

## Formulas

Hit chance (`CalcDefence.lua` `calcs.hitChance`, `CalcOffence.lua` 2965-2970):
`round(1.25 * acc / (acc + 0.3 * evasion) * 100)` clamped to 5..100; negative
accuracy gives 5. Rounding is half up in exact arithmetic. Zero accuracy with
zero evasion is refused ("hit chance undefined"). Spells always hit.

Crit chance (`CalcOffence.lua` 4054-4094): base crit capped at 100, then, as a
confirmation roll, multiplied by hit chance: `c = base * hit / 100`.

Crit multiplier (`Misc.lua` `base_critical_hit_damage_bonus` = 100, player):
`m = 1 + 100 / 100 = 2`. Crit effect (`CalcOffence.lua` 4235):
`1 - c + c * m`.

Per damage type, before mitigation, `mean` is the scaled mean of the hit.
Non-crit and crit hits (`mean`, `mean * m`) are mitigated separately with the
enemy's armour and resistances (PoB runs two damage passes, `CalcOffence.lua`
4513, 4620), then
`after = hit * ((1 - c) * mitigated(mean) + c * mitigated(mean * m))` and
`before = hit * (1 - c + c * m) * mean`. For elemental types this equals
mitigating the expected value; physical armour is not linear, so it differs.
The hit amount is the floored sum of `after`. Flooring an expected value per applied hit
biases the total low by under 1 per hit (the encounter takes integer
damage). A hit is refused as "no positive modeled base hit" only when the base
hit, before hit chance and crit, is zero, so a 5% hit chance on a mean of 15
still models (0.75 floors to 0). Breakdown `before` and `after`
are these expected values.

## Inputs

`HitRequest.accuracy` (int or None) and `Enemy.evasion` (int, default 0) are
scenario inputs, exact ints, bool refused. Attacks with accuracy None are
refused ("accuracy required"). A spell ignores accuracy. `Breakdown` reports
`hit_pct`, `base_crit_pct`, `crit_pct` (after confirmation) and
`crit_multiplier`.

## Limits

* Base crit from data only: no increased or more crit chance, no crit damage
  from gear or tree, no enemy crit modifiers.
* No lucky, bifurcating or inevitable crits, no `NeverCrit` skills.
* Accuracy and evasion are scenario inputs. No accuracy from gear, level or
  distance, no hit chance modifiers, no `CannotBeEvaded`, no enemy block.
* Fake-hit stat sets (Ignite, IgnitedGround) are not distinguished.
* `OffhandCritChance` (PoB `skills.lua` 331, 610) is not read.
* The crit confirmation roll is PoB behavior for PoE1 hits (forum link in
  `CalcOffence.lua` 4092). It is unverified for the PoE2 client.
* PoB rounds in doubles, the replay in exact fractions. A hit chance exactly
  at .5 could round differently.

## Audit

```powershell
python -m pob2opt.catalog.typed_v3 --install $game --tools $tools
python scripts/check_typed_v3.py --install $game --tools $tools --cost-hash $costHash --timing-hash $timingHash --profile-hash $profileHash --damage-hash $v3Hash --exports $pobDir
python -m pytest -q tests/unit/test_crit_accuracy.py tests/unit/test_typed_replay.py tests/unit/test_stat_sets.py
```

The audit runs every modeled part with accuracy 700 against evasion 1000, armour 300 and
25% fire, cold and lightning resistance, recomputes hit chance, base crit and expected damage
from the raw tables, and requires an exact match, including the separate armour mitigation of crit and non-crit hits. With `--exports` it compares
`crit_raw / 100` with `critChance` in `act_*.lua` (primary levels directly,
later parts by set label as in the stat set parity).
