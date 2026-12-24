# Client executable analysis (#339)

Static, read-only analysis of the installed game binary for client-side formulas and constants. Nothing was run, patched or
injected; no network use. Build and addresses below are for Steam build 27491293 (manifest `buildid`). Addresses are RVAs from
image base 0x140000000 (not file offsets); "function" is the start of a function, "instruction" the instruction that uses a value, "data" the
address of a constant in `.rdata`. The values live in `pob2opt/catalog/client_executable.py`; no decompiled code, binary or client content is
kept in the repo. The addresses of build 27615557: `docs/evidence/CLIENT-DIFF-388/addresses-27491293-27615557.csv`; its other rules: client-build-rules.md.

## Method

* File: `PathOfExileSteam.exe`, 85.9 MB, the game. `PathOfExile_x64Steam.exe` (496 KB) is a launcher. `.text` entropy 6.45: not packed.
* Tools (venv under `%LOCALAPPDATA%\pob2-exe-analysis\27491293\`): Python 3.12, `pefile` (sections, strings), `capstone` (x86-64
  disassembly), `numpy` (scan for rip-relative references). No Ghidra: the targeted scans below were enough and cheap. Small scripts
  there: strings dump, xref scan, immediate scan, disassembler, a function summary.
* The binary holds no stat ids as text. Stat code refers to a stat by its row number in `Stats` (the #337 dump, `Stats.jsonl`),
  and the exe number is the dump row number counting the header as row 0, so `exe index = data row index + 1` (verified on the
  deflect chain and `virtual_maximum_block_%`, whose neighbours are named in the code as the data predicts).
* Reading a stat is `mov edx, <index>` then a call to one getter. Derived stats are registered with `mov edx, <index>` and a call
  to one registrar, with the calculating function as `r8` and the stat ids it reads as an array. Finding a stat's registrar gives its
  formula; finding the immediate for a dependency gives its readers.
* `GameConstants` rows are loaded by name in one function (0x2b12d40) into one struct (0x4d61d30). Readers call an accessor (0x2b19330) and use a field
  offset, so a search for rip-relative references to a field finds none. `scripts/exe_formula_scan.py --constant` lists the readers.
  `DefaultMaxEvadeChancePercent` (+0x198) and `BasePercentDamageDeflected` (+0x19c, 0x27f8520) do have readers.

### Stat index (#374)

`scripts/exe_stat_index.py` indexes every stat reference of the executable in one pass (about 3 minutes, one process, under 400 MB) into a
SQLite file outside the repo, with queries by stat, function and calculating function. Counts, limits and the recall check:
`docs/evidence/EXE-STAT-INDEX/README.md`. Facts it rests on:

* The getter is 0x2b74a70 (stat in edx, checked against 30152 = rows + 1). Around it: a cached getter for calculating functions
  (0x26397e0, 0x2639860 as a flag), sorted stat lists (get 0x29252b0, has 0x2925360, set 0x2925410, add 0x2925680; the search step is
  0x29252a0), an item getter (0x2b60d80), a component writer (0x2b74d50), a virtual getter in vtable slot 0 of the stats object, and one at
  offset 0x78 of an object that holds it (0xee5da0).
* The registrar is 0x26398f0: derived stat in edx, calculating function in r8, {begin, end} of the input stats behind r9. 5270 calls, one per
  static initialiser. With r8 = 0 (953 calls) it is a link, not a formula: the recalculation (0x2b75640) leaves the stat's own value, stops
  when that is 0, and otherwise goes on to what uses the stat. When a stat is registered twice (15 stats) the later initialiser sets the
  function; only `virtual_global_apply_X_armour_break_on_crit` has two different ones (none, then 0x27fde90).
* A second function, 0x2639a20 (derived stat in ecx, input in edx), adds one input at run time. Three functions call it over table rows
  (0x2639ad0, 0x2783980, 0x27ec2b0), so some stats have more inputs than their registration names: the stats named by 23 columns of
  `WieldableClasses`; those of `TriggerStats`, for `skill_number_of_triggers` and three trigger flags; and those of a table
  `DropReplacementRecipes`, for three item replacement stats. The client does not ship that last table.
* The stats with a calculating function are exactly those with `IsVirtual` in `Stats`: 4317 of 4317.
* 35 derived stats share the function 0x12f4b0, which returns 0: the client registers them and does not calculate them.

## Results

| Target | Result | Where |
|---|---|---|
| Armour ratio | found: 10. Full formula: reduction = min(maximum / 100, extra / 100 + A / (A + 10 * D)) - penalty / 100, A the absolute armour, D the hit damage. `extra` is the stat `additional_physical_damage_reduction_%_against_hits`. `penalty` (r9) is 0 in the eight character-sheet estimate callers (0x2758288 to 0x2759afb) and the stat `virtual_enemy_phys_reduction_%_penalty_vs_hit` (or the main hand variant) in the outgoing-hit callers (0x2803f1d, 0x2808560 and others): enemy armour penalty, not a character term. | function 0x2b94cd0; `mulss` at instruction RVA 0x2b94cfb reads 10.0f at data RVA 0x3bd61c8; `minss` at 0x2b94d2e |
| Armour cap | not a code constant: maximum is the stat `maximum_physical_damage_reduction_%` (forced to 50 by `maximum_physical_damage_reduction_is_50%` or the Sacred Bastion keystone). Its value is in the data. | function 0x27da230 |
| Resistance floor | found: -200, resistance = min(maximum, max(uncapped, -200)), same shape per element (fire read) | function 0x271f8f0; `mov ecx, 0xffffff38` at instruction RVA 0x271fa78 |
| Resistance cap | found: maximum resistance = min(sum, 90), the same for each type; an override of the maximum replaces it without the cap | fire 0x271e470 (`mov ecx, 0x5a` at instruction RVA 0x271e59c), cold 0x271e5c0, lightning 0x271eb00, chaos 0x271f060 |
| Block cap | no 90 clamp in the code read, and none in the data. Maximum block = base (50, Character.ot `object_inherent_base_maximum_block_%_from_ot`) + `combined_additional_maximum_block_%`, or the override stats `maximum_block_chance_override` and the bulwark one; block = min(uncapped, maximum). No 90 or 95 immediate in 0x263b000 to 0x263d000. | functions 0x263c9c0, 0x263ca90, 0x263c190 |
| Block chance (#357) | found: the shield's block is (base + `local_additional_block_chance_%`) * (100 + `local_block_chance_+%`) / 100 in integers, 0 with `local_no_block_chance`; the uncapped chance rounds half away from zero; `block_%` = the bulwark link's override, else `unique_merit_of_service_block_%_override`, else min(uncapped, maximum); `overcapped_block_%` = max(0, uncapped - maximum); the maximum as in "Block cap", the base alone with `maximum_block_modifiers_apply_to_maximum_resistances_instead`; the per-block stats read `block_%`; `cannot_block` zeroes only the rolled chance | functions 0x2b72760, 0x263b4f0, 0x263c250, 0x263c190, 0x263c760, 0x263ca90, 0x263c9c0, 0x263cb80, 0x263c340; used by `ClientScorer._block` (`docs/specs/condition-derivations.md`, model choice 37) |
| Deflect chance | found: min(0.95, max(0, 1.5 * (1 - A / (A + 0.12 * B)))), A the accuracy, B the deflection rating, 0 if B is 0, truncated after 100 times. The engine computes the same (`combat.client_rules.deflect`). | function 0x2b94f10: 0.12f at data RVA 0x3bd57b4 (instruction 0x2b94f53), 1.5f at 0x3bd5da8 (instruction 0x2b94f67); callers 0x2757130, 0x2757370 |
| Deflect: always, rolls | `always_deflect` gives 100; `total_extra_deflect_rolls` n gives 1-(1-p)^(n+1) (n>0) or p^(abs(n)+1) (n<0) | function 0x2757370 |
| Deflect cap 95 | found: 0.95 as the immediate 0x3f733333 | instruction RVA 0x2b94f32 |
| Armour display | the sheet estimate rounds half away from zero; physical reduction uses the reference physical damage stat | function 0x2758640 |
| Monster AttackSpeed unit | found in data (`MonsterVarieties.AttackSpeed`, i32, 1500 most common); unit unresolved, searched: dump + exe (no code reads the column: loader columns are positional) | |
| MonsterResistances tier columns | found in data (24 rows, four tiers per element, each a list of values with a list of levels; the column named Fire5 is the level list of tier 4); no code names the tiers, searched: dump + exe (only the loader 0x2990da0 concerns the table, no function reads a value with a list of levels, the resistance display's nearby constants are layout sizes; the functions that set or add up a base resistance, 0x22d1960, 0x2ac1af0 and 0x271f1b0, were not seen to take a cell; `scripts/monster_resistance_tiers.py`); read as Normal, Magic, Rare, Unique, a choice (`catalog.monster_resistances`) | |
| Withered hit values | found in data: `KeywordPopups` Withered text (5% per stack, 10 stacks, read by `catalog.client_values`) and BuffDefinitions stats; per-hit values beyond that unresolved, searched: dump + exe (the exe only has duration and chance stats, 0x27b3040, 0x27ec660) | |
| Per-variety monster Power | by rarity: found in data (`KeywordPopups` Power, read by `client_values`: normal 1, magic 2, rare 5, unique 20). Per variety: unresolved, searched: dump + exe | |
| Engulf trigger rate | found in data: `KeywordPopups`/`ActiveSkills` text and the stat set `EngulfedInDarknessFromHitWithChaosSkillsPlayer` (read by `client_values`, `engulf_extra_consumes`); the rate itself is unresolved, searched: dump + exe (only `cannot_be_engulfed_in_darkness` and `consume_engulfed_in_darkness_on_hit` are registered stats) | |
| Skill-to-minion variety link | found for 48 of 62 gem skills (#356, #330). Data: the skill's `SkillArtVariations` row lists `MonsterVarietiesArtVariations` rows, whose first variety is the minion (45 skills; read by 0x1c0f5a0, 0x1c22e50, 0x22fb020, 0x21c7a60); `spectre_monster_variety_hash` is `MonsterVarieties.HASH16` (5 exile skills; the exe looks it up as a 16 bit value in `MonsterVarieties.dat`, function 0x21b11a0), `display_minion_monster_type` keys `DisplayMinionMonsterType` (one row, Ancestral Warrior; the exe returns 0 for a value with no row in the skill panel life, function 0x276d310, so 1, 2, 8, 20 are display groups), `Characters` columns (Dead Ringer by class), `SpectreOverrides`. The other 14 name none (any monster, or a row without monster art); the server spawns the minion. Not a skill link: `SummonedSpecificMonsters` (read with `alternate_minion`), `SkillTotemVariations` (totem skills), `MercenaryCompanionVarieties`, `MinionGemLevelScaling`. Wired in `catalog.minion_links`; record in docs/specs/minions.md. | |
| Item-granted skill level | found in data, wired (#339): see below. | |
| Gem level, quality and support rules | found (#373): which level stats reach a gem, the clamps, the cap, supports that copy the gem's level, coloured support thresholds. `docs/specs/gem-levels.md` | functions 0x290d420, 0x290c760, 0x290a980, 0x290ab70 |

For every target both sides were searched: the data dump (`client_dump.py search` over `index.sqlite`: tables, text files, stat
descriptions; e.g. `MonsterVarieties.AttackSpeed` is a plain i32 column, 1500 most common, with no unit text; `MonsterResistances` has
24 rows of unnamed tier columns; Withered and Engulf hits are skill texts and stat sets) and the executable (by stat index, by string
and by constant). "Not client-side" means no computation or value was found in either. It does not show the client only forwards the value. It does not prove the server holds none; it means the client does not.

Item-granted skill level (data, #339). The text "Grants Level {0} X Skill" is on 97 stats; 73 mods hold the level in `Stat<k>Value`
([level, level]), e.g. `GrantsBearTrapUniqueShieldDexInt1` 25. Those mods are not in `ModGrantedSkills` (0 of 73). Link rule
(`granted_skills.build`, snapshot `/3`, grant field `link: "name"`): the skill name in the stat text is matched, case and separators
ignored, against `ActiveSkills.DisplayedName` of a granted effect, or `GrantedEffects.Id` equal to the name or the name plus `Player`;
the link is accepted only when exactly one effect and exactly one `SkillGems` row match. Mods with several levels are skipped. Result:
4 mods linked (`IcestormUniqueStaff12` level 1, the three `GrantsPurityOf*Unique__1` level 25). Open, listed by skill: Anger, Aspect of
the Avian, Aspect of the Cat, Aspect of the Crab, Aspect of the Spider, Bear Trap, Blight, Blood Offering, Determination, Discipline,
Doryani's Touch, Envy, Gluttony of Elements, Grace, Haste, Hatred, Illusory Warp, Intimidating Cry, Lightning Warp, Malevolence,
Petrification Statue, Precision, Pride, Purity of Fire, Purity of Ice, Purity of Lightning (the Heist mods), Reckoning, Scorching Ray,
Summon Stone Golem, Vaal Impurity of Fire, of Ice and of Lightning, Wrath, Zealotry. Most name skills with no granted effect in this build
(Bear Trap, Envy, Gluttony of Elements, Haste...); the others match more than one effect or gem (e.g. Lightning Warp). The six
`local_display_triggers_level_x_*` mods in `ModGrantedSkills` hold level 1; the other 155 state no level (`UniqueGrantsBlinkSand1`:
`unique_blink_sand`, value [1,1], no level text). `combat.granted.resolve` uses the stated level, with `source_level` as the override
and the only source for the rest.

Block: `defence_taken.block_chances` and `fields` no longer clamp the maximum to 90; `reference_cap` / `reference_block_cap=True`
restores it, and `scripts/check_defence_taken.py` passes it, so no #326/#316 evidence row changes. A default engine build with a
maximum block above 90 now keeps it (opt-in path only). `flasks.apply_defences` follows the same rule (no clamp; `reference_block_cap=True` or `block_max` clamps).

The sheet's deflect estimate truncates (`cvttss2si`) and the engine does the same since #388 (`combat.client_rules.deflect`). It is read
only with the opt-in defence stats, so no pinned digest moved. The sheet's armour estimate rounds half away from zero, as the engine does.

## Wired

`catalog.engine_constants` now reads `ARMOUR_RATIO` (10), `RESIST_FLOOR` (-200), `DEFLECT_RATING_SCALE` (0.12),
`DEFLECT_ACCURACY_SCALE` (150 = 100 * 1.5), `DEFLECT_ACCURACY_OFFSET` (50 = 150 - 100) and `DEFLECT_CHANCE_CAP` (95) from
`catalog.client_executable`. Old and new values are equal. `MAX_RESIST_CAP` stays from the client text and a test checks it equals the
code's 90. `BLOCK_CHANCE_CAP` stays declared for the reference flag only. Tests: `tests/unit/test_client_executable.py`.
