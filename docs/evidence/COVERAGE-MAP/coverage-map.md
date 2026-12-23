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
| overall (pooled) | 37.25% | 10753 | 672 | 3427 | 245 | 30 | 68 | 2 | 13228 | 381 | 61 | 28867 |
| skills | 11.91% | 903 | 39 | 689 | 7 | 0 | 0 | 0 | 5825 | 118 | 4 | 7585 |
| supports | 14.60% | 226 | 5 | 184 | 1 | 30 | 68 | 2 | 1026 | 6 | 0 | 1548 |
| mods | 48.10% | 6358 | 92 | 1600 | 134 | 0 | 0 | 0 | 4720 | 256 | 57 | 13217 |
| passives | 50.12% | 3266 | 536 | 954 | 103 | 0 | 0 | 0 | 1657 | 1 | 0 | 6517 |
| balanced (mean of the four) | 31.18% | | | | | | | | | | | |
| mechanic families (mean) | 34.60% | | | | | | | | | | | |

Discovered (modeled, non_scoring or server_side): 38.78%, 11195 of 28867 units. skills 13.51%, supports 14.99%, mods 50.47%, passives 50.13%.

## Entities

| Category | Modeled | Partial | Missing | Total |
|---|---|---|---|---|
| skills | 3 | 342 | 374 | 719 |
| supports | 49 | 226 | 510 | 785 |

## Groups

| Category | Group | Coverage | Units |
|---|---|---|---|
| skills | ascendancy delivery | 2.44% | 328 |
| skills | ascendancy effect | 2.58% | 194 |
| skills | ascendancy hit | 30.30% | 33 |
| skills | ascendancy trigger | 33.33% | 6 |
| skills | gem delivery | 1.58% | 1202 |
| skills | gem effect | 3.37% | 832 |
| skills | gem hit | 20.96% | 3082 |
| skills | gem trigger | 35.14% | 37 |
| skills | item delivery | 1.14% | 612 |
| skills | item effect | 1.23% | 326 |
| skills | item hit | 21.51% | 581 |
| skills | item trigger | 33.33% | 6 |
| skills | passive delivery | 0.00% | 116 |
| skills | passive effect | 0.00% | 72 |
| skills | passive hit | 21.52% | 158 |
| supports | support | 14.60% | 1548 |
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
| mods | idol bonded | 47.56% | 82 |
| mods | idol socketed | 22.99% | 87 |
| mods | item corrupted | 62.93% | 116 |
| mods | item implicit | 32.18% | 376 |
| mods | item prefix | 71.39% | 2041 |
| mods | item suffix | 42.66% | 1287 |
| mods | item unique | 44.11% | 6865 |
| mods | jewel corrupted | 63.64% | 11 |
| mods | jewel implicit | 0.00% | 1 |
| mods | jewel prefix | 57.78% | 180 |
| mods | jewel suffix | 52.65% | 226 |
| mods | jewel unique | 32.64% | 622 |
| mods | reforged prefix | 0.00% | 21 |
| mods | reforged suffix | 0.00% | 21 |
| mods | rune bonded | 58.28% | 441 |
| mods | rune socketed | 50.25% | 394 |
| mods | soulcore socketed | 40.66% | 91 |
| passives | ascendancy notable | 13.36% | 434 |
| passives | ascendancy small | 64.96% | 234 |
| passives | keystone | 18.42% | 38 |
| passives | notable | 46.23% | 1951 |
| passives | small | 55.64% | 3859 |
| passives | socket | 0.00% | 1 |

## Mechanic families

| Family | Coverage | Modeled | Units | Discovered |
|---|---|---|---|---|
| damage scaling and elemental rules | 86.13% | 2186 | 2538 | 86.13% |
| minions and companions | 3.20% | 60 | 1873 | 3.47% |
| life, mana and energy shield pools | 65.89% | 1049 | 1592 | 65.89% |
| auras, buffs and reservation | 14.08% | 215 | 1527 | 14.34% |
| light, visuals and other utility | 0.00% | 0 | 1266 | 19.12% |
| skill timing: cooldown, duration, speed, cost | 42.20% | 525 | 1244 | 42.28% |
| accuracy, hit chance and weapon rules | 73.40% | 872 | 1188 | 73.40% |
| triggers and meta skills | 6.25% | 73 | 1168 | 6.93% |
| leech, regeneration and recovery | 39.80% | 439 | 1103 | 39.80% |
| shock, freeze, chill and electrocute | 31.40% | 331 | 1054 | 31.40% |
| area, range and geometry | 34.85% | 360 | 1033 | 34.85% |
| charges and resource economy | 30.32% | 309 | 1019 | 30.32% |
| projectiles, chain and fork | 15.84% | 156 | 985 | 15.84% |
| stun, pin and crowd control | 56.52% | 490 | 867 | 56.52% |
| damage taken, reflect and thorns | 55.80% | 438 | 785 | 55.80% |
| flasks and charms | 52.22% | 388 | 743 | 52.22% |
| curses, marks and warcries | 25.52% | 172 | 674 | 25.52% |
| totems, ballistae and banners | 2.23% | 15 | 673 | 2.67% |
| bleeding and poison | 41.82% | 276 | 660 | 41.82% |
| traps and mines | 0.31% | 2 | 637 | 1.73% |
| penetration and conversion | 65.02% | 396 | 609 | 65.02% |
| movement and travel | 21.01% | 121 | 576 | 21.01% |
| item properties | 51.50% | 292 | 567 | 51.50% |
| map, atlas and league content | 30.61% | 150 | 490 | 58.16% |
| block, parry and active defence | 4.33% | 20 | 462 | 4.33% |
| granted skills and slots | 3.44% | 15 | 436 | 3.44% |
| attributes and requirements | 96.73% | 414 | 428 | 96.73% |
| critical strikes | 82.31% | 349 | 424 | 82.31% |
| damage over time | 39.62% | 147 | 371 | 39.62% |
| ignite and burning | 53.78% | 199 | 370 | 53.78% |
| other | 3.02% | 11 | 364 | 10.99% |
| armour break and enemy debuffs | 71.51% | 251 | 351 | 71.51% |
| skill-specific parameters | 10.06% | 31 | 308 | 12.01% |
| skill gem levels and support slots | 0.39% | 1 | 255 | 0.39% |
| conditions and enemy states | 0.00% | 0 | 227 | 0.00% |

