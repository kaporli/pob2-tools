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
| overall (pooled) | 39.99% | 11543 | 816 | 4007 | 224 | 30 | 65 | 2 | 11738 | 381 | 61 | 28867 |
| skills | 13.09% | 993 | 130 | 708 | 7 | 0 | 0 | 0 | 5625 | 118 | 4 | 7585 |
| supports | 15.50% | 240 | 14 | 194 | 1 | 30 | 65 | 2 | 996 | 6 | 0 | 1548 |
| mods | 51.22% | 6770 | 116 | 2086 | 127 | 0 | 0 | 0 | 3805 | 256 | 57 | 13217 |
| passives | 54.32% | 3540 | 556 | 1019 | 89 | 0 | 0 | 0 | 1312 | 1 | 0 | 6517 |
| balanced (mean of the four) | 33.53% | | | | | | | | | | | |
| mechanic families (mean) | 38.09% | | | | | | | | | | | |

Discovered (modeled, non_scoring or server_side): 41.52%, 11985 of 28867 units. skills 14.70%, supports 15.89%, mods 53.59%, passives 54.33%.

## Entities

| Category | Modeled | Partial | Missing | Total |
|---|---|---|---|---|
| skills | 3 | 389 | 327 | 719 |
| supports | 49 | 246 | 490 | 785 |

## Groups

| Category | Group | Coverage | Units |
|---|---|---|---|
| skills | ascendancy delivery | 2.99% | 268 |
| skills | ascendancy effect | 2.58% | 194 |
| skills | ascendancy hit | 30.30% | 33 |
| skills | ascendancy trigger | 33.33% | 6 |
| skills | ascendancy triggered | 33.33% | 60 |
| skills | gem delivery | 2.28% | 1182 |
| skills | gem effect | 3.37% | 832 |
| skills | gem hit | 20.96% | 3082 |
| skills | gem trigger | 28.00% | 50 |
| skills | gem triggered | 0.00% | 7 |
| skills | item delivery | 2.69% | 335 |
| skills | item effect | 1.23% | 326 |
| skills | item hit | 21.51% | 581 |
| skills | item trigger | 21.74% | 23 |
| skills | item triggered | 18.46% | 260 |
| skills | passive delivery | 0.00% | 90 |
| skills | passive effect | 0.00% | 72 |
| skills | passive hit | 21.52% | 158 |
| skills | passive triggered | 30.77% | 26 |
| supports | support | 15.50% | 1548 |
| mods | abyssaleye socketed | 41.67% | 12 |
| mods | congealedmist socketed | 0.00% | 1 |
| mods | conqueror suffix | 6.32% | 95 |
| mods | crafted prefix | 0.00% | 1 |
| mods | crafted suffix | 37.50% | 8 |
| mods | crafted unique | 72.97% | 37 |
| mods | flask implicit | 100.00% | 13 |
| mods | flask prefix | 61.73% | 81 |
| mods | flask suffix | 72.50% | 40 |
| mods | flask unique | 35.82% | 67 |
| mods | idol bonded | 48.78% | 82 |
| mods | idol socketed | 22.99% | 87 |
| mods | item corrupted | 66.38% | 116 |
| mods | item implicit | 36.97% | 376 |
| mods | item prefix | 73.98% | 2041 |
| mods | item suffix | 47.40% | 1287 |
| mods | item unique | 47.60% | 6865 |
| mods | jewel corrupted | 63.64% | 11 |
| mods | jewel implicit | 0.00% | 1 |
| mods | jewel prefix | 58.33% | 180 |
| mods | jewel suffix | 55.31% | 226 |
| mods | jewel unique | 33.60% | 622 |
| mods | reforged prefix | 0.00% | 21 |
| mods | reforged suffix | 0.00% | 21 |
| mods | rune bonded | 59.64% | 441 |
| mods | rune socketed | 50.51% | 394 |
| mods | soulcore socketed | 45.05% | 91 |
| passives | ascendancy notable | 17.74% | 434 |
| passives | ascendancy small | 67.95% | 234 |
| passives | keystone | 34.21% | 38 |
| passives | notable | 50.44% | 1951 |
| passives | small | 59.78% | 3859 |
| passives | socket | 0.00% | 1 |

