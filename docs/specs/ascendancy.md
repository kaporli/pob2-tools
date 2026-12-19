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

## Derivation (`catalog/client_stats.py`)

A stat is accepted only from this evidence: its `Stats` row (not local, semantic not FLAG or OVERRIDE_VALUE), one
description with no value handler, a kind phrase (`{0}% increased` INC, `{0}% more` MORE, `{0:+d} to` BASE), a subject
in the lexicon (the game's nouns: damage types and qualifiers, speeds, crit, accuracy, life, attributes, resistances)
and a tail that is a hit tag (`for Spells`), a skill keyword (`with Attacks`), a weapon class (`with Axes`) or a
condition (`while`, `if`, `when`, `per`, `against`, `for each`, `during`, `after`). A condition becomes a `requires`
entry in the game's words ("while on Low Life"). Everything else is refused with its reason: `text is not a kind
phrase`, `semantic is flag or override`, `no description text`, `subject not in the lexicon`, `description scales the
value`, `unrecognised tail`, `description covers several stats`, `several different descriptions`, `item-local stat`.
Names, kinds and tags are the engine's row vocabulary. Not wired into `node_modifiers` yet: the hand tables stay the
source of the rows until the derivation is trusted. `modifiers.bucket` and `defences()` already leave rows with
`requires` (and kinds they cannot sum) unapplied or refused.

## Measured (`scripts/check_client_stats.py`, passive excerpt, PoB 0.26.0 oracle)

* Tree stats 2522: 289 accepted (111 unconditional, 178 with `requires`). Refused: 771 text not a kind phrase, 522
  semantic flag or override, 415 no description, 372 subject, 68 scaled, 43 tail, 37 several stats, 3 several
  descriptions, 2 local.
* Hand tables (passives `_STATS`, defence, weapon-class; 97 stats, 93 on the tree): 66 reproduced exactly, 27 differ
  and only by the PoB `Hit` tag on weapon-class rows (the text says "with Axes", nothing says Hit), 0 refused.
  Gear's global stats use these tables; gear local stats and supports are not measured.
* Oracle (`pob_oracle.py`, `docs/evidence/P07/ascendancy-2e216b1/`): of 227 stats with both a client-derived and a PoB template,
  185 agree, 42 disagree: 32 PoB `Hit` tags, 10 PoB-only rows: alias mods (`All`, `StrDex`, `StrInt`, `DexInt`,
  `WarcrySpeed`, `TotemPlacementSpeed`) and five copies of `damage_+%_per_enemy_elemental_ailment`, one per ailment.
  514 stats have a PoB template where the client derivation refused (mostly text shapes the lexicon does not read).
  62 client-derived stats have no PoB template.
* Ascendancy nodes (all modeled / partly / none / no stats): small 88/3/127/5 -> 90/5/123/5, notable 0/2/204/54 ->
  4/9/193/54, keystone 0/0/38 unchanged (keystone stats are FLAG semantics with prose text).

## Next

The lexicon and tail rules are the lever: the 771 refused "not a kind phrase" texts ("X Skills have {0}% increased Y",
"{0}% chance to ...", "gain as extra") need more shapes, each checked against the oracle. Engine row names for stats
PoB models with a dedicated name remain an engine decision.
