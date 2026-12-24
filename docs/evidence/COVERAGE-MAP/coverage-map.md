# Coverage map

Steam build 27615557, schema `b7b9b258b4eab7631890c5d75814ca0b4b25aaea7470f6549ee0fbad80e0006c`. Snapshots:
- `client_stats` `05694888b3af68270737c1dbc30777815046f7117253fcc657e9916f68aead09`
- `keystones` `96ee8ec712630400362489c28d6527fcc631e2dedb440215b1d7f105b21ad7bb`
- `passives` `c665a109125b7ee65609a5542f638afca3f00fe0f1ef89d81cdd751b78a07db1`
- `support_text` `92aba33162ba677afcf0c4ef6ad81577871f09daf3a8f13d659fdcbf133a0468`
- `triggers` `addd38697a02283c778d77f81f54f9c247c6c0eb0beeea2727763dbd499646c6`

## Headline

| Category | Coverage | modeled | modeled_declared | partial | conditional | neutral | ignored | gate | missing | non_scoring | server_side | Units |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| overall (pooled) | 42.69% | 12372 | 1421 | 4538 | 125 | 23 | 47 | 1 | 9337 | 1054 | 61 | 28979 |
| skills | 10.52% | 798 | 516 | 1098 | 0 | 0 | 0 | 0 | 4462 | 711 | 4 | 7589 |
| supports | 25.06% | 390 | 43 | 222 | 0 | 23 | 47 | 1 | 814 | 16 | 0 | 1556 |
| mods | 55.46% | 7364 | 194 | 2135 | 69 | 0 | 0 | 0 | 3145 | 315 | 57 | 13279 |
| passives | 58.28% | 3820 | 668 | 1083 | 56 | 0 | 0 | 0 | 916 | 12 | 0 | 6555 |
| balanced (mean of the four) | 37.33% | | | | | | | | | | | |
| mechanic families (mean) | 39.26% | | | | | | | | | | | |

Discovered (modeled, non_scoring or server_side): 46.54%, 13487 of 28979 units. skills 19.94%, supports 26.09%, mods 58.26%, passives 58.46%.

## Entities

| Category | Modeled | Partial | Missing | Total |
|---|---|---|---|---|
| skills | 3 | 493 | 223 | 719 |
| supports | 122 | 266 | 399 | 787 |

## Groups

| Category | Group | Coverage | Units |
|---|---|---|---|
| skills | ascendancy delivery | 2.71% | 258 |
| skills | ascendancy effect | 6.12% | 196 |
| skills | ascendancy hit | 9.09% | 33 |
| skills | ascendancy trigger | 33.33% | 6 |
| skills | ascendancy triggered | 25.71% | 70 |
| skills | gem delivery | 5.88% | 765 |
| skills | gem effect | 10.42% | 777 |
| skills | gem hit | 12.47% | 3480 |
| skills | gem trigger | 32.73% | 55 |
| skills | gem triggered | 0.00% | 77 |
| skills | item delivery | 5.81% | 258 |
| skills | item effect | 7.36% | 258 |
| skills | item hit | 11.64% | 584 |
| skills | item trigger | 21.74% | 23 |
| skills | item triggered | 15.14% | 403 |
| skills | passive delivery | 2.22% | 90 |
| skills | passive effect | 0.00% | 72 |
| skills | passive hit | 0.00% | 158 |
| skills | passive triggered | 30.77% | 26 |
| supports | support | 25.06% | 1556 |
| mods | abyssaleye socketed | 41.67% | 12 |
| mods | congealedmist socketed | 0.00% | 1 |
| mods | conqueror suffix | 11.00% | 100 |
| mods | crafted prefix | 0.00% | 1 |
| mods | crafted suffix | 37.50% | 8 |
| mods | crafted unique | 72.97% | 37 |
| mods | flask implicit | 100.00% | 13 |
| mods | flask prefix | 61.73% | 81 |
| mods | flask suffix | 72.50% | 40 |
| mods | flask unique | 35.82% | 67 |
| mods | idol bonded | 51.19% | 84 |
| mods | idol socketed | 30.34% | 89 |
| mods | item corrupted | 68.97% | 116 |
| mods | item implicit | 39.74% | 380 |
| mods | item prefix | 76.24% | 2041 |
| mods | item suffix | 53.06% | 1289 |
| mods | item unique | 51.58% | 6912 |
| mods | jewel corrupted | 63.64% | 11 |
| mods | jewel implicit | 0.00% | 1 |
| mods | jewel prefix | 63.89% | 180 |
| mods | jewel suffix | 57.96% | 226 |
| mods | jewel unique | 44.37% | 622 |
| mods | reforged prefix | 0.00% | 21 |
| mods | reforged suffix | 0.00% | 21 |
| mods | rune bonded | 65.76% | 441 |
| mods | rune socketed | 56.85% | 394 |
| mods | soulcore socketed | 58.24% | 91 |
| passives | ascendancy notable | 31.11% | 434 |
| passives | ascendancy small | 69.23% | 234 |
| passives | keystone | 36.84% | 38 |
| passives | notable | 53.44% | 1963 |
| passives | small | 63.32% | 3885 |
| passives | socket | 0.00% | 1 |

