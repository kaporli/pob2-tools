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
| overall (pooled) | 42.57% | 12289 | 1369 | 4486 | 124 | 23 | 45 | 1 | 9416 | 1053 | 61 | 28867 |
| skills | 10.19% | 773 | 465 | 1041 | 0 | 0 | 0 | 0 | 4591 | 711 | 4 | 7585 |
| supports | 25.13% | 389 | 42 | 222 | 0 | 23 | 45 | 1 | 810 | 16 | 0 | 1548 |
| mods | 55.53% | 7340 | 194 | 2144 | 69 | 0 | 0 | 0 | 3099 | 314 | 57 | 13217 |
| passives | 58.11% | 3787 | 668 | 1079 | 55 | 0 | 0 | 0 | 916 | 12 | 0 | 6517 |
| balanced (mean of the four) | 37.24% | | | | | | | | | | | |
| mechanic families (mean) | 39.26% | | | | | | | | | | | |

Discovered (modeled, non_scoring or server_side): 46.43%, 13403 of 28867 units. skills 19.62%, supports 26.16%, mods 58.34%, passives 58.29%.

## Entities

| Category | Modeled | Partial | Missing | Total |
|---|---|---|---|---|
| skills | 3 | 474 | 242 | 719 |
| supports | 122 | 266 | 397 | 785 |

## Groups

| Category | Group | Coverage | Units |
|---|---|---|---|
| skills | ascendancy delivery | 3.10% | 258 |
| skills | ascendancy effect | 6.19% | 194 |
| skills | ascendancy hit | 9.09% | 33 |
| skills | ascendancy trigger | 33.33% | 6 |
| skills | ascendancy triggered | 25.71% | 70 |
| skills | gem delivery | 5.50% | 764 |
| skills | gem effect | 9.11% | 790 |
| skills | gem hit | 12.23% | 3482 |
| skills | gem trigger | 32.73% | 55 |
| skills | gem triggered | 0.00% | 62 |
| skills | item delivery | 5.04% | 258 |
| skills | item effect | 5.30% | 283 |
| skills | item hit | 11.70% | 581 |
| skills | item trigger | 21.74% | 23 |
| skills | item triggered | 16.05% | 380 |
| skills | passive delivery | 2.22% | 90 |
| skills | passive effect | 0.00% | 72 |
| skills | passive hit | 0.00% | 158 |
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
| mods | item unique | 51.78% | 6865 |
| mods | jewel corrupted | 63.64% | 11 |
| mods | jewel implicit | 0.00% | 1 |
| mods | jewel prefix | 63.89% | 180 |
| mods | jewel suffix | 57.96% | 226 |
| mods | jewel unique | 44.05% | 622 |
| mods | reforged prefix | 0.00% | 21 |
| mods | reforged suffix | 0.00% | 21 |
| mods | rune bonded | 65.76% | 441 |
| mods | rune socketed | 56.85% | 394 |
| mods | soulcore socketed | 58.24% | 91 |
| passives | ascendancy notable | 31.11% | 434 |
| passives | ascendancy small | 69.23% | 234 |
| passives | keystone | 36.84% | 38 |
| passives | notable | 53.41% | 1951 |
| passives | small | 63.07% | 3859 |
| passives | socket | 0.00% | 1 |

## Mechanic families

| Family | Coverage | Modeled | Units | Discovered |
|---|---|---|---|---|
| damage scaling and elemental rules | 82.04% | 2119 | 2583 | 86.22% |
| minions and companions | 5.87% | 110 | 1874 | 8.86% |
| life, mana and energy shield pools | 74.34% | 1211 | 1629 | 74.40% |
| auras, buffs and reservation | 19.30% | 275 | 1425 | 28.07% |
| skill timing: cooldown, duration, speed, cost | 40.59% | 550 | 1355 | 41.40% |
| projectiles, chain and fork | 11.35% | 142 | 1251 | 14.79% |
| accuracy, hit chance and weapon rules | 70.94% | 874 | 1232 | 71.35% |
| triggers and meta skills | 15.18% | 184 | 1212 | 23.27% |
| area, range and geometry | 25.02% | 289 | 1155 | 26.23% |
| leech, regeneration and recovery | 57.08% | 629 | 1102 | 57.08% |
| charges and resource economy | 32.16% | 330 | 1026 | 32.46% |
| shock, freeze, chill and electrocute | 57.63% | 570 | 989 | 58.14% |
| stun, pin and crowd control | 57.01% | 496 | 870 | 57.01% |
| damage taken, reflect and thorns | 84.13% | 668 | 794 | 84.38% |
| light, visuals and other utility | 0.00% | 0 | 764 | 48.43% |
| flasks and charms | 61.13% | 453 | 741 | 61.13% |
| attributes and requirements | 56.66% | 417 | 736 | 56.66% |
| totems, ballistae and banners | 14.56% | 99 | 680 | 19.71% |
| curses, marks and warcries | 26.96% | 182 | 675 | 30.22% |
| bleeding and poison | 47.77% | 322 | 674 | 47.77% |
| movement and travel | 21.42% | 133 | 621 | 21.58% |
| item properties | 38.00% | 217 | 571 | 39.23% |
| map, atlas and league content | 31.98% | 158 | 494 | 59.92% |
| block, parry and active defence | 65.55% | 314 | 479 | 65.97% |
| critical strikes | 83.12% | 394 | 474 | 83.12% |
| penetration and conversion | 79.79% | 375 | 470 | 79.79% |
| granted skills and slots | 3.48% | 16 | 460 | 3.70% |
| ignite and burning | 64.81% | 245 | 378 | 65.34% |
| damage over time | 42.93% | 161 | 375 | 43.47% |
| other | 5.62% | 21 | 374 | 16.31% |
| armour break and enemy debuffs | 76.82% | 275 | 358 | 78.49% |
| skill-specific parameters | 10.93% | 34 | 311 | 13.83% |
| traps and mines | 5.64% | 15 | 266 | 8.65% |
| skill gem levels and support slots | 4.31% | 11 | 255 | 4.31% |
| conditions and enemy states | 0.00% | 0 | 214 | 0.00% |

