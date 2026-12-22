# Damage conversion, gain as extra and penetration (#376, opt-in)

`from_client(..., hashes with "damage_conversion")` (`catalog.damage_conversion/1`): rule id gains `+conversion`, the hit's rule `+conv`. Without the
hash nothing changes. `catalog/damage_conversion.py` maps 215 stat ids to what they add to; `combat/damage_matrix.py` computes the hit. RVAs are of Steam build
27491293. `scripts/check_damage_conversion_exe.py` checks the table against the executable: 184 stats are loaded by the functions below, 31 are not (see
"Rules from the text").

## Conversion and gain

Two steps, as in the client's keyword popups `Conversion` and `Gain`: conversion inherent to skills, then conversion from all other sources. Damage over
time is neither converted nor gained.

| Rule | Client |
|---|---|
| Percents of one source type are added per target. A target below 0 counts as 0. | skill step 0x265b720, other sources 0x265bb00, per pair 0x2659c70 to 0x265b4f0 |
| Sum above 100: every target becomes `value x 100 / sum`, rounded half away from zero, in 32-bit floats (90 of 144 gives 62, not 62.5 rounded up). Three 40s give 33, 33, 33. | 0x265c790, 0x265d500 |
| Each step has its own 100. | the same two functions |
| The type keeps 100 less the unscaled sum, at least 0. Nothing is kept at 100 or more, also when the rounded targets add up to 99. | 0x265bfc0, 0x265c360, 0x265c440 |
| Gain is added to the converted percent of the same step and takes nothing away. | 0x26646c0, 0x26652a0; gain sums 0x265f5b0 to 0x2664660 |
| The total of a source and target is the product of both steps, in permyriad, at least 0. | 0x2666f20 to 0x266a8e0, own type 0x2665fc0, clamp 0x1c1b70 |
| Damage modifiers apply by the final type only. | 0x26808b0 (spell), 0x2691a10 (main hand) |
| `all_damage_gained_as_cold_instead` moves every gain of both steps to cold. | 0x265eaa0 to 0x265f400, 0x2662910 to 0x2664470 |
| Avatar of Fire (75% to fire) and fire spells turned to chaos belong to the second step. | 0x265ab00 |

`combat/conversion.py` (used without this option, unchanged) has one shared 100 for both steps, reads skill gain from converted damage and keeps 1% for three 40s.

## Scopes and counts

| Rule | Client |
|---|---|
| "Mace Skills", "Sword Skills": every weapon class the skill allows is of that kind. A skill for maces, swords and axes is neither. | `ActiveSkillWeaponRequirement.Stat` gives `skill_is_mace_skill`, `skill_is_sword_skill` on exactly those rows; read by 0x265a7d0, 0x2659fd0 |
| "Werewolf and Ice Fragment Skills" counts once for a skill that is both. | 0x265a2f0 |
| "per 20 Life cost, up to 40%": the total stops at 40. | `non_skill_all_damage_%_to_gain_as_physical` |

A count is the number of whole steps ("per 3 Life Cost": the cost over 3, truncated), declared by the caller. The client's "per 2% Chance to Block" multiplies
before it halves, so an odd block chance gives a little more there.

## Penetration

