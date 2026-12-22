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
| overall (pooled) | 30.80% | 8891 | 231 | 1243 | 387 | 34 | 101 | 2 | 17428 | 550 | 0 | 28867 |
| skills | 10.97% | 832 | 0 | 122 | 0 | 0 | 0 | 0 | 6379 | 252 | 0 | 7585 |
| supports | 10.53% | 163 | 0 | 13 | 0 | 34 | 101 | 2 | 1227 | 8 | 0 | 1548 |
| mods | 38.41% | 5076 | 54 | 768 | 195 | 0 | 0 | 0 | 6839 | 285 | 0 | 13217 |
| passives | 43.27% | 2820 | 177 | 340 | 192 | 0 | 0 | 0 | 2983 | 5 | 0 | 6517 |
| balanced (mean of the four) | 25.79% | | | | | | | | | | | |
| mechanic families (mean) | 25.36% | | | | | | | | | | | |

Discovered (modeled, non_scoring or server_side): 32.71%, 9441 of 28867 units. skills 14.29%, supports 11.05%, mods 40.56%, passives 43.35%.

## Entities

| Category | Modeled | Partial | Missing | Total |
|---|---|---|---|---|
| skills | 2 | 310 | 407 | 719 |
| supports | 27 | 112 | 646 | 785 |

## Groups

| Category | Group | Coverage | Units |
|---|---|---|---|
| skills | ascendancy delivery | 4.57% | 328 |
| skills | ascendancy effect | 2.58% | 194 |
| skills | ascendancy hit | 30.30% | 33 |
| skills | ascendancy trigger | 33.33% | 6 |
| skills | gem delivery | 2.66% | 1317 |
| skills | gem effect | 0.28% | 717 |
| skills | gem hit | 19.08% | 3082 |
| skills | gem trigger | 35.14% | 37 |
| skills | item delivery | 2.45% | 612 |
| skills | item effect | 1.23% | 326 |
| skills | item hit | 19.45% | 581 |
| skills | item trigger | 33.33% | 6 |
| skills | passive delivery | 0.86% | 116 |
| skills | passive effect | 0.00% | 72 |
| skills | passive hit | 17.09% | 158 |
| supports | support | 10.53% | 1548 |
| mods | abyssaleye socketed | 25.00% | 12 |
| mods | congealedmist socketed | 0.00% | 1 |
| mods | conqueror suffix | 3.16% | 95 |
| mods | crafted prefix | 0.00% | 1 |
| mods | crafted suffix | 37.50% | 8 |
| mods | crafted unique | 70.27% | 37 |
| mods | flask implicit | 100.00% | 13 |
| mods | flask prefix | 51.85% | 81 |
| mods | flask suffix | 72.50% | 40 |
| mods | flask unique | 32.84% | 67 |
| mods | idol bonded | 40.24% | 82 |
| mods | idol socketed | 19.54% | 87 |
| mods | item corrupted | 56.03% | 116 |
| mods | item implicit | 24.47% | 376 |
| mods | item prefix | 54.39% | 2041 |
| mods | item suffix | 39.86% | 1287 |
| mods | item unique | 34.48% | 6865 |
| mods | jewel corrupted | 63.64% | 11 |
| mods | jewel implicit | 0.00% | 1 |
| mods | jewel prefix | 46.67% | 180 |
| mods | jewel suffix | 46.90% | 226 |
| mods | jewel unique | 29.10% | 622 |
| mods | reforged prefix | 0.00% | 21 |
| mods | reforged suffix | 0.00% | 21 |
| mods | rune bonded | 40.36% | 441 |
| mods | rune socketed | 39.59% | 394 |
| mods | soulcore socketed | 28.57% | 91 |
| passives | ascendancy notable | 7.14% | 434 |
| passives | ascendancy small | 59.40% | 234 |
| passives | keystone | 15.79% | 38 |
| passives | notable | 36.80% | 1951 |
| passives | small | 49.91% | 3859 |
| passives | socket | 0.00% | 1 |

## Mechanic families

| Family | Coverage | Modeled | Units | Discovered |
|---|---|---|---|---|
| damage scaling and elemental rules | 68.83% | 1751 | 2544 | 68.83% |
| minions and companions | 21.91% | 408 | 1862 | 22.40% |
| life, mana and energy shield pools | 65.89% | 1049 | 1592 | 65.89% |
| auras, buffs and reservation | 13.97% | 213 | 1525 | 16.13% |
| triggers and meta skills | 5.78% | 74 | 1281 | 7.65% |
| light, visuals and other utility | 0.00% | 0 | 1266 | 20.77% |
| skill timing: cooldown, duration, speed, cost | 42.52% | 529 | 1244 | 42.68% |
| accuracy, hit chance and weapon rules | 71.46% | 854 | 1195 | 71.46% |
| shock, freeze, chill and electrocute | 28.17% | 313 | 1111 | 28.17% |
| leech, regeneration and recovery | 39.80% | 439 | 1103 | 39.80% |
| area, range and geometry | 34.85% | 360 | 1033 | 34.85% |
| charges and resource economy | 10.63% | 108 | 1016 | 10.63% |
| projectiles, chain and fork | 15.85% | 156 | 984 | 15.85% |
| stun, pin and crowd control | 40.14% | 348 | 867 | 40.14% |
| damage taken, reflect and thorns | 55.67% | 437 | 785 | 55.67% |
| flasks and charms | 52.30% | 387 | 740 | 52.30% |
| totems, ballistae and banners | 6.60% | 45 | 682 | 7.33% |
| bleeding and poison | 3.34% | 22 | 659 | 3.34% |
| traps and mines | 0.31% | 2 | 637 | 3.30% |
| penetration and conversion | 11.85% | 73 | 616 | 11.85% |
| movement and travel | 1.22% | 7 | 576 | 1.22% |
| item properties | 50.62% | 284 | 561 | 50.62% |
| curses, marks and warcries | 2.33% | 13 | 559 | 2.33% |
| map, atlas and league content | 26.58% | 130 | 489 | 63.39% |
| block, parry and active defence | 0.64% | 3 | 468 | 0.64% |
| granted skills and slots | 3.42% | 15 | 439 | 3.42% |
| attributes and requirements | 94.39% | 404 | 428 | 94.39% |
| critical strikes | 80.66% | 342 | 424 | 80.66% |
| ignite and burning | 8.38% | 31 | 370 | 8.38% |
| other | 2.75% | 10 | 363 | 6.34% |
| armour break and enemy debuffs | 0.00% | 0 | 353 | 0.00% |
| damage over time | 26.18% | 83 | 317 | 26.18% |
| skill-specific parameters | 0.00% | 0 | 308 | 0.65% |
| skill gem levels and support slots | 0.39% | 1 | 255 | 0.39% |
| conditions and enemy states | 0.00% | 0 | 215 | 0.00% |

