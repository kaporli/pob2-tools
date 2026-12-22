# Damage conversion and penetration evidence (#376)

Kind of evidence: static reading of the client executable and runs of the engine on the live client (Steam build 27491293). No Path of Building data.
Spec: `docs/specs/damage-conversion.md`.

## Runs

| Command | Result |
|---|---|
| `scripts/check_damage_conversion_exe.py` | 215 stats: 184 loaded by the client's conversion, gain or penetration functions (6 through the main hand twin), 16 only tested for presence, 15 by none of them. The stat index of #374 agrees on all 215 |
| `scripts/check_damage_conversion_formulas.py` | 157 stats equal the client's translated formulas, 5 expected differences (see the spec), 26 read by no formula; 3000 random builds of 66 unconditional stats: 0 differ |
| `scripts/check_damage_conversion_score.py` | `real-score.json`, snapshot `8546274d...`, 6002 skill rows, 16 supports |

`real-score.json`: a Witch (level 90, Arc 20, lightning damage only) against a level 82 enemy with 40% elemental and 10% chaos resistance. `of_bare` is the dps over the
bare one.

| Case | `of_bare` | By hand |
|---|---|---|
| 8% lightning penetration | 1.1333 | (100 - 32) / (100 - 40) |
| 30% elemental penetration (support) | 1.5 | 90 / 60 |
| 15% chance to treat resistance as inverted | 1.2 | (0.85 x 60 + 0.15 x 140) / 60 |
| 15% of damage gained as cold, condition declared | 1.15 | same resistance |
| the same, condition not declared | 1.0, coverage 0 | |
| 40% of lightning gained as chaos (support) | 1.6 | 1 + 0.4 x 90 / 60 |
| 25% gained as cold, 50% less fire and lightning (support) | 0.75 | 0.5 + 0.25: the final type decides |
| 10% of physical damage gained | 1.0 | Arc deals no physical damage |

Same enemy, a Ranger with Lightning Arrow 20 (80% of physical converted to lightning by the skill) and a bow with a chaos implicit; ratios to the bow without the mod:

| Bow mod or support | Ratio |
|---|---|
| 30% elemental penetration with this weapon | 1.324 (1.324 on Ice Shot) |
| infinite lightning penetration on Shocked enemies: not declared, declared | 1.0, 1.432 (Ice Shot 1.0, 1.0) |
| 100% of physical gained as each element | 1.486: only the 20% the skill leaves physical is a source |
| 30% gained as fire against burning enemies (support): not declared, declared | 1.0, 1.2999 |

## Coverage

One collection of the live client on this branch (main a8683c8 merged), analysed with and without this model's claims.

| | without | with |
|---|---|---|
| penetration and conversion, modeled units of 609 | 73 (12.0%) | 396 (65.0%) |
| overall, modeled units | 9112 (31.57%) | 9612 (33.30%) |

559 units change: 500 to modeled, 45 to conditional, 11 to partial, 3 to declared. Of the 500, 385 have a stat whose wording an older layer (round 3, opt-in) already
turned into a conversion, gain or penetration row; the map counted them as missing. 115 had no row at all. 137 of the 500 are penetration units of the family "armour
break and enemy debuffs" (#378).

## Not computed by the client

Searched by stat id and index in the executable (scan and stat index) and in the dump (`Stats`, stat sets, quality stats, panel stats, descriptions): the 31 stats of
`PRESENCE_ONLY` and `TEXT_ONLY` in the first script. Their rule is the description text.

## Open

181 units of the family are still missing. Most are no conversion or penetration of damage (the family's search words catch them): turn duration, animation, range and spread
overrides, seal gain, experience. The rest:
* Life in place of Mana costs (26, 2 more with a share of the cost)
* maximum Life, Mana, Evasion or body armour converted to or gained as another defence (about 22)
* damage from hits taken as a random element (4): no reader in the executable
* `override_maximum_damage_resistance_%` (2)
* supports with other unread stats (Extraction, Uul-Netol, Atalui, Sandstorm and others): not admitted
* penetration from the highest uncapped resistance (0x27a9c70), per 15 Ascendance, per abyss jewel; Holy Flame and devotion conversion
* 45 conditional units: nothing evaluates the condition yet (Runic Ward, Totem, consumed Frenzy Charge, ground effects, Glory)
* the enemy debuffs model of #378 (PR #393): a hit with penetration refuses an enemy that carries its state. Its ignored, treated-as and negated resistance rules replace
  the ones here once it is merged; no client function gives the order of negation and penetration (0x272ddb0 only adds the chance up)
