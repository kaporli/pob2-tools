# Which weapon an attack needs and hits with (#391)

Standard mode only. `catalog/weapon_needs.py` reads the client, `combat/weapon_needs.py` holds the rules, `evaluation/weapon_score.py` adds the worn shield and the
gaps. Evidence: `docs/evidence/WEAPON-NEEDS/README.md`. Addresses are of the executable of Steam build 27491293, read statically. Build 27615557 has the same
functions; one branch of 0x229cab0 differs (below).

The rules decide only where no older rule does: an attack whose requirement row is empty, and an attack or spell whose row lists classes the hit did not
read (`Open.by_hand`). A row in `SIMPLE`, a Talisman, a crossbow and `Any Martial Weapon` for a skill in a form keep their rule.

## Which hand

The client judges each hand on its own (0x229cab0, joined in 0x229c250).

1. With a requirement row the class in the hand must be one the row lists. `Unarmed` in a row is an empty main hand.
2. Without a row the hand must hold an attack weapon (byte table 0x342f038) or the main hand must be empty. Wands, Staves, Sceptres and a shield alone do not allow the attack.
3. A skill of the type `UseGlobalStats` without a row asks for nothing. So does one with `any_weapon_type_allowed` or `ignore_skill_weapon_restrictions`.
4. `RequiresOffHandNotWeapon`: not with an attack weapon in the off hand.
5. A Talisman in the main hand takes no skill without a form, an attack or a spell, whichever rule reads its row (0x229c250). The check reads the class of the
   worn main-hand item (`main_hand_weapon_type`), not whether the character is in a form: a weapon set with a Talisman has a form of its own. A spell cast from the other weapon set is scored with
   that set's weapons. Exempt:
   `usable_with_talisman`, what 0x27c4930 lets through (`usable_while_shapeshifted`, always instant, a number of triggers, persistent) and the types `UsableWhileShapeshifted`,
   `Persistent` and `Instant`. It is the last reason: a skill refused for another one keeps that. Not for a trigger, nor for a spell a meta gem sets off. A totem, trap or
   mine is not judged: whether the check holds for the skill that places it is not read.
6. No hand allows it: "not possible in the game". Four modifiers let a hand use what its row does not list, and no rule reads what it then gives: "not covered yet" (`lifted`).
   `keystone_hollow_palm_technique` (empty hands for Warstaff skills), Facebreaker (empty hands for One Hand Mace skills), `keystone_feral` (an attack weapon for Talisman skills) and
   `keystone_trarthan_rebellion_technique` (any attack weapon for the type `Grenade`). In build 27491293 `keystone_feral` takes any class in the hand, in 27615557 only attack weapons.
   The engine has the new rule for both builds. For a triggered attack without a row it is "not covered yet": the check is followed for a use, not for a trigger.
7. The listed class only in the off hand, and no attack weapon in the main hand: the off hand hits, with its own weapon. With a pair of which only one weapon can use the attack,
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
after the multiplication, and each stat cuts its own term (`per_rating`, also the own hit of Parry and Raise Shield). The rating is the worn shield's own Armour, Evasion or their
sum, stats `base_shield_physical_damage_reduction_rating` and `base_shield_evasion_rating`, with its quality and local modifiers. That these two hold quality is inferred: the
character's Armour (0x272c2f0) reads the shield through the first alone and has no input for quality. The code that writes them is not traced. Step is 15 or 5, from the stat id. The weapon in the main hand gives nothing. `cannot_add_physical_damage_per_armour_and_evasion_rating` is refused.

## Stat sets

A later stat set holds the stats of the first that it does not ignore (`docs/specs/stat-sets.md`). The capture refuses a client in which a later set states one of these a second
time. A range of the first set gives a later set no number: the rule on when a later set hits still holds. `MeleeSpearOffHandPlayer` and `MeleeSwordShieldPlayer`
score their first set: their rows name a spear and a one-handed sword, and by rule 1 the hand that holds it hits, beside a shield, a second one or
nothing in the other. The table names no moment for their later sets, so those stay refused.

## Triggered skills

`score_triggered` uses the same rules. Where the model of triggers reads the same own range, it leaves it to this one. The requirement row of a triggered skill holds whatever its damage comes from: the weapon, a range of its own, an amount (Herald of Blood) or an Ignite without a hit
(Herald of Ash). `Any Martial Weapon` does not list `Unarmed`, so no herald works with an empty hand, a Wand, a Staff or a Sceptre (`weapon_score.check_row`, `_hand_source`). This row check holds outside the standard mode too.
A spell with a range of its own stays with the trigger model.

## Gaps and refusals

* `OPEN`: what the number of an attack leaves out, with how the count of hits errs.
* `NAMED`: Righteous Descent. Its text says "with your spear", but its requirement row is empty and no check reads its type `Spear`. Without a spear its number rests on the assumption
  that it can be used. Errs: unknown.
* `ASSUMED`: `TriggeredTrailOfCaltropsPlayer`. That the worn weapon does not join its own range is assumed. Errs: unknown.
* `STATES`, `DEPLOYED`: what a use needs and no rule reads (an object of another skill, a Minion, a form no Talisman gives).
* `BLOCKS_WHILE`: Resonating Shield and Shield Charge block while they channel. Their hits are no answer to an enemy's hit, so that reason is gone. The channel stays open.
* A thrown axe: what the attack hits with is not traced.
