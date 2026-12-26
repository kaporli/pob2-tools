# Kind of the hit and projectile count (#361, standard mode)

Whether a hit is a projectile's, a melee hit or an arrow's, and how many projectiles a use fires, follow from the stats of the stat set that
hits, not from the types of the skill. Code: `combat/hit_kind.py`, `combat/projectile_count.py`, read by the hit (`combat/damage_replay.py`), the
ailments, crowd control and `score_delivery` (`combat/delivery.py`, `combat/projectile_flight.py`). On in the standard mode only
(`replay.hit_kinds`); the minimal mode keeps the types. Evidence: `docs/evidence/HIT-KIND/`.

## Client rules

Addresses are of build 27491293. The rules are the same in 27615557 (`docs/evidence/CLIENT-DIFF-388/`).

| Rule | Where |
|---|---|
| A hit is a projectile's with `base_is_projectile`, or with `skill_can_fire_arrows` and a Bow in the main hand. Never with `is_not_projectile_override` | 0x2707980 |
| Projectile damage counts for such a hit only | 0x26be3b0 |
| So do the ailment chances of projectiles, and pin by projectile damage | 0x277dd80, 0x2801960, 0x277e940, 0x277f730; 0x27804a0 |
| A hit is melee when it is an attack with `attack_is_melee_override`, or an attack with a melee weapon or an empty hand that is no projectile and has no `attack_is_not_melee_override` | 0x2707ab0 |
| Melee damage counts for such a hit only. No skill type is asked | 0x26c2e00 |
| So do the stun buildup stats of melee hits, the inherent bonus of a melee hit among them | 0x27e1e50, 0x27e23f0 |
| Projectiles are arrows with `skill_can_fire_arrows` and a Bow | 0x275d220 |
| Arrow pierce, always pierce and arrow fork count for arrows only, and so do additional arrows | 0x27b61b0, 0x27b68f0, 0x27caa00; 0x1cf7880 |
| A chance "with Bow Attacks" asks the type of the skill | 0x278e750 |
| A stat set that fires no arrows and has neither `base_is_projectile` nor `show_number_of_projectiles` fires none | 0x278f250, 0x27ecb00 |
| The added projectiles of melee attacks ask the type of the skill, not the kind of the hit: `ActiveSkillType` links Melee to `skill_is_melee_skill` | 0x278df30 |
| The count is the own one when a stat says it is not modified | 0x278ee60 |
| Else (own + added) x the final multipliers, cut to a whole number | 0x1cf7aa0, 0x1cf7880 |
| A use with both hands doubles the count of a skill with `double_number_of_projectiles_from_dual_wielding` | 0x278f040, 0x2642b10 |
| Added projectiles become splits, or targets pierced, for a skill that says so | 0x278f9f0, 0x27b6660 |

The melee weapons are every martial class but Bow and Crossbow, the shields and the empty hand (the client's table by weapon class).
A further stat set has the stats of the first one that it does not ignore.

The other stats of melee hits (attack speed, critical chance, physical damage, stun) ask the hit. Attack, spell, lightning, grenade and bow attack
stats ask the skill.

## Declared layouts

`score_delivery` takes the kind of the hit too. When the caller leaves the mode open, the stat set of a projectile skill that is no projectile and has
an area is an area use: it is the blast, and hits every target in its radius. A target still takes one hit of a use.

Without an area, or when the caller declares a contact use, such a hit lands on the primary target first and then on the targets nearest to it, the order of
the flight model. It is not a projectile, so it takes no added ones. A flight scenario for it becomes such a contact use (`misses_meet_terrain` has no meaning
there) and is refused when it says how many projectiles connect. A declared path or chain range keeps the order of that path.

## Assumptions

- An effect the open skills snapshot lacks keeps its types, and every added projectile counts.
- `ProjectilesNumberModifiersNotApplied` still keeps added projectiles out. The count functions do not read that type; for three of the four skills with it
  a stat says the same. Spear of Solaris has no such stat: its added projectiles are kept out by the type alone.
- Freezing Salvo hands added projectiles to repeats: it gets none, and the repeats are not counted. `partial`, and the result says so. Not a lower bound, since
  the layout itself is a ceiling.
- Molten Blast doubles with a martial weapon in each hand. Nothing in the executable's readable code sets the two hand flags the client asks. The stat's own text
  names dual wielding and spreads the projectiles over both weapons, so that is the condition used. A build with two weapons that declares one hand or none is
  refused before that. Its 15% lower attack speed while dual wielding is not read:
  the doubled number is too high. `partial`, and the result says so.
- Falling Thunder hits a cone in front of the character. The client gives the length (its area radius) and no angle was found, so it is a circle of that length
  around the aim. The number can be too high. `partial`, and the result says so.

## Not covered yet

- Where a projectile starts and which way it points (0x1cf3aa0, 0x1cf5d90, 0x1cf60f0): it decides which target a path meets, and a layout does not know it.
- Still by the types of the skill: the poison stat of melee hits, and the events "a melee hit" and "a projectile attack hit" of buffs and triggers.
- `active_skill_projectile_count_+%_final_while_dual_wielding`: no snapshot has its value.
- The range of a projectile. Rule read, not built (0x1cf8290): the skill's override, else its longest flight time x speed, else 150
  units with the attack range stats. The flight model has no range, so every target of a layout is in reach.
- The time between the shots of a grenade or crossbow barrage (0x1cfc820).
- From how far a melee action starts and how far it dashes (0x1d553e0 and others): which rule a skill uses depends on the class of its
  action, and no table read so far gives that. It sets where the action starts, not what it hits.
