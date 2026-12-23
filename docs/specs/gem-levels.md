# Gem levels, gem quality and supports (#373, opt-in)

`ClientScorer.score_gems(build, enemy, inputs)` scores a build with its gems at the level and quality the client gives them. Snapshot
`catalog.gem_levels/1`, rules `combat.gem_levels` (`gem-levels/1`), score `evaluation.gem_score`. Nothing in the default scoring changes.
`evaluation.gem_score.resolve(scorer, build, inputs)` returns the resolved build alone, for the other `score_*` methods.

## Rules (executable of Steam build 27491293)

Own words; RVAs are functions. Stat indices are `Stats` data row + 1.

| Rule | Function |
|---|---|
| Build bonus of a gem: none for a support gem (`SkillGems.GemType` 1). Else the sum of the gem's own stat (`GlobalSkillLevelStat`), `all_skill_gem_level_+`, the unique jewel pair when `SkillGemsForUniqueStat[skill]` lists the gem, `elemental_skill_gem_level_+` once for a fire, cold or lightning tag, `corrupted_skill_gem_level_+` for a corrupted gem, for a spell the spell level stat of each tag and `corrupted_spell_skill_gem_level_+` when corrupted, and the level stat of each tag | 0x290d420; tag test 0x290def0 |
| Tags are `GemEffects.GemTags`. Three stat columns of `GemTags` (offsets 0x10, 0x20, 0x30): level of spells with the tag, level of all skills with the tag, level a support gives a skill with the tag. The pinned schema names them `LocalLevelStat`, `LocalQualityStat` and `GlobalSpellLevelStat`; the content and the readers say otherwise | 0x290d420, 0x290c760 |
| Support bonus: over the different supports that apply to the gem or to an effect it carries, `supported_active_skill_gem_level_+` always; a tag's `supported_*` stat when the gem has the tag; the three `_if_no_other`, `_if_one_other`, `_if_two_other` stats when exactly 1, 2, 3 supports that are not meta gems apply. Support quality stats count the same way | 0x290c760 |
| Level = clamp(clamp(gem level + support bonus) + build bonus), each clamp to 1 .. cap. The client never refuses a level | 0x290a980, 0x290adc0, 0x290c710 |
| A second reader adds the gem level and both bonuses in one sum and clamps once. It differs only when the inner clamp binds; the score uses the row above, which picks the effect's level row | 0x290c650 |
| Cap = last level of the unbroken run of `GrantedEffectsPerLevel` levels upward from the natural maximum (40 for most gems), one below the natural maximum when that level has no row. A gem that carries more effects takes the lowest cap of all of them (`SummonMetaTotemBallistaPlayer`: 40 itself, its carried support 1, so 1). A support gem: 1 | 0x290a270, called in 0x29097d0 |
| An effect whose unnamed `GrantedEffects` column 37 is above 1 (86 effects, all 40) runs at min(40, final level of the gem it is socketed with) | 0x290ab70 |
| Quality = the gem's + `all_skill_gem_quality_+` (not for a support) + the supports' `supported_active_skill_gem_quality_%`. A stat is worth trunc(permille x quality / 1000) | 0x290b7b0, 0x290b1d0 |
| The alternate quality stats count when `ascendancy_gemling_enable_thaumaturgy_quality_stats` is set | 0x290b1d0 |
| Copies of one lineage support over all skills: at most 1 + max(0, `lineage_support_gem_limit_+`); six support positions per gem | 0x213dc10 (stat at 0x213e6e1) |
| Two supports of one skill may not be the same SupportGems row and may not share a Family entry; lineage supports too. Replacing a support in its own position by one of the same family with a higher value at SkillGems offset 0xcb is allowed (no effect on a finished build) | 0x213dc10; `combat/support_families.py`, also used by the damage matrix, debuff, damage over time, curse and minion scores (the last three know no families: only the repeated support) |
| A support listed twice in one skill counts once in the client's level sum (0x290c760). The client marks the gem with an error (`ItemErrorDuplicateSupportGemInSkill`) when two of its six positions hold the same base item, also for the 15 rows without a family; the score refuses it | 0x290c760; test 0xb9a3f0, text 0xba7d00 |
| The 24 supports with SupportGems `_col8` set: one copy over all skills | 0x213dc10 (byte at row offset 0x5d) |
| Supports tagged `runeforged`: at most the `KalguuranSupportGemLimitPerLevel` count of the character level (1 at level 1, 6 at 80). A lineage support counts, but socketing one skips the test, so a build that sockets it last is accepted: the score leaves it out | 0x213dc10, table read in 0x2b60850 |
| Skill gem slots: nine, and one more per `num_additional_skill_slots`, clamped to 0 .. 3 | slot test 0x22a49a0, stat read in 0x22a35b0 |
| A skill gem inside a meta gem takes one of its six positions; a meta gem takes no other meta gem. At most `GemEffects` `_col14` skill gems (offset 0x8a; below zero: no limit of its own) | 0x213dc10 |
| Coloured supports: at least 5 for the maximum resistance stats, at least 10 for Life | 0x271dc4a, 0x2645c49 |
| Level of a gem with no level of its own: the highest level up to the natural maximum whose player level requirement (`ItemExperiencePerLevel`) is met. At or below the gem's own requirement: the level for that requirement (`HeraldOfChayulaPlayer` at character level 11 or lower: 4) | 0x290bbe0, the fallback level is set in 0x29097d0; used for the inherent skills of a base item in 0xb19530 |

