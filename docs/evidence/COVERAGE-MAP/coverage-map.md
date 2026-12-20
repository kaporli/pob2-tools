# Coverage map

Steam build 27491293. Snapshots:
- `client_stats` `0d1b66c89225b62f58f91bb30a200bf3145125942ff4613b7f8323b239f0ab9c`
- `keystones` `7501e7ae297df0cab7c58714325a978121d65f8fe40679c028ce07903d6bed72`
- `passives` `1af67a9861fa7615e5af5a8d416f275c684273ab7659644d992952fd00259a86`
- `support_text` `428821e76b8c9b534aeffbd597984659d17453810b6b19f5cb41eeca5d4c838d`

## Headline

| Category | Coverage | Modeled | Partial | Missing | Units |
|---|---|---|---|---|---|
| overall (pooled) | 26.80% | 7356 | | | 27445 |
| skills | 9.60% | 728 | 0 | 6857 | 7585 |
| supports | 18.54% | 287 | 0 | 1261 | 1548 |
| mods | 33.79% | 3985 | 2 | 7808 | 11795 |
| passives | 36.15% | 2356 | 4 | 4157 | 6517 |
| balanced (mean of the four) | 24.52% | | | | |
| mechanic families (mean) | 20.87% | | | | |

## Entities

| Category | Modeled | Partial | Missing | Total |
|---|---|---|---|---|
| skills | 2 | 253 | 464 | 719 |
| supports | 42 | 168 | 575 | 785 |

## Groups

| Category | Group | Coverage | Units |
|---|---|---|---|
| skills | delivery | 0.00% | 2745 |
| skills | effect | 0.00% | 930 |
| skills | hit | 18.62% | 3910 |
| supports | support | 18.54% | 1548 |
| mods | flask prefix | 0.00% | 81 |
| mods | flask suffix | 0.00% | 40 |
| mods | flask unique | 0.00% | 80 |
| mods | item corrupted | 47.41% | 116 |
| mods | item prefix | 56.83% | 2041 |
| mods | item suffix | 28.05% | 1287 |
| mods | item unique | 29.23% | 7110 |
| mods | jewel corrupted | 63.64% | 11 |
| mods | jewel prefix | 47.78% | 180 |
| mods | jewel suffix | 23.89% | 226 |
| mods | jewel unique | 29.53% | 623 |
| passives | ascendancy notable | 8.99% | 434 |
| passives | ascendancy small | 49.57% | 234 |
| passives | keystone | 15.79% | 38 |
| passives | notable | 31.93% | 1951 |
| passives | small | 40.74% | 3859 |
| passives | socket | 0.00% | 1 |

## Mechanic families

| Family | Coverage | Modeled | Units |
|---|---|---|---|
| damage scaling and elemental rules | 71.57% | 1777 | 2483 |
| minions and companions | 21.19% | 380 | 1793 |
| triggers and meta skills | 1.77% | 27 | 1528 |
| life, mana and energy shield pools | 84.63% | 1167 | 1379 |
| light, visuals and other utility | 0.08% | 1 | 1233 |
| auras, buffs and reservation | 10.95% | 132 | 1206 |
| accuracy, hit chance and weapon rules | 72.05% | 830 | 1152 |
| skill timing: cooldown, duration, speed, cost | 41.34% | 475 | 1149 |
| leech, regeneration and recovery | 1.53% | 17 | 1114 |
| shock, freeze, chill and electrocute | 9.36% | 100 | 1068 |
| area, range and geometry | 36.69% | 361 | 984 |
| projectiles, chain and fork | 17.81% | 174 | 977 |
| charges and resource economy | 9.76% | 92 | 943 |
| stun, pin and crowd control | 6.67% | 54 | 810 |
| flasks and charms | 4.66% | 34 | 729 |
| damage taken, reflect and thorns | 59.89% | 430 | 718 |
| totems, ballistae and banners | 5.05% | 34 | 673 |
| traps and mines | 0.94% | 6 | 637 |
| penetration and conversion | 13.60% | 85 | 625 |
| item properties | 35.48% | 220 | 620 |
| bleeding and poison | 9.67% | 58 | 600 |
| movement and travel | 2.13% | 12 | 563 |
| curses, marks and warcries | 6.02% | 32 | 532 |
| map, atlas and league content | 16.35% | 77 | 471 |
| critical strikes | 74.94% | 317 | 423 |
| block, parry and active defence | 2.86% | 12 | 419 |
| attributes and requirements | 94.36% | 385 | 408 |
| ignite and burning | 13.37% | 48 | 359 |
| armour break and enemy debuffs | 2.66% | 9 | 338 |
| other | 2.70% | 9 | 333 |
| damage over time | 0.00% | 0 | 291 |
| skill-specific parameters | 0.00% | 0 | 255 |
| skill gem levels and support slots | 0.41% | 1 | 245 |
| granted skills and slots | 0.00% | 0 | 213 |
| conditions and enemy states | 0.00% | 0 | 174 |

