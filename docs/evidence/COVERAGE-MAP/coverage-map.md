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
| overall (pooled) | 33.22% | 9590 | 250 | 2379 | 327 | 34 | 101 | 2 | 15906 | 278 | 0 | 28867 |
| skills | 11.52% | 874 | 0 | 551 | 0 | 0 | 0 | 0 | 6042 | 118 | 0 | 7585 |
| supports | 11.56% | 179 | 0 | 94 | 0 | 34 | 101 | 2 | 1132 | 6 | 0 | 1548 |
| mods | 41.30% | 5459 | 69 | 1073 | 170 | 0 | 0 | 0 | 6293 | 153 | 0 | 13217 |
| passives | 47.23% | 3078 | 181 | 661 | 157 | 0 | 0 | 0 | 2439 | 1 | 0 | 6517 |
| balanced (mean of the four) | 27.90% | | | | | | | | | | | |
| mechanic families (mean) | 29.34% | | | | | | | | | | | |

Discovered (modeled, non_scoring or server_side): 34.18%, 9868 of 28867 units. skills 13.08%, supports 11.95%, mods 42.46%, passives 47.25%.

## Entities

| Category | Modeled | Partial | Missing | Total |
|---|---|---|---|---|
| skills | 2 | 337 | 380 | 719 |
| supports | 27 | 173 | 585 | 785 |

## Groups

| Category | Group | Coverage | Units |
|---|---|---|---|
| skills | ascendancy delivery | 4.57% | 328 |
| skills | ascendancy effect | 2.58% | 194 |
| skills | ascendancy hit | 30.30% | 33 |
| skills | ascendancy trigger | 33.33% | 6 |
| skills | gem delivery | 3.08% | 1202 |
| skills | gem effect | 3.12% | 832 |
| skills | gem hit | 19.57% | 3082 |
| skills | gem trigger | 35.14% | 37 |
| skills | item delivery | 2.45% | 612 |
| skills | item effect | 1.23% | 326 |
| skills | item hit | 19.62% | 581 |
| skills | item trigger | 33.33% | 6 |
| skills | passive delivery | 0.86% | 116 |
| skills | passive effect | 0.00% | 72 |
| skills | passive hit | 17.09% | 158 |
| supports | support | 11.56% | 1548 |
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
| mods | idol socketed | 25.29% | 87 |
| mods | item corrupted | 62.93% | 116 |
| mods | item implicit | 26.33% | 376 |
| mods | item prefix | 57.18% | 2041 |
| mods | item suffix | 42.35% | 1287 |
| mods | item unique | 37.36% | 6865 |
| mods | jewel corrupted | 63.64% | 11 |
| mods | jewel implicit | 0.00% | 1 |
| mods | jewel prefix | 54.44% | 180 |
| mods | jewel suffix | 50.00% | 226 |
| mods | jewel unique | 30.06% | 622 |
| mods | reforged prefix | 0.00% | 21 |
| mods | reforged suffix | 0.00% | 21 |
| mods | rune bonded | 44.90% | 441 |
| mods | rune socketed | 42.13% | 394 |
| mods | soulcore socketed | 37.36% | 91 |
| passives | ascendancy notable | 8.99% | 434 |
| passives | ascendancy small | 64.10% | 234 |
| passives | keystone | 15.79% | 38 |
| passives | notable | 41.67% | 1951 |
| passives | small | 53.64% | 3859 |
| passives | socket | 0.00% | 1 |

## Mechanic families

| Family | Coverage | Modeled | Units | Discovered |
|---|---|---|---|---|
| damage scaling and elemental rules | 68.95% | 1754 | 2544 | 68.95% |
| minions and companions | 20.01% | 375 | 1874 | 20.28% |
| life, mana and energy shield pools | 65.89% | 1049 | 1592 | 65.89% |
| auras, buffs and reservation | 14.07% | 215 | 1528 | 14.33% |
| light, visuals and other utility | 0.00% | 0 | 1266 | 9.87% |
| skill timing: cooldown, duration, speed, cost | 42.52% | 529 | 1244 | 42.60% |
| accuracy, hit chance and weapon rules | 71.49% | 855 | 1196 | 71.49% |
| triggers and meta skills | 6.35% | 74 | 1166 | 7.03% |
| shock, freeze, chill and electrocute | 28.43% | 317 | 1115 | 28.43% |
| leech, regeneration and recovery | 39.80% | 439 | 1103 | 39.80% |
| area, range and geometry | 34.85% | 360 | 1033 | 34.85% |
| charges and resource economy | 27.77% | 283 | 1019 | 27.77% |
| projectiles, chain and fork | 15.84% | 156 | 985 | 15.84% |
| stun, pin and crowd control | 44.18% | 383 | 867 | 44.18% |
| damage taken, reflect and thorns | 55.80% | 438 | 785 | 55.80% |
| flasks and charms | 52.09% | 387 | 743 | 52.09% |
| curses, marks and warcries | 17.80% | 120 | 674 | 17.80% |
| totems, ballistae and banners | 2.23% | 15 | 673 | 2.53% |
| bleeding and poison | 4.55% | 30 | 659 | 4.55% |
| traps and mines | 0.31% | 2 | 637 | 1.73% |
| penetration and conversion | 11.83% | 73 | 617 | 11.83% |
| movement and travel | 21.01% | 121 | 576 | 21.01% |
| item properties | 51.77% | 292 | 564 | 51.77% |
| map, atlas and league content | 27.14% | 133 | 490 | 49.80% |
| block, parry and active defence | 2.94% | 14 | 477 | 2.94% |
| granted skills and slots | 3.42% | 15 | 439 | 3.42% |
| attributes and requirements | 94.39% | 404 | 428 | 94.39% |
| critical strikes | 82.31% | 349 | 424 | 82.31% |
| ignite and burning | 8.63% | 32 | 371 | 8.63% |
| other | 2.75% | 10 | 364 | 5.77% |
| armour break and enemy debuffs | 71.10% | 251 | 353 | 71.10% |
| damage over time | 26.18% | 83 | 317 | 26.18% |
| skill-specific parameters | 10.06% | 31 | 308 | 10.71% |
| skill gem levels and support slots | 0.39% | 1 | 255 | 0.39% |
| conditions and enemy states | 0.00% | 0 | 181 | 0.00% |

