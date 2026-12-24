# Which weapon an attack needs and hits with (#391)

Standard mode only. `catalog/weapon_needs.py` reads the client, `combat/weapon_needs.py` holds the rules, `evaluation/weapon_score.py` adds the worn shield and the
gaps. Evidence: `docs/evidence/WEAPON-NEEDS/README.md`. Addresses are of the executable of Steam build 27491293, read statically.

The rules decide only where no older rule does: an attack whose requirement row is empty, and an attack or spell whose row lists classes the hit did not
read (`Open.by_hand`). A row in `SIMPLE`, a Talisman, a crossbow and `Any Martial Weapon` for a skill in a form keep their rule.

## Which hand

The client judges each hand on its own (0x229cab0, joined in 0x229c250).

1. With a requirement row the class in the hand must be one the row lists. `Unarmed` in a row is an empty main hand.
2. Without a row the hand must hold an attack weapon (byte table 0x342f038) or the main hand must be empty. Wands, Staves, Sceptres and a shield alone do not allow the attack.
3. A skill of the type `UseGlobalStats` without a row asks for nothing. So does one with `any_weapon_type_allowed` or `ignore_skill_weapon_restrictions`.
4. `RequiresOffHandNotWeapon`: not with an attack weapon in the off hand.
5. No hand allows it: "not possible in the game". For a triggered attack without a row it is "not covered yet": the check is followed for a use, not for a trigger.
6. The listed class only in the off hand, and no attack weapon in the main hand: the off hand hits, with its own weapon. With a pair of which only one weapon can use the attack,
   or an empty main hand beside a weapon in the off hand that both can, no number: which hand hits is not traced.

`MeleeUnarmedPlayer` is held to an empty main hand: its text calls it an unarmed strike, and with a weapon the basic attack is another skill.

## What the hand gives

The base physical damage (0x2672e70, 0x2672ff0), attack time (0x27110c0, 0x2711390) and critical chance (0x2740230, 0x27402e0) each come from one source. Two sources never add up.

| Source | When | Damage | Attack time | Critical chance |
|---|---|---|---|---|
| the skill | the stat set has `main_hand_weapon_*` damage | that range by gem level | `main_hand_base_weapon_attack_duration_ms` | `main_hand_weapon_critical_strike_chance` |
| the shield | the stat set has `off_hand_weapon_*` damage or damage per rating | below | the skill's own | the stat set's own |
| an empty main hand | neither, and no weapon | `Characters`: 2 to 5, 2 to 6 or 2 to 8 by class | 606 ms | 5%, `metadata/characters/character.ot` |
| the worn weapon | otherwise | the weapon | the weapon | the weapon |

* `replace_main_hand_unarmed_attack_stats_with_*`: the class's unarmed values are left out. The Concoctions have it, with 714 ms of their own.
* An own critical chance of the stat set comes before all of these, as for every attack.
* `NonWeaponAttack` without a range of its own is refused, and so is an attack that leaves the unarmed values out and brings none: the client states no base damage.
* A modifier that gives an empty hand another base (`keystone_hollow_palm_technique`, `local_unique_facebreaker_minimum_base_damage`) is refused with an empty hand.

Shield (0x26787e0 minimum, 0x26799a0 maximum, 0x267ab70 and 0x267b0d0 fire): own range + rate x rating / step, for each stat. The division cuts to a whole number
after the multiplication, and each stat cuts its own term. The rating is the worn shield's own Armour, Evasion or their sum, with its quality and local modifiers. Step is 15 or
5, from the stat id. The weapon in the main hand gives nothing. `cannot_add_physical_damage_per_armour_and_evasion_rating` is refused.

## Stat sets

A later stat set holds the stats of the first that it does not ignore (`docs/specs/stat-sets.md`). The capture refuses a client in which a later set states one of these a second
time. A range of the first set gives a later set no number: the rule on when a later set hits still holds. `MeleeSpearOffHandPlayer` and `MeleeSwordShieldPlayer`
score their first set: their rows name a spear and a one-handed sword, and by rule 1 the hand that holds it hits, beside a shield, a second one or
nothing in the other. The table names no moment for their later sets, so those stay refused.

## Triggered skills

`score_triggered` uses the same rules. Where the model of triggers reads the same own range, it leaves it to this one. A given base damage (a pool) still has to pass the hand rule.
A spell with a range of its own stays with the trigger model.

## Gaps and refusals

* `OPEN`: what the number of an attack leaves out, with how the count of hits errs.
* `ASSUMED`: `TriggeredTrailOfCaltropsPlayer`. That the worn weapon does not join its own range is assumed. Errs: unknown.
* `STATES`, `DEPLOYED`: what a use needs and no rule reads (an object of another skill, a Minion, a form no Talisman gives).
* `BLOCKS_WHILE`: Resonating Shield and Shield Charge block while they channel. Their hits are no answer to an enemy's hit, so that reason is gone. The channel stays open.
* A thrown axe: what the attack hits with is not traced.
