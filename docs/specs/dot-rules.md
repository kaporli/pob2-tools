# Damage over time rules (#315, opt-in)

`docs/specs/ailments.md` describes the first model: constants, popup rules and 70 stat ids. This one keeps those rules and reads what a build
can change: about 200 stat ids, with the client's own formulas. `ClientScorer.score_dot(build, enemy, scenario)` gives the hit plus ignite,
bleeding, poison, Withered, skill damage over time and Decay. `score()` and every pinned digest are unchanged.

* `pob2opt/catalog/dot_rules.py`: the vocabulary (stat, part, target, limits), the values on skills and supports, four popup rules. Schema
  `catalog.dot_rules/1`. `from_client(hashes={..., "ailments": A, "dot_rules": D})` pins it.
* `pob2opt/combat/dot_rules.py`: the formulas, `Scenario`, `Facts`, the coverage claims.
* `pob2opt/evaluation/dot_score.py`: `DotScore`, rule id `<rule>+dot-rules`.
* `scripts/check_dot_formulas.py`: checks that each client function reads the stats a term needs. Its table stays on the machine that made it.

## Formulas

RVAs are for build 27491293. Increases of one line add up; "more" factors multiply.

| Term | Formula | Client function |
|---|---|---|
| Poisons held | 1 + additional, doubled by `double_number_of_poison_you_can_inflict` | 0x2763da0, 0x2763e20 |
| Bleeding held | X of "up to X times" | 0x27bfce0 |
| Increased chance | `ailment_chance_+%`, projectile and one handed forms, plus the ailment's own (ignite also elemental) | 0x2801960 |
| Ignite chance | (source / Ailment Threshold x 20 + base chance) x increased x more, x 2 when Flammability is doubled | 0x280fee0 |
| Bleeding chance | base, with attacks, on melee, of the weapon; "calculated from Poison instead" swaps the base | 0x27b7760, 0x27b7ac0 |
| Poison chance | (base + by skill type + per Power Charge) x the whole multiplier of `poison_chance_+%` + with attacks or spells + of the weapon | 0x27977e0, 0x27b88d0, 0x27b8c30 |
| Always, never | flags; never wins | 0x27afff0, 0x27066d0 |
| Magnitude | (1 + all ailments + damaging + elemental for ignite + the ailment's own) x each (1 + more); each family is a sum or a product of its own | 0x28136b0, 0x2813f00, 0x28147d0 |
| Faster | the ailment's own + all damaging; multiplies the damage per second and divides the duration | 0x27b01a0, 0x27c7bb0, 0x27c79d0 |
| Duration | base x increased x more / faster | 0x2784260, 0x2784650 |
| Skill damage over time | per minute / 60 x (1 + damage, damage over time and their type and elemental forms) x (1 + dot multipliers) x more | 0x26e0be0, 0x26d8780, 0x274d0d0, 0x26c81d0 |
| Decay inflicted | x (1 + increased + per 100 maximum Life) x more | 0x282ce40, 0x282cf40 |

The client's ailment damage estimates (0x28136b0, 0x2813f00, 0x28147d0) use the magnitude only: dot multipliers and `damage_over_time_+%` do
not reach ignite, bleeding or poison. A "per 10", "per 12" or "per 100" stat counts whole steps: the client divides first, then multiplies.

Skill damage over time also takes the more damage that hits take, 19 stats (`HIT_MORE`): all damage 0x26b76a0; physical 0x26c9c30; elemental
0x26cd3c0; fire, cold, lightning 0x26cf5e0, 0x26d1d80, 0x26d3c60; spell 0x26c1790 and projectile 0x26ad5c0 when the skill's stat set says that
spell or projectile modifiers apply (0x26c8c60). That function divides `support_controlled_destruction_spell_damage_+%_final` out again, so it is
not read. A support that holds one of the 19 changes the hit: it is never taken out of the hit, so it counts only when the hit catalog reads it.

Each of those client functions returns a whole percent, rounded half away from zero, and passes it on: the group of kinds of skill
(0x26b47a0) into all damage (0x26b76a0), spell and projectile into the skill's own factor (0x26c8c60). The damage per minute is a whole number
too (0x26d6d30, 0x26d8780, 0x26e0be0). Both scores round the same way (`combat.dot_damage.more`): 13 and 13 percent more give 28 percent.
The more families of the ailments are whole percents too: ignite chance with the doubled Flammability (0x277e530), the magnitude shared by the
damaging ailments (0x2786760), the ailment's own with Crimson Assault (0x2787260 for Bleeding), and each duration (0x2784650, 0x2789e80, 0x278ab90).

**Uptime.** `ClientScorer.score_dot_uptime` weights `score_dot` by the states of `score_uptime`, so one state moves the hit, its ailments and the
damage over time together. The conditions and counts that only a damage over time row asks for are asked for too. Refused: a charge method,
skill buffs, the inherent effect of Rage, and a build whose community score is refused, so also one with a support only this model reads.
A condition or count the uptime model does not read keeps the declared value and is named in `not_modelled`.

**Two hands.** Strikes that alternate (`Build.hands`): each hand has its own hit, chance, magnitude, duration and weapon stats, and strikes for its
share of the cycle. All instances are on one target, so the hands share the limit: the strongest of both count (`ailments.strongest_of`, one steady
stream per hand). The hands strike equally often and half a cycle apart, so when one has just struck the other has not: with fractions of a hit in
a duration their counts are linked, not independent. Checked against a simulation of strict alternation, fractions included. A weapon whose hits
ignore the Poison limit adds its Poisons to the limited ones of the other hand. Refused when the skill's own damage over time differs between the hands.

**Runes, soul cores and idols.** Their stats are read from the items (`Build.items` with sockets), scaled by the item's effect as in the hit model.

**A skill without a hit** is scored when the hit model admits it with 0 damage per second: no ailment applies, and a stat that needs a hit
is in `skipped` with "the skill does not hit". Its own damage over time and Decay count.

**Damage with a condition or count.** `combat.dot_damage` takes these rows from the hit model (nodes, items, jewels, supports), so one declared
condition or count (`Build.conditions`, `Build.counts`) moves the hit and the damage over time together: on low Life, per charge, per Combo,
while Leeching, for Channelling Skills. A counted row stops at the cap its text states, the smaller of the cap and value x count. What changes
no number is in `DotScore.skipped` with a reason, and `DotScore.unread` holds the part of it that may change the damage in the client: a condition
or count nobody declared, a stat behind a gate no model here has (minion, companion and thorns modifiers that reach the player, buffs that give
damage), and the skill's own stats that are not read (Incinerate per stage, Vine Arrow while wet, Tornado, Contagion after a spread). A stat no
damage over time formula of the client names (melee, area) is marked as for hits only. Unread rows lower the coverage.
The client reads `attack_damage_+%_while_moving` for every skill, its text says attacks: the text is followed.

Popup rules: a chance stops at 100 percent unless it can surpass it (Surpassing); Recently is 4 seconds; Aggravated Bleeding deals the moving
damage and gains nothing on a moving target (Aggravate); `no_extra_bleeding_damage_while_moving` and `bleeding_stacks_up_to_x_times` take that extra
damage away (their texts), for a moving target and for Aggravated Bleeding; Crimson Assault is Aggravated, 1 second base duration, 50 percent more
magnitude.

## What a stat needs

* Kind of skill (attack, spell, projectile, melee, bow, one handed, damage type) or the weapon that carries it: the skill's client types and
  weapon of the hand that strikes. Counted `partial` in the coverage map while the hit model refuses
  skills of that kind, except on the skill's own stat set, where the type is fixed.
* A stat that reaches Shock, Chill, Freeze or Electrocute too (`combat.dot_rules.ALSO_ELEMENTAL`: all or elemental ailments) is `partial` here. It
  counts as modeled when the elemental model (`combat.elemental`) claims it as well. The elemental model reads no support
  stats, so on a support it stays partial.
* The build: 150 Intelligence, per Dexterity, Intelligence or maximum Life, dual wielding, holding a Shield.
* Declared (`modeled_declared`): charges, Rage, Tribute, the enemy's rarity, states such as "enemy Frozen" or "while Poisoned". The words are
  in `catalog.dot_rules`; `Build.conditions`, `Build.counts` and `Scenario` give them. Undeclared rows are listed in `skipped`.

## Supports and the skill's own damage over time

The hit catalog refuses a support without a hit stat ("no modeled stat"). `score_dot` takes such a support out of the hit and reads it, when
every stat of it is read here (or named in `NEUTRAL` with the reason), it adds no skill type but Duration, Cooldown and SupportedBy markers,
it has no weapon restriction and it can support the skill's types. Otherwise the score is refused with the reason. The support's stats count
as coverage units. Supports the hit catalog accepts keep their hit part and have their ailment stats read here. A support listed twice, or listed
and given as `support:<id>` rows of `Scenario.stats` too, is refused.

Damage over time and Decay on the scored part of the main skill count without being listed. Most skills with a hit hold theirs on a later
part (Essence Drain, Soulrend, Vine Arrow: part 2; Blade Plunge, Bitter Dead: part 4): `Scenario.dot_skills` lists the skill, level and part. A
part of the main skill gets its supports; another skill gets none. A later part repeats the first part's values (Flame Wall): they count once. Every such stat is `modeled_declared`: the caller states that it holds.

## Model choices (for #135)

1. One ignite and one bleeding are held unless a stat says more. The client states no base for them. Poison's 1 is the client's.
2. The strongest of several instances (choice 3 there) and the carry of Flammability are as in `ailments.md`. Instances are ordered by source
   damage x magnitude, so a critical hit's instance wins only when it is stronger. More chance, magnitude, duration, "faster" or instances
   held never lowers the damage of an ailment. One exception, which follows from the rule of Aggravated Bleeding (choice 7): when a later hit
   Aggravates it, a Bleeding that ends sooner is Aggravated for a smaller share of its time. At 1 hit a second of 100 damage, 5 percent
   chance to bleed and 10 percent to Aggravate, +200 percent faster takes 13.2 to 12.9 a second; a simulation gives 13.2 to 12.5.
3. Chance of a critical hit adds to the chance on hit, for critical hits, before the increases.
4. Increased magnitude of critical hits joins the other increases, for the instances critical hits inflict.
5. A chance above 100 percent that can surpass it applies chance / 100 instances per hit on average (the popup's rule in expectation).
6. "For each ... Recently" counts the expected events of 4 seconds from the skill's own rate, up to the stat's cap.
7. Aggravated on hit: hits that do it arrive at a constant rate, so the share of a duration T is 1 - (1 - e^-x) / x, x = rate x chance x T.
8. Withered: the support text "1% chance for every N% of threshold" shows 100 / value (its handler `one_hundred_divide_by_value`), so the stat is
   the chance per 100 percent, as its id says. Stacks = hits per second x stacks per hit x duration, at most 10, unless declared. Magnitude scales the 5 percent of a stack.
9. A skill's damage over time holds on the target all the time. Decay is only removed by a skill that consumes it.
10. The index finds no code reference for 30 of the stats read here (critical hit magnitudes, Withered, Frozen, poisoned, blinded and rare enemy
    forms, additional ignites; list in `docs/evidence/dot-rules/README.md`). Their rule is their description text, joined to the line of their kind.
11. `poison_chance_+%`: the client rounds (100 + x) / 100 to a whole number before it multiplies (0x27977e0, `cvttss2si` at 0x2797cba, `imul` at
    0x2797cbe), so +49 percent changes nothing and +50 percent doubles. Followed as it is. Only the chances that function adds up are
    multiplied, not those with attacks, spells, melee or the weapon. Whether the server rounds the same way is not verified.
12. Bleeding and poison chance are cut to a whole percent after (100 + increased) and again after the "more" factor (0x27b7760, 0x27b7ac0,
    0x27b88d0, 0x27b8c30, registered as calculated stats): 7 percent with 20 percent increased is 8. Followed for both. Ignite chance is kept
    exact: the only client function that rounds it (0x280fee0) estimates it for the skill panel.

`ailments` and `dot_rules` are two pins of one opt-in: the first holds the constants and popup rules, the second the vocabulary. `score_dot`
refuses to run without either.

## Server-side

The functions above give chance, magnitude, duration and limits for the character sheet and the skill panel. No client function was found for the
29 stats of choice 10 (stat index, by row), so the client does not show how they are applied. The roll on a hit and the ticks of an instance were
not searched for: unverified.

## Open

* Ailments on the player (duration, magnitude, avoidance, threshold), spread, refresh, consume, reflect, and effects on kill. A spread, a
  refresh or an explosion needs a second target or a kill: `score_dot` has one target that does not die.
* A skill without a hit as the main skill: this score takes it, the hit model still refuses most of them, so they are read through
  `dot_skills` (`modeled_declared`).
* `poison_effect_+%_vs_non_poisoned_enemies` and its chance form, `non_necrotic_poison_%_chance_to_reapply_on_expiry`, Aggravate of older
  Bleeding, against Heavy Stunned, pinned or jagged ground targets, Incision, corrupted blood, impale.
* Poison chance with a beast minion and during a flask effect, and bleeding chance with a beast minion (terms of 0x27977e0 and 0x27b6cd0).
  `your_ailments_deal_damage_faster_%_while_affected_by_malevolence` (one mod).
* `poison_chance_+%` reaches a build only through `Scenario.stats`: the two mods that hold it are Abyss mods (domain UNVEILED), which the gear
  snapshot and the coverage map leave out.
* Skill damage over time: the rows of `DotScore.unread` (above). `score_ailments` reads no row with a condition for it and names those it has.
* `score_ailments` does not read the stats of supports; it names them.
* A main or listed stat set with damage over time of its own and the no-damage flag is refused: the flag stops damage over time too (0x2705030).
* A skill that hits with both hands at once: the hit model has no rule for it. Area damage does not reach skill damage over time.
* The caps of counted rows: the hit model uses whole steps under the cap, the client the smaller of the cap and the product (4 percent each up to 50:
  48 or 50). Damage over time follows the client; the hit model is unchanged.