## Mechanic families

| Family | Coverage | Modeled | Units | Discovered |
|---|---|---|---|---|
| damage scaling and elemental rules | 82.23% | 2138 | 2600 | 86.38% |
| minions and companions | 7.14% | 134 | 1876 | 10.13% |
| life, mana and energy shield pools | 74.39% | 1214 | 1632 | 74.45% |
| auras, buffs and reservation | 20.22% | 289 | 1429 | 28.97% |
| skill timing: cooldown, duration, speed, cost | 40.75% | 553 | 1357 | 41.56% |
| projectiles, chain and fork | 11.49% | 144 | 1253 | 14.92% |
| accuracy, hit chance and weapon rules | 70.85% | 875 | 1235 | 71.26% |
| triggers and meta skills | 15.19% | 184 | 1211 | 23.29% |
| area, range and geometry | 25.35% | 293 | 1156 | 26.56% |
| leech, regeneration and recovery | 57.08% | 629 | 1102 | 57.08% |
| charges and resource economy | 32.20% | 332 | 1031 | 32.49% |
| shock, freeze, chill and electrocute | 57.63% | 570 | 989 | 58.14% |
| stun, pin and crowd control | 57.01% | 496 | 870 | 57.01% |
| damage taken, reflect and thorns | 84.15% | 669 | 795 | 84.40% |
| light, visuals and other utility | 0.00% | 0 | 765 | 48.24% |
| flasks and charms | 61.13% | 453 | 741 | 61.13% |
| attributes and requirements | 56.66% | 417 | 736 | 56.66% |
| totems, ballistae and banners | 14.56% | 99 | 680 | 19.71% |
| bleeding and poison | 47.28% | 321 | 679 | 47.28% |
| curses, marks and warcries | 26.96% | 182 | 675 | 30.22% |
| movement and travel | 21.31% | 133 | 624 | 21.47% |
| item properties | 38.18% | 218 | 571 | 39.40% |
| map, atlas and league content | 29.76% | 158 | 531 | 56.12% |
| block, parry and active defence | 65.62% | 315 | 480 | 66.04% |
| critical strikes | 83.16% | 395 | 475 | 83.16% |
| penetration and conversion | 79.37% | 377 | 475 | 79.37% |
| granted skills and slots | 3.48% | 16 | 460 | 3.70% |
| ignite and burning | 65.09% | 248 | 381 | 65.62% |
| damage over time | 42.74% | 162 | 379 | 43.27% |
| other | 5.60% | 21 | 375 | 16.27% |
| armour break and enemy debuffs | 76.94% | 277 | 360 | 78.61% |
| skill-specific parameters | 10.93% | 34 | 311 | 13.83% |
| traps and mines | 5.47% | 15 | 274 | 8.39% |
| skill gem levels and support slots | 4.30% | 11 | 256 | 4.30% |
| conditions and enemy states | 0.00% | 0 | 215 | 0.00% |

## Backlog (top 40 work packages by distinct stats unlocked)