## Mechanic families

| Family | Coverage | Modeled | Units | Discovered |
|---|---|---|---|---|
| damage scaling and elemental rules | 86.13% | 2186 | 2538 | 86.13% |
| minions and companions | 3.20% | 60 | 1873 | 3.47% |
| life, mana and energy shield pools | 68.00% | 1086 | 1597 | 68.00% |
| auras, buffs and reservation | 14.08% | 215 | 1527 | 14.34% |
| light, visuals and other utility | 0.00% | 0 | 1266 | 19.12% |
| skill timing: cooldown, duration, speed, cost | 42.20% | 525 | 1244 | 42.28% |
| accuracy, hit chance and weapon rules | 73.40% | 872 | 1188 | 73.40% |
| triggers and meta skills | 14.73% | 172 | 1168 | 15.41% |
| leech, regeneration and recovery | 56.17% | 619 | 1102 | 56.17% |
| shock, freeze, chill and electrocute | 31.50% | 332 | 1054 | 31.50% |
| area, range and geometry | 34.85% | 360 | 1033 | 34.85% |
| charges and resource economy | 32.09% | 327 | 1019 | 32.09% |
| projectiles, chain and fork | 15.84% | 156 | 985 | 15.84% |
| stun, pin and crowd control | 57.32% | 497 | 867 | 57.32% |
| damage taken, reflect and thorns | 55.80% | 438 | 785 | 55.80% |
| flasks and charms | 61.13% | 453 | 741 | 61.13% |
| curses, marks and warcries | 25.52% | 172 | 674 | 25.52% |
| totems, ballistae and banners | 2.38% | 16 | 673 | 2.82% |
| bleeding and poison | 46.21% | 305 | 660 | 46.21% |
| traps and mines | 0.63% | 4 | 637 | 2.04% |
| penetration and conversion | 65.37% | 402 | 615 | 65.37% |
| movement and travel | 21.01% | 121 | 576 | 21.01% |
| item properties | 54.69% | 303 | 554 | 54.69% |
| map, atlas and league content | 31.43% | 154 | 490 | 58.98% |
| block, parry and active defence | 61.47% | 284 | 462 | 61.47% |
| granted skills and slots | 3.67% | 16 | 436 | 3.67% |
| attributes and requirements | 96.74% | 416 | 430 | 96.74% |
| critical strikes | 82.31% | 349 | 424 | 82.31% |
| damage over time | 42.86% | 159 | 371 | 42.86% |
| ignite and burning | 62.43% | 231 | 370 | 62.43% |
| other | 8.17% | 30 | 367 | 16.08% |
| armour break and enemy debuffs | 71.51% | 251 | 351 | 71.51% |
| skill-specific parameters | 10.06% | 31 | 308 | 12.01% |
| skill gem levels and support slots | 0.39% | 1 | 255 | 0.39% |
| conditions and enemy states | 0.00% | 0 | 227 | 0.00% |

## Backlog (top 40 work packages by distinct stats unlocked)

| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |
|---|---|---|---|---|---|
| 1 | minions and companions | 638 | 1808 | 618 / 129 / 649 / 412 | minions and companions: the minion model does not read this stat |
| 2 | auras, buffs and reservation | 583 | 1308 | 933 / 46 / 193 / 136 | auras, buffs and reservation: the engine has no effect model |
| 3 | triggers and meta skills | 441 | 988 | 729 / 214 / 23 / 22 | triggers and meta skills: the engine has no delivery model |
| 4 | charges and resource economy | 361 | 692 | 161 / 100 / 263 / 168 | no engine reader for this skill stat |
| 5 | shock, freeze, chill and electrocute | 283 | 722 | 119 / 79 / 305 / 219 | open subject |
| 6 | totems, ballistae and banners | 257 | 654 | 332 / 59 / 65 / 198 | totems, ballistae and banners: the engine has no delivery model |
| 7 | skill timing: cooldown, duration, speed, cost | 239 | 718 | 425 / 49 / 126 / 118 | reported by the timing score, no score number uses it |
| 8 | traps and mines | 226 | 624 | 522 / 20 / 38 / 44 | traps and mines: the engine has no delivery model |
| 9 | projectiles, chain and fork | 218 | 829 | 389 / 85 / 235 / 120 | no engine reader for this skill stat |
| 10 | stun, pin and crowd control | 209 | 370 | 86 / 72 / 120 / 92 | no engine reader for this skill stat |
| 11 | curses, marks and warcries | 203 | 502 | 258 / 39 / 121 / 84 | curses, marks and warcries: not read by the opt-in curse, mark and warcry models |
| 12 | bleeding and poison | 194 | 355 | 65 / 37 / 176 / 77 | open subject |
| 13 | area, range and geometry | 186 | 673 | 298 / 42 / 198 / 135 | no engine reader for this skill stat |
| 14 | flasks and charms | 181 | 288 | 9 / 21 / 193 / 65 | item-local stat |
| 15 | item properties | 180 | 251 | 1 / 34 / 176 / 40 | item-local stat |
| 16 | light, visuals and other utility | 167 | 1024 | 143 / 9 / 534 / 338 | no reason |
| 17 | leech, regeneration and recovery | 158 | 483 | 7 / 21 / 377 / 78 | needs a declared kill rate (Scenario.kill_rate) or derive_kills |
| 18 | granted skills and slots | 139 | 420 | 4 / 2 / 338 / 76 | item-local stat |
| 19 | damage scaling and elemental rules | 130 | 352 | 154 / 25 / 92 / 81 | no engine reader for this skill stat |
| 20 | damage taken, reflect and thorns | 130 | 347 | 47 / 11 / 244 / 45 | open subject |
| 21 | skill-specific parameters | 126 | 271 | 108 / 28 / 119 / 16 | no engine reader for this skill stat |
| 22 | accuracy, hit chance and weapon rules | 120 | 316 | 112 / 7 / 151 / 46 | no engine reader for this skill stat |
| 23 | damage over time | 114 | 212 | 105 / 16 / 72 / 19 | damage over time: the engine has no effect model |
| 24 | block, parry and active defence | 111 | 178 | 36 / 19 / 104 / 19 | score_block reads nodes, item mods and jewels; the stats of socketed augments only as declared rows |
| 25 | map, atlas and league content | 107 | 201 | 9 / 17 / 156 / 19 | open subject |
| 26 | other | 100 | 308 | 165 / 26 / 71 / 46 | no engine reader for this skill stat |
| 27 | life, mana and energy shield pools | 98 | 511 | 2 / 13 / 373 / 123 | Mana is scored only in an opt-in model |
| 28 | ignite and burning | 97 | 139 | 29 / 17 / 83 / 10 | open subject |
| 29 | penetration and conversion | 96 | 213 | 67 / 23 / 79 / 44 | no engine reader for this skill stat |
| 30 | conditions and enemy states | 72 | 227 | 139 / 4 / 67 / 17 | no engine reader for this skill stat |
| 31 | armour break and enemy debuffs | 56 | 100 | 21 / 12 / 59 / 8 | damage taken needs two opt-ins (roundN and defence_stats), and from_client cannot build a scorer with both (#N notes) |
| 32 | movement and travel | 44 | 455 | 376 / 6 / 28 / 45 | changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving |
| 33 | critical strikes | 40 | 75 | 0 / 10 / 52 / 13 | open subject |
| 34 | skill gem levels and support slots | 35 | 254 | 0 / 10 / 242 / 2 | scored for N of N gems |
| 35 | attributes and requirements | 10 | 14 | 1 / 0 / 12 / 1 | open subject |
