# Level and base values of granted and triggered skills (#313, opt-in)

A skill a node, an item or a gem grants has no gem of its own to level. `catalog.granted_skills` reads who grants what, what each
gem level needs and which skills each level stat reaches; `combat.granted` resolves the level and hands it to the hit and timed
models. Nothing in the default scoring path changes: a build scores as before unless a caller resolves a granted skill, and every
old pinned digest is the same. Parent #80, #23. Prerequisite for the Eclipse, Glory and Decay work.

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
| Attribute requirements of a gem | `SkillGems.Strength/Dexterity/IntelligenceRequirementPercent` (above 0 means required) |
| Level stats of the build | classified below |
| Supports: where they fit and their level | `GrantedEffects.AllowedActiveSkillTypes` and `ExcludedActiveSkillTypes` (kept per support, with `GemEffects.SupportText`), the support's constant stats |

Snapshot `catalog.granted_skills/3` (adds `level` to mod grants, #339; the /2 digest was 8a926262bd1e8795ffbc9ff187c0719c137cddd44a95a0a00786df40aa3a555c), Steam build 27491293, digest `e6696a551809ae83a245d23aba9367c90673e15bc02a951dee9003ed9986640a`
(same on Python 3.10 and 3.12), 380 grants (all tier 0 gems), 1203 effects. Capture with
`python -m pob2opt.catalog.granted_skills --install <PoE2 Steam dir> --tools <client tools> [--out FILE]`; `load(snapshot)` checks the pin.

## Level stats are classified from the client, none is dropped

Every stat id that reads as a level modifier (`gem_level_+`, `skill_level_+` anywhere in the id, 99 ids in this build) gets exactly one class
(`catalog.granted_skills.classify_level_stats`, stored in `level_stats`):

| Class | How the client says it | Count | Treatment |
|---|---|---|---|
| `per_gem` | `SkillGems.GlobalSkillLevelStat` names the stat for a gem (Summon Skeleton, Raise Zombie, Temporal Chains, ...) | 8 | applies to the effects of those gems |
| `global` | the English text of the stat, "to Level of all [Fire] [Spell] Skills": each keyword is an `ActiveSkillType` id the skill must have; "all Skills" is every skill; "Skills with a [Strength] requirement" reads the gem's attribute requirement | 34 | applies to effects that satisfy every keyword |
| `support` | `supported_*`: the level a support gives the skill it supports | 11 | applied only when the support fits (below) |
| `conditional` | `supported_*_if_*_other_supports` | 3 | refused when met |
| `socketed` | `local_*`: the gems socketed in an item | 30 | listed in `skipped_rows`, not applied (a granted skill has no socket in that item) |
| `unclassified` | the text names no skill type or reads no other way: `curse_`, `totem_`, `trap_`, `elemental_`, `corrupted_`, `crossbow_`, `sword_`, `critical_support_`, `active_skill_level_+`, the jewel pair, `demon_form_` | 13 | a build carrying one is refused, with the reason (it is never ignored) |

The unclassified ones are the keywords with no `ActiveSkillType` of the same name (Totem, Trap, Curse, Elemental, Sword, Crossbow). A table
mapping them would be engine vocabulary, so they refuse until the client names the link. This replaces the earlier hand-written table.

## What the client does not hold: the level an item states

`ModGrantedSkills` has no level column. The item line is the client string `ItemDisplayGrantedSkill`, "Grants Skill: <underline>{Level {1}
{0}}", where `{1}` is a property of the item instance, so the level is the item's. Since #339 the mod's own value is used when the client has one (the six `level_x` trigger mods, value 1) and `source_level` overrides it or supplies it for the rest (73 "Grants Level {0} X Skill" mods hold a level and are not in ModGrantedSkills; 4 link to a gem by skill name, the rest stay open, see docs/specs/client-executable.md; the other mods state none). The base
item's drop level (72 for the dagger base) does not give 19. The same strings file says `SkillLevelFromGrantedSkill`: "This skill is from a
weapon and can only be upgraded by getting a new weapon", and `ItemDisplaySkillGemLevelIsCopyingGemLevelFromParent`: "Effect scaled with the
Level of the {0} Gem this is Socketed into" (a skill follows the level of its gem). Both are kept in `client_strings`.