## Backlog (top 40 work packages by distinct stats unlocked)

| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |
|---|---|---|---|---|---|
| 1 | triggers and meta skills | 589 | 1501 | 1265 / 177 / 25 / 34 | triggers and meta skills: the engine has no delivery model |
| 2 | minions and companions | 569 | 1413 | 641 / 129 / 436 / 207 | minions and companions: the engine has no delivery model |
| 3 | auras, buffs and reservation | 494 | 1074 | 597 / 42 / 226 / 209 | auras, buffs and reservation: the engine has no effect model |
| 4 | charges and resource economy | 394 | 851 | 146 / 102 / 374 / 229 | open subject |
| 5 | shock, freeze, chill and electrocute | 301 | 968 | 133 / 43 / 395 / 397 | open subject |
| 6 | flasks and charms | 269 | 695 | 9 / 21 / 455 / 210 | item-local stat |
| 7 | totems, ballistae and banners | 257 | 639 | 360 / 59 / 53 / 167 | totems, ballistae and banners: the engine has no delivery model |
| 8 | stun, pin and crowd control | 248 | 756 | 116 / 74 / 273 / 293 | open subject |
| 9 | item properties | 235 | 400 | 6 / 84 / 263 / 47 | item-local stat |
| 10 | skill timing: cooldown, duration, speed, cost | 228 | 674 | 420 / 40 / 106 / 108 | no engine reader for this skill stat |
| 11 | traps and mines | 228 | 631 | 533 / 20 / 35 / 43 | traps and mines: the engine has no delivery model |
| 12 | leech, regeneration and recovery | 214 | 1097 | 11 / 32 / 640 / 414 | variants differ in wording |
| 13 | projectiles, chain and fork | 210 | 803 | 412 / 84 / 209 / 98 | no engine reader for this skill stat |
| 14 | bleeding and poison | 200 | 542 | 71 / 23 / 245 / 203 | open subject |
| 15 | light, visuals and other utility | 199 | 1232 | 239 / 13 / 642 / 338 | no description text |
| 16 | map, atlas and league content | 184 | 394 | 12 / 14 / 336 / 32 | open subject |
| 17 | curses, marks and warcries | 180 | 500 | 169 / 46 / 164 / 121 | curses, marks and warcries: the engine has no effect model |
| 18 | area, range and geometry | 172 | 623 | 272 / 31 / 189 / 131 | no engine reader for this skill stat |
| 19 | damage scaling and elemental rules | 164 | 706 | 201 / 25 / 455 / 25 | no engine reader for this skill stat |
| 20 | penetration and conversion | 162 | 540 | 107 / 31 / 315 / 87 | no engine reader for this skill stat |
| 21 | granted skills and slots | 143 | 213 | 4 / 2 / 190 / 17 | item-local stat |
| 22 | skill-specific parameters | 130 | 255 | 94 / 28 / 104 / 29 | no engine reader for this skill stat |
| 23 | damage taken, reflect and thorns | 123 | 288 | 49 / 7 / 199 / 33 | open subject |
| 24 | accuracy, hit chance and weapon rules | 122 | 322 | 109 / 7 / 164 / 42 | no engine reader for this skill stat |
| 25 | damage over time | 118 | 291 | 102 / 9 / 141 / 39 | damage over time: the engine has no effect model |
| 26 | block, parry and active defence | 117 | 407 | 36 / 19 / 208 / 144 | no consumer for BlockChance |
| 27 | other | 115 | 324 | 153 / 27 / 88 / 56 | no engine reader for this skill stat |
| 28 | ignite and burning | 113 | 311 | 39 / 8 / 167 / 97 | open subject |
| 29 | armour break and enemy debuffs | 84 | 329 | 24 / 21 / 156 / 128 | text is not a sentence shape the grammar reads |
| 30 | life, mana and energy shield pools | 82 | 212 | 3 / 13 / 104 / 92 | open subject |
| 31 | movement and travel | 53 | 551 | 373 / 6 / 95 / 77 | no engine reader for this skill stat |
| 32 | critical strikes | 42 | 106 | 1 / 10 / 85 / 10 | open subject |
| 33 | skill gem levels and support slots | 30 | 244 | 0 / 10 / 232 / 2 | no consumer for SkillLevel |
| 34 | conditions and enemy states | 30 | 174 | 149 / 4 / 20 / 1 | no engine reader for this skill stat |
| 35 | attributes and requirements | 20 | 23 | 1 / 0 / 21 / 1 | item-local stat |