| Rank | Work package | Stats | Units | Skills / supports / mods / passives | Most common reason |
|---|---|---|---|---|---|
| 1 | minions and companions | 617 | 1686 | 550 / 126 / 624 / 386 | minions and companions: the minion model does not read this stat |
| 2 | auras, buffs and reservation | 534 | 1015 | 649 / 31 / 206 / 129 | auras, buffs and reservation: the engine has no effect model |
| 3 | triggers and meta skills | 471 | 929 | 613 / 213 / 85 / 18 | triggers and meta skills: the engine has no delivery model |
| 4 | charges and resource economy | 363 | 696 | 156 / 96 / 265 / 179 | no engine reader for this skill stat |
| 5 | projectiles, chain and fork | 248 | 1066 | 626 / 83 / 237 / 120 | no engine reader for this skill stat |
| 6 | totems, ballistae and banners | 246 | 546 | 297 / 54 / 45 / 150 | totems, ballistae and banners: the engine has no delivery model |
| 7 | skill timing: cooldown, duration, speed, cost | 242 | 793 | 467 / 51 / 140 / 135 | reported by the timing score, no score number uses it |
| 8 | shock, freeze, chill and electrocute | 207 | 414 | 58 / 48 / 160 / 148 | read for Chill; the other Slows are not modelled |
| 9 | area, range and geometry | 202 | 849 | 484 / 48 / 160 / 157 | no engine reader for this skill stat |
| 10 | bleeding and poison | 199 | 358 | 86 / 27 / 168 / 77 | open subject |
| 11 | stun, pin and crowd control | 196 | 374 | 107 / 48 / 122 / 97 | no engine reader for this skill stat |
| 12 | curses, marks and warcries | 191 | 471 | 227 / 39 / 121 / 84 | curses, marks and warcries: not read by the opt-in curse, mark and warcry models |
| 13 | flasks and charms | 181 | 288 | 9 / 21 / 193 / 65 | item-local stat |
| 14 | item properties | 170 | 346 | 111 / 34 / 160 / 41 | item-local stat |
| 15 | leech, regeneration and recovery | 150 | 473 | 7 / 21 / 369 / 76 | needs a declared kill rate (Scenario.kill_rate) or derive_kills |
| 16 | granted skills and slots | 150 | 443 | 4 / 2 / 351 / 86 | item-local stat |
| 17 | damage scaling and elemental rules | 140 | 354 | 151 / 12 / 104 / 87 | no reason |
| 18 | map, atlas and league content | 135 | 233 | 14 / 12 / 191 / 16 | open subject |
| 19 | traps and mines | 125 | 251 | 144 / 18 / 37 / 52 | scored with N of N such skills, not with PoisonTrapThrowPlayer, WeaverTrapThrowPlayer |
| 20 | skill-specific parameters | 124 | 268 | 108 / 26 / 118 / 16 | no engine reader for this skill stat |
| 21 | accuracy, hit chance and weapon rules | 121 | 355 | 152 / 7 / 153 / 43 | no engine reader for this skill stat |
| 22 | damage over time | 112 | 215 | 110 / 15 / 71 / 19 | damage over time: the engine has no effect model |
| 23 | block, parry and active defence | 108 | 163 | 29 / 19 / 97 / 18 | score_block reads nodes, item mods and jewels; the stats of socketed augments only as declared rows |
| 24 | ignite and burning | 94 | 131 | 38 / 13 / 69 / 11 | open subject |
| 25 | other | 90 | 314 | 172 / 24 / 65 / 53 | no engine reader for this skill stat |
| 26 | life, mana and energy shield pools | 83 | 417 | 2 / 9 / 352 / 54 | scored for N of N skills that cost something and are not persistent, N of them only with the open skills snapshot (open_skills) |
| 27 | damage taken, reflect and thorns | 74 | 124 | 57 / 12 / 45 / 10 | no engine reader for this skill stat |
| 28 | armour break and enemy debuffs | 54 | 77 | 20 / 12 / 38 / 7 | scoped to one skill kind: attacks with this weapon |
| 29 | conditions and enemy states | 53 | 215 | 152 / 4 / 49 / 10 | no engine reader for this skill stat |
| 30 | movement and travel | 46 | 490 | 419 / 6 / 22 / 43 | changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving |
| 31 | critical strikes | 42 | 80 | 0 / 7 / 59 / 14 | open subject |
| 32 | penetration and conversion | 36 | 98 | 39 / 7 / 44 / 8 | item-local stat |
| 33 | light, visuals and other utility | 35 | 396 | 17 / 5 / 370 / 4 | no description text |
| 34 | skill gem levels and support slots | 26 | 245 | 0 / 0 / 242 / 3 | scored for N of N gems |
| 35 | attributes and requirements | 11 | 319 | 1 / 0 / 11 / 307 | no reason |
