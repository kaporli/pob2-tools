# Level and base values of granted and triggered skills (#313, opt-in)

A skill a node, an item or a gem grants has no gem of its own to level. `catalog.granted_skills` reads who grants what and what each
gem level needs; `combat.granted` resolves the level and hands it to the hit and timed models. Nothing in `client_score`, the hit
model or the pinned digests changes: a build scores as before unless a caller resolves a granted skill. Parent #80, #23. Prerequisite
for the Eclipse, Glory and Decay work.

## What is client data

| Item | Source |
|---|---|
| A node grants a gem | `PassiveSkills.GrantedSkill` (99 nodes) |
| An item modifier grants a gem | `ModGrantedSkills` (161) and `CharacterSkillDisplayMods` (7), with the stat ids of the modifier (`mod_stats`: the Conqueror trigger stat sits on the same modifier) |
| A base item grants a gem | `ItemInherentSkills` (113) |
| A gem's effects | `GemEffects.GrantedEffect` (role `primary`) and `AdditionalGrantedEffects` (role `additional`: the Herald's Dreamer's Wrath, 78 effects) |
| Player level each gem level needs | `ItemExperiencePerLevel` of the gem's `ItemExperienceType`: a running maximum; the last value holds beyond the table |
| Natural maximum of a gem | the number of `ItemExperiencePerLevel` rows of its type (20 for most) |
| Base values per level | `GrantedEffectStatSetsPerLevel` of every stat set of the effect: float stats (`BaseResolvedValues`), additional stats, `BaseMultiplier`, `SpellCritChance`, `AttackCritChance`; constants from `GrantedEffectStatSets` |
| Skill types of an effect | `ActiveSkills.ActiveSkillTypes` |
| Level stats of supports | the constant and per-level stats of support effects named in `SUPPORT_LEVEL` |

Snapshot `catalog.granted_skills/1`, Steam build 27491293, digest `8d2a588972c735fd23aa34a5bf6e5c4f41b8f1477dcf0604d7970098630bfe27`
(same on Python 3.10 and 3.12), 380 grants (all tier 0 gems), 1203 effects. Capture with
`python -m pob2opt.catalog.granted_skills --install <PoE2 Steam dir> --tools <client tools> [--out FILE]`; `load(snapshot)` checks the pin.
The classification of the level stats (`GLOBAL_LEVEL`, `SUPPORT_LEVEL`: which skill type each names) is engine vocabulary read off the
stat id; the snapshot checks every id exists in the client `Stats` table.

## What the client does not hold

* **The level an item states.** `ModGrantedSkills` has no level column, the stat text of such a modifier has no placeholder for one
  (the trigger stat of the Conqueror modifier reads "[Trigger] Engulf In Darkness on [Hit] with [Chaos] Skills"), and the base item's
  drop level (72 for the dagger base) does not give 19. The stated level ("Grants Skill: Level 19 Grasp of Darkness") is therefore an
  input, `source_level`. It is required for item-modifier grants and refused for node and base grants.
* **Support grants.** No support gem lists a granted skill: the only grants are nodes, item modifiers, base items and the additional
  effects of gems. 26 of the grants' effects are support effects (supports granted by unique items); they appear in `grants` and get
  levels like any gem.
* **Level stats of the build** are not stored in the snapshot: they come from the build's own nodes and items.

## The level (`combat.granted.resolve`)

1. Ceiling: node and base grants the natural maximum of the gem; an item-modifier grant the stated `source_level`.
2. Base level: the highest gem level at or below the ceiling whose player level requirement the character meets. A character who
   meets none is refused.
3. Bonus: the sum of the level stats of the build that name the skill by its types (`chaos_skill_gem_level_+` needs Chaos,
   `attack_skill_gem_level_+` Attack, `all_skill_gem_level_+` every skill, and the rest of `GLOBAL_LEVEL`), plus the level stats of
   the supports linked to it (`supported_chaos_skill_gem_level_+` needs Chaos). A level the client does not have is refused.
4. An `additional` effect takes the base level of the primary effect of its gem, and its own bonus by its own types.

`resolve(snapshot, source, character_level, source_level=None, stats=(), supports=())` returns one `GrantedSkill` per effect
(`effect_id, source, role, level, base_level, bonus, ceiling, limited_by, required_level, bonus_rows`). `stats` is
`combat.mana_model.raw_stats` of the build; `for_build(snapshot, scorer, build, source, ...)` reads it. `level_of` picks one effect.

## Exposure to the models

The hit and timed models are keyed by (effect id, level). `GrantedSkill.hit_request(**kw)` and `.timed_request(action, kind, **kw)`
build the replay requests at the resolved level, `.scored_build(build, supports=None)` a `Build` for the granted skill (so
`ClientScorer.score` runs it), and `.base_values(snapshot, part=1)` the base values of the level. The hit model's own gem level rows
(round 3, `SkillLevel`) still apply when the replay runs the request, so a caller that passes the resolved level (which already holds
the bonus) to a round 3 replay would count the same stats twice: pass `base_level` there, or resolve without `stats`.

### Coverage (character level 80; item grants at stated level 20)

| | Effects | With typed damage, cost and timing rows at the resolved level |
|---|---|---|
| Granted active effects, primary | 346 | 346 |
| Granted active effects, additional (Dreamer's Wrath and the like) | 78 | 1 |
| Support effects granted | 26 | not applicable |

The existing cost, timing and typed damage snapshots link only the primary effect of each gem, so the additional effects (Dreamer's
Wrath is one) have levels and base values here but no hit or timed row: a replay of one is refused as an unknown skill. Linking them
needs a new version of those snapshots and changes their pinned digests, so it is left out here.

## Oracle

`scripts/check_granted_skill_level_pob.py` (PoB 0.26.0 at 2e216b1 through `Pob2Engine`, test oracle only). Synthetic Monk builds of the
Acolyte of Chayula with node 34817 (Herald of the Dreamer) at character levels 60, 77, 78, 83, 84, 90 and 100, a dagger with the two
Conqueror lines ("Trigger Engulf In Darkness on Hit with Chaos Skills", "Grants Skill: Level 19 Grasp of Darkness") at 77, 78, 80,
84 and 90, node 63074 (+1 Chaos skills), "+2 Attack Skills" and "+1 all Skills" on an item. 25 of 25 counted rows agree, for the Herald and
its explosion skill (the Herald levels 14, 17, 18, 18, 19, 20, 20; Grasp 17, 18, 18, 19, 19). Chaos Mastery linked to the Herald: PoB
leaves the level at 18, the engine gives 19 (client text: "granting them an additional level"). The same stat of Fire Mastery raises
Fireball in PoB, so PoB does apply support level stats in general; why it does not for Chaos Mastery is unverified. Those two rows are
recorded, not counted. Evidence in `docs/evidence/P-313/`.

## Not modelled

* Stat requirements (Str, Dex, Int) of the gem, which PoB also applies to item-granted skills but not to node grants. The oracle build has
  no such limit.
* Supports with a condition on other supports (`supported_active_skill_gem_level_+_if_*_other_supports`).
* Gem levels of the build's own main skill: `Build.skill_level` stays the caller's.
