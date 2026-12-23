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
| overall (pooled) | 43.57% | 12577 | 1003 | 4175 | 139 | 23 | 46 | 1 | 10072 | 770 | 61 | 28867 |
| skills | 14.42% | 1094 | 180 | 754 | 0 | 0 | 0 | 0 | 5046 | 507 | 4 | 7585 |
| supports | 25.13% | 389 | 39 | 218 | 0 | 23 | 46 | 1 | 826 | 6 | 0 | 1548 |
| mods | 55.28% | 7307 | 159 | 2127 | 78 | 0 | 0 | 0 | 3233 | 256 | 57 | 13217 |
| passives | 58.11% | 3787 | 625 | 1076 | 61 | 0 | 0 | 0 | 967 | 1 | 0 | 6517 |
| balanced (mean of the four) | 38.24% | | | | | | | | | | | |
| mechanic families (mean) | 41.99% | | | | | | | | | | | |

Discovered (modeled, non_scoring or server_side): 46.45%, 13408 of 28867 units. skills 21.16%, supports 25.52%, mods 57.65%, passives 58.12%.

## Entities

| Category | Modeled | Partial | Missing | Total |
|---|---|---|---|---|
| skills | 3 | 442 | 274 | 719 |
| supports | 122 | 263 | 400 | 785 |

## Groups

| Category | Group | Coverage | Units |
|---|---|---|---|
| skills | ascendancy delivery | 2.99% | 268 |
| skills | ascendancy effect | 4.12% | 194 |
| skills | ascendancy hit | 30.30% | 33 |
| skills | ascendancy trigger | 33.33% | 6 |
| skills | ascendancy triggered | 33.33% | 60 |
| skills | gem delivery | 2.71% | 1182 |
| skills | gem effect | 5.41% | 832 |
| skills | gem hit | 22.45% | 3082 |
| skills | gem trigger | 36.00% | 50 |
| skills | gem triggered | 0.00% | 7 |
| skills | item delivery | 3.88% | 335 |
| skills | item effect | 4.29% | 326 |
| skills | item hit | 22.03% | 581 |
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
| mods | item prefix | 76.19% | 2041 |
| mods | item suffix | 52.29% | 1287 |
| mods | item unique | 51.45% | 6865 |
| mods | jewel corrupted | 63.64% | 11 |
| mods | jewel implicit | 0.00% | 1 |
| mods | jewel prefix | 62.78% | 180 |
| mods | jewel suffix | 58.85% | 226 |
| mods | jewel unique | 43.89% | 622 |
| mods | reforged prefix | 0.00% | 21 |
| mods | reforged suffix | 0.00% | 21 |
| mods | rune bonded | 65.76% | 441 |
| mods | rune socketed | 56.85% | 394 |
| mods | soulcore socketed | 58.24% | 91 |
| passives | ascendancy notable | 29.95% | 434 |
| passives | ascendancy small | 69.23% | 234 |
| passives | keystone | 34.21% | 38 |
| passives | notable | 53.51% | 1951 |
| passives | small | 63.18% | 3859 |
| passives | socket | 0.00% | 1 |

## Mechanic families

| Family | Coverage | Modeled | Units | Discovered |
|---|---|---|---|---|
| damage scaling and elemental rules | 86.35% | 2201 | 2549 | 90.04% |
| minions and companions | 5.34% | 100 | 1873 | 7.31% |
| life, mana and energy shield pools | 74.14% | 1207 | 1628 | 74.14% |
| auras, buffs and reservation | 18.96% | 265 | 1398 | 26.75% |
| skill timing: cooldown, duration, speed, cost | 40.08% | 533 | 1330 | 40.68% |
| light, visuals and other utility | 0.94% | 12 | 1275 | 19.92% |
| accuracy, hit chance and weapon rules | 73.30% | 873 | 1191 | 73.30% |
| triggers and meta skills | 15.23% | 177 | 1162 | 21.51% |
| projectiles, chain and fork | 13.92% | 157 | 1128 | 15.87% |
| leech, regeneration and recovery | 56.17% | 619 | 1102 | 56.17% |
| shock, freeze, chill and electrocute | 56.14% | 594 | 1058 | 56.14% |
| area, range and geometry | 39.44% | 409 | 1037 | 39.44% |
| charges and resource economy | 32.75% | 335 | 1023 | 32.75% |
| stun, pin and crowd control | 60.21% | 522 | 867 | 60.21% |
| damage taken, reflect and thorns | 84.88% | 651 | 767 | 84.88% |
| flasks and charms | 61.13% | 453 | 741 | 61.13% |
| curses, marks and warcries | 25.52% | 172 | 674 | 28.04% |
| totems, ballistae and banners | 11.00% | 74 | 673 | 15.75% |
| bleeding and poison | 49.70% | 328 | 660 | 49.70% |
| traps and mines | 1.73% | 11 | 635 | 5.51% |
| movement and travel | 23.05% | 133 | 577 | 23.22% |
| item properties | 56.14% | 311 | 554 | 56.14% |
| map, atlas and league content | 32.45% | 159 | 490 | 60.00% |
| critical strikes | 83.12% | 394 | 474 | 83.12% |
| block, parry and active defence | 63.48% | 299 | 471 | 63.48% |
| granted skills and slots | 3.64% | 16 | 439 | 3.64% |
| attributes and requirements | 96.98% | 417 | 430 | 96.98% |
| penetration and conversion | 92.06% | 394 | 428 | 92.06% |
| damage over time | 43.67% | 162 | 371 | 44.20% |
| ignite and burning | 67.12% | 249 | 371 | 67.12% |
| other | 8.72% | 32 | 367 | 16.62% |
| armour break and enemy debuffs | 77.68% | 275 | 354 | 77.68% |
| skill-specific parameters | 10.39% | 32 | 308 | 12.34% |
| skill gem levels and support slots | 4.31% | 11 | 255 | 4.31% |
| conditions and enemy states | 0.00% | 0 | 207 | 0.00% |

