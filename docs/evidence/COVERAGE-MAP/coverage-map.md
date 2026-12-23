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
| overall (pooled) | 41.29% | 11918 | 854 | 4261 | 219 | 30 | 65 | 2 | 11076 | 381 | 61 | 28867 |
| skills | 14.15% | 1073 | 141 | 704 | 7 | 0 | 0 | 0 | 5538 | 118 | 4 | 7585 |
| supports | 15.57% | 241 | 14 | 217 | 1 | 30 | 65 | 2 | 972 | 6 | 0 | 1548 |
| mods | 52.72% | 6968 | 124 | 2195 | 125 | 0 | 0 | 0 | 3492 | 256 | 57 | 13217 |
| passives | 55.79% | 3636 | 575 | 1145 | 86 | 0 | 0 | 0 | 1074 | 1 | 0 | 6517 |
| balanced (mean of the four) | 34.56% | | | | | | | | | | | |
| mechanic families (mean) | 39.16% | | | | | | | | | | | |

Discovered (modeled, non_scoring or server_side): 42.82%, 12360 of 28867 units. skills 15.75%, supports 15.96%, mods 55.09%, passives 55.81%.

## Entities

| Category | Modeled | Partial | Missing | Total |
|---|---|---|---|---|
| skills | 3 | 402 | 314 | 719 |
| supports | 49 | 256 | 480 | 785 |

## Groups

| Category | Group | Coverage | Units |
|---|---|---|---|
| skills | ascendancy delivery | 2.99% | 268 |
| skills | ascendancy effect | 4.12% | 194 |
| skills | ascendancy hit | 30.30% | 33 |
| skills | ascendancy trigger | 33.33% | 6 |
| skills | ascendancy triggered | 33.33% | 60 |
| skills | gem delivery | 2.28% | 1182 |
| skills | gem effect | 4.69% | 832 |
| skills | gem hit | 22.45% | 3082 |
| skills | gem trigger | 36.00% | 50 |
| skills | gem triggered | 0.00% | 7 |
| skills | item delivery | 2.69% | 335 |
| skills | item effect | 3.07% | 326 |
| skills | item hit | 22.03% | 581 |
| skills | item trigger | 21.74% | 23 |
| skills | item triggered | 20.38% | 260 |
| skills | passive delivery | 0.00% | 90 |
| skills | passive effect | 0.00% | 72 |
| skills | passive hit | 22.78% | 158 |
| skills | passive triggered | 30.77% | 26 |
| supports | support | 15.57% | 1548 |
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
| mods | idol bonded | 48.78% | 82 |
| mods | idol socketed | 22.99% | 87 |
| mods | item corrupted | 67.24% | 116 |
| mods | item implicit | 37.23% | 376 |
| mods | item prefix | 74.08% | 2041 |
| mods | item suffix | 50.19% | 1287 |
| mods | item unique | 48.73% | 6865 |
| mods | jewel corrupted | 63.64% | 11 |
| mods | jewel implicit | 0.00% | 1 |
| mods | jewel prefix | 61.11% | 180 |
| mods | jewel suffix | 57.96% | 226 |
| mods | jewel unique | 43.25% | 622 |
| mods | reforged prefix | 0.00% | 21 |
| mods | reforged suffix | 0.00% | 21 |
| mods | rune bonded | 60.77% | 441 |
| mods | rune socketed | 51.27% | 394 |
| mods | soulcore socketed | 46.15% | 91 |
| passives | ascendancy notable | 28.34% | 434 |
| passives | ascendancy small | 67.95% | 234 |
| passives | keystone | 34.21% | 38 |
| passives | notable | 51.77% | 1951 |
| passives | small | 60.40% | 3859 |
| passives | socket | 0.00% | 1 |

## Mechanic families

| Family | Coverage | Modeled | Units | Discovered |
|---|---|---|---|---|
| damage scaling and elemental rules | 86.21% | 2188 | 2538 | 86.21% |
| minions and companions | 3.15% | 59 | 1873 | 3.42% |
| life, mana and energy shield pools | 68.69% | 1097 | 1597 | 68.69% |
| auras, buffs and reservation | 15.74% | 240 | 1525 | 16.00% |
| light, visuals and other utility | 0.95% | 12 | 1266 | 20.06% |
| skill timing: cooldown, duration, speed, cost | 42.04% | 523 | 1244 | 42.12% |
| accuracy, hit chance and weapon rules | 73.48% | 873 | 1188 | 73.48% |
| triggers and meta skills | 15.15% | 177 | 1168 | 15.84% |
| leech, regeneration and recovery | 56.17% | 619 | 1102 | 56.17% |
| shock, freeze, chill and electrocute | 53.51% | 564 | 1054 | 53.51% |
| area, range and geometry | 39.79% | 411 | 1033 | 39.79% |
| charges and resource economy | 32.38% | 330 | 1019 | 32.38% |
| projectiles, chain and fork | 15.84% | 156 | 985 | 15.84% |
| stun, pin and crowd control | 57.44% | 498 | 867 | 57.44% |
| damage taken, reflect and thorns | 56.69% | 445 | 785 | 56.69% |
| flasks and charms | 61.13% | 453 | 741 | 61.13% |
| curses, marks and warcries | 25.52% | 172 | 674 | 25.52% |
| totems, ballistae and banners | 2.38% | 16 | 673 | 2.82% |
| bleeding and poison | 46.21% | 305 | 660 | 46.21% |
| traps and mines | 1.41% | 9 | 637 | 2.83% |
| penetration and conversion | 65.53% | 403 | 615 | 65.53% |
| movement and travel | 21.01% | 121 | 576 | 21.01% |
| item properties | 56.04% | 311 | 555 | 56.04% |
| map, atlas and league content | 31.43% | 154 | 490 | 58.98% |
| block, parry and active defence | 62.55% | 289 | 462 | 62.55% |
| granted skills and slots | 3.67% | 16 | 436 | 3.67% |
| attributes and requirements | 96.74% | 416 | 430 | 96.74% |
| critical strikes | 83.29% | 354 | 425 | 83.29% |
| damage over time | 42.86% | 159 | 371 | 42.86% |
| ignite and burning | 62.70% | 232 | 370 | 62.70% |
| other | 8.72% | 32 | 367 | 16.62% |
| armour break and enemy debuffs | 71.79% | 252 | 351 | 71.79% |
| skill-specific parameters | 10.06% | 31 | 308 | 12.01% |
| skill gem levels and support slots | 0.39% | 1 | 255 | 0.39% |
| conditions and enemy states | 0.00% | 0 | 227 | 0.00% |