## Backlog (top 40 work packages by distinct stats unlocked)

| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |
|---|---|---|---|---|---|
| 1 | minions and companions | 610 | 1494 | 584 / 129 / 523 / 258 | minions and companions: the minion model does not read this stat |
| 2 | auras, buffs and reservation | 584 | 1309 | 933 / 46 / 194 / 136 | auras, buffs and reservation: the engine has no effect model |
| 3 | triggers and meta skills | 473 | 1084 | 817 / 224 / 22 / 21 | triggers and meta skills: the engine has no delivery model |
| 4 | charges and resource economy | 383 | 736 | 161 / 102 / 295 / 178 | no engine reader for this skill stat |
| 5 | shock, freeze, chill and electrocute | 325 | 798 | 120 / 95 / 338 / 245 | open subject |
| 6 | totems, ballistae and banners | 259 | 656 | 333 / 60 / 65 / 198 | totems, ballistae and banners: the engine has no delivery model |
| 7 | skill timing: cooldown, duration, speed, cost | 239 | 714 | 425 / 50 / 122 / 117 | reported by the timing score, no score number uses it |
| 8 | bleeding and poison | 232 | 629 | 82 / 53 / 287 / 207 | open subject |
| 9 | stun, pin and crowd control | 232 | 484 | 116 / 73 / 154 / 141 | no engine reader for this skill stat |
| 10 | traps and mines | 226 | 626 | 524 / 20 / 38 / 44 | traps and mines: the engine has no delivery model |
| 11 | flasks and charms | 225 | 356 | 9 / 21 / 242 / 84 | item-local stat |
| 12 | curses, marks and warcries | 219 | 554 | 260 / 39 / 157 / 98 | curses, marks and warcries: not read by the opt-in curse and warcry models |
| 13 | projectiles, chain and fork | 218 | 829 | 389 / 85 / 235 / 120 | no engine reader for this skill stat |
| 14 | leech, regeneration and recovery | 196 | 664 | 7 / 21 / 486 / 150 | needs a declared kill rate (Scenario.kill_rate) |
| 15 | item properties | 193 | 272 | 1 / 34 / 192 / 45 | item-local stat |
| 16 | area, range and geometry | 186 | 673 | 298 / 42 / 198 / 135 | no engine reader for this skill stat |
| 17 | light, visuals and other utility | 175 | 1141 | 143 / 9 / 651 / 338 | no description text |
| 18 | penetration and conversion | 169 | 544 | 67 / 32 / 352 / 93 | open subject |
| 19 | damage scaling and elemental rules | 164 | 790 | 154 / 25 / 524 / 87 | no engine reader for this skill stat |
| 20 | granted skills and slots | 142 | 424 | 4 / 2 / 338 / 80 | item-local stat |
| 21 | block, parry and active defence | 137 | 463 | 36 / 19 / 264 / 144 | item-local stat |
| 22 | damage taken, reflect and thorns | 130 | 347 | 47 / 11 / 244 / 45 | open subject |
| 23 | accuracy, hit chance and weapon rules | 129 | 341 | 119 / 7 / 168 / 47 | no engine reader for this skill stat |
| 24 | skill-specific parameters | 129 | 275 | 108 / 28 / 123 / 16 | no engine reader for this skill stat |
| 25 | map, atlas and league content | 123 | 246 | 9 / 17 / 197 / 23 | open subject |
| 26 | damage over time | 121 | 234 | 105 / 9 / 94 / 26 | damage over time: the engine has no effect model |
| 27 | ignite and burning | 117 | 339 | 35 / 29 / 180 / 95 | no consumer for FlammabilityMagnitude |
| 28 | other | 115 | 343 | 168 / 26 / 93 / 56 | no engine reader for this skill stat |
| 29 | life, mana and energy shield pools | 101 | 543 | 2 / 13 / 394 / 134 | Mana is scored only in an opt-in model |
| 30 | armour break and enemy debuffs | 58 | 102 | 21 / 12 / 61 / 8 | damage taken needs two opt-ins (roundN and defence_stats), and from_client cannot build a scorer with both (#N notes) |
| 31 | movement and travel | 44 | 455 | 376 / 6 / 28 / 45 | changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving |
| 32 | critical strikes | 40 | 75 | 0 / 10 / 52 / 13 | open subject |
| 33 | skill gem levels and support slots | 35 | 254 | 0 / 10 / 242 / 2 | no consumer for SkillLevel |
| 34 | conditions and enemy states | 34 | 181 | 139 / 4 / 30 / 8 | no engine reader for this skill stat |
| 35 | attributes and requirements | 20 | 24 | 1 / 0 / 22 / 1 | open subject |