## Backlog (top 40 work packages by distinct stats unlocked)

| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |
|---|---|---|---|---|---|
| 1 | minions and companions | 603 | 1445 | 580 / 126 / 505 / 234 | minions and companions: the minion model does not read this stat |
| 2 | auras, buffs and reservation | 582 | 1279 | 904 / 46 / 194 / 135 | auras, buffs and reservation: the engine has no effect model |
| 3 | triggers and meta skills | 508 | 1183 | 916 / 224 / 22 / 21 | triggers and meta skills: the engine has no delivery model |
| 4 | charges and resource economy | 412 | 908 | 173 / 102 / 393 / 240 | open subject |
| 5 | shock, freeze, chill and electrocute | 325 | 798 | 120 / 95 / 338 / 245 | open subject |
| 6 | totems, ballistae and banners | 259 | 632 | 332 / 60 / 62 / 178 | totems, ballistae and banners: the engine has no delivery model |
| 7 | skill timing: cooldown, duration, speed, cost | 238 | 713 | 424 / 50 / 122 / 117 | reported by the timing score, no score number uses it |
| 8 | stun, pin and crowd control | 237 | 519 | 119 / 74 / 168 / 158 | no engine reader for this skill stat |
| 9 | bleeding and poison | 233 | 637 | 82 / 53 / 287 / 215 | open subject |
| 10 | traps and mines | 225 | 616 | 514 / 20 / 38 / 44 | traps and mines: the engine has no delivery model |
| 11 | flasks and charms | 223 | 353 | 9 / 21 / 241 / 82 | item-local stat |
| 12 | projectiles, chain and fork | 217 | 828 | 389 / 85 / 234 / 120 | no engine reader for this skill stat |
| 13 | leech, regeneration and recovery | 196 | 664 | 7 / 21 / 486 / 150 | needs a declared kill rate (Scenario.kill_rate) |
| 14 | curses, marks and warcries | 196 | 546 | 169 / 47 / 204 / 126 | curses, marks and warcries: the engine has no effect model |
| 15 | item properties | 196 | 277 | 1 / 34 / 196 / 46 | item-local stat |
| 16 | area, range and geometry | 186 | 673 | 298 / 42 / 198 / 135 | no engine reader for this skill stat |
| 17 | light, visuals and other utility | 168 | 1003 | 72 / 7 / 590 / 334 | no description text |
| 18 | penetration and conversion | 168 | 543 | 67 / 32 / 352 / 92 | open subject |
| 19 | damage scaling and elemental rules | 167 | 793 | 154 / 25 / 524 / 90 | no engine reader for this skill stat |
| 20 | granted skills and slots | 142 | 424 | 4 / 2 / 338 / 80 | item-local stat |
| 21 | block, parry and active defence | 139 | 465 | 36 / 19 / 265 / 145 | item-local stat |
| 22 | damage taken, reflect and thorns | 131 | 348 | 47 / 11 / 245 / 45 | open subject |
| 23 | skill-specific parameters | 131 | 306 | 108 / 28 / 141 / 29 | no engine reader for this skill stat |
| 24 | accuracy, hit chance and weapon rules | 129 | 341 | 119 / 7 / 168 / 47 | no engine reader for this skill stat |
| 25 | damage over time | 121 | 234 | 105 / 9 / 94 / 26 | damage over time: the engine has no effect model |
| 26 | ignite and burning | 117 | 339 | 35 / 29 / 180 / 95 | no consumer for FlammabilityMagnitude |
| 27 | other | 114 | 340 | 168 / 26 / 91 / 55 | no engine reader for this skill stat |
| 28 | map, atlas and league content | 111 | 179 | 9 / 18 / 128 / 24 | open subject |
| 29 | life, mana and energy shield pools | 101 | 543 | 2 / 13 / 394 / 134 | Mana is scored only in an opt-in model |
| 30 | armour break and enemy debuffs | 89 | 353 | 22 / 21 / 177 / 133 | open subject |
| 31 | conditions and enemy states | 63 | 215 | 139 / 4 / 52 / 20 | no engine reader for this skill stat |
| 32 | movement and travel | 54 | 569 | 376 / 6 / 106 / 81 | no engine reader for this skill stat |
| 33 | critical strikes | 43 | 82 | 0 / 10 / 59 / 13 | open subject |
| 34 | skill gem levels and support slots | 35 | 254 | 0 / 10 / 242 / 2 | no consumer for SkillLevel |
| 35 | attributes and requirements | 20 | 24 | 1 / 0 / 22 / 1 | open subject |
