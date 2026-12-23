# Incoming hit mitigation and survival (#253)

`pob2opt.combat.incoming` is the player side of `combat/mitigation.py`. It takes explicit numbers (no client data, no
catalog): `Defences` (Life, EnergyShield, Armour, Evasion, elemental and chaos resistances after caps) and `Hit`
(raw damage per type, enemy accuracy, crit chance and bonus, penetration, overwhelm, hit rate). PoB 2e216b1,
`CalcDefence.lua` line numbers below.

## Functions

| Function | Result | PoB |
|---|---|---|
| `monster_hit_chance(evasion, accuracy)` | percent a hit lands, `round((1 - 0.95 E / (E + 4 A)) * 100)` clamped to 5..100 | 41-48 |
| `evade_chance(evasion, accuracy)` | `100 - hit chance`, clamped to 0..95 (`DefaultMaxEvadeChancePercent`, Misc.lua 124) | 1511-1523 |
| `armour_reduction(armour, raw)` | `round(armour / (armour + 10 raw) * 100)`, ratio from Data.lua 270 | 57-69 |
| `taken_per_hit(defences, hit)` | per type damage reaching the pools, expected damage after evasion, evade chance, crit effect, physical reduction | 2250-2256, 2509-2562, 2590 |
| `max_hit(defences, type, penetration, overwhelm)` | `<Type>MaximumHitTaken`, no conversion | 3693-3745, 3793 |
| `survival(defences, hit, duration)` | `hits`, `total_hits`, `ehp`, `time_to_death`, `dies_before` | 2021-2190, 3222, 3359-3396, 3403 |

## Rules

- Physical: armour reduction is rounded, capped at 90 (characterConstants `maximum_physical_damage_reduction_%`,
  Misc.lua 287; monsters use 75), then `1 - max(min(90, reduction - overwhelm), 0) / 100`. The hit's crit effect is
  applied to the damage first, so the reduction depends on the crit-adjusted hit (2253-2256, 2561). Armour applies to
  physical only (`ArmourAppliesToPhysicalDamageTaken` 100, line 1877; other sources omitted).
- Resistance: `1 - (res > 0 ? max(res - pen, 0) : res) / 100` (2549). Resistances are inputs, already capped.
  Physical resistance does not exist for the player and is refused.
- Evasion: PoB uses the same formula for melee, projectile and spell hits (1512-1515), so spells are evaded here
  too. There is no per category input.
- Crit: `crit = clamp(crit_chance * (1 - evade / 100), 0, 100)`, `effect = 1 + crit / 100 * crit_bonus / 100`
  (2250, 2256). PoB defaults are 5 and 30; the caller passes them.
- Pools: life (PoB LifeRecoverable, at least 1) plus energy shield. A hit drains types in reverse list order
  (chaos, fire, cold, lightning, physical), each taking energy shield first, then life; chaos costs energy shield
  double (591, `ChaosNotDoubleESDamage` omitted). The share that bypasses energy shield goes to life (opt-in `hit_rules`, `combat/client_pools.py`, #388).
  With it, a build that dies with energy shield left can show up to one hit too many: the last hit counts as the share of its damage a pool
  took, and the part energy shield could still hold is left out. Damage left after life is overkill.
- `survival`: `hits` is PoB `NumberOfDamagingHits`, the repeated-hit simulation with PoB's 8x batching,
  50 iterations, 1e8 damage cap and overkill subtraction. `total_hits = hits / (1 - evade / 100)`
  (`TotalNumberOfHits`). `ehp = total_hits * sum(raw damage)` (`TotalEHP`, raw before crit, penetration and
  resistance). `time_to_death = total_hits / hit_rate` (`EHPSurvivalTime`, PoB default 700 ms per hit).
  `dies_before` is `time_to_death < duration`. No damage gives infinite hits and never dies.
- Max hit: pool is life plus energy shield (chaos halves the shield) divided by the resistance multiplier. With armour
  on physical PoB solves the quadratic in the unrounded reduction and clamps to the cap (3716-3732), so the in-game
  rounded reduction leaves a gap of a fraction of a percent. Result is `round(floor(x))`.
- Inputs are validated: ints are ints (bool refused), damage is finite and nonnegative, resistances in -200..90,
  duplicate or unknown types refused.

## Omitted

Block, suppression, deflect, dodge, avoidance, spell and attack taken-as, more or less taken, flat taken, enemy
damage conversion and enemy damage multipliers, armour from evasion or energy shield, armour break (negative
armour), mind over matter, ward, aegis, guard, ally pools, life loss prevention, recoup, gain on block, life and
energy shield recovery, regeneration, recharge, maximum hit smoothing for conversion, Average / Melee / Spell
category mixing (one evade formula is used for all). The `survival` simulation is a single hit profile with no
recovery between hits.

Opt-in (#316, [defence-stats.md](defence-stats.md)): block, deflection, taken as, more or less taken, physical reduction, gain on block and
recoup rows can be read from the client stats and passed as defaulted fields of `Defences` and `Hit`. Without them the omissions above hold.

## Parity

`scripts/check_incoming.py --raw docs/evidence/P07/defence-2e216b1/pob_def_raw.json --pob-src runs/p12-dev/src` feeds PoB's own
Life, EnergyShield, Armour, Evasion and capped resistances plus PoB's default enemy hit for each scenario's config
(level damage table * 1.5 * DPS multiplier, chaos / 2.5, accuracy table, 5% crit, +30%, 700 ms, boss penetration 3).
Exact comparison for EvadeChance and the five MaximumHitTaken; PhysicalDamageReduction and TotalEHP within a relative
1e-9. `--custom docs/evidence/P07/defence-2e216b1/pob_def_custom.json` adds 24 defence-heavy Witch level 1 rows (armour, evasion, ES,
resistances, max resistance, hybrid), each against None and Pinnacle: 63 rows in all. The 39 base scenarios are naked
characters. Only None and Pinnacle enemies are supported; Boss and Uber are refused.

## Decisions

Spells are evaded like attacks, as PoB does. `dies_before` is strict. Armour max hit uses the unrounded quadratic.
Armour break (negative armour) and Boss/Uber enemies are refused.
