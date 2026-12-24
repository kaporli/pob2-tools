# Which weapon an attack needs and hits with (#391): evidence

Spec: `docs/specs/weapon-needs.md`. Main 6e83a5b0, Steam build 27491293. The record is `docs/evidence/STANDARD-MODE/units.json`.

## The 137 skills

Before, the mode refused them all: the requirement row was not read (42), it was empty and what the attack hits with was not read (89, of which 7 had another reason too), the
weapon needed "additional damage rules" (4), or the tables did not settle the weapons (2).

| | Skills |
|---|---|
| scored by use, no gap | 4: MeleeSpearOffHand, MeleeSwordShield (first set), MeleeUnarmed, PlaytestAttack (no player can get it) |
| scored by use, gap named | 8: five Concoctions, Shield Throw, Soaring Midnight, Righteous Descent |
| number in `score_triggered` | 47. With a weapon worn each is what it was; with an empty main hand they now score too |
| refused, precise reason | 78 |

The 78:

| Missing | Skills |
|---|---|
| `score_triggered` has no rule for the trigger | 31 |
| the trigger model names another reason (support unused, no base damage stated, damage of another object) | 15 |
| when it hits: it belongs to another skill, an object, a Minion, a mirage or a form | 16 |
| cost in Ward | 5 |
| the first stat set deals no damage, and when the second hits is unknown | 4 |
| a channel, or a hit in answer to a block | 4 |
| a thrown axe | 1 |
| Engulfed in Darkness: how often its target dies or is Immobilised | 1 |
| Queen's Procession: no base damage stated | 1 |

## Every other skill

The 965 skills of the census, each stat set, with no weapon, each weapon class, two pairs and three shields (31475 scores), on main and on this branch: no
number outside the 137 changes. One text does: Shield Charge no longer says that it hits only in answer to an enemy's hit.

The 169 triggered skills on eleven sources: 92 score on some source before and after. On the six sources with a weapon every result is equal. The other five have
an empty hand (four spells and the unarmed attack), and there more skills score, none less:

* Four spells: 15 skills each, 13 of the 137 and two others, `ReleaseToxinsPlayer` and `SandDiskPlayer`. They are attacks without a requirement row, which now hit with the empty hand.
* The unarmed attack: 66 skills, 33 of them outside the 137 (heralds and triggered spells among them). It had no number itself, so nothing it sets off had one.

## PoB 0.26.0, a check only

Warrior 90, gem level 20, an enemy without defences, quality 20 on the items. Average hit, uses per second.

| Skill | Client rule | PoB | Difference |
|---|---|---|---|
| Righteous Descent | 71.925, 0.1 | 71.925, 0.1 | none |
| Unarmed attack, level 1 | 5.25, 1.65 | 5.25, 1.65 | none |
| Bleeding Concoction | 1025.85, 1.19 | 1036.875, 1.403 | PoB adds the unarmed 2 to 8 and takes 606 ms. The client leaves the unarmed values out and states 714 ms |
| Shattering, Fulminating, Explosive, Acidic Concoction | 1309.28, 1371.8, 2467.5, 943.95 | 1324.96, 1387.0, 2489.0, 959.2 | the same |
| Shield Throw | 36.2 | 32.0 | PoB cuts rating / 15 before the multiplication, the client after it |
| Soaring Midnight | 223.3 | 213.4 | the same |
| Shield Wall (its refusal lifted for the check) | 357.0 | 348.1 | the same |

## Not settled

* `block_score.own_hit` cuts armour / 5 before the multiplication. The client cuts after it, as here. Not changed.
* A pair of weapons of which only one can use the attack, and an empty main hand beside a weapon in the off hand: refused, which hand hits is not traced.
* The check of the hands is followed for a use of a skill, not for a trigger. A triggered attack without a row and with a Wand, Staff or Sceptre is refused for that.
* Hollow Palm Technique and Facebreaker give an empty hand another base. Refused.
* Whether a charge of the Mana Flask is there for each Concoction: assumed, named as a gap.
