# Which weapon an attack needs and hits with (#391): evidence

Spec: `docs/specs/weapon-needs.md`. Main c226b954, Steam build 27615557. The record is `docs/evidence/STANDARD-MODE/units.json`.

The rules were read in build 27491293. The capture `weapon_needs` has the same rows on both builds, so only its hash moved. Of the functions the spec cites one changed, 0x229cab0, in
the branch of `keystone_feral` (spec, rule 6). It changes no score.

## The 137 skills

Before, the mode refused them all: the requirement row was not read (42), it was empty and what the attack hits with was not read (89, of which 7 had another reason too), the
weapon needed "additional damage rules" (4), or the tables did not settle the weapons (2).

| | Skills |
|---|---|
| scored by use, no gap | 4: MeleeSpearOffHand, MeleeSwordShield (first set), MeleeUnarmed, PlaytestAttack (no player can get it) |
| scored by use, gap named | 8: five Concoctions, Shield Throw, Soaring Midnight, Righteous Descent. Righteous Descent and PlaytestAttack not with a Talisman (0x229c250) |
| number in `score_triggered` | 48. With a weapon worn each is what it was; with an empty main hand they now score too, unless their row asks for a weapon |
| refused, precise reason | 77 |

One of the four without a gap, PlaytestAttack, is a skill no player can get: so is one of the four new modeled units.

The 77:

| Missing | Skills |
|---|---|
| `score_triggered` has no rule for the trigger (none of them is in the snapshot of triggered skills) | 30 |
| the trigger model names another reason (support unused, no base damage stated, damage of another object) | 15 |
| when it hits: it belongs to another skill, an object, a Minion, a mirage or a form | 16 |
| cost in Ward | 5 |
| the first stat set deals no damage, and when the second hits is unknown | 4 |
| a channel, or a hit in answer to a block | 4 |
| a thrown axe | 1 |
| Engulfed in Darkness: how often its target dies or is Immobilised | 1 |
| Queen's Procession: no base damage stated | 1 |

## Every other skill

The 966 skills of the census, each stat set, with no weapon, each weapon class, two pairs and three shields (31500 scores), on main and on this branch. Outside the 137:

* 61 results of 60 spells lose their number, each with a Talisman: the spell has no form and nothing lifts the need of one (0x229c250). Nothing else with a Talisman changes, so a skill that was
  refused for another reason keeps that reason.
* No other number changes. Two texts do. Shield Charge no longer says that it hits only in answer to an enemy's hit. `ExplodeShadowIllusionSprintingPlayer`, new in this build, has no
  requirement row: it was refused for its weapon and is now refused for how it is activated.

What still has a number with a Talisman: 15 stat sets of skills with a form, two of the type `UsableWhileShapeshifted`, and the projectiles of the Dark Effigy and the Flame Effigy, which a totem fires.
On main 63 stat sets of 62 skills without a form had one: these 61 and the two Effigies.

A skill that is triggered by a formless skill with a Talisman falls with its source. On two sources with a form (Lunar Assault, Wing Blast) and a Talisman no triggered skill loses or changes its number;
29 and 21 more have one, all attacks the engine refused with a Talisman.

The 169 triggered skills on eleven sources, 92 of which score on some source before and after. On the six sources with a weapon every result is equal. The other five have
an empty hand (four spells and the unarmed attack), and there more skills score:

* Four spells: 15 skills each, 13 of the 137 and two others, `ReleaseToxinsPlayer` and `SandDiskPlayer`. They are attacks without a requirement row, which now hit with the empty hand.
* The unarmed attack: 63 skills, 30 of them outside the 137 (triggered spells among them). It had no number itself, so nothing it sets off had one.
* One skill scores less often: Herald of Blood gave 1076.925 with a spell and no weapon, on main too. Its row, `Any Martial Weapon`, does not list an empty hand: now "not possible
  in the game", outside the standard mode too. So are Herald of Ash and its unique version with the unarmed attack. With a weapon they keep 1076.925, 1470 and 1470.

Caltrops needs a projectile attack of a spear as its source, which none of the eleven is. With Spear of Solaris it gives 63.07584 in the standard mode, as on main.
`check_triggered_skills.py` cannot repeat that: its scorer stops at the implicit of every spear base ("no stats"). So its stats stay unclaimed.

## The own hit of an active block

`block_score.own_hit` cut rating / 5 before the multiplication; the client cuts after it (0x26787e0). Now the same function as the shield skills. Gem level 15, build 27491293, before to after:

| Shield | Rating | Parry | Raise Shield |
|---|---|---|---|
| Desert Buckler | 192 Evasion | 201.075 to 202.65 (114 to 152, now 115 to 153) | 0 |
| Tawhoan Tower Shield | 264 Armour | 275.625 to 279.3 | 340.2 to 344.925 |
| Golden Targe | 145 Armour, 132 Evasion | 291.375 to 292.425 | 189.525, equal |
| Blacksteel Crest Shield | 145 Armour | 153.3, equal | 189.525, equal |

`docs/evidence/BLOCK-372/on-block-score.json` is written again: on build 27491293, dps with a Buckler 20.81 to 21.01, a Targe 30.87 to 31.09, a Tower Shield 44.91 to 45.82, nothing else.
No scenario of the two digests holds such a hit: both are unchanged.

## PoB 0.26.0, a check only

Build 27491293. Warrior 90, gem level 20, an enemy without defences, quality 20 on the items. Average hit, uses per second.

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

* That the shield's rating stats hold its quality: inferred, the code that writes them is not traced (spec).
* Righteous Descent without a spear: nothing in the client data forbids it. Named as an assumption in the result.
* With a Talisman, whether a totem, trap or mine of a skill without a form can be placed. Not judged.
* A pair of weapons of which only one can use the attack, and an empty main hand beside a weapon in the off hand: refused, which hand hits is not traced.
* The check of the hands is followed for a use of a skill, not for a trigger. A triggered attack without a row and with a Wand, Staff or Sceptre is refused for that.
* Hollow Palm Technique, Facebreaker, `keystone_feral` and `keystone_trarthan_rebellion_technique` let a hand use what the row does not list. What the hand then gives is not modelled: "not covered yet".
* Whether a charge of the Mana Flask is there for each Concoction: assumed, named as a gap.
