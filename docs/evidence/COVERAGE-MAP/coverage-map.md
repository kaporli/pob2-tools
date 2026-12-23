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
| overall (pooled) | 43.61% | 12589 | 1291 | 3989 | 132 | 23 | 46 | 1 | 9682 | 1053 | 61 | 28867 |
| skills | 14.74% | 1118 | 400 | 528 | 0 | 0 | 0 | 0 | 4824 | 711 | 4 | 7585 |
| supports | 25.13% | 389 | 39 | 220 | 0 | 23 | 46 | 1 | 814 | 16 | 0 | 1548 |
| mods | 55.35% | 7315 | 191 | 2157 | 71 | 0 | 0 | 0 | 3112 | 314 | 57 | 13217 |
| passives | 57.80% | 3767 | 661 | 1084 | 61 | 0 | 0 | 0 | 932 | 12 | 0 | 6517 |
| balanced (mean of the four) | 38.25% | | | | | | | | | | | |
| mechanic families (mean) | 40.49% | | | | | | | | | | | |

Discovered (modeled, non_scoring or server_side): 47.47%, 13703 of 28867 units. skills 24.17%, supports 26.16%, mods 58.15%, passives 57.99%.

## Entities

| Category | Modeled | Partial | Missing | Total |
|---|---|---|---|---|
| skills | 3 | 438 | 278 | 719 |
| supports | 122 | 265 | 398 | 785 |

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
| skills | gem hit | 23.00% | 3082 |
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
| mods | item implicit | 38.83% | 376 |
| mods | item prefix | 76.19% | 2041 |
| mods | item suffix | 52.53% | 1287 |
| mods | item unique | 51.59% | 6865 |
| mods | jewel corrupted | 63.64% | 11 |
| mods | jewel implicit | 0.00% | 1 |
| mods | jewel prefix | 62.78% | 180 |
| mods | jewel suffix | 57.08% | 226 |
| mods | jewel unique | 43.89% | 622 |
| mods | reforged prefix | 0.00% | 21 |
| mods | reforged suffix | 0.00% | 21 |
| mods | rune bonded | 65.76% | 441 |
| mods | rune socketed | 56.85% | 394 |
| mods | soulcore socketed | 58.24% | 91 |
| passives | ascendancy notable | 30.65% | 434 |
| passives | ascendancy small | 69.23% | 234 |
| passives | keystone | 34.21% | 38 |
| passives | notable | 53.15% | 1951 |
| passives | small | 62.76% | 3859 |
| passives | socket | 0.00% | 1 |

## Mechanic families

| Family | Coverage | Modeled | Units | Discovered |
|---|---|---|---|---|
| damage scaling and elemental rules | 85.81% | 2201 | 2565 | 89.55% |
| minions and companions | 5.34% | 100 | 1873 | 8.33% |
| life, mana and energy shield pools | 74.09% | 1207 | 1629 | 74.16% |
| auras, buffs and reservation | 19.02% | 269 | 1414 | 27.86% |
| skill timing: cooldown, duration, speed, cost | 40.48% | 542 | 1339 | 41.30% |
| accuracy, hit chance and weapon rules | 71.03% | 873 | 1229 | 71.44% |
| triggers and meta skills | 14.46% | 177 | 1224 | 22.63% |
| projectiles, chain and fork | 13.88% | 157 | 1131 | 17.68% |
| area, range and geometry | 37.51% | 419 | 1117 | 38.76% |
| leech, regeneration and recovery | 56.72% | 625 | 1102 | 56.72% |
| charges and resource economy | 32.78% | 336 | 1025 | 33.07% |
| shock, freeze, chill and electrocute | 59.61% | 586 | 983 | 60.12% |
| stun, pin and crowd control | 59.28% | 514 | 867 | 59.28% |
| damage taken, reflect and thorns | 84.89% | 663 | 781 | 85.15% |
| flasks and charms | 61.13% | 453 | 741 | 61.13% |
| light, visuals and other utility | 0.00% | 0 | 738 | 47.29% |
| attributes and requirements | 56.66% | 417 | 736 | 56.66% |
| curses, marks and warcries | 25.63% | 173 | 675 | 28.89% |
| totems, ballistae and banners | 11.28% | 76 | 674 | 16.47% |
| bleeding and poison | 49.47% | 328 | 663 | 49.47% |
| traps and mines | 1.73% | 11 | 636 | 7.86% |
| movement and travel | 22.93% | 133 | 580 | 23.10% |
| item properties | 56.14% | 311 | 554 | 57.40% |
| map, atlas and league content | 32.45% | 159 | 490 | 60.61% |
| block, parry and active defence | 64.02% | 306 | 478 | 64.44% |
| critical strikes | 83.12% | 394 | 474 | 83.12% |
| granted skills and slots | 3.48% | 16 | 460 | 3.70% |
| penetration and conversion | 85.84% | 394 | 459 | 85.84% |
| ignite and burning | 66.76% | 249 | 373 | 67.29% |
| damage over time | 43.67% | 162 | 371 | 44.20% |
| other | 5.18% | 19 | 367 | 16.08% |
| armour break and enemy debuffs | 77.68% | 275 | 354 | 79.38% |
| skill-specific parameters | 10.68% | 33 | 309 | 13.59% |
| skill gem levels and support slots | 4.31% | 11 | 255 | 4.31% |
| conditions and enemy states | 0.00% | 0 | 201 | 0.00% |