## Backlog (top 40 work packages by distinct stats unlocked)

| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |
|---|---|---|---|---|---|
| 1 | minions and companions | 639 | 1809 | 618 / 129 / 650 / 412 | minions and companions: the minion model does not read this stat |
| 2 | auras, buffs and reservation | 562 | 1281 | 913 / 46 / 192 / 130 | auras, buffs and reservation: the engine has no effect model |
| 3 | triggers and meta skills | 439 | 983 | 725 / 213 / 23 / 22 | triggers and meta skills: the engine has no delivery model |
| 4 | charges and resource economy | 360 | 689 | 161 / 100 / 260 / 168 | no engine reader for this skill stat |
| 5 | totems, ballistae and banners | 257 | 654 | 332 / 59 / 65 / 198 | totems, ballistae and banners: the engine has no delivery model |
| 6 | shock, freeze, chill and electrocute | 244 | 490 | 69 / 79 / 174 / 168 | open subject |
| 7 | skill timing: cooldown, duration, speed, cost | 241 | 720 | 425 / 49 / 128 / 118 | reported by the timing score, no score number uses it |
| 8 | traps and mines | 225 | 619 | 517 / 20 / 38 / 44 | traps and mines: the engine has no delivery model |
| 9 | projectiles, chain and fork | 218 | 829 | 389 / 85 / 235 / 120 | no engine reader for this skill stat |
| 10 | stun, pin and crowd control | 208 | 369 | 86 / 72 / 119 / 92 | no engine reader for this skill stat |
| 11 | curses, marks and warcries | 203 | 502 | 258 / 39 / 121 / 84 | curses, marks and warcries: not read by the opt-in curse, mark and warcry models |
| 12 | bleeding and poison | 194 | 355 | 65 / 37 / 176 / 77 | open subject |
| 13 | flasks and charms | 181 | 288 | 9 / 21 / 193 / 65 | item-local stat |
| 14 | item properties | 175 | 244 | 1 / 34 / 169 / 40 | item-local stat |
| 15 | area, range and geometry | 168 | 622 | 298 / 42 / 147 / 135 | no engine reader for this skill stat |
| 16 | light, visuals and other utility | 166 | 1012 | 143 / 9 / 534 / 326 | no reason |
| 17 | leech, regeneration and recovery | 158 | 483 | 7 / 21 / 377 / 78 | needs a declared kill rate (Scenario.kill_rate) or derive_kills |
| 18 | granted skills and slots | 139 | 420 | 4 / 2 / 338 / 76 | item-local stat |
| 19 | damage scaling and elemental rules | 128 | 350 | 154 / 25 / 90 / 81 | no engine reader for this skill stat |
| 20 | skill-specific parameters | 126 | 271 | 108 / 28 / 119 / 16 | no engine reader for this skill stat |
| 21 | damage taken, reflect and thorns | 125 | 340 | 47 / 11 / 243 / 39 | open subject |
| 22 | accuracy, hit chance and weapon rules | 119 | 315 | 112 / 7 / 154 / 42 | no engine reader for this skill stat |
| 23 | damage over time | 114 | 212 | 105 / 16 / 72 / 19 | damage over time: the engine has no effect model |
| 24 | block, parry and active defence | 108 | 173 | 36 / 19 / 99 / 19 | score_block reads nodes, item mods and jewels; the stats of socketed augments only as declared rows |
| 25 | map, atlas and league content | 107 | 201 | 9 / 17 / 156 / 19 | open subject |
| 26 | other | 98 | 306 | 165 / 26 / 71 / 44 | no engine reader for this skill stat |
| 27 | ignite and burning | 97 | 138 | 28 / 17 / 83 / 10 | open subject |
| 28 | penetration and conversion | 95 | 212 | 67 / 23 / 79 / 43 | no engine reader for this skill stat |
| 29 | life, mana and energy shield pools | 89 | 500 | 2 / 13 / 371 / 114 | Mana is scored only in an opt-in model |
| 30 | conditions and enemy states | 72 | 227 | 139 / 4 / 67 / 17 | no engine reader for this skill stat |
| 31 | armour break and enemy debuffs | 55 | 99 | 21 / 12 / 59 / 7 | damage taken needs two opt-ins (roundN and defence_stats), and from_client cannot build a scorer with both (#N notes) |
| 32 | movement and travel | 44 | 455 | 376 / 6 / 28 / 45 | changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving |
| 33 | critical strikes | 38 | 71 | 0 / 10 / 52 / 9 | open subject |
| 34 | skill gem levels and support slots | 35 | 254 | 0 / 10 / 242 / 2 | scored for N of N gems |
| 35 | attributes and requirements | 10 | 14 | 1 / 0 / 12 / 1 | item-local stat |