## The level (`combat.granted.resolve`)

1. Ceiling: a node or base grant the natural maximum of the gem; an item-modifier grant the mod's level, or `source_level`.
2. Base level: the highest gem level at or below the ceiling whose player level requirement the character meets (a character who meets none
   is refused). The client does this in function 0x290bbe0 (the highest gem level up to the natural maximum whose
   player level is met), called for the inherent skills of a base item from 0xb19530. Its use for node grants was not found: an inference
   (`docs/specs/gem-levels.md`). It is on for node and base grants, which have no other source of a level, and off for item grants unless
   `item_gate=True` (the stated level then stands: Grasp of Darkness "Level 19" is 19 at character level 80, PoB clamps it to 18).
3. Bonus: the level stats of the build that reach the skill (`raw_stats` of its nodes and items), then the level stats of its supports.
4. The result must be a level the client has.

A support adds its level stat only when the client's type lists allow it: its `ExcludedActiveSkillTypes` must not match the skill's types and
its `AllowedActiveSkillTypes` must (postfix `OR`/`AND`/`NOT` expressions, `combat.support_eligibility.matches`). A support that does not fit refuses.

**Chaos Mastery** ("Supports [Chaos] Skills, granting them an additional level", allowed `Chaos`, excluded `SingleLevelSkill`, constant
`supported_chaos_skill_gem_level_+` 1) therefore gives the Herald (a Chaos skill) one level: 19 at character level 80, and the engine is right
by the client. PoB at 2e216b1 leaves the level at 18 for the Herald and for Ethereal Knives, while the same stat of Fire Mastery raises
Fireball from 15 to 16, so the oracle rows for Chaos Mastery are recorded and not counted (why PoB skips Chaos Mastery is unverified).

