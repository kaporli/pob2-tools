# Differences between the engine and the client's own functions (#388)

Rules read in `PathOfExileSteam.exe`, Steam build 27491293, static reading only. Functions are named by RVA; the rules below are in our own
words. Code: `combat/client_rules.py`, `combat/rage.py`, `combat/impale.py`. Tests: `test_client_rules.py`, `test_charges_economy.py`, `test_impale.py`.

## Rules

| Rule | Function | Engine before | Engine now |
|---|---|---|---|
| Critical damage bonus: 0 with `no_critical_strike_multiplier` (or the item-local stat on the weapon that hits), else 250 with `critical_strike_multiplier_is_250`, else the sum | 0x274c6e0 main hand, 0x274c910 off hand, 0x274cb40 spells | the sum | as the client. 10% critical chance, bonus 150: x1.15, with the 250 stat x1.25 |
| Evade cap 50 with `maximum_chance_to_evade_is_50%`, else `DefaultMaxEvadeChancePercent` | 0x2756b70 | the default | accuracy 500, evasion 10000: 79% to 50% |
| `base_cannot_evade`: 0 | 0x2756f00 | not read | 0 |
| Extra evade rolls n: 1 - (1 - p)^(n + 1), or p^(1 - n) below 0. n = min((lucky with Stealth broken Recently) - (Glancing Blows), 1) | 0x2756f00, 0x277c3f0 | one roll | same numbers: lucky 95.66%, unlucky 62.67%; with the cap of 50: 75% and 25% |
| Deflect: 1.5 x (1 - accuracy / (0.12 x rating + accuracy)), 0 to 0.95, times 100, truncated | 0x2b94f10, 0x2757130 | rounded | accuracy 1000, rating 1050: 17 to 16 |
| Extra deflect rolls, -1 to 1: Glancing Blows, lucky on Low Life, lucky with Stealth broken Recently | 0x2757330, 0x27f7cd0 | one roll | same numbers: 30 lucky, 2 unlucky |
| Inherent Life: (Strength, or Intelligence when its bonus is moved) x 2, doubled by the Gemling stat, halved by Giant's Blood | 0x281da90 | 2 per Strength | 100 Strength doubled: 200 to 400 |
| An attribute's inherent bonus is also removed by keystones: Iron Grip, Iron Will (Strength), Supreme Prodigy (all), the alternate bonus keystones | 0x281d980, 0x281d9f0, 0x281da40 | kept | 200 Strength with Iron Will: 400 Life to 0 |
| Inherent Mana: (Intelligence, or Dexterity when moved) x 2, doubled | 0x281dc00 | 2 per Intelligence | as the client |
| Inherent Accuracy: (Dexterity, or Strength when moved) x 6, doubled | 0x281dd10 | 6 per Dexterity | as the client |
| Maximum Rage: more terms; "doubled" is a yes or no | 0x27d5fe0 | doubled once per source; axe in the main hand only | two sources of the stat double once; an axe in either hand counts |
| Rage effect: trunc(Rage x ((increased) x final + 100) / 100), 32 bit floats | 0x27bdeb0 | increased only | 30 Rage, 20% increased, 50% more: 36 to 39 |
| Rage regeneration | 0x27d6680, 0x27d6920 | not read | counted against the inherent loss (a lower bound), scaled by the known Mana regeneration rate (0x27d6610) |
| Rage cost of a use | 0x27d0460, 0x27d3550 | not read | paid from regeneration and gains: Furious Wellspring at one use a second x1.01, not x1.37 |
| Impale magnitude: min(Impales extracted in 8 s x value, 40) is added to the increased magnitude | 0x27b9980 | not read | 5 extracted at 5%: +25%; the expectation of the minimum, 20 even chances at 4%: +36.5%, not +40% |

The rounding of the evade and deflect chance, their exponents and the factor 6 of the accuracy were also checked in the disassembly.

## Model choices

* The stat text of `strength_inherently_grants_accuracy_instead_of_life` says +5 Accuracy per Strength. The function multiplies Strength and
  Dexterity by the same 6. The engine uses 6.
* With an extra evade roll the engine keeps the unrounded chance. The sheet rounds: a lucky 95% shows as 100% and would mean no hit lands.
* Stealth broken Recently and Low Life are declared conditions. Without them the lucky stats stay unread.
* The deflect rules act only with the opt-in defence stats and a hit that declares its kind, as deflection did before.
* A passive is not scored with its drawback alone. Stay Light, Use Cover (`AscendancyMercenary1Notable7`) caps the evade chance at 50% and
  doubles armour, caps physical reduction at 50% and gives enemies an accuracy falloff; only the cap could be read, so it stays unread there and is
  read from an item only. Glancing Blows (unlucky evade, lucky deflect) is read as a whole with the opt-in defence stats, else not at all.
* Iron Grip and Iron Will: only the loss of Strength's bonus is read; the keystone row stays unapplied and lowers the coverage.
* Rage and Impale: see `docs/specs/charges-economy.md` (choices 8, 10 and 11) and `docs/specs/impale.md` (choice 12).

## Not read, with the search

Searched in the client tables (Stats, Mods, PassiveSkills, gem stat sets) and the stat index of the executable.

* Rage: the per one hand sword term is read but has no source on the tree, a mod or a gem. The Tribute terms (timeless jewels only) and the per
  Glory Skill term (no source found) are not read. The parts of Mana and Life
  regeneration converted to Rage and conditional increases of the Mana regeneration rate are not modeled.
* `base_deflect_chance_luck` and `base_cannot_deflect`: no source on the tree, a mod or a gem. `always_deflect` (0x2757520) comes from stats
  with a state (Endurance Charges, not hit Recently, Magic Barrier) and is not read.
* The keystone Elemental Overload also removes the critical damage bonus (0x274c6a0). It is not read: the tables reference
  `keystone_elemental_overload` only from two columns of one buff (`elemental_overload_from_unique`) and one ModType row, no passive, mod, skill
  or support carries it.
* Critical chance cap (0x27403b0) and extra critical rolls (0x2743980): the player sources are the support Garukhan's Resolve, one unique mod and
  a timeless jewel keystone (`keystone_sharp_and_brittle`). Open.

## Coverage

Units of one collection, main 116ce3d against this branch. The record is not regenerated here.

| Family | Before | After | Units |
|---|---|---|---|
| critical strikes | 342 (80.7%) | 349 (82.3%) | 424 |
| charges and resource economy | 265 (26.0%) | 266 (26.1%) | 1019 |
| item properties | 288 (51.2%) | 291 (51.7%) | 563 |
| block, parry and active defence | 13 (2.7%) | 14 (2.9%) | 478 |
| map, atlas and league content (the Gemling node) | 132 (26.9%) | 133 (27.1%) | 490 |
| skill-specific parameters (Nature's Sustenance) | 30 (9.7%) | 31 (10.1%) | 308 |
| all | 9220 (31.94%) | 9234 (31.99%) | 28867 |

Balanced 26.81% to 26.84%, mean of the families 26.66% to 26.75%. The Impale stat stays missing, as the other Impale stats: only the opt-in Impale
model reads it. `gain_no_inherent_bonus_from_intelligence` is partial, it changes Mana only. Partial 1422 to 1437, declared 230 to 237. Glancing Blows also goes from
refused to partial (2 units); the keystone statuses are in the cached collection, so the numbers above do not show it.
