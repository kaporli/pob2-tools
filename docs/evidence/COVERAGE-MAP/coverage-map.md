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
| overall (pooled) | 41.32% | 11929 | 844 | 4120 | 224 | 23 | 46 | 2 | 11237 | 381 | 61 | 28867 |
| skills | 13.88% | 1053 | 130 | 698 | 7 | 0 | 0 | 0 | 5575 | 118 | 4 | 7585 |
| supports | 24.81% | 384 | 34 | 190 | 1 | 23 | 46 | 2 | 862 | 6 | 0 | 1548 |
| mods | 52.21% | 6901 | 116 | 2131 | 127 | 0 | 0 | 0 | 3629 | 256 | 57 | 13217 |
| passives | 55.10% | 3591 | 564 | 1101 | 89 | 0 | 0 | 0 | 1171 | 1 | 0 | 6517 |
| balanced (mean of the four) | 36.50% | | | | | | | | | | | |
| mechanic families (mean) | 39.31% | | | | | | | | | | | |

Discovered (modeled, non_scoring or server_side): 42.86%, 12371 of 28867 units. skills 15.49%, supports 25.19%, mods 54.58%, passives 55.12%.

## Entities

| Category | Modeled | Partial | Missing | Total |
|---|---|---|---|---|
| skills | 3 | 389 | 327 | 719 |
| supports | 124 | 246 | 415 | 785 |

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
| skills | gem hit | 22.45% | 3082 |
| skills | gem trigger | 36.00% | 50 |
| skills | gem triggered | 0.00% | 7 |
| skills | item delivery | 2.69% | 335 |
| skills | item effect | 1.23% | 326 |
| skills | item hit | 22.03% | 581 |
| skills | item trigger | 21.74% | 23 |
| skills | item triggered | 20.38% | 260 |
| skills | passive delivery | 0.00% | 90 |
| skills | passive effect | 0.00% | 72 |
| skills | passive hit | 22.78% | 158 |
| skills | passive triggered | 30.77% | 26 |
| supports | support | 24.81% | 1548 |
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
| mods | item implicit | 36.97% | 376 |
| mods | item prefix | 74.08% | 2041 |
| mods | item suffix | 50.19% | 1287 |
| mods | item unique | 48.58% | 6865 |
| mods | jewel corrupted | 63.64% | 11 |
| mods | jewel implicit | 0.00% | 1 |
| mods | jewel prefix | 59.44% | 180 |
| mods | jewel suffix | 56.19% | 226 |
| mods | jewel unique | 35.37% | 622 |
| mods | reforged prefix | 0.00% | 21 |
| mods | reforged suffix | 0.00% | 21 |
| mods | rune bonded | 60.77% | 441 |
| mods | rune socketed | 51.27% | 394 |
| mods | soulcore socketed | 46.15% | 91 |
| passives | ascendancy notable | 18.20% | 434 |
| passives | ascendancy small | 67.95% | 234 |
| passives | keystone | 34.21% | 38 |
| passives | notable | 51.72% | 1951 |
| passives | small | 60.40% | 3859 |
| passives | socket | 0.00% | 1 |

## Mechanic families

| Family | Coverage | Modeled | Units | Discovered |
|---|---|---|---|---|
| damage scaling and elemental rules | 86.64% | 2199 | 2538 | 86.64% |
| minions and companions | 3.20% | 60 | 1873 | 3.47% |
| life, mana and energy shield pools | 68.25% | 1090 | 1597 | 68.25% |
| auras, buffs and reservation | 15.06% | 230 | 1527 | 15.32% |
| light, visuals and other utility | 0.00% | 0 | 1266 | 19.12% |
| skill timing: cooldown, duration, speed, cost | 42.85% | 533 | 1244 | 42.93% |
| accuracy, hit chance and weapon rules | 73.40% | 872 | 1188 | 73.40% |
| triggers and meta skills | 15.15% | 177 | 1168 | 15.84% |
| leech, regeneration and recovery | 56.44% | 622 | 1102 | 56.44% |
| shock, freeze, chill and electrocute | 56.07% | 591 | 1054 | 56.07% |
| area, range and geometry | 34.85% | 360 | 1033 | 34.85% |
| charges and resource economy | 32.58% | 332 | 1019 | 32.58% |
| projectiles, chain and fork | 15.84% | 156 | 985 | 15.84% |
| stun, pin and crowd control | 60.09% | 521 | 867 | 60.09% |
| damage taken, reflect and thorns | 55.80% | 438 | 785 | 55.80% |
| flasks and charms | 61.13% | 453 | 741 | 61.13% |
| curses, marks and warcries | 25.52% | 172 | 674 | 25.52% |
| totems, ballistae and banners | 2.38% | 16 | 673 | 2.82% |
| bleeding and poison | 48.03% | 317 | 660 | 48.03% |
| traps and mines | 1.73% | 11 | 637 | 3.14% |
| penetration and conversion | 66.34% | 408 | 615 | 66.34% |
| movement and travel | 21.01% | 121 | 576 | 21.01% |
| item properties | 54.69% | 303 | 554 | 54.69% |
| map, atlas and league content | 32.45% | 159 | 490 | 60.00% |
| block, parry and active defence | 61.47% | 284 | 462 | 61.47% |
| granted skills and slots | 3.67% | 16 | 436 | 3.67% |
| attributes and requirements | 96.74% | 416 | 430 | 96.74% |
| critical strikes | 83.02% | 352 | 424 | 83.02% |
| damage over time | 43.13% | 160 | 371 | 43.13% |
| ignite and burning | 63.78% | 236 | 370 | 63.78% |
| other | 8.17% | 30 | 367 | 16.08% |
| armour break and enemy debuffs | 71.51% | 251 | 351 | 71.51% |
| skill-specific parameters | 10.39% | 32 | 308 | 12.34% |
| skill gem levels and support slots | 4.31% | 11 | 255 | 4.31% |
| conditions and enemy states | 0.00% | 0 | 227 | 0.00% |

