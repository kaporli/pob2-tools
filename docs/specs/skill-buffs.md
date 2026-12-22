# Skill buffs and persistent effects (#320, opt-in)

Buffs that skills grant to the player or put on enemies: Into the Breach (damage gained as extra Chaos), Heralds, persistent auras and
curses (Blasphemy, Withering Presence), banners (War Banner), and supports socketed in a buff skill that act on the buff (Direstrike).
The hit model is unchanged: `Build.buffs` becomes `HitRequest.buffs`, which `DamageReplay` adds to the rows, gain-as table and enemy it
already has. Default results and pinned digests are the same. Parent #80, #23. What remains is at the end.

Opt-in: `ClientScorer(..., buffs=<catalog.skill_buffs/1 snapshot>)` or `from_client(..., hashes={..., "buffs": DIGEST})`. The rule id gains
`+buffs`, the pins gain a `buffs` entry only then. A build with `Build.buffs` and no snapshot is refused. `Score.buffs` (left out of
`as_dict` when None) reports every statement read and not read.

## What is client data

| Item | Source |
|---|---|
| Which skills are buff skills, their types | `GrantedEffects` to `ActiveSkills.ActiveSkillTypes` (Buff, Aura, Herald, Banner, AppliesCurse) |
| A skill's stats at each gem level | `GrantedEffectStatSets` constants and `GrantedEffectStatSetsPerLevel` (additional and float stats) |
| Buff definitions of a skill | `BuffDefinitions` whose `Name` is the skill's name (listed in the report) |
| The words of a stat | English text of the skill's own description file, `gem_stat_descriptions.csd`, `meta_gem_stat_descriptions.csd`, `skill_stat_descriptions.csd` |
| Which supports fit a buff skill | the support's `AllowedActiveSkillTypes` and `ExcludedActiveSkillTypes` against the skill's types (postfix AND/OR/NOT, as the support catalog reads them) |
| Flames of Chayula: 7% per Purple Flame, up to 10 stacks, 8 s | `KeywordPopups` `PurpleFlamesOfChayula` and `FlamesOfChayula`, parsed, and checked against the skill's constant `breach_flame_chaos_addition_%` (a mismatch refuses the snapshot) |
| Curse effect lost to rarity: 15, 30, 50 percent | `KeywordPopups` `Curse` |
| Duration of a timed buff (War Banner 10 s; Despair 8 s at level 1 to 9 s at 18) | the skill's `base_skill_effect_duration` at its level |
| Flame spawn interval, colours, additional and duplicate chances, doubling; curse limit and level cap | the skill's level stats and the stats named in the lexicon file, `KeywordPopups` for the colours and the limit |

