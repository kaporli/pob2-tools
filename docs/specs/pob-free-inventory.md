# PoB-free inventory (#259)

Rule: engine data and rules come from the game client. PoB is a development reference and test oracle only (scripts/ and tests).
This lists every PoB-sourced value, table, filter and constant in `pob2-optimizer/pob2opt/`, its client source or the reason
none exists. Build 27491293, client constants hash `6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b`.
Line numbers are for the PR 1 tree; the PR 2 section below says what moved. `tests/unit/test_pob_free_inventory.py` fails when a file names
PoB outside the by-design list and the counts at the end, or when a listed count changes.

Statuses: **done** (client source read, earlier PR), **replaced** (PR 1 or PR 2), **retired** (removed from the engine in PR 2),
**declared** (no client source; kept as a named engine constant in `catalog/engine_constants.py`), **no source** (nothing found in the
client, kept), **formula** (a rule, not a table; PoB is its oracle), **by design** (PoB-facing code).

## Already on the client before this PR

| ID | Where | What | Client source | Status |
|---|---|---|---|---|
| E1 | `catalog/client_constants.py` | life/mana/accuracy per level, base evasion, max level, physical reduction caps (player 90, monster 75), base maximum resistance 75, crit damage bonus 100/30, evade cap 95, resistance penalties | Character.ot, Monster.ot, GameConstants, ExperienceLevels, HideoutResistPenalties | done (#263), see client-constants.md |
| E2 | `catalog/campaign_rewards.py` | campaign quest rewards, -60 resistance | QuestStaticRewards, PassiveSkillQuestStaticRewards, HideoutResistPenalties | done (#248) |
| E3 | `catalog/client_stats.py`, `stat_text.py`, `fixtures/stat_lexicon*.json` | passive and item-mod stat rows | Stats, stat description text | done (#264, gear_mods/2) |
| E4 | `catalog/monster_stats.py` | monster life, damage, accuracy, evasion, armour per level | DefaultMonsterStats | done |
| E5 | `catalog/armour_bases.py:19` `SLOT_CLASSES` | item classes per armour slot | ItemClasses.Id | done |

## Replaced in PR 1 (results unchanged)

| ID | Where | What | Client source / action | Status |
|---|---|---|---|---|
| P1 | `catalog/gear.py:17` `ITEM_DOMAIN = 1` | item mod domain | `ModDomains.ITEM`, enum index 1 in the pinned schema (comment said "PoB's item list") | replaced (source recorded) |
| P2 | `catalog/skill_conversions.py:39` `STAT_MAP` | stat id to mod name for conversion and gain-as | 19 of 46 ids do not exist in the client (`skill_<src>_damage_%_to_convert_to_<dst>` 10, `<src>_damage_%_to_add_as_<dst>` 7, `active_skill_base_fire_..._to_cold/lightning` 2); removed. The 27 left are all client Stats ids. `skill_conversions/1` `612515dd...` and `/2` `15d773dd...` unchanged. PR 2 added 41 ids (68 total), see T5 | replaced |
| P3 | was `catalog/passives.py` `_FLAG_TAGS`, `_KEYWORD_TAGS` | PoB ModFlag and KeywordFlag names to tags | read only by the oracle; moved to `scripts/pob_oracle.py` | replaced (moved to oracle) |
| P4 | was `catalog/passives.py` `comparable`, `COMPARE_KEYS` | row fields compared with a PoB mod | oracle and tests only; moved to `scripts/pob_oracle.py` | replaced (moved to oracle) |
| P5 | was `catalog/gear.py` `pob_local`, `_LOCAL_POB`, `_TYPE_NAME` | PoB name/type/flags of a local weapon block | oracle and tests only; moved to `scripts/pob_oracle.py` | replaced (moved to oracle) |
| P6 | `catalog/gear.py:29` `_LOCAL` (15 stats), `:42` `_LOCAL_ARMOUR` (10 stats) | stats that are local to the item | `Stats.IsLocal`: all 25 are local in the client (checked); `_LOCAL_ARMOUR` comment now cites it. The stat to block-field map stays (engine data) | replaced (source recorded) |
| P7 | `catalog/passives.py`, `gear.py`, `hit_supports.py`, `skill_conversions.py` | PoB file and line citations in comments | removed on the lines touched; the facts are in this file | replaced |

## Hand tables (PR 1 listing; PR 2 status)

| ID | Where | What | Client source | Status |
|---|---|---|---|---|
| T1 | was `catalog/passives.py` `_STATS` (41), `_DEFENCE_STATS` (28), `_WEAPON_STATS` (28), `all_templates`, `make_rows`, `classify` | stat id to (name, kind, damage types, tags, keywords, weapons) for 97 stats | stat lexicon (E3) reproduces 66 exactly; 27 differ only by PoB's `Hit` tag (weapon-class and attack-speed rows); 0 other; 4 are off the tree | retired: moved to `scripts/pob_stat_table.py`, a test reference. The engine has no copy; the 27 differences are an audited comparison, not engine data |
| T2 | `catalog/gear.py` `item_modifiers`, `load`, `capture` | the only shipped reader of T1: the `gear_mods/1` snapshot (typed-hit/4 and /5, gear hash `e7b55cc8...`) | `gear_mods/2` (hash `188fa6d2...`, lexicon, typed-hit/6) | retired: `gear.load` refuses `gear_mods/1`; typed-hit/4 and `skill_conversions/1` are refused by `DamageReplay` |
| T3 | `catalog/passives.py:22` `_DAMAGE` (7), `:27` `_OTHER` (7), `:30` `DEFENCE_NAMES` (17), `:34` `WEAPON_FLAGS` (18) | modifier names and weapon class names | row vocabulary, a naming convention (issue scope note); the client has no such names | no source (kept) |
| T4 | was `catalog/hit_supports.py` `_STATS` (26), `_SPECS` (2), `_NEUTRAL` (3) | v1/v2 support stat table | support text is in the client: `gem_stat_descriptions.csd` (26 of the 29 ids), `meta_gem_stat_descriptions.csd` (`trigger_meta_gem_damage_+%_final`) and `stat_descriptions.csd` (`support_hourglass_damage_+%_final`); `wall_maximum_length_+%` has none | replaced (#292): the engine has no copy. The support catalog v3 reads the gem description files first (`client_stats.capture_support`, `load_support`; the global text and the other readers are unchanged) through lexicon version 3 (`fixtures/stat_lexicon_support.json`). The v1/v2 catalogs are refused with a pointer to v3 (`project_supports`, `typed_v3.capture`, `DamageReplay` on a snapshot with their entries). The table is `scripts/support_stat_table.py`, a test reference: of its 26 stats, 20 equal the client row and 6 differ (listed in `docs/evidence/P07/supports-client-434e656/README.md`); of the 3 neutral stats, 2 stay neutral and attack speed is a modeled row |
| T5 | `catalog/skill_conversions.py` `STAT_MAP` | `Skill<From>DamageConvertTo<To>`, `DamageGainAs<To>` names | client has the same family under `active_skill_<src>_damage_%_to_convert_to_<dst>` (11 ids) and `active_skill_<src\|all>_damage_%_to_gain_as_<dst>` (25 + 5 `all`) | replaced (PR 2): the 41 ids are in the map (68). No skill stat set of this build lists them, so no hit changes |
| T6 | `catalog/skill_conversions.py` refusal strings | "conditional in PoB", "no unconditional PoB stat mapping" | stored in the `/2` snapshot | replaced (PR 2): "conditional stat", "no unconditional engine stat mapping". Moves `skill_conversions/2` |

## `_STATS` decision (PR 2)

`gear_mods/1` and the hand table it read are retired. `gear.item_modifiers` needs an index with the lexicon (`gear.load` of a `gear_mods/2`
snapshot); `DamageReplay` refuses a `/1` conversions snapshot (typed-hit/4). A run with passives and conversions and no gear snapshot keeps the
label `typed-hit/5`; with a `gear_mods/2` snapshot it is `typed-hit/6`. The typed-hit/4 audit (`664076ca...`, lexicon group `6b58dd84...`)
and the typed-hit/5 audit (`a12ee642...`) are gone; `check_typed_v4.py` and `check_typed_v5.py` stay as libraries of the scenario
recomputation and the PoB comparison (typed-hit/6 and the oracle checks import them). The first digest line of `check_typed_v6.py` equals the old
typed-hit/5 digest.

## Constants and formulas with no client source

| ID | Where | What | Why none | Status |
|---|---|---|---|---|
| N1 | `catalog/engine_constants.py` `LIFE_PER_STRENGTH`, `MANA_PER_INTELLIGENCE`, `ACCURACY_PER_DEXTERITY` (read through `class_base.UNSOURCED`) | life per Strength 2, mana per Intelligence 2, accuracy per Dexterity 6 | not in the 100 Character.ot or 33 Monster.ot stats, nor in any of the GameConstants rows (all read and checked by name). `stat_descriptions.csd` 10712-10724 has swap stats: `strength_inherently_grants_accuracy_instead_of_life` ("+5 to Accuracy Rating per Strength instead"), `dexterity_inherently_grants_mana_instead_of_accuracy` ("+2 to Mana per Dexterity instead"), `intelligence_inherently_grants_life_instead_of_mana` ("+2 to Life per Intelligence instead"). They give the swapped rates, not the base rates. They suggest 2 life per Int and 2 mana per Dex as swaps of the base roles, but 5 accuracy per Strength in the swap is not the 6 per Dexterity in the base (6 is only a PoB value). `gain_no_inherent_bonus_from_*` (10727-10739) and a doubling stat (40126) exist but carry no rate. PR 2 searched again (below), nothing new | declared |
| N2 | `catalog/engine_constants.py` `MAX_RESIST_CAP`, `RESIST_FLOOR` (imported by `combat/defences.py`, `combat/incoming.py`) | resistance cap 90, floor -200 | Character.ot has only `base_maximum_all_resistances_%` 75 | declared |
| N3 | `catalog/engine_constants.py` `ARMOUR_RATIO` 10 | armour formula constant | no GameConstants row | declared |
| N4 | `catalog/engine_constants.py` `HITS_SPEEDUP`, `HITS_MAX_DAMAGE`, `HITS_MAX_ITERATIONS` | PoB's survival solver limits | tuning of PoB's solver | declared |
| N5 | `catalog/engine_constants.py` `CHAOS_ES_MULTIPLIER` 2 | chaos damage against energy shield | none found | declared |
| N6 | `combat/damage_replay.py:105` `hit_chance` (1.25, 0.3, 5..100) | hit chance formula | none found | formula |
| N7 | `combat/modifiers.py:35` `WEAPON_CLASS_FLAGS` (16 classes) | client weapon class to flag name and melee or ranged | `ItemClasses` and `WeaponTypes` have no melee flag (`RangeMax` is not a definition); 1H or 2H already comes from the client | no source |
| N8 | `combat/defences.py:27` `ARMOUR_SLOTS`, `:32` `LOCAL_NAMES`, `:34` `GLOBAL_ON_ITEMS`, `:36` `MORE_NAMES` | which names sum how | `GLOBAL_ON_ITEMS` stats are not `IsLocal` in the client (agrees, checked); the rest is model rules | formula |
| N9 | `combat/modifiers.py:14` `INC_NAMES`, `:24` `_FLAT`, `:376-405` local rate, crit and accuracy rounding; `combat/conversion.py:3` type order; `catalog/typed_v3.py:35` crit source; `catalog/stat_sets.py:46,84` set concatenation; `catalog/class_base.py:136-223` rounding and base formulas; `combat/defences.py:42`; `combat/incoming.py` `pob_round`; `combat/typed_hit.py` crit confirmation; `combat/timing.py` (docstring only, the rates are client rows) | stacking, rounding and order rules | rules, not data. PoB is the oracle | formula |
| N10 | `catalog/implicits.py:15-18` applied and plain added pairs, `:25` `_NEUTRAL` | which implicit stats change the base hit | author's classification of client stat ids; the "plain pairs ignored" rule follows PoB and is 0..0 on the only bases that have them | formula |

Searched for N1 to N3 (build 27491293): Character.ot and Monster.ot `Stats` blocks by name (no per-attribute, no resistance cap above
`base_maximum_all_resistances_%` 75, no floor, no armour ratio), every `GameConstants` row by Id (Monster*, ailment, stun, charge and
price constants only), and `stat_descriptions.csd` for inherent-bonus, resistance cap and armour ratio text (only the swap stats above and
`+1 to Armour per Strength` at line 39405, which is a modifier text, not a base rate). Nothing for the resistance cap 90, floor -200 or armour ratio 10.
PR 2 searched again: all 30151 `Stats` ids by name (inherent, per attribute, resistance floor or cap, armour ratio), the full schema (1687
tables) by table and column name, and all 845 description files extracted with `scripts/client_csd_files.mjs` for support text. Nothing new.
`CharacterPanelStats` is display text and stat references only. The docstring of `catalog/engine_constants.py` records this search.

## Mana and recovery constants (owned by #280, reader untouched)

| ID | Where | What | Client value found |
|---|---|---|---|
| M1 | `combat/mana.py`, `combat/values.py:31` `ManaRegenRecovery` | mana regeneration per second, read from a PoB capture | Character.ot `character_inherent_mana_regeneration_rate_per_minute_%` 240 |
| M2 | `combat/values.py`, `combat/resolutions.py:128` | one mana flask "from PoB flaskData" | `Flasks`, `ComponentCharges` tables (not read) |
| M3 | `combat/recovery_model.py` (#288, after this inventory was written) | energy shield recharge, ES recharge delay | Character.ot `energy_shield_recharge_rate_per_minute_%` 750, GameConstants `BaseShieldRegenCooldownTimeMs` 4000: now read from the client (`catalog.client_constants` recovery) |
| M4 | not used yet | monster base mana | Monster.ot `base_maximum_mana` 200 |

## PoB-facing by design (not line by line)

Packages, all PoB-facing (engine adapter, build import, record schemas and storage that name the PoB engine, market and source clients, captured evidence): `evaluation/`, `lua/`, `parsers/`, `chayula/`, `acquisition/`, `coverage/`, `domain/`, `storage/`, `market/`, `sources/`, `schemas/`. Their references are counted per file below, not described.

| ID | Where | Why |
|---|---|---|
| O1 | `catalog/export.py`, `catalog/rules.py`, `catalog/sources.py:44` `PATTERNS`, `catalog/evidence.py`, `catalog/compatibility.py`, `catalog/reader.py` (`EngineCatalogReader`), `catalog/cli.py`, `catalog/context.py`, `catalog/resolve.py` | the P02 catalog exported from a pinned PoB checkout, with its commit as evidence. `rules.py:296` reads `characterConstants` (weapon sets) and `sources.py` the level cap, point maximums and support socket limit from PoB source. Client values exist (Character.ot `base_number_of_weapon_sets` 2, ExperienceLevels 100) but replacing them changes the catalog hash and evidence. Separate decision |
| O2 | `evaluation/`, `domain/` (record schemas that name the PoB engine), `storage/`, `market/`, `sources/`, `schemas/` (only where the table below lists them), `lua/`, `parsers/pob.py`, `parsers/formats.py`, `chayula/p12*.py`, `chayula/client.py`, `coverage/` (PoB captures and the coverage registry), `acquisition/`, `harvest.py`, `doctor.py` | the PoB engine adapter, build document import and the oracle runtime. PoB is the input or the checker here, not a data source |
| O3 | `combat/values.py`, `combat/flicker.py`, `combat/resolutions.py`, `combat/attribution.py`, `combat/timeline.py`, `combat/dreamer_search.py`, `combat/policy.py` (names the `pob-community-v2` assumption set), `combat/mana.py` (M1, owned by #280), `concentration.py`, `legacy_estimates.py`, `policy.py`, top-level `cli.py` | values and rotations taken from PoB runs and recorded as evidence (P09-T01.x); `policy.py` also holds field-measured constants that are not PoB |

## Allowed PoB references

Lines per file that match the PoB pattern of `tests/unit/test_pob_free_inventory.py` (case-insensitive: PoB, Path of Building, PoB file names). A file not listed has none; a new reference in a listed file fails the test until this count and the table above are updated. Outside the PoB-facing packages, only the files of O1 and O3 may be listed (the test has the same list): the engine code that carried PoB citations (`catalog/` and `combat/` apart from those files) has none left.

```pob-refs
acquisition/__init__.py 1
acquisition/content.py 6
acquisition/service.py 2
catalog/cli.py 6
catalog/context.py 1
catalog/evidence.py 2
catalog/export.py 2
catalog/reader.py 2
catalog/resolve.py 4
catalog/rules.py 2
catalog/sources.py 2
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
combat/dreamer_search.py 2
combat/flicker.py 14
combat/mana.py 1
combat/policy.py 1
combat/resolutions.py 9
combat/timeline.py 3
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

Rows by status after #292, one per ID above: done 5 (E1 to E5), replaced 10 (P1 to P7 in PR 1; T5 and T6 in PR 2; T4 in #292), retired 2 (T1, T2),
declared 5 (N1 to N5, in `catalog/engine_constants.py`), no source 2 (T3, N7), formula 4 (N6, N8, N9, N10), mana (inventory only) 4
(M1 to M4, owned by #280; #284 landed, the readers named there are unchanged), by design 3 (O1 to O3). Every row has a status and a reason; the rows that are not replaced or retired are the
vocabulary (T3), the weapon class names (N7), the declared constants, the formulas, the mana rows
that #280 owns and the PoB-facing code.

## PR 2 result (#259)

Moved digests (build 27491293, `docs/evidence/P07/pob-free-2-8782e4d/README.md` has the commands and outputs):

| What | Old | New | Cause |
|---|---|---|---|
| `catalog.skill_conversions/2` snapshot hash | `15d773ddae09da0d4245ac9b430d3e4a21d4882236aa35e764badfc95dff2526` | `9011172d1174756786dd947b866c458e3778b5008fb43b830fba6c6b431bbbc4` | The two refusal strings in the stored `refused` entries were reworded ("conditional in PoB" to "conditional stat", "no unconditional PoB stat mapping" to "no unconditional engine stat mapping"). A row-by-row comparison of the 37100 rows finds no other difference: stats, mods, values and area flags are identical. The 41 added `STAT_MAP` ids match no stat of any skill set in this build |
| `--gear-hash` of the defences audits | `e7b55cc8446cace9653a3be96bbdd80adbd407b2159ff9b934f628acf49e3dbe` (`gear_mods/1`) | `188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8` (`gear_mods/2`, already pinned by typed-hit/6 and the scorer) | `gear_mods/1` is retired. The defences records digests did not move (below) |
| smoke `scores_digest` of every run, `ranking_digest` of runs with ranked candidates | e.g. Warrior uniform `6310feac...`, Sorceress uniform `3807b883...`, Warrior scorable `615cca95...` | `c072c515...`, `5acb070d...`, `9e5585d3...` (13 runs, all listed in the evidence README) | every `Score` carries the conversions pin in its digest. A run of the PR 1 tree and a run of this tree agree on the top 5, the counts, the coverage and every other output field; 3.10 equals 3.12 |

Retired, no new value: typed-hit/4 audit `664076ca...` (its lexicon group `6b58dd84...`, conversions/1 `612515dd...`) and the typed-hit/5 audit
`a12ee642...faecfba1`. The first line of the typed-hit/6 audit prints the `a12ee642...` value again, unchanged. The lexicon scenario group of the
typed-hit/4 audit (3468 scenarios) has no runner now: `check_typed_v4.audit_lexicon` and its unit tests remain.

Unchanged (every output file of the audits compared byte for byte with a run of the PR 1 tree, apart from the defence coverage summary below):
typed-hit/6 `1a7ef8f654f0b4a4ce56180c64b19e5db39cc48a3dc05931bee7bec3dd9130c7` (29 ok, 8 allowed, 2 skipped; pinned records `a12ee642...`;
weapon-class scenarios `723790ed...`), defences 48/48 `462c994a...`, 39/39 `d6f2bea7...`, lexicon `505cba5d...`, conditions `40aeb64f...`, scoring
parity `cdcf70147649...` (29 of 45 ranked), class base `01f0657d...`, passives
`ae8a3f68...`, damage `6a14155b...`, constants `6eb8b1b7...`, geometry `97f02ee3...`.

One printed count moved, no digest: the defence coverage line of the lexicon defences audit, from "33 applied, 143 unapplied, 19 refused" to
"33 applied, 162 unapplied, 0 refused". The 19 refusals came from the gear hand table; the lexicon reads those item stats and the defence model
does not use their rows.

PoB oracle comparisons (saved PoB results replayed): keystones 193 ok; jewels 102 ok and 1 allowed mismatch (records `b3cf9b28...`); round 3 26 ok and 2 variants on
nodes the PoB tree lacks (records `e12b06f5...`); mana 84 ok; recovery 78 ok; geometry (live PoB) `/2` and `/3` outputs identical to the committed ones; the PoB scenario comparisons inside
typed-hit/6, the defences audits and the parity audit are in the table above. "Before" values are a run of origin/main 8782e4d (after #284, #285, #287); #288 (recovery) and #290 (switchable nodes) moved none of them.

Not changed here, by decision: O1 (catalog export), O3 and M1 to M4 (see their rows). T4 was left for the v1/v2 retirement on the v3 catalog: #292 (below).

## #292: support rows from the client stat text (T4)

The v1/v2 support table is out of the engine. `docs/evidence/P07/supports-client-434e656/README.md` has the commands and outputs.

Per stat (`scripts/check_support_table.py`, the 26 stats of the table against the client text, the lexicon and the id grammar): 20 equal (kind, damage types, required
tags). The 6 that differ: `support_controlled_destruction_spell_damage_+%_final` (the text says "Supported Spells deal more Hit Damage": tags Hit and Spell, the table had Hit; the support is spell-only anyway),
`support_additional_fissures_damage_+%_final` (the text names no scope, the table had Hit), `support_slow_cast_spell_damage_+%_final` (text: Supported Spells, tag Spell, the table none),
`support_sunblast_hazard_hazard_damage_+%_final` (text: Hazards created by Supported Skills, tag Hazard, the table none), `support_wall_fortress_hit_damage_+%_final` (text: with Hits, tag Hit, the table none),
`trigger_meta_gem_damage_+%_final` (a meta gem stat: "Socketed Skills", the id is not support-scoped, v3 refuses it). Of the 3 neutral stats, `support_melee_physical_damage_attack_speed_+%_final` is the attack speed row of the support (modeled), the other
two (area of effect, wall length) are geometry stats and stay neutral. The neutral stats are a rule on the id (`_GEOMETRY`, 9 ids in this build); no effect is modeled that the table did not model because of it.

Moved digests (build 27491293), every one by the same cause: the damage snapshot now holds the v3 support entries read from the client text (24 effects; the v2 snapshot had 13).

| What | Old | New |
|---|---|---|
| damage snapshot (`typed_v3.capture`, `--damage-hash`) | `6a14155b19d40b406f2bf4921e5e223a403cac8bea13b49855dc55a332eb2cb7` (v2) | `890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f` (v3; the v3 snapshot before the gem files were read was `ba3a7bdc...`) |
| smoke `scores_digest` (13 runs) | `c072c515...` and the others of `pob-free-2-8782e4d` | `2f85401b...` and the others (the evidence README lists all 13) |
| smoke `ranking_digest` of the two scorable pools | `6753e9b1...`, `995dfeec...` | `dbfa5cc9...`, `64fc91f2...` |
| `typed_damage/1` and `/2` snapshots (`typed-damage.md`, `stat-sets.md`) | `56872b62...`, `29c13dcf...` | `bf4ccc43...`, `72d14141...` (no v1 support entries; `supports` is empty) |
| support wording map hash | `91fdbf56...` | `721d2ab2...` |
| scorer rule label | `typed-hit/6` | `typed-hit/8` (keystones oracle output lines) |

Every output field of the smoke runs other than the digests is equal (counts, coverage, top 5). Unchanged: typed-hit/6 audit `1a7ef8f6...` (output byte equal), conditions `40aeb64f...`, scoring parity records `cdcf7014...`
(the printed count of ranked builds is 28 of 45, was 29: `pob/lightning_arrow_conc_area`, Concentrated Area, coverage 1.0 to 0.0, hit and DPS equal; its Area-scoped row is now a listed row that the non-area hit does not use),
defences, lexicon, class base, passives, gear, constants, geometry. Supports ceiling: 264 of 785 reachable and 24 modeled (was 245 and 22). Retired as a run, no new value: the typed-hit/3 audit (`check_typed_v3.py`, its support scenarios read v1/v2).