| Rule | Client |
|---|---|
| Penetration of a type is a sum; elemental penetration is added to fire, cold and lightning. | 0x2748390, 0x2748c10, 0x2748f90, 0x2749270; per hand 0x27a6f90 to 0x27a7e60 |
| Weapon stats (`local_*_penetration_%`) are read through their `main_hand_*` and `off_hand_*` twins (`Stats.MainHandAlias_Stat`), for hits of that weapon only. | per hand functions |
| Order: "Resisted by" value, cannot penetrate or ignore, ignore, penetration. | 0x2804150, 0x2806430; chaos 0x2806fd0 |
| "Resisted by X%" is the sum of the stat: 20 and 20 give 40. A sum of 0 counts as no such stat. All four types. | the same functions read the total; popup `ResistedBy`: ignore and penetration do not apply to it |
| "Cannot penetrate or ignore" drops the penetration and the ignored resistances of every source, also the enemy's debuffs and supports. | the same functions skip both |
| Penetration takes a positive resistance to 0, or to -50 with the stat that allows it, and never raises a resistance already below. | text only: the popups `Penetration` and `ResistedBy`, the description of `elemental_penetration_can_go_down_to_override`. The constant -50 is in 0x2804150 |
| "for each time you've used a Skill that Requires Glory in the past 6 seconds" counts once, however often. | 0x2748390 reads the count through the yes or no getter 0x2639860 |
| Critical hits only: Zealotry's penetration. | 0x27c7920 |
| Ignored elemental and chaos resistance: 0, also when it was negative, which lowers the damage. | 0x27bfdd0, 0x27bfdf0, 0x27bfe10; popup `IgnoreResistances`: the damage "cannot be modified in any way" by the resistance |
| Exception: the stats that say "non-negative" or "positive" leave a negative resistance as it is (critical hits, Frozen enemies). | their descriptions |
| Chance to treat resistance as inverted: the chances add up to one chance. That it holds for fire, cold and lightning together is the rule of the debuffs model (#378). | 0x272ddb0 (the sum only) |

0x2804150 calculates `estimate_mitigated_main_hand_minimum_fire_damage`, a tooltip estimate against an enemy with 0 resistance. It uses the lower of the
floor (0 or -50) and minus the penetration (compare and conditional move at 0x28042e3), so 30% penetration shows 30% more damage. That contradicts the client's own text for a real enemy; the text is
followed. The function is a source for the order, the sums and the constant only.

## Damage taken as another type

0x26e8d90 adds the shares to other types, 0 to 100; 0x26e9c90 gives each target its own percent without scaling. `incoming.converted` (opt-in defence stats)
already does that, so nothing was added. Hit totals: 0x27ba8c0, 0x27bab00, 0x27bace0, 0x27baf70.

## Refusals of `catalog.skill_conversions` settled

| Pattern | Answer |
|---|---|
| Convert and gain on one skill, several targets, sum above 100 | the skill step above |
| `exploit_debuff...` | not a conversion of the hit: applies Broken Stance to Dazed enemies (its text) |
| `windstorm_gain...`, `blade_vortex_...`, `walking_calamity...` | belong to the empowered whirlwinds, the spectral or electrified blades and the buff, not to every hit. Listed as unapplied |

## Check against the translated formulas

`scripts/check_damage_conversion_formulas.py` evaluates the client's own totals (the formula files of #374) and compares them with the model. 159 stats are equal one
by one with their gates on, 26 are read by no formula, and 3000 random builds of unconditional stats give the same 25 cells (0 differ). It lists 5 as different:
four count in raw units where the model takes whole steps, and in one (Heat) other gated terms of the client are on at the same time.

## With the enemy debuffs (#378)

Both models use one enemy, `debuffs.DebuffedEnemy`, so penetration combines with its Armour Break, Exposure and damage taken. With both options on:
* the stats both read (`debuffs.HIT_RULES`: treated as, ignored, negated) are applied by the hit's conversion model only; the debuff score adds those of its own supports;
* the chance of negated resistances is one state of the debuff score's joint states. Without that score the hit takes the mean over negated and not negated.

A skill takes one support of a Support Gem Category (`SupportGems.Family`, popup `SupportGemCategory`). Two of a category that holds a support of this model are refused,
whoever reads the other one.

Stats of socketed runes and soul cores are read from the core, also where the lexicon has no row for them (Soul Core of 25% Elemental Penetration).

## Rules from the text

16 stats are read, but not computed with: 15 by the check whether the attacker has a stat that depends on the target (0x27aaca0), one by the check whether
"revived recently" must be tracked (0x27a5520).
15 are loaded by none of the functions; two of those are read by skill code (0x1d79e40, 0x1d81460), the others nowhere (stat index of #374). The client does not compute them (the server applies them, unverified); it only says what they do in the description. Both lists are in the script.

## Model choices

| Choice | Status in the coverage map |
|---|---|
| "a random Element": a third to each element | partial |
| Inverted resistance is capped at the monster maximum, penetration applies after it, as in the debuff score (#378). The client gives no order | modeled |
| "Penetrate infinite Resistance" is 1000000 down to the usual floor | modeled |
| An admitted support uses the cost multiplier of the support catalog v4 | modeled |

## Conditions

`score_uptime` answers the conditions of these stats. The ones added for them are in `combat/conversion_states.py`:

| Condition | From | Client |
|---|---|---|
| while missing Runic Ward | `combat.ward` | `missing_ward`: a maximum above 0 and not full (0x27aefb0) |
| per 50 Runic Ward Cost | the skill's own Ward cost, no cost modifiers: partial | trunc(cost / 50) (0x2661670) |
| per 3 Life Cost, per 20 Life cost, Spells which cost Life | Life cost of a use, opt-in mana model: partial | trunc(cost / 3) (0x2661f10), trunc(cost / 20) and cost above 0 (0x265fb30) |
| against Electrocuted Enemies | elemental model | text |
| per 1% Chill Magnitude on enemy | elemental model: average magnitude times the share of time Chilled, whole percent (model choice, a lower bound): partial | text |
| per N Intelligence, Unarmed | the total; the value is the divisor. Partial: the hit model has no Unarmed attack | trunc(Int / value) (0x265ff70) |
| Readied, ground under the player, consumed Frenzy Charge, Empowered Skills, whirlwind and blade kinds, Walking Calamity, Heat, sacrificed Minion, all Shaper or Elder Items | `Scenario.declared` | |
| Spirit Charges, Shaper Items, Sacrificial Flames, different Grenades, tenths of Mana missing | `Scenario.counts` | trunc(tenths x value / 100) for Mana (0x265fb30) |

Not answered: "while you have a Totem" (#333), "per Undead Minion" (#330), Glory skills used (#375), "per Curse on target" (#368), "for Sand Disks" (#379), "if one of your
Minions has Revived Recently" (#330), "per Rune Socketed" (only on a stat that is partial anyway).
