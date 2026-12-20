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
| Duration of a timed buff (War Banner 10 s, Despair 9 s) | the skill's `base_skill_effect_duration` at its level |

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
4. **Magnitude.** Aura and banner rows: (100 + aura effect increases) / 100. Curse: (100 + curse effect increases) / 100, times each final
   effect (Blasphemy support at its level), times the client's rarity reduction of the declared enemy rarity (Normal, Magic, Rare, Unique;
   `Build.rarity`). A scaled row is a whole percent (rounded half up). Resistance taken off the enemy is a whole point (rounded half up)
   and is subtracted before penetration and the cap, the way the Exposure state does. The client does not state the rounding; the oracle
   below does.
5. **Flames of Chayula.** The percent of one flame is floor(7 x (100 + remnant effect) / 100) whole percent (the skill's own level stat, its
   supports, and the build's nodes and mods); the gain is that times the stacks held; it joins the skill's gain-as table before increases.
   Stacks are an action of the player. They are declared (`BuffSkill.stacks`) or, when not, the client maximum (10), labelled "client maximum
   (assumed)". Or a pickup rate is declared (`BuffSkill.rate`): the count is the capped Poisson count of `combat.uptime.distribution` over the
   client's 8 s ("independent" or "shared" expiry), and the score is the mean over the counts.
6. **Uptime.** A persistent skill is on while it is active: always on unless `BuffSkill.uptime` (a declared share) is given. A timed buff
   (banner) with `BuffSkill.rate` (uses per second, declared) is on for the skill's client duration after each use: 1 - exp(-rate x
   duration). Buffs are independent; their joint states (at most `combat.uptime.MAX_STATES`) are scored by `score_uptime`, the mean is the
   weighted dps (`UptimeScore.buff_states`). The community score (`score`) has every buff on, as declared.
7. **Blasphemy.** A curse in Blasphemy carries the client's `SupportBlasphemyPlayer` (its final curse effect at the Blasphemy level, and
   `curse_apply_as_aura`): list it in `BuffSkill.supports`. Blasphemy's own Spirit reservation is not scored.
8. **Reservation** (Spirit) of buff skills is not read; Spirit is outside the hit.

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

## What remains

* Withered, Herald on-kill effects, Archmage, Berserk, Attrition, Elemental Conflux and the other buff skills whose client text is not a buff
  statement: listed unread; each needs its own rule from the client text.
* Buffs on allies, minions, and the player's defences (the rows are read, the defences do not consume `buff:` rows).
* Banner Glory (usage condition) and the rate of Flame pickups are declared inputs; the client gives the Glory cost (100) and the Flame spawn
  interval (`breach_flame_spawn_rate_ms`) but not how often the player collects or places.
* A buff skill's effect on the player of `Triggered` or `Meta` skills.
