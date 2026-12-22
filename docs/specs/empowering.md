# Empowering skills (#329, opt-in)

A skill other than a warcry that Empowers the next uses of another skill: Barrage, Unleash and so on. Warcries: `curses-warcries.md` (`score_warcry`); a warcry here is refused. `evaluation.empower_score.score_empowered`
scores the source skill plain and Empowered, and weights the two by how many uses one use of the empowering skill Empowers.
`ClientScorer.score` is untouched. Code: `catalog/empowering.py` (snapshot `catalog.empowering/1`), `combat/empower.py` (the rules),
`combat/empowered_uses.py` (whole uses, shared with the warcries), `combat/empower_claims.py`, `evaluation/empower_score.py`. Tests: `tests/unit/test_empowering.py`, `test_empowered_uses.py`. Evidence: `docs/evidence/EMPOWERING/README.md`.

## The cycle

dps = (Empowered uses x Empowered damage + other uses x plain damage) / seconds between two uses of the empowering skill.

* Seconds: the longest of its cooldown after recovery (held to the server tick), the time to build its Combo, and its use time plus the Empowered uses it gives. The
  uses are never cut short by the cooldown, so more recovery never lowers the score.
* Its use time is taken from the source.
* Empowered uses: the count below, at most those that start before its `base_osm_duration` ends and those that fit in the window.
* `dps` is the better of this cycle and the source alone, `used` says which, `rotation_dps` is the cycle. `EmpowerScenario.forced` scores the cycle in any case.
* An Empowered Attack gets `empowered_attack_damage_+%` as increased damage of every type. The client adds it in the calculator of a hit's increased damage only when the
  hit is an Empowered Attack (0x26b0100, from 0x27f1a60). It is summed from the build's raw stats and passed as one increase, so a build that declares the condition
  "for Empowered Attacks" itself is refused.

## Rules

| Skill | Empowers | An Empowered use gets |
|---|---|---|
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
| Barrage, Unleash: percent x the attack or cast time in ms / 100, cut, added to the cooldown. The time is the Empowered skill's own, not the time between two uses | 0x1cade50, 0x15f9820; the time is set at 0x275a160 |
| How long the Empowerment lasts: `base_osm_duration` in ms | 0x15f9370 |
| `chance_for_exerted_attacks_to_not_reduce_count_%`: such an Attack is not counted | 0x1dd7980 |
| A Repeat makes a use 5% longer | `KeywordPopups` Repeat (parsed) |
| `cannot_be_empowered_by_warcries`: asked only when the Empowering skill is a warcry, so not read here | 0x1dba0a0 |

The functions were found with the stat index (`runs/STAT_INDEX.md`, #374): `exe_stat_index.py stat <id>`.
`mantra_of_destruction_grant_all_damage_%_to_gain_as_chaos_with_attacks` has no reference in the executable: its text is the source.

## Model choices

1. The empowering skill is used as soon as it can be, the source the rest of the time. Charges spent to bypass a cooldown are not modelled.
2. The time Barrage and Unleash add is part of the cooldown that recovery shortens. The client adds it when the Empowered use happens;
   when recovery applies was not traced.
3. A chance not to count is rolled per Attack; the cycle is averaged over the whole uses (`combat.empowered_uses`). At 100% the uses last for the `base_osm_duration` or the window.
4. One Combo per Strike that hits. The Empowered Strike builds it too.
5. Repeats all hit the target.
6. A conversion from an empowering skill acts on what the source's own conversion leaves of the type.
7. One empowering skill at a time. Supports on it are not read.

## Refused

`combat.empower.REFUSED` gives the reason for the other 14 skills. Two (Temper Weapon, Rain of Blades) trigger a separate skill of their gem with its own Attack
damage (`GemEffects.AdditionalGrantedEffects`): a next step. The rest need a state or a damage the engine does not have.

## Not read

`empowered_attack_damage_+%_per_10_tribute`; the gain of passives 44974 (Cold) and 20511 (Fire) with Empowered Attacks; `can_be_exerted`; the uses added per Endurance Charge
consumed, by Ice Crystals destroyed or by Olroth's Conviction (all in 0x1d9a290) are not read.