## Backlog (top 40 work packages by distinct stats unlocked)

| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |
|---|---|---|---|---|---|
| 1 | minions and companions | 634 | 1736 | 582 / 126 / 633 / 395 | minions and companions: the minion model does not read this stat |
| 2 | auras, buffs and reservation | 536 | 1024 | 670 / 31 / 193 / 130 | auras, buffs and reservation: the engine has no effect model |
| 3 | triggers and meta skills | 432 | 912 | 659 / 213 / 22 / 18 | triggers and meta skills: the engine has no delivery model |
| 4 | charges and resource economy | 361 | 688 | 161 / 96 / 262 / 169 | no engine reader for this skill stat |
| 5 | skill timing: cooldown, duration, speed, cost | 247 | 789 | 460 / 47 / 143 / 139 | reported by the timing score, no score number uses it |
| 6 | totems, ballistae and banners | 245 | 567 | 296 / 54 / 55 / 162 | totems, ballistae and banners: the engine has no delivery model |
| 7 | projectiles, chain and fork | 234 | 949 | 509 / 85 / 235 / 120 | no engine reader for this skill stat |
| 8 | shock, freeze, chill and electrocute | 228 | 464 | 69 / 52 / 173 / 170 | open subject |
| 9 | traps and mines | 219 | 600 | 500 / 18 / 38 / 44 | traps and mines: the engine has no delivery model |
| 10 | curses, marks and warcries | 200 | 485 | 241 / 39 / 121 / 84 | curses, marks and warcries: not read by the opt-in curse, mark and warcry models |
| 11 | stun, pin and crowd control | 191 | 345 | 86 / 48 / 119 / 92 | no engine reader for this skill stat |
| 12 | flasks and charms | 181 | 288 | 9 / 21 / 193 / 65 | item-local stat |
| 13 | bleeding and poison | 180 | 332 | 65 / 25 / 165 / 77 | open subject |
| 14 | item properties | 174 | 243 | 1 / 34 / 167 / 41 | item-local stat |
| 15 | area, range and geometry | 171 | 628 | 299 / 45 / 149 / 135 | no engine reader for this skill stat |
| 16 | light, visuals and other utility | 169 | 1021 | 143 / 10 / 542 / 326 | no reason |
| 17 | leech, regeneration and recovery | 158 | 483 | 7 / 21 / 377 / 78 | needs a declared kill rate (Scenario.kill_rate) or derive_kills |
| 18 | granted skills and slots | 142 | 423 | 4 / 2 / 338 / 79 | item-local stat |
| 19 | skill-specific parameters | 126 | 270 | 108 / 27 / 119 / 16 | no engine reader for this skill stat |
| 20 | damage scaling and elemental rules | 125 | 254 | 65 / 12 / 90 / 87 | no reason |
| 21 | accuracy, hit chance and weapon rules | 120 | 318 | 112 / 7 / 156 / 43 | no engine reader for this skill stat |
| 22 | damage over time | 109 | 207 | 103 / 15 / 70 / 19 | damage over time: the engine has no effect model |
| 23 | block, parry and active defence | 108 | 172 | 36 / 19 / 98 / 19 | score_block reads nodes, item mods and jewels; the stats of socketed augments only as declared rows |
| 24 | map, atlas and league content | 103 | 196 | 9 / 12 / 156 / 19 | open subject |
| 25 | other | 98 | 306 | 165 / 26 / 71 / 44 | no engine reader for this skill stat |
| 26 | ignite and burning | 93 | 122 | 28 / 13 / 70 / 11 | open subject |
| 27 | life, mana and energy shield pools | 86 | 421 | 2 / 9 / 354 / 56 | scored for N of N skills that are not persistent |
| 28 | damage taken, reflect and thorns | 73 | 116 | 47 / 12 / 47 / 10 | no engine reader for this skill stat |
| 29 | conditions and enemy states | 56 | 207 | 139 / 4 / 55 / 9 | no engine reader for this skill stat |
| 30 | armour break and enemy debuffs | 52 | 79 | 22 / 12 / 38 / 7 | no engine reader for this skill stat |
| 31 | movement and travel | 43 | 443 | 375 / 6 / 22 / 40 | every part scored for N of the N skills with these stats; changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving |
| 32 | critical strikes | 42 | 80 | 0 / 7 / 59 / 14 | open subject |
| 33 | penetration and conversion | 28 | 34 | 7 / 5 / 14 / 8 | no reason |
| 34 | skill gem levels and support slots | 26 | 244 | 0 / 0 / 242 / 2 | scored for N of N gems |
| 35 | attributes and requirements | 9 | 13 | 1 / 0 / 11 / 1 | item-local stat |