## Backlog (top 40 work packages by distinct stats unlocked)

| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |
|---|---|---|---|---|---|
| 1 | minions and companions | 638 | 1808 | 618 / 129 / 649 / 412 | minions and companions: the minion model does not read this stat |
| 2 | auras, buffs and reservation | 583 | 1308 | 933 / 46 / 193 / 136 | auras, buffs and reservation: the engine has no effect model |
| 3 | triggers and meta skills | 475 | 1087 | 817 / 224 / 24 / 22 | triggers and meta skills: the engine has no delivery model |
| 4 | charges and resource economy | 365 | 710 | 161 / 102 / 270 / 177 | no engine reader for this skill stat |
| 5 | shock, freeze, chill and electrocute | 284 | 723 | 119 / 80 / 305 / 219 | open subject |
| 6 | totems, ballistae and banners | 258 | 655 | 332 / 60 / 65 / 198 | totems, ballistae and banners: the engine has no delivery model |
| 7 | skill timing: cooldown, duration, speed, cost | 239 | 718 | 425 / 49 / 126 / 118 | reported by the timing score, no score number uses it |
| 8 | traps and mines | 226 | 626 | 524 / 20 / 38 / 44 | traps and mines: the engine has no delivery model |
| 9 | flasks and charms | 224 | 355 | 9 / 21 / 241 / 84 | item-local stat |
| 10 | projectiles, chain and fork | 218 | 829 | 389 / 85 / 235 / 120 | no engine reader for this skill stat |
| 11 | stun, pin and crowd control | 209 | 377 | 86 / 72 / 122 / 97 | no engine reader for this skill stat |
| 12 | curses, marks and warcries | 203 | 502 | 258 / 39 / 121 / 84 | curses, marks and warcries: not read by the opt-in curse, mark and warcry models |
| 13 | bleeding and poison | 202 | 384 | 65 / 37 / 202 / 80 | open subject |
| 14 | leech, regeneration and recovery | 196 | 664 | 7 / 21 / 486 / 150 | needs a declared kill rate (Scenario.kill_rate) |
| 15 | item properties | 196 | 275 | 1 / 34 / 194 / 46 | item-local stat |
| 16 | area, range and geometry | 186 | 673 | 298 / 42 / 198 / 135 | no engine reader for this skill stat |
| 17 | light, visuals and other utility | 167 | 1024 | 143 / 9 / 534 / 338 | no reason |
| 18 | granted skills and slots | 139 | 421 | 4 / 2 / 338 / 77 | item-local stat |
| 19 | damage scaling and elemental rules | 130 | 352 | 154 / 25 / 92 / 81 | no engine reader for this skill stat |
| 20 | damage taken, reflect and thorns | 130 | 347 | 47 / 11 / 244 / 45 | open subject |
| 21 | skill-specific parameters | 126 | 271 | 108 / 28 / 119 / 16 | no engine reader for this skill stat |
| 22 | block, parry and active defence | 122 | 442 | 36 / 19 / 243 / 144 | item-local stat |
| 23 | accuracy, hit chance and weapon rules | 120 | 316 | 112 / 7 / 151 / 46 | no engine reader for this skill stat |
| 24 | damage over time | 120 | 224 | 105 / 16 / 82 / 21 | damage over time: the engine has no effect model |
| 25 | map, atlas and league content | 110 | 205 | 9 / 17 / 158 / 21 | open subject |
| 26 | other | 102 | 324 | 165 / 26 / 77 / 56 | no engine reader for this skill stat |
| 27 | ignite and burning | 102 | 171 | 29 / 17 / 106 / 19 | open subject |
| 28 | life, mana and energy shield pools | 101 | 543 | 2 / 13 / 394 / 134 | Mana is scored only in an opt-in model |
| 29 | penetration and conversion | 96 | 213 | 67 / 23 / 79 / 44 | no engine reader for this skill stat |
| 30 | conditions and enemy states | 72 | 227 | 139 / 4 / 67 / 17 | no engine reader for this skill stat |
| 31 | armour break and enemy debuffs | 56 | 100 | 21 / 12 / 59 / 8 | damage taken needs two opt-ins (roundN and defence_stats), and from_client cannot build a scorer with both (#N notes) |
| 32 | movement and travel | 44 | 455 | 376 / 6 / 28 / 45 | changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving |
| 33 | critical strikes | 40 | 75 | 0 / 10 / 52 / 13 | open subject |
| 34 | skill gem levels and support slots | 35 | 254 | 0 / 10 / 242 / 2 | no consumer for SkillLevel |
| 35 | attributes and requirements | 10 | 14 | 1 / 0 / 12 / 1 | open subject |
