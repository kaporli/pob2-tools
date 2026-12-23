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
| overall (pooled) | 35.60% | 10277 | 660 | 3308 | 203 | 30 | 68 | 2 | 13877 | 381 | 61 | 28867 |
| skills | 11.42% | 866 | 39 | 634 | 0 | 0 | 0 | 0 | 5924 | 118 | 4 | 7585 |
| supports | 13.82% | 214 | 5 | 151 | 0 | 30 | 68 | 2 | 1072 | 6 | 0 | 1548 |
| mods | 45.65% | 6034 | 88 | 1570 | 113 | 0 | 0 | 0 | 5099 | 256 | 57 | 13217 |
| passives | 48.53% | 3163 | 528 | 953 | 90 | 0 | 0 | 0 | 1782 | 1 | 0 | 6517 |
| balanced (mean of the four) | 29.86% | | | | | | | | | | | |
| mechanic families (mean) | 32.51% | | | | | | | | | | | |

Discovered (modeled, non_scoring or server_side): 37.13%, 10719 of 28867 units. skills 13.03%, supports 14.21%, mods 48.02%, passives 48.55%.

## Entities

| Category | Modeled | Partial | Missing | Total |
|---|---|---|---|---|
| skills | 2 | 342 | 375 | 719 |
| supports | 49 | 198 | 538 | 785 |

## Groups

| Category | Group | Coverage | Units |
|---|---|---|---|
| skills | ascendancy delivery | 2.44% | 328 |
| skills | ascendancy effect | 2.58% | 194 |
| skills | ascendancy hit | 30.30% | 33 |
| skills | ascendancy trigger | 33.33% | 6 |
| skills | gem delivery | 1.58% | 1202 |
| skills | gem effect | 3.37% | 832 |
| skills | gem hit | 20.02% | 3082 |
| skills | gem trigger | 35.14% | 37 |
| skills | item delivery | 1.14% | 612 |
| skills | item effect | 1.23% | 326 |
| skills | item hit | 20.65% | 581 |
| skills | item trigger | 33.33% | 6 |
| skills | passive delivery | 0.00% | 116 |
| skills | passive effect | 0.00% | 72 |
| skills | passive hit | 19.62% | 158 |
| supports | support | 13.82% | 1548 |
| mods | abyssaleye socketed | 41.67% | 12 |
| mods | congealedmist socketed | 0.00% | 1 |
| mods | conqueror suffix | 5.26% | 95 |
| mods | crafted prefix | 0.00% | 1 |
| mods | crafted suffix | 37.50% | 8 |
| mods | crafted unique | 72.97% | 37 |
| mods | flask implicit | 100.00% | 13 |
| mods | flask prefix | 51.85% | 81 |
| mods | flask suffix | 72.50% | 40 |
| mods | flask unique | 32.84% | 67 |
| mods | idol bonded | 45.12% | 82 |
| mods | idol socketed | 21.84% | 87 |
| mods | item corrupted | 62.93% | 116 |
| mods | item implicit | 31.65% | 376 |
| mods | item prefix | 66.59% | 2041 |
| mods | item suffix | 42.27% | 1287 |
| mods | item unique | 41.66% | 6865 |
| mods | jewel corrupted | 63.64% | 11 |
| mods | jewel implicit | 0.00% | 1 |
| mods | jewel prefix | 57.78% | 180 |
| mods | jewel suffix | 50.89% | 226 |
| mods | jewel unique | 31.51% | 622 |
| mods | reforged prefix | 0.00% | 21 |
| mods | reforged suffix | 0.00% | 21 |
| mods | rune bonded | 55.56% | 441 |
| mods | rune socketed | 44.42% | 394 |
| mods | soulcore socketed | 38.46% | 91 |
| passives | ascendancy notable | 10.60% | 434 |
| passives | ascendancy small | 62.82% | 234 |
| passives | keystone | 18.42% | 38 |
| passives | notable | 43.41% | 1951 |
| passives | small | 54.83% | 3859 |
| passives | socket | 0.00% | 1 |

## Mechanic families

| Family | Coverage | Modeled | Units | Discovered |
|---|---|---|---|---|
| damage scaling and elemental rules | 86.13% | 2186 | 2538 | 86.13% |
| minions and companions | 3.20% | 60 | 1873 | 3.47% |
| life, mana and energy shield pools | 65.89% | 1049 | 1592 | 65.89% |
| auras, buffs and reservation | 14.07% | 215 | 1528 | 14.33% |
| light, visuals and other utility | 0.00% | 0 | 1266 | 19.12% |
| skill timing: cooldown, duration, speed, cost | 42.52% | 529 | 1244 | 42.60% |
| accuracy, hit chance and weapon rules | 72.14% | 857 | 1188 | 72.14% |
| triggers and meta skills | 6.26% | 73 | 1166 | 6.95% |
| leech, regeneration and recovery | 39.80% | 439 | 1103 | 39.80% |
| shock, freeze, chill and electrocute | 30.34% | 321 | 1058 | 30.34% |
| area, range and geometry | 34.85% | 360 | 1033 | 34.85% |
| charges and resource economy | 29.73% | 303 | 1019 | 29.73% |
| projectiles, chain and fork | 15.84% | 156 | 985 | 15.84% |
| stun, pin and crowd control | 44.18% | 383 | 867 | 44.18% |
| damage taken, reflect and thorns | 55.80% | 438 | 785 | 55.80% |
| flasks and charms | 52.09% | 387 | 743 | 52.09% |
| curses, marks and warcries | 25.52% | 172 | 674 | 25.52% |
| totems, ballistae and banners | 2.23% | 15 | 673 | 2.67% |
| bleeding and poison | 41.82% | 276 | 660 | 41.82% |
| traps and mines | 0.31% | 2 | 637 | 1.73% |
| penetration and conversion | 11.83% | 73 | 617 | 11.83% |
| movement and travel | 21.01% | 121 | 576 | 21.01% |
| item properties | 51.68% | 292 | 565 | 51.68% |
| map, atlas and league content | 30.41% | 149 | 490 | 57.96% |
| block, parry and active defence | 3.40% | 16 | 471 | 3.40% |
| granted skills and slots | 3.42% | 15 | 439 | 3.42% |
| attributes and requirements | 96.73% | 414 | 428 | 96.73% |
| critical strikes | 82.31% | 349 | 424 | 82.31% |
| damage over time | 36.66% | 136 | 371 | 36.66% |
| ignite and burning | 53.10% | 197 | 371 | 53.10% |
| other | 3.02% | 11 | 364 | 10.99% |
| armour break and enemy debuffs | 71.10% | 251 | 353 | 71.10% |
| skill-specific parameters | 10.06% | 31 | 308 | 12.01% |
| skill gem levels and support slots | 0.39% | 1 | 255 | 0.39% |
| conditions and enemy states | 0.00% | 0 | 203 | 0.00% |

