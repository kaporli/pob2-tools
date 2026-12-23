# Coverage map

Steam build 27491293, schema `b7b9b258b4eab7631890c5d75814ca0b4b25aaea7470f6549ee0fbad80e0006c`. Snapshots:
- `client_stats` `0d1b66c89225b62f58f91bb30a200bf3145125942ff4613b7f8323b239f0ab9c`
- `keystones` `7501e7ae297df0cab7c58714325a978121d65f8fe40679c028ce07903d6bed72`
- `passives` `1af67a9861fa7615e5af5a8d416f275c684273ab7659644d992952fd00259a86`
- `support_text` `428821e76b8c9b534aeffbd597984659d17453810b6b19f5cb41eeca5d4c838d`
- `triggers` `48ddb41fcaea64d67e7f93431a4789c331919df98990629451a948df219c87b6`

## Headline

| Category | Coverage | modeled | modeled_declared | partial | conditional | neutral | ignored | gate | missing | non_scoring | server_side | Units |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| overall (pooled) | 43.87% | 12663 | 1313 | 4097 | 124 | 23 | 46 | 1 | 9486 | 1053 | 61 | 28867 |
| skills | 15.40% | 1168 | 421 | 631 | 0 | 0 | 0 | 0 | 4650 | 711 | 4 | 7585 |
| supports | 25.13% | 389 | 39 | 222 | 0 | 23 | 46 | 1 | 812 | 16 | 0 | 1548 |
| mods | 55.44% | 7327 | 191 | 2157 | 69 | 0 | 0 | 0 | 3102 | 314 | 57 | 13217 |
| passives | 57.99% | 3779 | 662 | 1087 | 55 | 0 | 0 | 0 | 922 | 12 | 0 | 6517 |
| balanced (mean of the four) | 38.49% | | | | | | | | | | | |
| mechanic families (mean) | 40.45% | | | | | | | | | | | |

Discovered (modeled, non_scoring or server_side): 47.73%, 13777 of 28867 units. skills 24.83%, supports 26.16%, mods 58.24%, passives 58.17%.

## Entities

| Category | Modeled | Partial | Missing | Total |
|---|---|---|---|---|
| skills | 3 | 456 | 260 | 719 |
| supports | 122 | 266 | 397 | 785 |

## Groups

| Category | Group | Coverage | Units |
|---|---|---|---|
| skills | ascendancy delivery | 2.99% | 268 |
| skills | ascendancy effect | 4.12% | 194 |
| skills | ascendancy hit | 30.30% | 33 |
| skills | ascendancy trigger | 33.33% | 6 |
| skills | ascendancy triggered | 33.33% | 60 |
| skills | gem delivery | 5.28% | 795 |
| skills | gem effect | 5.41% | 832 |
| skills | gem hit | 21.59% | 3469 |
| skills | gem trigger | 36.00% | 50 |
| skills | gem triggered | 0.00% | 7 |
| skills | item delivery | 3.88% | 335 |
| skills | item effect | 4.29% | 326 |
| skills | item hit | 23.24% | 581 |
| skills | item trigger | 21.74% | 23 |
| skills | item triggered | 20.38% | 260 |
| skills | passive delivery | 2.22% | 90 |
| skills | passive effect | 0.00% | 72 |
| skills | passive hit | 22.78% | 158 |
| skills | passive triggered | 30.77% | 26 |
| supports | support | 25.13% | 1548 |
| mods | abyssaleye socketed | 41.67% | 12 |
| mods | congealedmist socketed | 0.00% | 1 |
| mods | conqueror suffix | 7.37% | 95 |
| mods | crafted prefix | 0.00% | 1 |
| mods | crafted suffix | 37.50% | 8 |
| mods | crafted unique | 72.97% | 37 |
| mods | flask implicit | 100.00% | 13 |
| mods | flask prefix | 61.73% | 81 |
| mods | flask suffix | 72.50% | 40 |
| mods | flask unique | 35.82% | 67 |
| mods | idol bonded | 51.22% | 82 |
| mods | idol socketed | 31.03% | 87 |
| mods | item corrupted | 68.97% | 116 |
| mods | item implicit | 39.10% | 376 |
| mods | item prefix | 76.24% | 2041 |
| mods | item suffix | 52.91% | 1287 |
| mods | item unique | 51.61% | 6865 |
| mods | jewel corrupted | 63.64% | 11 |
| mods | jewel implicit | 0.00% | 1 |
| mods | jewel prefix | 63.89% | 180 |
| mods | jewel suffix | 57.96% | 226 |
| mods | jewel unique | 43.89% | 622 |
| mods | reforged prefix | 0.00% | 21 |
| mods | reforged suffix | 0.00% | 21 |
| mods | rune bonded | 65.76% | 441 |
| mods | rune socketed | 56.85% | 394 |
| mods | soulcore socketed | 58.24% | 91 |
| passives | ascendancy notable | 30.65% | 434 |
| passives | ascendancy small | 69.23% | 234 |
| passives | keystone | 34.21% | 38 |
| passives | notable | 53.25% | 1951 |
| passives | small | 63.02% | 3859 |
| passives | socket | 0.00% | 1 |