**Additional effects** (Dreamer's Wrath) have no level of their own: the level belongs to the gem, so they take the primary effect's level,
level stats and supports included. Justification: the client words the same rule for skills that follow their gem
(`ItemDisplaySkillGemLevelIsCopyingGemLevelFromParent`), and the stats are worded for gems ("all Herald Skill Gems"), so
`herald_skill_gem_level_+` reaches the explosion skill although its types lack `Herald`. The oracle agrees in all rows. Supports are
checked once, on the primary skill the gem is socketed to; they are not checked again on the additional effect.

## Exposure to the models

The hit and timed models are keyed by (effect id, level). `GrantedSkill.hit_request(**kw)` and `.timed_request(action, kind, **kw)` build the
replay requests at the resolved level, `.scored_build(build, supports=None)` a `Build` for the granted skill (so `ClientScorer.score` runs it),
and `.base_values(snapshot, part=1)` the base values of the level. Round 3 (`SkillLevel` rows) still adds its own gem level rows when the replay
runs a request: a caller that passes a level already holding the bonus to a round 3 replay counts those stats twice. Pass `base_level` there,
or resolve without `stats`.

## `gem_links2` and the /2 snapshots (Dreamer's Wrath and the other additional effects)

`chayula.p12_lineage.gem_links` lists the primary effect of each gem and stays as it is. `gem_links2` returns the same rows (each with
`role` "primary") plus one row (`role` "additional") per `GemEffects.AdditionalGrantedEffects` entry. The reader flag `--links2` of
`scripts/chayula_dat.mjs` adds that column (the other flags are unchanged). Built from it, opt-in, with their own pins:

| Snapshot | Capture | Digest (build 27491293) |
|---|---|---|
| `catalog.skill_costs/2` | `skill_costs.capture2` | `c97ed38f28df1168a92309d16ccf2c1ef082bf7dd1bbaca43020fb67d70ffbf2` |
| `catalog.skill_timing/2` | `skill_timing.capture2` | `9b47d24521da8714b3d6fb3107898e9e51340df0a37a7c7c800b5006e928968e` |
| `catalog.action_profiles/2` | `action_profiles.capture2` | `44b7d9bec44a4126a43be8ca458904ec7aa1c5b6addb95452ffce9c85916bb0d` |
| `catalog.typed_damage/4` (typed damage /3 with the additional effects) | `typed_v3.capture(..., links2=True)` | `1d0fbf62632f89b3746ad32f782626987a29601a02167021b8b423825c8ec758` |
| `catalog.skill_conversions/3` (rows of /2 for the additional effects) | `skill_conversions.capture(..., links2=True)` | `e03249d4c8c4a4c9b2cf35ff152e83d6a6a6cdfaa5dc68b902c4c359966bddf8` |

The typed damage snapshot is /4 and not /2 because `typed_damage/2` already exists (the stat sets snapshot). The replay accepts the /2 costs,
timing and profile snapshots and /4 damage like their /1 and /3 forms; `typed_damage/4` with passives or gear needs conversions /3 (a /2
conversions snapshot has no rows for the additional effects and would skip their conversions silently), and conversions /3 goes with
/4 only. `client_score.from_client(..., links2=True)` takes them (the hashes passed are those of the /2 snapshots).

### Coverage (character level 80; item grants at stated level 20)

| | Effects | With cost, timing, profile and typed damage rows at the resolved level |
|---|---|---|
| Granted active effects, primary | 346 | 346 |
| Granted active effects, additional | 78 | 78 (1 of 78 before) |
| Support effects granted | 26 | not applicable |

The rows exist; whether the hit model scores an effect is a separate question that its own rules answer. `scripts/check_additional_effect_replay.py`
scores each of the 78 additional effects as a one-skill Monk build (bare-handed and with one weapon of each class): **0 of 78 score**, with the
model's own reasons: 35 "no direct hit tag" (the client gives them no `Hit` type; Dreamer's Wrath is one: `Attack Chaos NonWeaponAttack
Triggerable`), 28 "missing weapon or unsupported requirement" (weapon requirements such as `Any Martial Weapon` are outside the model),
9 "missing payment components", 5 "no resolved spell damage", 1 skill damage conversion refused. Dreamer's Wrath has rows but is refused by the hit model (no `Hit` type, triggered); scoring it belongs to the trigger work (#329) and the DoT work (#315, #328), not here. So Dreamer's Wrath now has its cost, timing,
profile and typed damage rows at every level and reaches the hit model, which refuses it by its own rule (and the timed model refuses a
`Triggerable` skill by design: "requires a manual gem without special timing"). The replay of an additional effect through the whole-build
score is shown by a fixture in `tests/unit/test_gem_links2.py` (the same hit as the /1 snapshots give), and the client facts (rows present,
the refusal is the hit tag rule and not "unknown skill") by an opt-in test (`POB2_CLIENT_INSTALL`, `POB2_CLIENT_TOOLS`). The explosion damage of
the Herald is its second stat set (`part=2`), which has no damage evidence in the client (`stat set part: no damage evidence`); it is Decay
based. Dreamer's Wrath is scored by the opt-in `ClientScorer.score_dreamers_wrath` (#338, `docs/specs/dreamers-wrath.md`), at the level this
document resolves.

## Oracle

`scripts/check_granted_skill_level_pob.py` (PoB 0.26.0 at 2e216b1 through `Pob2Engine`, test oracle only; the item-gate clamp is on there).
Synthetic Monk builds of the Acolyte of Chayula with node 34817 (Herald of the Dreamer) at character levels 60, 77, 78, 83, 84, 90 and 100, a
dagger with the two Conqueror lines at 77, 78, 80, 84 and 90 (stated level 19), node 63074 (+1 Chaos skills), and items with +2 Attack, +1 all,
+1 Herald (gems), +1 Fire (no effect) and +1 Projectile (no effect). 31 of 31 counted rows agree, on the Herald and its explosion skill.
Two Chaos Mastery rows are recorded, not counted. Evidence in `docs/evidence/P-313/`.

## Not modelled

* Stat requirements (Str, Dex, Int) of the gem, which PoB also applies to item-granted skills but not to node grants.
* Supports that depend on other supports; `unclassified` level stats; `AddedActiveSkillTypes` of a support.
* Gem levels of the build's own main skill: `Build.skill_level` stays the caller's.