## Backlog (top 40 work packages by distinct stats unlocked)

| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |
|---|---|---|---|---|---|
| 1 | minions and companions | 638 | 1808 | 618 / 129 / 649 / 412 | minions and companions: the minion model does not read this stat |
| 2 | auras, buffs and reservation | 573 | 1293 | 933 / 31 / 193 / 136 | auras, buffs and reservation: the engine has no effect model |
| 3 | triggers and meta skills | 439 | 983 | 725 / 213 / 23 / 22 | triggers and meta skills: the engine has no delivery model |
| 4 | charges and resource economy | 358 | 687 | 161 / 95 / 263 / 168 | no engine reader for this skill stat |
| 5 | totems, ballistae and banners | 257 | 654 | 332 / 59 / 65 / 198 | totems, ballistae and banners: the engine has no delivery model |
| 6 | skill timing: cooldown, duration, speed, cost | 235 | 710 | 425 / 41 / 126 / 118 | reported by the timing score, no score number uses it |
| 7 | shock, freeze, chill and electrocute | 226 | 463 | 69 / 52 / 174 / 168 | open subject |
| 8 | traps and mines | 225 | 617 | 517 / 18 / 38 / 44 | traps and mines: the engine has no delivery model |
| 9 | projectiles, chain and fork | 218 | 829 | 389 / 85 / 235 / 120 | no engine reader for this skill stat |
| 10 | curses, marks and warcries | 203 | 502 | 258 / 39 / 121 / 84 | curses, marks and warcries: not read by the opt-in curse, mark and warcry models |
| 11 | stun, pin and crowd control | 192 | 346 | 86 / 48 / 120 / 92 | no engine reader for this skill stat |
| 12 | bleeding and poison | 187 | 343 | 65 / 25 / 176 / 77 | open subject |
| 13 | area, range and geometry | 186 | 673 | 298 / 42 / 198 / 135 | no engine reader for this skill stat |
| 14 | flasks and charms | 181 | 288 | 9 / 21 / 193 / 65 | item-local stat |
| 15 | item properties | 180 | 251 | 1 / 34 / 176 / 40 | item-local stat |
| 16 | light, visuals and other utility | 167 | 1024 | 143 / 9 / 534 / 338 | no reason |
| 17 | leech, regeneration and recovery | 158 | 480 | 7 / 18 / 377 / 78 | needs a declared kill rate (Scenario.kill_rate) or derive_kills |
| 18 | granted skills and slots | 139 | 420 | 4 / 2 / 338 / 76 | item-local stat |
| 19 | damage taken, reflect and thorns | 130 | 347 | 47 / 11 / 244 / 45 | open subject |
| 20 | skill-specific parameters | 126 | 270 | 108 / 27 / 119 / 16 | no engine reader for this skill stat |
| 21 | damage scaling and elemental rules | 123 | 339 | 154 / 12 / 92 / 81 | no engine reader for this skill stat |
| 22 | accuracy, hit chance and weapon rules | 120 | 316 | 112 / 7 / 151 / 46 | no engine reader for this skill stat |
| 23 | damage over time | 113 | 211 | 105 / 15 / 72 / 19 | damage over time: the engine has no effect model |
| 24 | block, parry and active defence | 111 | 178 | 36 / 19 / 104 / 19 | score_block reads nodes, item mods and jewels; the stats of socketed augments only as declared rows |
| 25 | map, atlas and league content | 103 | 196 | 9 / 12 / 156 / 19 | open subject |
| 26 | other | 100 | 308 | 165 / 26 / 71 / 46 | no engine reader for this skill stat |
| 27 | life, mana and energy shield pools | 96 | 507 | 2 / 9 / 373 / 123 | Mana is scored only in an opt-in model |
| 28 | ignite and burning | 96 | 134 | 28 / 13 / 83 / 10 | open subject |
| 29 | penetration and conversion | 92 | 207 | 67 / 17 / 79 / 44 | no engine reader for this skill stat |
| 30 | conditions and enemy states | 72 | 227 | 139 / 4 / 67 / 17 | no engine reader for this skill stat |
| 31 | armour break and enemy debuffs | 56 | 100 | 21 / 12 / 59 / 8 | damage taken needs two opt-ins (roundN and defence_stats), and from_client cannot build a scorer with both (#N notes) |
| 32 | movement and travel | 44 | 455 | 376 / 6 / 28 / 45 | changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving |
| 33 | critical strikes | 37 | 72 | 0 / 7 / 52 / 13 | open subject |
| 34 | skill gem levels and support slots | 26 | 244 | 0 / 0 / 242 / 2 | scored for N of N gems |
| 35 | attributes and requirements | 10 | 14 | 1 / 0 / 12 / 1 | open subject |