## What the score does

1. Reads the level stats of nodes, items and jewels (`ClientScorer.raw_stats`) by stat id, those of socketed runes and soul cores
   (`catalog.gear.item_modifiers`, needs the socketables snapshot; `raw_stats` does not list them) and the level stats of the supports.
2. Resolves the main skill, every `Build.buffs` skill and every `Build.reservations` skill, and the level of the supports that copy theirs.
3. Hands the resolved build to the ordinary models with `Build.level_final`, so the round 3 level rows are not added a second time.
4. Supports that carry only level and quality stats leave the hit request: they are read here. A level support whose type lists do not fit the
   skill refuses, and so do a lineage support socketed too often and more skill gems than slots. Skills the worn items and nodes grant
   take no slot. A meta gem takes one slot; a skill takes none when `Inputs.inside` says which meta gem it sits in.
5. Quality stats the hit model has a row for (attack, cast and skill speed, more damage) and cooldown recovery change the score; the others are
   listed in `skipped` with their id.
6. Coloured support counts set the condition words and counts of the lexicon rows ("if you have at least 5 Red Support Gems Socketed", "per
   Connected Red Support Gem"). Connected is client text (`KeywordPopups` ConnectedGem): socketed in the skill, or both in one meta gem.
7. A totem, ballista or trap skill goes through `score_deployed` (needs the deployables snapshot).

Declared (`combat.gem_levels.Inputs`): gem quality, corrupted gems, the source of a granted main skill (`node/`, `base/`, `mod/`), the level of a
mod grant the client states no level for, coloured supports of skills the record does not list, the meta gem a skill
sits in (`inside`), the skill a worn item grants when its base lists several (`granted_effects`).

## Model choices

| Choice | Why |
|---|---|
| A node's grant follows the player level like a base item's | the function that does it for base items is client code; its use for nodes was not found, so this is an inference |
| The supports read here carry no drawback the score hides: nine of the ten leave the cost at 100%, `SupportDiallasDesirePlayer` lowers it to 90%. That 10% is not credited | `GrantedEffectsPerLevel.CostMultiplier` |
| A quality stat with an empty stat set list applies to every set | the lists name set positions; an empty list has no other reading, not traced in the code |
| The main skill, every buff skill and every reservation of the build record takes one skill slot, unless a worn item or an allocated node grants it | the nine slots and the clamp are code; what fills a slot is read from the build record |
| A meta gem takes one skill slot | the slot test does not look at the gem type |
| A base item that lists several skills (`FourAmuletB1a` 42, `FourAmuletB1b` 9, `FourAmuletB1c` 7) grants the one the caller names, and frees no slot while none is named | not determined from the client. Three functions reach `ItemInherentSkills` (0x187d500, 0x21cba80, 0xb19530); the last two walk the whole list and none picks one. No stat or text id about it was found |
| `skill_level` of the build is the gem's level with its own +1 (`local_gem_level_+`) included | the client adds an item field of the gem there; which stat fills it was not traced |

## Difference with the other level readers

`combat.granted` and the round 3 rows scope a level stat by `ActiveSkillTypes`; the client scopes it by gem tags. Some gems have the tags and lack
the types (`docs/evidence/GEM-LEVELS/scope.json`): 40 of 134 for projectile, 31 of 335 for attack. The other way round happens for one stat: 23 gems
have the Bow type, but no gem has the bow tag, so `bow_skill_gem_level_+` reaches nothing. Round 3
also gives `strength_`, `dexterity_` and `intelligence_skill_gem_level_+` to every skill, without the requirement. Their defaults are unchanged here.
Example: `EscapeShotPlayer` has the projectile gem tag but not the Projectile type, so an amulet with +1 to projectile skills adds 1 in
`score_gems` and 0 in `score()`. This difference was there before and is listed in #388.

`score_gems` refuses a build whose level already holds these stats (`Build.level_final`, or `GrantedSkill.scored_build`).

## Open

- Quality stats with no consumer (most of them), and quality of buff, reservation and support gems.
- The meta gem half of "Connected".
- `SupportEshsProwess` has a lightning level stat beside other stats. The level is read, but the support itself was not scored: not claimed.
- The three skill slots after the extra ones (12 to 14) hang on something else the actor has (0x22a49a0); not traced, not counted.
- Stats of gems socketed in items. Stat index, by id: `local_display_socketed_gems*` 182 ids without a code reference and 1 in a data array only;
  `local_display_grants*` 79 without a reference; `local_socketed_*` 50 without a reference and 2 with one (`local_socketed_items_effect_+%`,
  `local_socketed_augments_have_no_effect`, which are about runes). No reference by id is not proof that they do nothing: they stay missing.
- The unique jewel pair is resolved, but only unique jewels carry it and `catalog.jewels` refuses unique jewels: partial.
- Level stats on conqueror modifiers (warcry, wind): that modifier domain is not in the gear index.
- The cost multiplier of Dialla's Desire (90%) is not charged by the opt-in mana report.