## Mechanic families

| Family | Coverage | Modeled | Units | Discovered |
|---|---|---|---|---|
| damage scaling and elemental rules | 85.35% | 2203 | 2581 | 89.46% |
| minions and companions | 5.87% | 110 | 1873 | 8.86% |
| life, mana and energy shield pools | 74.09% | 1207 | 1629 | 74.16% |
| auras, buffs and reservation | 18.88% | 269 | 1425 | 27.65% |
| skill timing: cooldown, duration, speed, cost | 40.00% | 542 | 1355 | 40.81% |
| projectiles, chain and fork | 12.71% | 159 | 1251 | 16.15% |
| accuracy, hit chance and weapon rules | 70.94% | 874 | 1232 | 71.35% |
| triggers and meta skills | 14.46% | 177 | 1224 | 22.63% |
| area, range and geometry | 37.88% | 436 | 1151 | 39.10% |
| leech, regeneration and recovery | 56.72% | 625 | 1102 | 56.72% |
| charges and resource economy | 32.75% | 336 | 1026 | 33.04% |
| shock, freeze, chill and electrocute | 59.35% | 587 | 989 | 59.86% |
| stun, pin and crowd control | 59.15% | 514 | 869 | 59.15% |
| damage taken, reflect and thorns | 83.63% | 664 | 794 | 83.88% |
| light, visuals and other utility | 0.00% | 0 | 764 | 48.43% |
| flasks and charms | 61.13% | 453 | 741 | 61.13% |
| attributes and requirements | 56.66% | 417 | 736 | 56.66% |
| totems, ballistae and banners | 14.56% | 99 | 680 | 19.71% |
| curses, marks and warcries | 25.63% | 173 | 675 | 28.89% |
| bleeding and poison | 48.81% | 329 | 674 | 48.81% |
| movement and travel | 21.42% | 133 | 621 | 21.58% |
| item properties | 55.09% | 314 | 570 | 56.32% |
| map, atlas and league content | 32.19% | 159 | 494 | 60.12% |
| block, parry and active defence | 64.02% | 306 | 478 | 64.44% |
| critical strikes | 83.12% | 394 | 474 | 83.12% |
| penetration and conversion | 85.50% | 401 | 469 | 85.50% |
| granted skills and slots | 3.48% | 16 | 460 | 3.70% |
| ignite and burning | 65.87% | 249 | 378 | 66.40% |
| damage over time | 43.20% | 162 | 375 | 43.73% |
| other | 5.09% | 19 | 373 | 15.82% |
| armour break and enemy debuffs | 76.82% | 275 | 358 | 78.49% |
| skill-specific parameters | 10.93% | 34 | 311 | 13.83% |
| traps and mines | 6.02% | 16 | 266 | 9.02% |
| skill gem levels and support slots | 4.31% | 11 | 255 | 4.31% |
| conditions and enemy states | 0.00% | 0 | 214 | 0.00% |

## Backlog (top 40 work packages by distinct stats unlocked)

| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |
|---|---|---|---|---|---|
| 1 | minions and companions | 620 | 1707 | 553 / 126 / 633 / 395 | minions and companions: the minion model does not read this stat |
| 2 | auras, buffs and reservation | 547 | 1031 | 665 / 31 / 206 / 129 | auras, buffs and reservation: the engine has no effect model |
| 3 | triggers and meta skills | 475 | 947 | 632 / 213 / 84 / 18 | triggers and meta skills: the engine has no delivery model |
| 4 | charges and resource economy | 359 | 687 | 150 / 96 / 262 / 179 | no engine reader for this skill stat |
| 5 | skill timing: cooldown, duration, speed, cost | 248 | 802 | 469 / 51 / 143 / 139 | reported by the timing score, no score number uses it |
| 6 | totems, ballistae and banners | 246 | 546 | 297 / 54 / 45 / 150 | totems, ballistae and banners: the engine has no delivery model |
| 7 | projectiles, chain and fork | 243 | 1049 | 611 / 81 / 237 / 120 | no engine reader for this skill stat |
| 8 | area, range and geometry | 202 | 701 | 337 / 48 / 160 / 156 | no engine reader for this skill stat |
| 9 | shock, freeze, chill and electrocute | 201 | 397 | 41 / 48 / 160 / 148 | read for Chill; the other Slows are not modelled |
| 10 | curses, marks and warcries | 195 | 480 | 236 / 39 / 121 / 84 | curses, marks and warcries: not read by the opt-in curse, mark and warcry models |
| 11 | stun, pin and crowd control | 193 | 355 | 88 / 48 / 122 / 97 | no engine reader for this skill stat |
| 12 | bleeding and poison | 190 | 345 | 78 / 25 / 165 / 77 | open subject |
| 13 | flasks and charms | 181 | 288 | 9 / 21 / 193 / 65 | item-local stat |
| 14 | item properties | 170 | 249 | 14 / 34 / 160 / 41 | item-local stat |
| 15 | leech, regeneration and recovery | 154 | 477 | 7 / 21 / 372 / 77 | needs a declared kill rate (Scenario.kill_rate) or derive_kills |
| 16 | granted skills and slots | 150 | 443 | 4 / 2 / 351 / 86 | item-local stat |
| 17 | damage scaling and elemental rules | 132 | 272 | 69 / 12 / 104 / 87 | no reason |
| 18 | skill-specific parameters | 124 | 268 | 108 / 26 / 118 / 16 | no engine reader for this skill stat |
| 19 | traps and mines | 124 | 242 | 142 / 18 / 37 / 45 | scored with N of N such skills, not with PoisonTrapThrowPlayer, WeaverTrapThrowPlayer |
| 20 | accuracy, hit chance and weapon rules | 121 | 353 | 150 / 7 / 153 / 43 | no engine reader for this skill stat |
| 21 | damage over time | 109 | 211 | 107 / 15 / 70 / 19 | damage over time: the engine has no effect model |
| 22 | block, parry and active defence | 108 | 170 | 36 / 19 / 97 / 18 | score_block reads nodes, item mods and jewels; the stats of socketed augments only as declared rows |
| 23 | map, atlas and league content | 103 | 197 | 13 / 12 / 156 / 16 | open subject |
| 24 | ignite and burning | 94 | 127 | 34 / 13 / 69 / 11 | open subject |
| 25 | other | 90 | 314 | 171 / 23 / 66 / 54 | no engine reader for this skill stat |
| 26 | life, mana and energy shield pools | 86 | 421 | 2 / 9 / 355 / 55 | scored for N of N skills that cost something and are not persistent, N of them only with the open skills snapshot (open_skills) |
| 27 | damage taken, reflect and thorns | 75 | 128 | 60 / 12 / 46 / 10 | no engine reader for this skill stat |
| 28 | armour break and enemy debuffs | 54 | 77 | 20 / 12 / 38 / 7 | scoped to one skill kind: attacks with this weapon |
| 29 | conditions and enemy states | 52 | 214 | 152 / 4 / 49 / 9 | no engine reader for this skill stat |
| 30 | movement and travel | 45 | 487 | 419 / 6 / 22 / 40 | changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving |
| 31 | critical strikes | 42 | 80 | 0 / 7 / 59 / 14 | open subject |
| 32 | light, visuals and other utility | 34 | 394 | 17 / 5 / 368 / 4 | no description text |
| 33 | penetration and conversion | 33 | 68 | 10 / 5 / 45 / 8 | item-local stat |
| 34 | skill gem levels and support slots | 26 | 244 | 0 / 0 / 242 / 2 | scored for N of N gems |
| 35 | attributes and requirements | 11 | 319 | 1 / 0 / 11 / 307 | no reason |