## Backlog (top 40 work packages by distinct stats unlocked)

| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |
|---|---|---|---|---|---|
| 1 | minions and companions | 620 | 1708 | 554 / 126 / 633 / 395 | minions and companions: the minion model does not read this stat |
| 2 | auras, buffs and reservation | 543 | 1025 | 659 / 31 / 206 / 129 | auras, buffs and reservation: the engine has no effect model |
| 3 | triggers and meta skills | 472 | 930 | 615 / 213 / 84 / 18 | triggers and meta skills: the engine has no delivery model |
| 4 | charges and resource economy | 361 | 693 | 156 / 96 / 262 / 179 | no engine reader for this skill stat |
| 5 | projectiles, chain and fork | 246 | 1066 | 628 / 81 / 237 / 120 | no engine reader for this skill stat |
| 6 | totems, ballistae and banners | 246 | 546 | 297 / 54 / 45 / 150 | totems, ballistae and banners: the engine has no delivery model |
| 7 | skill timing: cooldown, duration, speed, cost | 243 | 794 | 469 / 51 / 140 / 134 | reported by the timing score, no score number uses it |
| 8 | shock, freeze, chill and electrocute | 207 | 414 | 58 / 48 / 160 / 148 | read for Chill; the other Slows are not modelled |
| 9 | area, range and geometry | 202 | 852 | 488 / 48 / 160 / 156 | no engine reader for this skill stat |
| 10 | stun, pin and crowd control | 196 | 374 | 107 / 48 / 122 / 97 | no engine reader for this skill stat |
| 11 | bleeding and poison | 193 | 352 | 85 / 25 / 165 / 77 | open subject |
| 12 | curses, marks and warcries | 191 | 471 | 227 / 39 / 121 / 84 | curses, marks and warcries: not read by the opt-in curse, mark and warcry models |
| 13 | flasks and charms | 181 | 288 | 9 / 21 / 193 / 65 | item-local stat |
| 14 | item properties | 170 | 347 | 112 / 34 / 160 / 41 | item-local stat |
| 15 | leech, regeneration and recovery | 150 | 473 | 7 / 21 / 369 / 76 | needs a declared kill rate (Scenario.kill_rate) or derive_kills |
| 16 | granted skills and slots | 150 | 443 | 4 / 2 / 351 / 86 | item-local stat |
| 17 | damage scaling and elemental rules | 140 | 356 | 153 / 12 / 104 / 87 | no reason |
| 18 | skill-specific parameters | 124 | 268 | 108 / 26 / 118 / 16 | no engine reader for this skill stat |
| 19 | traps and mines | 124 | 243 | 143 / 18 / 37 / 45 | not read by the triggered skill model |
| 20 | accuracy, hit chance and weapon rules | 121 | 353 | 150 / 7 / 153 / 43 | no engine reader for this skill stat |
| 21 | damage over time | 110 | 212 | 108 / 15 / 70 / 19 | damage over time: the engine has no effect model |
| 22 | block, parry and active defence | 108 | 163 | 29 / 19 / 97 / 18 | score_block reads nodes, item mods and jewels; the stats of socketed augments only as declared rows |
| 23 | map, atlas and league content | 103 | 198 | 14 / 12 / 156 / 16 | open subject |
| 24 | ignite and burning | 94 | 131 | 38 / 13 / 69 / 11 | open subject |
| 25 | other | 89 | 313 | 172 / 23 / 65 / 53 | no engine reader for this skill stat |
| 26 | life, mana and energy shield pools | 83 | 417 | 2 / 9 / 352 / 54 | scored for N of N skills that cost something and are not persistent, N of them only with the open skills snapshot (open_skills) |
| 27 | damage taken, reflect and thorns | 74 | 124 | 57 / 12 / 45 / 10 | no engine reader for this skill stat |
| 28 | armour break and enemy debuffs | 54 | 77 | 20 / 12 / 38 / 7 | scoped to one skill kind: attacks with this weapon |
| 29 | conditions and enemy states | 52 | 214 | 152 / 4 / 49 / 9 | no engine reader for this skill stat |
| 30 | movement and travel | 45 | 487 | 419 / 6 / 22 / 40 | changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving |
| 31 | critical strikes | 42 | 80 | 0 / 7 / 59 / 14 | open subject |
| 32 | light, visuals and other utility | 34 | 394 | 17 / 5 / 368 / 4 | no description text |
| 33 | penetration and conversion | 34 | 95 | 39 / 5 / 43 / 8 | item-local stat |
| 34 | skill gem levels and support slots | 26 | 244 | 0 / 0 / 242 / 2 | scored for N of N gems |
| 35 | attributes and requirements | 11 | 319 | 1 / 0 / 11 / 307 | no reason |
