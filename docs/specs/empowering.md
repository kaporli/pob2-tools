# Empowering skills (#329, opt-in)

A skill that Empowers the next uses of another skill: Infernal Cry, Barrage, Unleash and so on. `evaluation.empower_score.score_empowered`
scores the source skill plain and Empowered, and weights the two by how many uses one use of the empowering skill Empowers.
`ClientScorer.score` is untouched. Code: `catalog/empowering.py` (snapshot `catalog.empowering/1`), `combat/empower.py` (the rules),
`combat/empower_claims.py`, `evaluation/empower_score.py`. Tests: `tests/unit/test_empowering.py`. Evidence: `docs/evidence/EMPOWERING/README.md`.

## The cycle

dps = (Empowered uses x Empowered damage + other uses x plain damage) / seconds between two uses of the empowering skill.

* Seconds: its cooldown after recovery, held to the server tick. Without a cooldown: the time to build its Combo.
* Its use time is taken from the source.
* Empowered uses: the count below, at most what fits before the next use and before the buff ends.
* "for Empowered Attacks" holds for the Empowered damage, so `empowered_attack_damage_+%` counts for that share of the uses (its coverage status is unchanged: declared).

## Rules

| Skill | Empowers | An Empowered use gets |
|---|---|---|
| Infernal Cry | Melee Attacks, by Power | damage as extra Fire |
| Whispers of the Damned | Attacks, by Power | damage as extra Chaos. The damage linked targets share is not scored |
| Seismic Cry | Slams, by Power; declared: an enemy in range is Heavy Stunned | one more Aftershock on the target. The cry's own hit is not scored |
| Barrage | the next Barrageable Attack | Repeats with less damage |
| Unleash | the next Unleashable Spell without a cooldown | Repeats with full damage |
| Ice-Tipped Arrows | Barrageable Attacks that are not Sustained | Physical converted to Cold. Its Ice Fragments are not scored |
| Mantra of Destruction | the next Quarterstaff Strike, for Combo | damage as extra Chaos. Purple Flames are not scored |
| Mana Tempest, and the unique's own | Spells cast inside it; declared share of uses | damage as extra Lightning. Its Mana drain is not charged |

## Client sources

| Item | Source |
|---|---|
| Values by level, quality, use time, cooldown | `GrantedEffectStatSets`, `...PerLevel`, `GrantedEffectQualityStats`, `GrantedEffects`, `GrantedEffectsPerLevel` |
| What each stat means | `stat_descriptions.csd`, `skill_stat_descriptions.csd`, `gem_stat_descriptions.csd` |
| Power counted: Power x (100 + `warcry_monster_power_+%`) / 100, in hundredths, cut | executable, function RVA 0x1d985d0 |
| Uses by Power: at least the Power of one use when any is counted, at most the cap, cut to whole, integer-divided by the Power per use | 0x1d9a290, 0x1d9a6f0 (`warcry_minimum_benefit_if_monster_power_present`) |
| Plus `warcry_empowers_next_x_melee_attacks`, and 3 at a chance of `chance_to_gain_3_additional_exerted_attacks_%`, whatever the Power | 0x27ed8d0, 0x1d9a290 |
| Warcry speed: 100 + `warcry_speed_+%` + skill speed | 0x28037d0 |
| Warcry cooldown recovery joins the other increases | 0x2793f50 |
| Barrage, Unleash: percent x the use time in ms / 100, cut, added to the cooldown | 0x1cade50, 0x15f9820 |
| `chance_for_exerted_attacks_to_not_reduce_count_%`: such an Attack is not counted | 0x1dd7980 |
| Power by rarity; a Repeat makes a use 5% longer; an Aftershock deals the damage of the impact unless its skill says otherwise | `KeywordPopups` Power, Repeat, Aftershock (parsed); `active_skill_aftershock_damage_+%_final` |

The functions were found with the stat index (`runs/STAT_INDEX.md`, #374): `exe_stat_index.py stat <id>`.
`mantra_of_destruction_grant_all_damage_%_to_gain_as_chaos_with_attacks` has no reference in the executable: its text is the source.

## Model choices

1. The empowering skill is used as soon as it can be, the source the rest of the time. Charges spent to bypass a cooldown are not modelled.
2. The Power counted is the one enemy's by its rarity, or a declared total.
3. The time Barrage and Unleash add is part of the cooldown that recovery shortens. The client adds it when the Empowered use happens;
   when recovery applies was not traced.
4. A chance not to count, or of 3 more Attacks, is taken as its mean.
5. One Combo per Strike that hits. The Empowered Strike builds it too.
6. Repeats and Aftershocks all hit the target.
7. A conversion from an empowering skill acts on what the source's own conversion leaves of the type.
8. One empowering skill at a time. Supports on it are not read.

## Refused

`combat.empower.REFUSED` gives the reason for the other 19 skills. Three (Intimidate, Temper Weapon,
Rain of Blades) trigger a separate skill of their gem with its own Attack damage (`GemEffects.AdditionalGrantedEffects`): a next step. Arctic
Howl: the client reads the Power and does not use it, so its added Cold damage is not scaled (0x1dc44b0, checked in the disassembly); what is
missing is adding it to the hit. The rest need a state or a damage the engine does not have. Uses added per Endurance Charge
consumed, by Ice Crystals destroyed or by Olroth's Conviction (all in 0x1d9a290) are not read.
