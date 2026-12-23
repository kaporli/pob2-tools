# Armour Break, Exposure and other enemy debuffs (#378, opt-in)

`ClientScorer.score_debuffs(build, enemy, Scenario)` scores a build with the debuffs its hits put on the enemy. It needs the
`catalog.debuffs/1` snapshot (`from_client(hashes={"debuffs": ...})`). Without it nothing changes; `score` never reads it.

* `catalog/debuffs.py`: the snapshot (popup numbers, rarity modifiers, skill and support stats) and the vocabulary (stat, role, scope).
* `combat/debuffs.py`: the debuffs, their uptimes and the enemy each joint state leaves.
* `evaluation/debuff_score.py`: one hit-model score per joint state, weighted by its probability, and the weakened enemy in the survival.

`Scenario` holds what neither build nor client states: the enemy rarity (default: the build's), extra stat rows, and the conditions
`boosted` and `enemy_in_presence`.

RVAs are of the executable of Steam build 27491293 (method: `client-executable.md`). Text sources are `KeywordPopups` rows.

## Client rules

| Rule | Value | Source |
|---|---|---|
| Fully Broken Armour | no armour, 25% increased Physical damage taken from hits, 15 s | popup ArmourBreak, GameConstants `BaseBrokenArmourDurationMs` |
| Armour Break against rarity | x3 normal, x2 magic, x1 rare and unique | popup, `Character.ot` `object_inherent_armour_break_amount_+%_final_against_*` |
| Flat break of a hit | round(sum x (1 + increased) x more), half away from zero, both factors at least 0 | 0x27fd510 (attack), 0x27fd290 (spell), factors 0x27fd040, 0x27fd140 |
| Flat break of a crit | the same factors, rounded on its own, added to the hit's | 0x27fde90 |
| Category of a support | one support of a category per skill | popup SupportGemCategory, `SupportGems.Family` |
| Cost of a support | its cost multiplier multiplies the skill's cost | `GrantedEffectsPerLevel.CostMultiplier` |
| Resistance the hit treats as x% | replaces the enemy's; goes before "ignore"; neither is penetrated further | 0x2806430 and its hand variants |
| Percent of damage as Armour Break | the percents are summed per damage type | 0x27de0c0 |
| Remaining armour | max(0, armour - broken) | 0x272d0b9 to 0x272d150 |
| Break duration | base x (1 + sum of increased); the client's own code does this for the skills whose duration is that of Sundered Armour, the enemy's debuff is timed by the server | 0x272e9a0 |
| Sundered Armour | a further 25% increased Physical damage taken, same duration, refreshed when applied | popup SunderedArmour, GameConstants |
| Broken, sundered and other damage taken | added together | 0x27729d7 to 0x2772a51 |
| Physical damage reduction | min(cap, additional + A / (A + 10 D)), then minus a penalty | 0x2b94cd0; every caller found passes a penalty of 0 |
| Exposure | -30 elemental resistances, 4 s; less effect on magic 15%, rare 30%, unique 50% | popup Exposure, mods MonsterMagic14, MonsterRare16, MonsterUnique14 |
| Fire Exposure and Elemental Exposure | both are subtracted from the sum of the resistance; all of them whole numbers | 0x271f680 |
| Final resistance | floor -200, then the maximum | 0x271f8f0 (floor at 0x271fa78) |
| Chance to treat resistances as negated | a chance per hit | 0x272ddb0; no function that applies the negation was found |
| Intimidate | 10% increased damage taken, 10% reduced damage dealt, 4 s | popup; effect stats added at 0x27cb8c0 |
| Blind | 20% less accuracy and evasion, 4 s | popup; effect 0x2709280 |
| Maim | 15% reduced evasion, 30% slower movement, 4 s | popup; chance 0x27ce000 |
| Hinder | 30% slower movement, 4 s | popup |
| Crushed | 15% less Physical Damage Reduction (additive, can go below 0), 4 s | popup |
| Chance to Blind | weapon, global and attack chances are added; the chance on a crit is a stat of its own | 0x276cc00, 0x27c0380 |
| Chance to Crush, chance of Fire, Cold or Lightning Exposure | sums, one per element | 0x27dac00, 0x276ce30, 0x276cfd0, 0x276d170 |
| Enemies in Presence are Blinded | an aura of the Presence radius | 0x2753b10 |
| Same debuff twice | does not stack, the strongest applies | popup Debuff |

## Model choices

The client does not state these; each is one reading and is named here so that it can be replaced.

1. **Steady cycle.** Hits break the armour from full to 0, it is Fully Broken for its duration, then it is whole again. A hit does not
   refresh a Fully Broken state. The buff row has MergeMode 2, and no client table names what that number means.
2. **Armour while it breaks.** Each hit of the fill meets the armour left by the hits before it (the expected break per hit, crits
   included). The physical reduction is averaged over those values, not computed from an average armour. A fill over 64 hits is averaged
   in 64 equal parts, which keeps its mean; over 20,000 hits the armour counts as never broken.
3. **At least one hit.** An enemy without armour takes one hit to be Fully Broken.
4. **"Damage dealt"** in a percent Armour Break is the damage after the enemy's mitigation: the client writes "Pre-mitigation" where it
   means the other (popup BrokenStance). That enemy has the penetration of the hit and of its supports, and the Exposure, Intimidate,
   Crushed, negated resistance and Smelting damage taken of the build, each at its uptime. Rows that need a state ("against Blinded
   Enemies") are not in this damage, and Exposure applied by the break itself counts as over before the next fill. The increased, more and rarity factors multiply this part too; the executable shows them only on
   the flat part.
5. **Independent debuffs.** The uptime of each debuff is computed on its own (`combat.uptime.streams_uptime`, a roll per landing hit) and
   the states are combined as independent. Several chances for one debuff are separate rolls.
6. **Sunder** is applied by the hits that land while the armour is broken: its share of that window is 1 - (1 - e^-x) / x, x the expected
   applications in it.
7. **Smelting support** ("up to 20%"): counted at its cap in the steady state.
8. **Extra exposure points** are added before the rarity and effect modifiers. The result is a whole point, as every term the client adds
   up; rounding half up is the engine's convention for resistance taken off an enemy (`combat/buffs.py`). **Unverified:** the client
   function that scales and rounds an Exposure was not found.
9. **Blind and Intimidate** lower the enemy's accuracy and damage in the survival model: the loss rates of the states are averaged.
   Intimidate on block takes the community block rate, or the blocks of `score_block` when `Scenario.block` holds its scenario (`block.md`).
10. **Evasion debuffs** multiply (Blind is "less", Maim "reduced", and no other evasion modifier of the enemy is known).
11. **Effect stats** ("increased effect of Fully Broken Armour and Sundered Armour", "Exposure Effect") multiply the debuff's number. No client
   function loads either stat by name (`exe-stats.json`), so the form is read from the text.
12. **Negated resistances** (a chance per hit): the final resistance, after every change (Exposure, curses, buffs), the floor and the
   maximum, changes sign; the maximum holds again (-80 counts as +75); then penetration applies. A treated or ignored resistance stays
   as it is. The client states the chance only, so the order and the maximum are choices.
13. **`armour_break_+%_on_critical_strikes`** is added to the increased Armour Break of critical hits, flat and percent. **Unverified:** no
   client function reads the stat (`exe-stats.json`), so the form comes from its text.
14. **Supports read here** (`snapshot.json`, `supports`) leave the hit model's list. Their cost multiplier stays: every state is scored with
   it (`Build.cost_pct`), and `DebuffScore.cost` reports the cost of a use and, with `mana=True`, the mana report. `community` is without
   these supports and their cost. No score limits dps by mana. The first Fire, Cold and Lightning Penetration supports have an effect but
   no gem in this client: they are scored when a build lists them, in no category.

## What the score refuses

Builds with several hands; hits that consume Fully Broken Armour; a build that also declares Fully Broken, Exposure or Intimidate as an enemy
state, or one of the wordings the states give ("against Enemies with Fully Broken Armour", ...) as a condition or count; more than 1024
joint states; a support read here on a skill that takes no supports or whose types do not allow it, or at a level the client lacks; two
supports of one category, when the category holds a support read here.

## Coverage claims

`combat.debuffs.claims` is what the map counts as modeled: a number `score_debuffs` consumes for any skill that hits. `round3_claims` are the
penetration stats of nodes and items: `score` with round 3 consumes them, this model does not read them. `partial_claims` holds the reason of each partial: attack only, spell only, stats of one weapon, Hinder (movement only),
damage taken of the player. `scripts/check_debuffs_score.py` checks on the real client that every claimed stat moves the score.

## Not modelled

Crushing Blow and Break or Crush on Heavy Stun, consumers of Fully Broken Armour, exposure on ignite, shock, freeze or from ground effects,
breaks that need a Final Strike, a Parried or a Pinned enemy, Debilitate, Withered, Sunder on Knockback, movement speed, and Armour Break of the
player's own armour (the client holds no break amount of a monster). Overwhelm: `physical_reduction` has no penalty term. The client's stats for
it (`enemy_phys_reduction_%_penalty_vs_hit`, its weapon forms, `*_overwhelm_%_*`) are not read; no unit of the coverage map holds one. Daze belongs to `score_stun`.

The supports Breachlord's Rift, Brittle Armour, Meginord's Pride and Uul-Netol's Embrace hold a stat of the vocabulary beside one no model reads:
the hit model refuses them. `enemies_in_presence_are_blinded_by_the_wendigo` (one unique) is not read either.
