# Primary base-hit replay (#80, #117)

Use the [timed replay environment and three existing snapshot hashes](timed-replay.md).
Keep generated catalogs outside Git. Obtain the fourth digest from a reviewed
client capture and retain it with the other inputs.

```powershell
python -m pob2opt.catalog.base_damage --install $game --tools $tools
python scripts/check_damage_replay.py --install $game --tools $tools --cost-hash $costHash --timing-hash $timingHash --profile-hash $profileHash --damage-hash $damageHash
python -m pytest -q tests/unit/test_damage_levels.py tests/unit/test_weapons.py tests/unit/test_damage_replay.py tests/unit/test_timed_replay.py
```

The audit chooses the first eligible test base in source order without
implicit modifiers. It tests one connected hit per level with ample mana,
default rates, and an action-length drain when required. For each modeled
attack it also checks a weapon outside the allowed classes. It reopens
the client data and compares the realized hits against independent range
calculations. The digest covers level row, status and, on success, base ID
and realized damage. It describes this fixture only.

## Usage

```python
from pob2opt.catalog import action_profiles, base_damage, skill_costs, skill_timing
from pob2opt.combat.damage_replay import DamageReplay, HitRequest
from pob2opt.combat.encounter import Actor, Target

engine = DamageReplay(skill_costs.capture(game, tools), cost_hash,
                      skill_timing.capture(game, tools), timing_hash,
                      action_profiles.capture(game, tools), profile_hash,
                      base_damage.capture(game, tools), damage_hash)
request = HitRequest(0, "ArmourBreakerPlayer", 1, "target")
report = engine.run(Actor(100), [Target("target", 1000)], [request], 5_000_000,
                    weapon_id="Metadata/Items/Weapons/OneHandWeapons/OneHandMaces/FourOneHandMace1")
```

The caller supplies requests and one fixed weapon base. The engine resolves
damage and weapon interval. No manually supplied hit value enters this API.
If status is unsupported, inspect gaps. On success, hits describe the planned
base ranges in ten-thousandths and timed.bindings describes planned timing
and costs. Use result.trace for actual impacts, skips and overkill. Only the
encounter owns damage application. A skipped cast does no damage.

## Inputs and calculation

* Follow ActiveSkills.WeaponRequirements through ActiveSkillWeaponRequirement
  and WieldableClasses to ItemClasses. Keep the two-slot flag. Validate
  WeaponTypes.WeaponClass and BaseItemTypes.ItemClass agree. Use an explicit
  list of simple requirement IDs. Match both the class ID and source row.
  Null requirements do not authorize a weapon attack. A spell with no
  recorded requirement may run without a weapon. Reject combinations needing
  an offhand, shield, dual wielding or an unmodeled weapon rule.
* Join the primary GrantedEffects.StatSet to GrantedEffectStatSetsPerLevel
  by set and gem level. Check the effect appears in the reverse link.
  Missing rows stay unresolved. Reject secondary ownership and additional
  sets. Require the active Hit tag and all timed replay checks.
* For an attack, multiply both unmodified weapon endpoints by
  `(10000 + BaseMultiplier) / 10000` and use WeaponTypes.Speed in milliseconds.
  Reject bases with implicit modifiers because they can convert or add damage.
  See [PoB base export](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/ce566eac45ea8a86477f513c7ee65a1ebe60014e/src/Export/Scripts/bases.lua#L248-L290),
  [level multiplier](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/ce566eac45ea8a86477f513c7ee65a1ebe60014e/src/Export/Scripts/skills.lua#L291-L293)
  and [damage calculation](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/ce566eac45ea8a86477f513c7ee65a1ebe60014e/src/Modules/CalcOffence.lua#L4131-L4136).
* For a spell, read paired minimum and maximum base damage Stats IDs from
  FloatStats and their matching BaseResolvedValues. Sum the endpoints across
  physical, fire, cold, lightning and chaos. Require a unity attack multiplier.
  Do not scale resolved values a second time. See [PoB resolved values](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/blob/ce566eac45ea8a86477f513c7ee65a1ebe60014e/src/Export/Scripts/skills.lua#L586-L625).

Rule `primary-base-hit/1` floors the midpoint once per hit as a deterministic
integer scenario choice. It does not roll damage. This is a pre-mitigation
base contribution. Excluded effects include accuracy, critical hits, quality,
equipment affixes, support scaling, conversion, enemy defenses, secondary
hits and conditions. Base rows may include unavailable items. No equip
legality, complete damage, DPS or live patch claim follows from this audit.
The timed model also omits newer additional attack-time offsets absent from
the pinned named schema. Preserve those limits in downstream reporting.