Engine vocabulary (`catalog/fixtures/stat_lexicon_buff.json`, the game's words): the buff phrases ("Aura grants", "Deal", "Curse inflicts"),
the ending "while a Supported Skill is active", and which stats size an aura (`aura_effect_+%`), a curse (`curse_effect_+%`, the Blasphemy
support's `support_blasphemy_curse_effect_+%_final`) or the Flames (`remnant_effect_+%`). The grammar that turns the rest of the sentence
into a row is the one of passives and supports (`catalog.client_stats.derive`).

## Model choices (for #135)

1. **A buff statement** is a stat of the skill, or of a support on it, whose client text starts with a buff phrase or ends with "while a
   Supported Skill is active". The phrase says who gets it: "Aura grants" and "Deal" the player, "Curse inflicts" the enemy. The ending is the
   uptime of the buff skill, not a condition of the hit (`uptime_source` on the row). Every other stat of the skill is listed as unread with
   its reason; nothing is guessed. Not read: Withered (Withering Presence applies it; the client text is 5% increased damage over time taken,
   and the hit model has no damage over time), Archmage and Berserk (their texts are not buff statements), Heralds' on-kill effects.
2. **Which skills a buff affects**: the row carries the tags and keywords of its client wording ("Attack" for "more Attack damage"), and the
   hit model's scope check applies them to the main skill. Gain-as of the Flames has no scope ("of damage"): every hit.
3. **Supports** apply to a buff skill when the client's allowed and excluded types admit the skill's types; a support that does not fit is
   refused. A support's own buff statement joins the buff (Direstrike II: 70% increased Attack Damage while on Low Life, row condition `while
   on Low Life`). Supports that size a buff (Remnant effect, curse effect) enter the magnitude.
4. **Magnitude.** Client text: an increase to "Buff Magnitudes" scales the values of the stats the buff applies (`KeywordPopups` BuffMagnitude),
   and the stat texts word it as "Aura Skills have X% increased Buff Magnitudes" (`aura_effect_+%`), the same for Banner Skills and for War Banner
   (`banner_aura_effect_+%`, `war_banner_aura_effect_+%`), "X% increased Curse Magnitudes" (`curse_effect_+%`) and "Supported Curses have X% more
   Magnitudes" (the Blasphemy support). Increases of one skill add; a more multiplies. Aura and banner rows: (100 + increases) / 100. Curse:
   (100 + curse effect increases) / 100, times each final effect, times the client's less curse effect of the declared enemy rarity
   (`Build.rarity`). Resistance taken off the enemy is subtracted before penetration and the cap, the way the Exposure state does.
   **Model choices, no client text found:** a scaled row is a whole percent and resistance taken off is a whole point, both rounded half up (the
   engine's rows are whole percents; the oracle agrees).
5. **Flames of Chayula.** Client text: Flames "have increased effect" with `remnant_effect_+%` ("Remnants you create have X% increased effect"), so
   the percent of one flame is 7 x (100 + remnant effect) / 100, with the effect from the skill's level stat, its supports and the build's nodes
   and mods; Purple Flames stack up to 10 for 8 s; "Effect and Duration of Flames on You is Doubled" (`breach_flame_effects_doubled`) doubles
   the percent and the duration. **Model choice, no client text found:** the percent of one flame is rounded down to a whole percent.
   The supply is from the client: the skill's spawn interval at its level (`breach_flame_spawn_rate_ms`, 1400 ms at level 1, 1230 at 18), times
   (1 + the additional remnant chance, `chance_%_to_create_additional_remnant`), times the purple share. The share is 1 with
   `can_only_spawn_purple_flame_of_chayula_remnants` (0 with the blue or red twin). **Model choice:** otherwise the client names three colours
   (Red, Blue, Purple) and gives no split, so the share is a third. Searched for a split: the stat sets of the skill and supports (the stats
   `maximum_number_of_purple_flames` and `breach_flame_*` appear in no other player skill; `AncientGiftsPlayer` holds `breach_flame_*` for
   Ancient Blooms), every stat description, `KeywordPopups`, `ClientStrings`, `Character.ot`. Engulf in Darkness remnants are Darkness
   remnants (the Flames popup lists Red, Blue and Purple only) and add nothing to the supply. A pickup that duplicates its result
   (`created_remnants_have_%_chance_to_duplicate_pick_up_results`) adds a stack with that chance. The mean stacks at full collection is
   supply x duration x (1 + duplicate chance), at most 10. The only declared input is `BuffSkill.collect`, the share of the supply the player
   collects, 0 to 1 (above 1 is refused): the stacks are then the capped Poisson count of `combat.uptime.distribution` and the score is the mean
   over the counts. Without `collect` all of the supply is collected and the stacks are the floor of the mean. `BuffSkill.stacks` is a declared
   count, at most 10, for tests and what-ifs. The gain joins the skill's gain-as table before increases.
6. **Uptime.** A persistent skill is on while it is active: always on unless `BuffSkill.uptime` (a declared share) is given. A timed buff
   (banner) with `BuffSkill.rate` (uses per second, declared) is on for the skill's client duration after each use: 1 - exp(-rate x
   duration). Buffs are independent; their joint states (at most `combat.uptime.MAX_STATES`) are scored by `score_uptime`, the mean is the
   weighted dps (`UptimeScore.buff_states`). The community score (`score`) has every buff on, as declared.
7. **Curse limit.** Client text: "By default a target can have one Curse on them at a time" (`KeywordPopups` Curse, parsed). The limit is that plus
   `number_of_additional_curses_allowed` from the build and its supports. At most that many curses apply: the ones named in `Build.curses`, else
   the strongest (the most resistance points taken off). A support with `curse_ignores_curse_limit` is exempt. The report lists the curses left
   out with the reason.
8. **Curse level cap and duration.** `skill_curses_cannot_apply_to_targets_above_level` is a stat of the curse's level (Despair: 20 at level 1, 52 at
   10, 78 at 17, 0 from 18). The stat has no text. **Model choice:** a cap above 0 is the highest enemy level the curse applies to and 0 is no cap.
   `Build.enemy_level` is declared and needed when the cap is above 0; a higher enemy level leaves the curse out. A curse's duration is its
   level's `base_skill_effect_duration` (Despair 8 s at level 1, 8.4 s at 10, 9 s at 18).
9. **Blasphemy.** A curse in Blasphemy carries the client's `SupportBlasphemyPlayer` (its final curse effect at the Blasphemy level, and
   `curse_apply_as_aura`): list it in `BuffSkill.supports`. Blasphemy's own Spirit reservation is not scored.
10. **Reservation** (Spirit) of buff skills is read by the opt-in Spirit model, not by the hit: `docs/specs/spirit-reservation.md` (#351).

## Result

`combat.buffs.resolve(snapshot, buffs, raw stats, rarity)` gives `Applied(rows, gain, enemy, report)`; rows have the shape of
`client_stats.rows` with source `buff:<skill>[:<support>]`, so they pass through the hit model's bucket and its coverage like any row.
`Score.buffs` carries the report: per skill its types, buff definitions, supports, the magnitude basis, every statement (read or unread, with
the reason), the Flames numbers, and the rows, gain and enemy points applied.

## Oracle

PoB 0.26.0 at 2e216b1 (oracle only; `scripts/check_skill_buffs_pob.py`, `docs/evidence/P09-BUFFS/`). 13 of 13 compared rows agree (2 engine-only
rows listed: the banner's attack speed and the Direstrike condition): Into the Breach at levels 1 and 18, with Remnant Resonance, with 5 and 10 stacks (percent gained as Chaos 70, 100, 50, 120);
War Banner (25% more Attack damage, 50% increased Accuracy; PoB has no attack speed row for the banner, the engine reads the client's 25%);
Despair alone, with Heightened Curse and with the Blasphemy support, on Normal and Unique enemies (47, 24, 59, 26, 13, 16 points); Direstrike II on
Withering Presence (70% increased Attack Damage). Agreement needs the rounding of choice 4 and 5 (PoB rounds scaled curse points to nearest and
floors the percent of one flame). `tests/unit/test_skill_buffs.py` states the expected values on synthetic tables and runs the buffs through the
scorer.

## Curse limit exemption (#368)

`curse_ignores_curse_limit` is an implicit stat of the support that carries it (Atziri's Allure) and a stat of one unique mod. It was not read from
either; now a curse with that support, or every curse of a build that wears the mod, is applied outside the curse limit. Other results are unchanged.

## What remains

* Withered, Herald on-kill effects, Archmage, Berserk, Attrition, Elemental Conflux and the other buff skills whose client text is not a buff
  statement: listed unread; each needs its own rule from the client text.
* Buffs on allies and minions. The player's defences and regeneration read the `buff:` rows with the opt-in aura effects
  (`docs/specs/aura-effects.md`, #351).
* Banner Glory (usage condition) and the rate of banner placements are declared inputs; the client gives the Glory cost (100) but not how often
  the player places. The colour split of the Flames is not in the client data searched (model choice 5).
* A buff skill's effect on the player of `Triggered` or `Meta` skills.
