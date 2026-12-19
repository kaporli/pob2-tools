# Stat templates from client data (#246)

The engine takes its data and rules from the game client. PoB is a development reference and a test oracle only:
nothing shipped or committed is derived from PoB's parse.

## What the client provides

`python -m pob2opt.catalog.client_stats --install $game --tools $tools --out client_stats.json` (reader flag `--stats`
in `scripts/chayula_dat.mjs`; the other flags are unchanged). Build 27491293, schema pinned.

* `Stats` (30151 rows): `Id`, `IsLocal`, `IsWeaponLocal`, `Semantic` (1 PERCENT, 2 OVERRIDE_VALUE, 3 VALUE, 4 FLAG,
  5 OVERRIDE_PERCENT, 6 PERMYRIAD, 7 OVERRIDE_PERMYRIAD), `IsVirtual`, `Category` (PassiveSkillStatCategories, 20 rows),
  `IsScalable`, `ContextFlags` and `DotFlag` (rows into `VirtualStatContextFlags`, 42 rows).
  `Semantic` does not decide the kind: `attack_damage_+%` is VALUE, the resistance stats are PERCENT, crit damage bonus
  is VALUE with text "increased". `ContextFlags` are set on virtual stats only, not on passive stats (empty for
  `axe_damage_+%`, `attack_damage_+%`), so they give no hit tags.
* Stat description files are readable: `data/statdescriptions/*.csd` (UTF-16, 847 files incl. `stat_descriptions`
  1.9 MB of English text, `passive_skill_stat_descriptions`, `advanced_mod_stat_descriptions`, aura and variant files, per
  skill files). Each entry gives the stat ids, conditions on the value and the game's text with handlers
  (`negate 1`, unit conversions): "{0}% increased [Attack] Damage with Bows". The reader keeps the English text of
  the first three files. 11879 stats have a description; 1951 of the 2522 tree stats appear in the descriptions.

## Parser and derivation (#261)

* `catalog/stat_text.py` parses `.csd` entries: stat ids, one variant per line with a value condition per stat
  (`#`, `N`, `N|#`, `#|N`, `N|M`, `!N`), the format string with placeholders (`{0}`, `{0:+d}`, `{}`) and handlers
  (`negate`, `per_minute_to_per_second`, `milliseconds_to_seconds`, `divide_by_*`, `double`, ...). Handlers give a display
  scale (a fraction, kept as `scale`; the value stays in the stat's unit) and a sign; an unknown handler refuses the stat.
  It then reads the English text of a variant: verbs increased, more, reduced, less ("{0}% increased X"), "+X to", "gain X%
  of A as extra B", "X% chance", "recover or gain X of", "X% of", an optional scope before have or deal ("Herald Skills
  have"), and tails after the subject (`while`, `if`, `when`, `per`, `against`, `during`, `after`, `with`, `for`, `on`).
* A negative variant (`#|-1`) must repeat the positive one with the opposite verb and a negate handler (the game's own
  sign rule); otherwise `variants differ in wording` or `negative variant has no negate handler`.
* `catalog/fixtures/stat_lexicon.json` is the engine-authored vocabulary in one file: subject phrases to row names, damage
  types and qualifiers, scopes, tails that are tags or keywords, weapon nouns, flag names and consumers.
* `client_stats.derive` combines them. A subject outside the vocabulary gives an open name (`text:<subject>`) and its rows
  are `unapplied: open subject`; a name no consumer reads is `unapplied: no consumer for <name>`. A condition becomes
  `requires` in the game's words. FLAG semantics give a boolean row named by the vocabulary or by the stat id. Stats
  that are FLAG, `Semantic` 4; 2, 5 and 6 are limits (max charges, maximum resistance) and read by their text.
* Wired into `node_modifiers` for passives (#259, docs/specs/passives.md): the rows of a node stat are these. The consumers apply only the unconditional named rows. Gear and the support table still use the hand tables.

## Measured (`scripts/check_client_stats.py`, build 27491293, PoB 0.26.0 oracle)

* Passive tree, 2522 stats: 1686 accepted (495 named by the vocabulary, 675 open subject, 516 flags; 758 with
  `requires`, 20 scaled). Refused: 415 no description, 324 shape, 37 several stats, 34 variants differ in wording,
  21 negative variant without negate, 3 several descriptions, 2 local. Before: 289.
* Item-domain mods, 3085 stats: 1869 accepted (390 named), refused 566 local, 385 shape, 141 several stats, 56 no
  description, 50 sign wording, 13 unknown handler. Support effects, 1036 stats: 329 accepted (20 named, 242 flags),
  667 refused for no description (their stats are not described: support text lives in other files).
* Hand tables (97 stats, 93 on the tree): 66 exact, 27 differ only by PoB's `Hit` tag on weapon rows, 0 refused.
* Oracle on the tree: 277 agree, 54 disagree, 322 client open subject, 1033 client only, 88 where PoB has a template and the
  client refuses (58 shape, 28 sign wording, 1 several descriptions, ...). Disagreements: 34 PoB adds `Hit` to hit-scoped
  rows, 10 PoB alias mods (`All`, `StrDex`, `WarcrySpeed`, ...), 5 keyword differences (PoB's `Spell` or `Hit` keyword
  for a game state: invocated, triggered, opening blows, "with Spells that cost Life"), 2 game state phrases the
  vocabulary lacks, 3 other tag or name differences.
* Not measured: gear's local stats and the support hand table (supports use stat sets, not these texts).

## Ascendancy rows where the engine exceeds PoB

(`check_defences.py` offline now also needs `--client-stats` and the constants snapshot; the commands are in the evidence README.)

`check_defences.py` on `pob_asc_def.json`: Invoker Evasion 9 vs 7 and Gemling Legionnaire Str 11 vs 9, Dex 11 vs 9, Int 7 vs 6
are missing rows, not wrong ones. Invoker node 65173: `master_of_elements_evasion_rating_+%_final` is Evasion MORE -25
(7 * 1.35 * 0.75 = 7.09; without it 9.45); the stat is not in the hand tables and `defences()` does not sum MORE.
Gemling nodes 1442 and 36822 `all_attributes_+%` (INC 3 each) and 58591 `gemling_all_attributes_+%_final` (MORE -20) change
Str 11 (Mercenary base) to 11 * 1.06 * 0.8 = 9.3. Node 58591 also has `gemling_double_basic_attribute_bonuses`; PoB's Life
1279, Mana 435 and Evasion 8 against 1195, 424 and 7 follow from it, but the exact arithmetic is unverified.

## Vocabulary round (#261)

Named subjects grew from 496 to 816 tree stats, 390 to 820 item stats and 20 to 55 support stats; every subject on the top-30 open lists is named. New shapes: added damage ranges, "up to a maximum of", gain as extra with and without a source type, penetration, faster and slower, "gain X equal to Y% of Z", armour break. `attributes` names Str, Dex and Int rows. PoB oracle: 318 agree, 181 disagree; the 127 new disagreements are classified by `scripts/check_client_stats.py` (engine name vs PoB name, shapes without a modifier kind that PoB reads as INC or BASE, PoB generic names under a condition, PoB aliases such as `All` and a single `Speed`), none resolved toward PoB. Shipped results on the PoB sets are unchanged except the ascendancy set, where Gemling Legionnaire attributes now match.
