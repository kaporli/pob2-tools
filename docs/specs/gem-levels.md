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
| Level = clamp(clamp(gem level + support bonus) + build bonus), each clamp to 1 .. cap. The client never refuses a level | 0x290a980, 0x290c650, 0x290c710, 0x290adc0 |
| Cap = last level of the unbroken run of `GrantedEffectsPerLevel` levels upward from the natural maximum (40 for most gems) | 0x290a270 |
| An effect whose unnamed `GrantedEffects` column 37 is above 1 (86 effects, all 40) runs at min(40, final level of the gem it is socketed with) | 0x290ab70 |
| Quality = the gem's + `all_skill_gem_quality_+` (not for a support) + the supports' `supported_active_skill_gem_quality_%`. A stat is worth trunc(permille x quality / 1000) | 0x290b7b0, 0x290b1d0 |
| The alternate quality stats count when `ascendancy_gemling_enable_thaumaturgy_quality_stats` is set | 0x290b1d0 |
| Copies of one lineage support over all skills: at most 1 + max(0, `lineage_support_gem_limit_+`); six support positions per gem | 0x213dc10 (stat at 0x213e6e1) |
| Coloured supports: at least 5 for the maximum resistance stats, at least 10 for Life | 0x271dc4a, 0x2645c49 |
| Level of a gem with no level of its own: the highest level up to the natural maximum whose player level requirement (`ItemExperiencePerLevel`) is met | 0x290bbe0; used for the inherent skills of a base item in 0xb19530 |

## What the score does

1. Reads the level stats of nodes, items and jewels (`ClientScorer.raw_stats`) by stat id and the level stats of the supports.
2. Resolves the main skill, every `Build.buffs` skill and every `Build.reservations` skill, and the level of the supports that copy theirs.
3. Hands the resolved build to the ordinary models with `Build.level_final`, so the round 3 level rows are not added a second time.
4. Supports that carry only level and quality stats leave the hit request: they are read here. A level support whose type lists do not fit the
   skill refuses, and so does a lineage support socketed too often.
5. Quality stats the hit model has a row for (attack, cast and skill speed, more damage) and cooldown recovery change the score; the others are
   listed in `skipped` with their id.
6. Coloured support counts set the condition words and counts of the lexicon rows ("if you have at least 5 Red Support Gems Socketed", "per
   Connected Red Support Gem"). Connected is client text (`KeywordPopups` ConnectedGem): socketed in the skill, or both in one meta gem.
7. A totem, ballista or trap skill goes through `score_deployed` (needs the deployables snapshot).

Declared (`combat.gem_levels.Inputs`): gem quality, corrupted gems, the source of a granted main skill (`node/`, `base/`, `mod/`), the level of a
mod grant the client states no level for, coloured supports of skills the record does not list.

## Model choices

| Choice | Why |
|---|---|
| A node's grant follows the player level like a base item's | the function that does it for base items is client code; its use for nodes was not found, so this is an inference |
| A gem below its own requirement gets level 1 | the client returns the gem's lowest usable level there; that it is 1 for every gem was not checked |
| A quality stat with an empty stat set list applies to every set | the lists name set positions; an empty list has no other reading, not traced in the code |
| `skill_level` of the build is the gem's level with its own +1 (`local_gem_level_+`) included | the client adds an item field of the gem there; which stat fills it was not traced |

## Difference with the other level readers

`combat.granted` and the round 3 rows scope a level stat by `ActiveSkillTypes`; the client scopes it by gem tags. Some gems have the tags and lack
the types (`docs/evidence/GEM-LEVELS/scope.json`): 40 of 134 for projectile, 31 of 335 for attack. The other way round happens for one stat: 23 gems
have the Bow type, but no gem has the bow tag, so `bow_skill_gem_level_+` reaches nothing. Round 3
also gives `strength_`, `dexterity_` and `intelligence_skill_gem_level_+` to every skill, without the requirement. Their defaults are unchanged here.

## Open

- Quality stats with no consumer (most of them), and quality of buff, reservation and support gems.
- The family rule of supports (two supports of one family) and `num_additional_skill_slots`: the check was not found in the code.
- The meta gem half of "Connected".
- `local_socketed_*`, `local_display_socketed_gems_*` and `local_display_grants_*`: stats of gems socketed in items. No record says yet that they are dead.
- The cost multiplier of Dialla's Desire (90%) is not charged by the opt-in mana report.