## Backlog (top 40 work packages by distinct stats unlocked)

| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |
|---|---|---|---|---|---|
| 1 | minions and companions | 627 | 1717 | 563 / 126 / 633 / 395 | minions and companions: the minion model does not read this stat |
| 2 | auras, buffs and reservation | 544 | 1020 | 654 / 31 / 206 / 129 | auras, buffs and reservation: the engine has no effect model |
| 3 | triggers and meta skills | 475 | 947 | 632 / 213 / 84 / 18 | triggers and meta skills: the engine has no delivery model |
| 4 | charges and resource economy | 359 | 686 | 149 / 96 / 262 / 179 | no engine reader for this skill stat |
| 5 | skill timing: cooldown, duration, speed, cost | 248 | 786 | 453 / 51 / 143 / 139 | reported by the timing score, no score number uses it |
| 6 | totems, ballistae and banners | 243 | 563 | 291 / 54 / 56 / 162 | totems, ballistae and banners: the engine has no delivery model |
| 7 | projectiles, chain and fork | 234 | 931 | 493 / 81 / 237 / 120 | no engine reader for this skill stat |
| 8 | traps and mines | 215 | 586 | 485 / 18 / 38 / 45 | traps and mines: the engine has no delivery model |
| 9 | area, range and geometry | 198 | 684 | 320 / 48 / 160 / 156 | no engine reader for this skill stat |
| 10 | shock, freeze, chill and electrocute | 197 | 392 | 36 / 48 / 160 / 148 | read for Chill; the other Slows are not modelled |
| 11 | curses, marks and warcries | 195 | 480 | 236 / 39 / 121 / 84 | curses, marks and warcries: not read by the opt-in curse, mark and warcry models |
| 12 | stun, pin and crowd control | 192 | 353 | 86 / 48 / 122 / 97 | no engine reader for this skill stat |
| 13 | bleeding and poison | 182 | 335 | 68 / 25 / 165 / 77 | open subject |
| 14 | flasks and charms | 181 | 288 | 9 / 21 / 193 / 65 | item-local stat |
| 15 | item properties | 170 | 236 | 1 / 34 / 160 / 41 | item-local stat |
| 16 | leech, regeneration and recovery | 154 | 477 | 7 / 21 / 372 / 77 | needs a declared kill rate (Scenario.kill_rate) or derive_kills |
| 17 | granted skills and slots | 150 | 443 | 4 / 2 / 351 / 86 | item-local stat |
| 18 | damage scaling and elemental rules | 129 | 268 | 65 / 12 / 104 / 87 | no reason |
| 19 | skill-specific parameters | 123 | 267 | 107 / 26 / 118 / 16 | no engine reader for this skill stat |
| 20 | accuracy, hit chance and weapon rules | 120 | 351 | 148 / 7 / 153 / 43 | no engine reader for this skill stat |
| 21 | damage over time | 109 | 207 | 103 / 15 / 70 / 19 | damage over time: the engine has no effect model |
| 22 | block, parry and active defence | 108 | 170 | 36 / 19 / 97 / 18 | score_block reads nodes, item mods and jewels; the stats of socketed augments only as declared rows |
| 23 | map, atlas and league content | 102 | 193 | 9 / 12 / 156 / 16 | open subject |
| 24 | ignite and burning | 94 | 122 | 29 / 13 / 69 / 11 | open subject |
| 25 | other | 89 | 308 | 165 / 23 / 66 / 54 | no engine reader for this skill stat |
| 26 | life, mana and energy shield pools | 86 | 421 | 2 / 9 / 355 / 55 | scored for N of N skills that cost something and are not persistent, N of them only with the open skills snapshot (open_skills) |
| 27 | damage taken, reflect and thorns | 73 | 116 | 48 / 12 / 46 / 10 | no engine reader for this skill stat |
| 28 | conditions and enemy states | 52 | 201 | 139 / 4 / 49 / 9 | no engine reader for this skill stat |
| 29 | armour break and enemy debuffs | 51 | 73 | 16 / 12 / 38 / 7 | scoped to one skill kind: attacks with this weapon |
| 30 | movement and travel | 44 | 446 | 378 / 6 / 22 / 40 | changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving |
| 31 | critical strikes | 42 | 80 | 0 / 7 / 59 / 14 | open subject |
| 32 | light, visuals and other utility | 32 | 389 | 12 / 5 / 368 / 4 | no description text |
| 33 | penetration and conversion | 32 | 65 | 7 / 5 / 45 / 8 | item-local stat |
| 34 | skill gem levels and support slots | 26 | 244 | 0 / 0 / 242 / 2 | scored for N of N gems |
| 35 | attributes and requirements | 11 | 319 | 1 / 0 / 11 / 307 | no reason |