## Backlog (top 40 work packages by distinct stats unlocked)

| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |
|---|---|---|---|---|---|
| 1 | minions and companions | 638 | 1808 | 618 / 129 / 649 / 412 | minions and companions: the minion model does not read this stat |
| 2 | auras, buffs and reservation | 584 | 1309 | 933 / 46 / 194 / 136 | auras, buffs and reservation: the engine has no effect model |
| 3 | triggers and meta skills | 474 | 1085 | 817 / 224 / 23 / 21 | triggers and meta skills: the engine has no delivery model |
| 4 | charges and resource economy | 371 | 716 | 161 / 102 / 275 / 178 | no engine reader for this skill stat |
| 5 | shock, freeze, chill and electrocute | 298 | 737 | 119 / 80 / 312 / 226 | open subject |
| 6 | totems, ballistae and banners | 258 | 655 | 332 / 60 / 65 / 198 | totems, ballistae and banners: the engine has no delivery model |
| 7 | skill timing: cooldown, duration, speed, cost | 239 | 714 | 425 / 50 / 122 / 117 | reported by the timing score, no score number uses it |
| 8 | stun, pin and crowd control | 232 | 484 | 116 / 73 / 154 / 141 | no engine reader for this skill stat |
| 9 | traps and mines | 226 | 626 | 524 / 20 / 38 / 44 | traps and mines: the engine has no delivery model |
| 10 | flasks and charms | 225 | 356 | 9 / 21 / 242 / 84 | item-local stat |
| 11 | projectiles, chain and fork | 218 | 829 | 389 / 85 / 235 / 120 | no engine reader for this skill stat |
| 12 | curses, marks and warcries | 203 | 502 | 258 / 39 / 121 / 84 | curses, marks and warcries: not read by the opt-in curse, mark and warcry models |
| 13 | bleeding and poison | 202 | 384 | 65 / 37 / 202 / 80 | open subject |
| 14 | leech, regeneration and recovery | 196 | 664 | 7 / 21 / 486 / 150 | needs a declared kill rate (Scenario.kill_rate) |
| 15 | item properties | 194 | 273 | 1 / 34 / 192 / 46 | item-local stat |
| 16 | area, range and geometry | 186 | 673 | 298 / 42 / 198 / 135 | no engine reader for this skill stat |
| 17 | penetration and conversion | 169 | 544 | 67 / 32 / 352 / 93 | open subject |
| 18 | light, visuals and other utility | 167 | 1024 | 143 / 9 / 534 / 338 | no reason |
| 19 | granted skills and slots | 142 | 424 | 4 / 2 / 338 / 80 | item-local stat |
| 20 | block, parry and active defence | 131 | 455 | 36 / 19 / 256 / 144 | item-local stat |
| 21 | damage scaling and elemental rules | 130 | 352 | 154 / 25 / 92 / 81 | no engine reader for this skill stat |
| 22 | damage taken, reflect and thorns | 130 | 347 | 47 / 11 / 244 / 45 | open subject |
| 23 | damage over time | 128 | 235 | 105 / 16 / 85 / 29 | damage over time: the engine has no effect model |
| 24 | skill-specific parameters | 126 | 271 | 108 / 28 / 119 / 16 | no engine reader for this skill stat |
| 25 | accuracy, hit chance and weapon rules | 121 | 331 | 119 / 7 / 158 / 47 | no engine reader for this skill stat |
| 26 | map, atlas and league content | 111 | 206 | 9 / 17 / 159 / 21 | open subject |
| 27 | ignite and burning | 105 | 174 | 29 / 18 / 107 / 20 | open subject |
| 28 | other | 102 | 324 | 165 / 26 / 77 / 56 | no engine reader for this skill stat |
| 29 | life, mana and energy shield pools | 101 | 543 | 2 / 13 / 394 / 134 | Mana is scored only in an opt-in model |
| 30 | armour break and enemy debuffs | 58 | 102 | 21 / 12 / 61 / 8 | damage taken needs two opt-ins (roundN and defence_stats), and from_client cannot build a scorer with both (#N notes) |
| 31 | conditions and enemy states | 52 | 203 | 139 / 4 / 52 / 8 | no engine reader for this skill stat |
| 32 | movement and travel | 44 | 455 | 376 / 6 / 28 / 45 | changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving |
| 33 | critical strikes | 40 | 75 | 0 / 10 / 52 / 13 | open subject |
| 34 | skill gem levels and support slots | 35 | 254 | 0 / 10 / 242 / 2 | no consumer for SkillLevel |
| 35 | attributes and requirements | 10 | 14 | 1 / 0 / 12 / 1 | open subject |
