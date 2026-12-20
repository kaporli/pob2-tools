# PoB-free inventory (#259)

Rule: engine data and rules come from the game client. PoB is a development reference and test oracle only (scripts/ and tests).
This lists every PoB-sourced value, table, filter and constant in `pob2-optimizer/pob2opt/`, its client source or the reason
none exists. Build 27491293, client constants hash `6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b`.
Line numbers are for the PR 1 tree. `tests/unit/test_pob_free_inventory.py` fails when a file outside the listed areas names PoB and is
not mentioned here.

Statuses: **done** (client source read, earlier PR), **replaced** (this PR), **differs** (client value or semantics differ, PR 2),
**no source** (nothing found in the client, kept), **formula** (a rule, not a table; PoB is its oracle), **by design** (PoB-facing code).

## Already on the client before this PR

| ID | Where | What | Client source | Status |
|---|---|---|---|---|
| E1 | `catalog/client_constants.py` | life/mana/accuracy per level, base evasion, max level, physical reduction caps (player 90, monster 75), base maximum resistance 75, crit damage bonus 100/30, evade cap 95, resistance penalties | Character.ot, Monster.ot, GameConstants, ExperienceLevels, HideoutResistPenalties | done (#263), see client-constants.md |
| E2 | `catalog/campaign_rewards.py` | campaign quest rewards, -60 resistance | QuestStaticRewards, PassiveSkillQuestStaticRewards, HideoutResistPenalties | done (#248) |
| E3 | `catalog/client_stats.py`, `stat_text.py`, `fixtures/stat_lexicon*.json` | passive and item-mod stat rows | Stats, stat description text | done (#264, gear_mods/2) |
| E4 | `catalog/monster_stats.py` | monster life, damage, accuracy, evasion, armour per level | DefaultMonsterStats | done |
| E5 | `catalog/armour_bases.py:19` `SLOT_CLASSES` | item classes per armour slot | ItemClasses.Id | done |

## Replaced in this PR (results unchanged)

| ID | Where | What | Client source / action | Status |
|---|---|---|---|---|
| P1 | `catalog/gear.py:17` `ITEM_DOMAIN = 1` | item mod domain | `ModDomains.ITEM`, enum index 1 in the pinned schema (comment said "PoB's item list") | replaced (source recorded) |
| P2 | `catalog/skill_conversions.py:39` `STAT_MAP` | stat id to mod name for conversion and gain-as | 19 of 46 ids do not exist in the client (`skill_<src>_damage_%_to_convert_to_<dst>` 10, `<src>_damage_%_to_add_as_<dst>` 7, `active_skill_base_fire_..._to_cold/lightning` 2); removed. The 27 left are all client Stats ids. `skill_conversions/1` `612515dd...` and `/2` `15d773dd...` unchanged | replaced |
| P3 | was `catalog/passives.py` `_FLAG_TAGS`, `_KEYWORD_TAGS` | PoB ModFlag and KeywordFlag names to tags | read only by the oracle; moved to `scripts/pob_oracle.py` | replaced (moved to oracle) |
| P4 | was `catalog/passives.py` `comparable`, `COMPARE_KEYS` | row fields compared with a PoB mod | oracle and tests only; moved to `scripts/pob_oracle.py` | replaced (moved to oracle) |
| P5 | was `catalog/gear.py` `pob_local`, `_LOCAL_POB`, `_TYPE_NAME` | PoB name/type/flags of a local weapon block | oracle and tests only; moved to `scripts/pob_oracle.py` | replaced (moved to oracle) |
| P6 | `catalog/gear.py:29` `_LOCAL` (15 stats), `:42` `_LOCAL_ARMOUR` (10 stats) | stats that are local to the item | `Stats.IsLocal`: all 25 are local in the client (checked); `_LOCAL_ARMOUR` comment now cites it. The stat to block-field map stays (engine data) | replaced (source recorded) |
| P7 | `catalog/passives.py`, `gear.py`, `hit_supports.py`, `skill_conversions.py` | PoB file and line citations in comments | removed on the lines touched; the facts are in this file | replaced |

## Hand tables kept (frozen reference of the gear_mods/1 path)

| ID | Where | What | Client source | Status |
|---|---|---|---|---|
| T1 | `catalog/passives.py:64` `_STATS` (41), `:95` `_DEFENCE_STATS` (28), `:124` `_WEAPON_STATS` (28), `all_templates`, `make_rows` | stat id to (name, kind, damage types, tags, keywords, weapons) for 97 stats | stat lexicon (E3) reproduces 66 exactly; 27 differ only by PoB's `Hit` tag (weapon-class and attack-speed rows); 0 other; 4 are off the tree | differs (`Hit` tag, PR 2) |
| T2 | `catalog/gear.py` `item_modifiers` | the only shipped reader of T1: used when the index is a `gear_mods/1` snapshot (typed-hit/4 and /5, gear hash `e7b55cc8...`) | `gear_mods/2` (hash `188fa6d2...`) carries `stat_text` and uses the lexicon (typed-hit/6) | see "`_STATS` decision" |
| T3 | `catalog/passives.py:22` `_DAMAGE` (7), `:27` `_OTHER` (7), `:30` `DEFENCE_NAMES` (17), `:34` `WEAPON_FLAGS` (18) | modifier names and weapon class names | row vocabulary, a naming convention (issue scope note); the client has no such names | no source (kept) |
| T4 | `catalog/hit_supports.py:20` `_STATS` (26), `:11` `_SPECS` (2), `:49` `_NEUTRAL` (3) | v1/v2 support stat table | lexicon reproduces 2 exactly, 23 stats have no description text (support text is not in the three description files read), 1 has no negate handler | no source (v1/v2 pinned) |
| T5 | `catalog/skill_conversions.py:39` `STAT_MAP` names | `Skill<From>DamageConvertTo<To>`, `DamageGainAs<To>` names | client has the same family under `active_skill_<src>_damage_%_to_convert_to_<dst>` (11 ids) and `..._to_gain_as_<dst>` (25 + 5 `all`) that the map lacks; no skill row of this build uses them (49 conversion-pattern ids used, 6 mapped) | differs (coverage, no current digest effect) |
| T6 | `catalog/skill_conversions.py:76-77` | refusal strings "conditional in PoB", "no unconditional PoB stat mapping" | stored in the `/2` snapshot (`15d773dd...`); renaming moves it | differs (wording, PR 2) |

## `_STATS` decision (item 3)

`gear.item_modifiers` reads it through `make_rows` and `_classify` only when the index has no `derived` lexicon, that is for a
`catalog.gear_mods/1` snapshot. Pinned things that use `/1`: typed-hit/4 (`664076ca`), typed-hit/5 (`a12ee642...faecfba1`), the
defences audits (gear hash `e7b55cc8...`), `tests/hit4_fixtures.py`. A `/1` snapshot has no `stat_text`, so the table cannot be
derived from the client at load time without a new snapshot schema, and retiring `/1` moves those pins. So neither in PR 1: the
table stays as the frozen `/1` reference, marked as such in `catalog/passives.py`. Retiring `gear_mods/1` with typed-hit/4 and /5 is PR 2.

## Constants and formulas with no client source (kept)

| ID | Where | What | Why none | Status |
|---|---|---|---|---|
| N1 | `catalog/class_base.py:29` `UNSOURCED` | life per Strength 2, mana per Intelligence 2, accuracy per Dexterity 6 | not in the 100 Character.ot or 33 Monster.ot stats, nor in any of the GameConstants rows (all read and checked by name). `stat_descriptions.csd` 10712-10724 has swap stats: `strength_inherently_grants_accuracy_instead_of_life` ("+5 to Accuracy Rating per Strength instead"), `dexterity_inherently_grants_mana_instead_of_accuracy` ("+2 to Mana per Dexterity instead"), `intelligence_inherently_grants_life_instead_of_mana` ("+2 to Life per Intelligence instead"). They give the swapped rates, not the base rates. They suggest 2 life per Int and 2 mana per Dex as swaps of the base roles, but 5 accuracy per Strength in the swap is not the 6 per Dexterity in the base (6 is only a PoB value). `gain_no_inherent_bonus_from_*` (10727-10739) and a doubling stat (40126) exist but carry no rate. Unresolved, PR 2 | no source |
| N2 | `combat/defences.py:18`, `combat/incoming.py:18-19` | resistance cap 90, floor -200 | Character.ot has only `base_maximum_all_resistances_%` 75 | no source |
| N3 | `combat/incoming.py:16` `ARMOUR_RATIO` 10 | armour formula constant | no GameConstants row | no source |
| N4 | `combat/incoming.py:20-22` `HITS_SPEEDUP`, `HITS_MAX_DAMAGE`, `HITS_MAX_ITERATIONS` | PoB's survival solver limits | tuning of PoB's solver | no source |
| N5 | `combat/incoming.py:23` `CHAOS_ES_MULTIPLIER` 2 | chaos damage against energy shield | none found | no source |
| N6 | `combat/damage_replay.py:105` `hit_chance` (1.25, 0.3, 5..100) | hit chance formula | none found | formula |
| N7 | `combat/modifiers.py:35` `WEAPON_CLASS_FLAGS` (16 classes) | client weapon class to flag name and melee or ranged | `ItemClasses` and `WeaponTypes` have no melee flag (`RangeMax` is not a definition); 1H or 2H already comes from the client | no source |
| N8 | `combat/defences.py:27` `ARMOUR_SLOTS`, `:32` `LOCAL_NAMES`, `:34` `GLOBAL_ON_ITEMS`, `:36` `MORE_NAMES` | which names sum how | `GLOBAL_ON_ITEMS` stats are not `IsLocal` in the client (agrees, checked); the rest is model rules | formula |
| N9 | `combat/modifiers.py:14` `INC_NAMES`, `:24` `_FLAT`, `:376-405` local rate, crit and accuracy rounding; `combat/conversion.py:3` type order; `catalog/typed_v3.py:35` crit source; `catalog/stat_sets.py:46,84` set concatenation; `catalog/class_base.py:136-223` rounding and base formulas; `combat/defences.py:42`; `combat/incoming.py` `pob_round`; `combat/typed_hit.py` crit confirmation; `combat/timing.py` (docstring only, the rates are client rows) | stacking, rounding and order rules | rules, not data. PoB is the oracle | formula |
| N10 | `catalog/implicits.py:15-18` applied and plain added pairs, `:25` `_NEUTRAL` | which implicit stats change the base hit | author's classification of client stat ids; the "plain pairs ignored" rule follows PoB and is 0..0 on the only bases that have them | formula |

Searched for N1 to N3 (build 27491293): Character.ot and Monster.ot `Stats` blocks by name (no per-attribute, no resistance cap above
`base_maximum_all_resistances_%` 75, no floor, no armour ratio), every `GameConstants` row by Id (Monster*, ailment, stun, charge and
price constants only), and `stat_descriptions.csd` for inherent-bonus, resistance cap and armour ratio text (only the swap stats above and
`+1 to Armour per Strength` at line 39405, which is a modifier text, not a base rate). Nothing for the resistance cap 90, floor -200 or armour ratio 10.

## Mana and recovery constants (owned by #280, reader untouched)

| ID | Where | What | Client value found |
|---|---|---|---|
| M1 | `combat/mana.py`, `combat/values.py:31` `ManaRegenRecovery` | mana regeneration per second, read from a PoB capture | Character.ot `character_inherent_mana_regeneration_rate_per_minute_%` 240 |
| M2 | `combat/values.py`, `combat/resolutions.py:128` | one mana flask "from PoB flaskData" | `Flasks`, `ComponentCharges` tables (not read) |
| M3 | not used yet | energy shield recharge, ES recharge delay | Character.ot `energy_shield_recharge_rate_per_minute_%` 750, GameConstants `BaseShieldRegenCooldownTimeMs` 4000 |
| M4 | not used yet | monster base mana | Monster.ot `base_maximum_mana` 200 |

## PoB-facing by design (not line by line)

Packages, all PoB-facing (engine adapter, build import, record schemas and storage that name the PoB engine, market and source clients, captured evidence): `evaluation/`, `lua/`, `parsers/`, `chayula/`, `acquisition/`, `coverage/`, `domain/`, `storage/`, `market/`, `sources/`, `schemas/`. Their references are counted per file below, not described.

| ID | Where | Why |
|---|---|---|
| O1 | `catalog/export.py`, `catalog/rules.py`, `catalog/sources.py:44` `PATTERNS`, `catalog/evidence.py`, `catalog/compatibility.py`, `catalog/reader.py` (`EngineCatalogReader`), `catalog/cli.py`, `catalog/context.py`, `catalog/resolve.py` | the P02 catalog exported from a pinned PoB checkout, with its commit as evidence. `rules.py:296` reads `characterConstants` (weapon sets) and `sources.py` the level cap, point maximums and support socket limit from PoB source. Client values exist (Character.ot `base_number_of_weapon_sets` 2, ExperienceLevels 100) but replacing them changes the catalog hash and evidence. Separate decision |
| O2 | `evaluation/`, `domain/` (record schemas that name the PoB engine), `storage/`, `market/`, `sources/`, `schemas/` (only where the table below lists them), `lua/`, `parsers/pob.py`, `parsers/formats.py`, `chayula/p12*.py`, `chayula/client.py`, `coverage/` (PoB captures and the coverage registry), `acquisition/`, `harvest.py`, `doctor.py` | the PoB engine adapter, build document import and the oracle runtime. PoB is the input or the checker here, not a data source |
| O3 | `combat/values.py`, `combat/flicker.py`, `combat/resolutions.py`, `combat/attribution.py`, `combat/timeline.py`, `combat/dreamer_search.py`, `concentration.py`, `legacy_estimates.py`, `policy.py`, top-level `cli.py` | values and rotations taken from PoB runs and recorded as evidence (P09-T01.x); `policy.py` also holds field-measured constants that are not PoB |

## Allowed PoB references

Lines per file that match the PoB pattern of `tests/unit/test_pob_free_inventory.py` (case-insensitive: PoB, Path of Building, PoB file names). A file not listed has none; a new reference in a listed file fails the test until this count and the table above are updated.

```pob-refs
acquisition/__init__.py 1
acquisition/content.py 6
acquisition/service.py 2
catalog/armour_bases.py 3
catalog/class_base.py 14
catalog/cli.py 6
catalog/client_constants.py 1
catalog/client_stats.py 1
catalog/context.py 1
catalog/evidence.py 2
catalog/export.py 2
catalog/hit_supports.py 1
catalog/implicits.py 5
catalog/monster_stats.py 1
catalog/passives.py 1
catalog/reader.py 2
catalog/release.py 1
catalog/resolve.py 4
catalog/rules.py 2
catalog/skill_conversions.py 2
catalog/sources.py 2
catalog/stat_sets.py 2
catalog/typed_v3.py 4
chayula/catalog.py 2
chayula/client.py 17
chayula/inputs.py 3
chayula/live.py 1
chayula/live_mechanics.py 1
chayula/live_sockets.py 1
chayula/p12.py 11
chayula/p12_diff.py 1
chayula/planner.py 2
chayula/reconcile.py 7
chayula/report.py 1
chayula/snapshot.py 1
cli.py 6
combat/attribution.py 2
combat/conversion.py 5
combat/damage_replay.py 6
combat/defences.py 20
combat/dreamer_search.py 2
combat/enemy_presets.py 1
combat/flicker.py 14
combat/incoming.py 24
combat/mana.py 1
combat/modifiers.py 23
combat/policy.py 1
combat/resolutions.py 9
combat/timeline.py 3
combat/timing.py 1
combat/typed_hit.py 2
combat/values.py 6
concentration.py 6
coverage/__init__.py 1
coverage/analysis.py 37
coverage/capture.py 3
coverage/flicker_v1.py 48
coverage/inputs.py 13
coverage/registry.py 2
doctor.py 9
domain/enums.py 1
domain/identity.py 1
domain/migrate.py 3
domain/records.py 6
evaluation/__init__.py 3
evaluation/adapter.py 6
evaluation/builddoc.py 62
evaluation/checkout.py 1
evaluation/client_score.py 1
evaluation/documents.py 2
evaluation/importaudit.py 16
evaluation/itemtext.py 42
evaluation/legality/__init__.py 1
evaluation/legality/engine.py 1
evaluation/naming.py 19
evaluation/primitives.py 15
evaluation/protocol.py 7
evaluation/roundtrip.py 1
evaluation/variants.py 9
evaluation/worker.py 5
harvest.py 2
legacy_estimates.py 1
market/capture.py 1
market/cli.py 2
market/importer.py 2
parsers/__init__.py 2
parsers/claims.py 1
parsers/cli.py 3
parsers/corpus.py 4
parsers/dispatch.py 3
parsers/formats.py 10
parsers/gametext.py 8
parsers/pob.py 11
parsers/resolve.py 10
policy.py 8
storage/__init__.py 1
storage/legacy.py 1
```

## Counts

Rows by status, counting one per ID above: done 5, replaced 7, differs 3 (T1, T5, T6), no source 8 (T3, T4, N1, N2, N3, N4, N5, N7),
formula 4 (N6, N8, N9, N10), mana (inventory only) 4, by design 3, plus T2 (the `_STATS` decision).

## PR 2 scope (re-pins digests; lands after the other engine PRs)

1. Retire `gear_mods/1` and typed-hit/4 and /5: the 27 `Hit`-tag differences (T1) stop mattering, and the hand tables T1 and T4 (v1/v2)
   go. Moves `664076ca`, `a12ee642...faecfba1`, gear hash `e7b55cc8...`, defences audits that load `/1`. The smoke search uses `gear_mods/2`.
2. Conversion stats from the client (T5, T6): derive the family from stat descriptions instead of `STAT_MAP`, add the 11 + 30 client ids,
   rename the two refusal strings. Moves `skill_conversions/2` `15d773dd...` and everything that embeds it (typed4/5/6, smoke).
3. Supports (T4): read support stat text (csd files not yet read) so the 23 stats without description text get rows.
4. Attribute bonuses (N1), armour ratio (N3), resistance cap and floor (N2), `WEAPON_CLASS_FLAGS` (N7): search further (attribute stat
   descriptions, `Stats` flags) before deciding; if found and equal, the pins do not move, if different they do.
5. Optional: O1 (catalog export) on client values.
