# Passive node modifiers (#237)

`pob2opt/catalog/passives.py` turns client passive rows into modifier rows that
gear (#238) and the hit model (#239) can share. It reads `PassiveSkills`
(`PassiveSkillGraphId`, `Stats` refs, `Stat1Value..Stat7Value`) and `Stats`.
Values must be exact integers (bool refused).

Since #259 the rows of a node stat come from the client stat lexicon (see "Rows from the client lexicon" below), not
from the hand table `_STATS`. The hand table is PoB-derived and retired from the engine with `gear_mods/1` (#259, PR 2); it is
`scripts/pob_stat_table.py`, the reference set and the pinned stat list of tests and audits. The sections below that describe
`_STATS`, `_DEFENCE_STATS` and `_WEAPON_STATS` describe that table.

## API

* `project_passives(tables)`: `{graph_id: {graph_id, id, name, stats: [[stat_id, value]]}}`.
  A duplicate graph id or a bad reference is refused.
* `node_modifiers(index, allocated)`: `{"rows": [...], "refusals": [...]}` for a set of
  graph ids, in id order. An unknown or repeated id raises. A refused stat is
  reported, not raised, and does not hide the modeled stats of the same node. The index must come from `load` (it
  carries the derived stat results); a plain dict raises when a node has stats.
* `classify(stat_id)` is gone (it was the hand table's refusal reason); `scripts/pob_stat_table.classify` keeps it for the audits.
* `pob_row(mod, flag_bits)` moved to `scripts/pob_oracle.py` as `pob_mod_row` (#259, #267): translating a PoB mod is test
  tooling, not shipped code. The hand tables (`_STATS`, `_EXTRA`) moved to `scripts/pob_stat_table.py` when `gear_mods/1` and
  typed-hit/4 were retired (#259, PR 2).

## Row shape

`{source, stat, name, kind, value, damage_types, tags_required, keywords_required}`

* `source`: `passive:<graph_id>`. `stat`: client stat id.
* `name`: PoB modifier name (`Damage`, `FireDamage`, `ElementalDamage`, `CritChance`,
  `CritMultiplier`, `Accuracy`, `Speed`, `Str`, `Dex`, `Int`).
* `kind`: `INC`, `MORE` or `BASE`. `value`: the client value, sign kept.
* `damage_types`: tuple for typed names (`ElementalDamage` is fire, cold, lightning),
  `None` for generic damage and for non-damage names.
* `tags_required`: from PoB ModFlag: the hit must have these (`Attack, Spell, Hit, Cast,
  Melee, Area, Projectile`). `Cast` is PoB's cast flag, kept apart from `Spell`.
* `keywords_required`: from PoB KeywordFlag: the skill must have these keywords
  (`Attack, Spell, Hit`). A keyword also covers damage over time, a hit tag does not.
  `elemental_damage_with_attack_skills_+%` is a keyword row, `attack_damage_+%` a tag row.

## Stat table

Data in `_STATS`: client stat id to one or more templates. Covered: generic, typed
and elemental damage; attack, spell, melee, projectile, area and attack-area and
spell-area damage; physical and cold attack damage and elemental attack-skill
damage; crit chance and crit damage bonus (generic, attack, spell); accuracy
(INC and BASE); attack, cast and skill speed; Str, Dex, Int (BASE, `+%`, pairs and
all-attributes expanded to three rows). No unconditional MORE stat exists on the
passive tree (all `_final` stats are conditional), so no MORE row is produced yet;
the kind is supported by the shape and by `pob_row`.

Each entry was chosen because PoB 0.23.1 parses the same stat to the same name,
kind, flags and keyword flags with no tags. `check_passives.py` re-verifies this.

## Defence and weapon-class stats (#251)

`_DEFENCE_STATS` and `_WEAPON_STATS` extend the table (now in `scripts/pob_stat_table.py`); `all_templates()` lists all three. A scope picked the
table: `"all"` (default) or `"hit"`, the typed-hit/4 table, where the new stats were refused with their old
reasons. Gear scope now only decides whether a local armour stat is the item's own row (`gear.item_modifiers`).

* Defence rows (PoB names, no tags): `Life`, `Mana`, `EnergyShield`, `Evasion`, `Armour` (BASE and INC),
  `ArmourAndEvasion` INC, `Spirit`, `FireResist`, `ColdResist`, `LightningResist`, `ChaosResist`,
  `ElementalResist` (BASE), `<Type>ResistMax` and `ElementalResistMax` (BASE). `global_armour_evasion_energy_shield_+%`
  gives Armour, Evasion and EnergyShield INC; the three `<element>_and_chaos_damage_resistance_%` stats give two rows.
  PoB's `{type = "Global"}` tag on `EnergyShield` INC is not a condition (ModParser 2622) and `pob_row` ignores it.
* Weapon-class rows: the row has `weapon_class`, a sorted tuple of PoB ModFlag weapon names (`Axe, Bow, Claw, Crossbow,
  Dagger, Flail, Mace, Spear, Staff, Sword, Wand, Warstaff, Talisman, Unarmed, Weapon1H, Weapon2H, WeaponMelee,
  WeaponRanged`) that the equipped weapon must all satisfy. Rows without a requirement have no `weapon_class` key.
  Covered: `<weapon>_damage_+%`, `<weapon>_attack_speed_+%`, `<weapon>_critical_strike_multiplier_+`,
  `bow_accuracy_rating_+%`, one and two handed (melee) damage, attack speed and accuracy, `melee_accuracy_rating_+%`.
  Nothing applies them yet.
* Refused: block, deflection, regeneration, leech, per-count and conditional stats, local armour, evasion and energy
  shield, and every stat PoB's data does not exercise (`fire_and_cold_damage_resistance_%` and the other two element
  pairs, `resist_all_%`, `additional_maximum_all_resistances_%`: no PoB parse to compare with).
* Every new template is compared with PoB on a tree node or an item mod. Offline (excerpts, PoB 0.23.1 parser, tree 1_0):
  1340 comparable nodes, 1028 hit rows, 410 defence rows, 119 weapon-class rows, 0 mismatched.
  Templates seen only on items (`check_gear.py`): `base_maximum_fire_damage_resistance_%`,
  `additional_maximum_all_elemental_resistances_%`, `base_spirit_from_equipment`, the three chaos pairs.

## PoB flag translation

PoB ModFlag names `Attack, Spell, Hit, Cast, Melee, Area, Projectile` map to
`tags_required` and KeywordFlag names `Attack, Spell, Hit` to `keywords_required`,
kept separate. Any other set bit
(weapon, totem, damage type, dot, composite masks) is refused as
`unsupported flag <name>` or `unsupported keyword <name>`.

## Refusal reasons

A stat outside the table is refused with a reason from its id (labels only, in
`_REASONS`): display only, map or league mechanic, condition or enemy state,
scaled per count or stat, weapon specific, minion companion or ally, conversion
extra or added damage, ailment buildup or status, defence resource or recovery,
penetration, area duration cooldown or movement, critical or damage with unmodeled
scope, else `unmodeled stat`. In a PoB mod, any tag is refused: `condition`,
`multiplier`, `per stat`, `actor or enemy condition`, `distance`,
`multiplier threshold`, `unknown tag <type>`; other types give `unsupported type`
or `unmodeled modifier <name>`.

## Switchable nodes (#289)

Some tree nodes are switchable: the client replaces them for a class or an ascendancy. A Witch holding node 17973 (Rapid Recharge, +12% recharge rate
and 12% faster start) reads node 48926 (Living Death, +15% minion maximum Life and 15% faster minion revive) instead. The client tables are
`ClassPassiveSkillOverrides` (`CharacterToOverrideFor`, `SkillToOverride`, `Override`) and `AscendancyPassiveSkillOverrides` (`AscendancyToOverrideFor`, the
same two columns). `SkillToOverride` and `Override` are `PassiveSkills` rows; the option is an ordinary node with its own graph id and stats, so the stat text of
a snapshot already holds it. Build 27491293: 255 class options (Witch 23, Marauder 32, Warrior 32, Duelist 30, Mercenary 30, Shadow 35, Monk 35, Huntress 18, Druid 20;
Sorceress, Ranger and Templar have none) over 158 nodes, and 13 options of the ascendancy `Witch3b`. No node has both a class and an ascendancy option.

`catalog.passives/3` is `/2` plus `overrides`: `characters` and `ascendancies` (every client class name and ascendancy id), `class` (`character`, `id`, `node`, `to`) and
`ascendancy` (`ascendancy`, `node`, `to`), sorted. `capture(install, tools, overrides=True)` and `python -m pob2opt.catalog.passives ... --overrides` write it (a third
reader pass, `--overrides`); without the flag `capture` is the `/2` snapshot it was, with the same hash. `load` takes both. On `/3` it checks the lists, integer
graph ids, both ends present in `nodes`, known class names and no repeated `(class, node)`, and sets `PassiveIndex.overrides` (`{"class": {name: {node: to}}, "ascendancy": {...}}`, None on `/2`).

`node_modifiers(index, allocated, character=None, ascendancy=None)` and `combat.modifiers.collect(..., character=None, ascendancy=None)` take the build's class name
(`Witch`) and ascendancy id (`Witch3b`). `resolve_node` gives the class option, else the ascendancy option, else the node. The rows keep the source `passive:<allocated id>`.
With neither argument nothing is switched, so every existing caller, snapshot, digest and pinned scenario reads what it read before (opt in). A class or ascendancy the snapshot
does not know, or an index without options (`/2`) given a class, is refused with `ValueError`. The class order is arbitrary: no client node has both options.

Scorer opt-in: `client_score.from_client(..., passives="v3")` loads `/3` (its hash is the passives hash) and the rule id gains `+options`. `Build.ascendancy` and
`HitRequest.ascendancy` (default None) name the ascendancy; `build.class_name` and it then reach every `modifiers.collect` of the hit (`damage_replay`), the defences
(`defences(..., ascendancy=)`) and the mana model (`mana_model.raw_stats(..., character=, ascendancy=)`) through `modifiers.options_of`, which is empty for a `/2` index. Without
the opt-in nothing changes. Jewel radius reads are refused by the scorer today, so they never see a switched node.

Oracle (`scripts/check_switchable_pob.py`, `scripts/pob_switchable_runner.lua`, evidence in `docs/evidence/P09/switchable/README.md`): the options PoB reads equal the client's for 169
(class or ascendancy, node) pairs; the unconditional rows of 1794 allocated nodes over 11 specs (10 classes and the Witch with the Abyssal Lich ascendancy) equal PoB's mods; and PoB's energy shield and recharge outputs move as the
switched rows say.

## Parity check

## Snapshot

`python -m pob2opt.catalog.passives --install $game --tools $tools` prints the
build and the content hash of a `catalog.passives/2` snapshot (`schema`,
`sources` as in `catalog.typed_damage`, `nodes` sorted by graph id, `stat_text`). `stat_text` holds, for every stat on a
node, its `Stats` row fields (`Id`, `IsLocal`, `IsWeaponLocal`, `Semantic`; null when the stat is not in the table) and its
parsed English description entry (null when it has none), from a second reader pass (`--stats`).
`load(snapshot, digest, only=None)` returns a `PassiveIndex`: `{graph_id: node}` plus `.derived`, the `client_stats.derive`
result of every stat (computed at load with the vocabulary in `fixtures/stat_lexicon.json`). It refuses a wrong schema or
hash with `invalid or stale passives snapshot`, and malformed or duplicate entries (node object, int graph id, `[str, int]`
stats, `stat_text` items) with `ValueError`. `only` (a set of stat ids) pins the stat set: every other stat is refused as
`not in the pinned stat set`. Audits use it to reproduce an older stat list.

## Parity check

```powershell
python scripts/check_passives.py --install $game --tools $tools --passives-hash $hash --pob pob_nodes_1_0.json
python scripts/check_passives.py --excerpt passives.json --pob pob_nodes_1_0.json
```

For each node with a modeled stat, the rows are compared with PoB's mods (name,
kind, value, damage types, translated tags). The script prints the build, coverage
by reason (nodes and stat occurrences), a records digest, and comparable, missing,
name-differs and mismatched counts. It also checks, and exits 1 on:

* any mismatch;
* a modeled stat template with no identical PoB match on any node (listed;
  `--allow-uncompared` waives it). Currently `additional_strength`,
  `additional_dexterity`, `additional_intelligence`, whose nodes are not in PoB's tree;
* a PoB mod that carries the value of a modeled stat line (and of no unmodeled line on
  the node) but has no row, unless allowlisted in `EXTRA_OK`: `WarcrySpeed` and
  `TotemPlacementSpeed` (`skill_speed_+%`), `All`, `DexInt`, `StrDex`, `StrInt`
  (attribute aggregates). Attribution by value is a heuristic.

**Parity source.** PoB's 1_0 tree from `2e216b1` (the client is 1.0), parsed with
PoB 0.23.1's parser: 914 comparable nodes, 1028 rows, 0 mismatched. 396 modeled
nodes are absent from that tree. Their id prefixes (`physical_witch`, `*_class_start`,
`attack`, `Ascendancy*`, `QuestFlagReward*`) look like character tree ids, not atlas
or league trees, but the check cannot say whether they are placed on the tree.

Against the older tree 0_5 (0.23.1) 72 rows differed in value or stat. That is tree
drift, classified `drift: ...`; `--allow-drift` stops it failing the run. Kind, tag
or conditional-parse mismatches always fail.

## Reviewed snapshot

Steam build 27491293: passives hash
`a2767393b09f2e304ad48bebd9f96868445c2048d8ff505482368c82c17fd9e7`, audit records
digest `58ce0ea1526ea383b02a4118de27dc0ab66fc82286f1418d5471a2fe94680245`.
The 396 modeled nodes absent from PoB's 1_0 tree have legacy or class-start ids
(for example `physical_witch`, `*_class_start`) and three `QuestFlagRewardPassiveTattoo*`
rows; whether any is placed on the live tree is unconfirmed.
The three attribute templates never compared on tree nodes (`additional_strength`,
`additional_dexterity`, `additional_intelligence` as `Str`, `Dex`, `Int` BASE) match
PoB's parse of the item mods `Strength1`, `Dexterity1` and `Intelligence1`, which use
the same client stat ids. The audit runs with `--allow-uncompared` for them.

## Client-derived stats (#246)

`catalog/client_stats.py` derives templates from the client's Stats table and stat descriptions. It is measured against these
hand tables and PoB. Since #259 passive rows come from it (see "Rows from the client lexicon" below); gear and supports still use the hand tables. See `ascendancy.md`.


## Rows from the client lexicon (#259)

Rule: engine data and rules come from the game client; PoB is a development reference and a test oracle only.

A node stat gives the rows of `client_stats.derive` (docs/specs/ascendancy.md): the stat's `Stats` row and the English text of
its description, read with the engine's vocabulary. Row shape as above plus `requires` (the game's condition words), and
`scale` (the display factor of the text's handlers, when not 1) or `unapplied` (`open subject`, `no consumer for <name>`)
when set. A stat the lexicon cannot read is a refusal with the lexicon's reason (`no description text`, `text is not a
sentence shape the grammar reads`, ...). The engine's tags are what the game text says: the lexicon rows carry no `Hit`
tag (PoB adds `Hit` to weapon-class and some hit-scoped rows; the text does not).

Which rows apply is decided by the consumers, not by the table:

* Hit (`combat.modifiers.bucket`): a row with `requires`, `unapplied`, a `weapon_class` or a `scale` stays unapplied with
  that reason; so does a kind other than INC, MORE or BASE (FLAG, EXTRA, CHANCE, ...) and a name the hit does not read.
  Only unconditional named rows (no condition, no weapon class, no scale) are applied. Defence names on a node are
  unapplied (`modifier name not used by the hit`) where the old hit scope refused them.
* Defences (`combat.defences.defences`): `requires`, `weapon_class`, `scale` and `unapplied` rows are ignored (listed);
  an unconditional MORE row of a defence name is refused as `<name> MORE not summed`, as before.
* Scope: `collect(..., scope)` and `node_modifiers` no longer take a scope for passives (the rows are the same in both).
  Gear keeps its scopes.

Rows with `requires`, FLAG rows and open-subject names are therefore listed and unapplied. A scaled row is unapplied
because the consumers do not convert units: the one such row on the tree is
`attack_additional_critical_strike_chance_permyriad` (CritChance BASE, scale 1/100).

### The hand table as a reference

A unit test (`test_lexicon_rows_equal_the_hand_rows`, with the wording fixture `tests/hand_stat_text.json`: the
`Stats` row fields and parsed description entries of the 97 hand-table stats, from build 27491293) asserts that the lexicon
rows equal the hand rows for every hand-table stat. The one permitted difference is PoB's `Hit` tag (27 stats: weapon-class and
attack-speed rows). `check_client_stats.py` repeats the comparison on the real client (66 exact, 27 `Hit` only, 0 other) and
`check_passives.py` compares the lexicon rows with PoB's parse on the tree with the same single allowance (`Hit` is dropped
from PoB's side only when the client row lacks it): 1347 comparable nodes, 1569 rows (hit 1028, defence 415, weapon-class
126), 0 mismatched; 26 ascendancy scenarios, 0 problems. Any other difference blocks the switch.

The hit-table stat list `PINNED` of `check_typed_v4.py` (its own independent tables) equals `passives._STATS` (test). The
hand table stays in `passives.py`: typed-hit/4 and /5 gear read it, and tests and audits use it as the reference. typed-hit/6 reads gear from the lexicon (`typed-hit-6.md`).

### What the switch changes

Unconditional named rows on the tree that the hand table did not have (`check_passives.py`): 39 rows of 19 stats. None reaches
the hit: 33 carry a weapon class (`claw_damage_+%`, `mace_damage_+%`, `physical_bow_damage_+%`, ...) and stay unapplied; 1 is
scaled (`attack_additional_critical_strike_chance_permyriad`); 5 are MORE rows of defence names
(`oracle_maximum_life_+%_final`, `oracle_maximum_mana_+%_final`, `titan_maximum_life_+%_final`,
`master_of_elements_evasion_rating_+%_final`, `witchhunter_armour_evasion_+%_final`) and are refused as not summed. So 0 rows
enter the hit scope and 0 enter the defence totals; 0 applied rows changed value.

### Audits and digests

`catalog.passives/2` has a new snapshot hash, `ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a` (build 27491293).
The nodes, and so the `check_passives.py` records digest, are unchanged:
`58ce0ea1526ea383b02a4118de27dc0ab66fc82286f1418d5471a2fe94680245`.

* The typed-hit/4 and /5 scenario audits are pinned to the old hand-table stat list (`check_typed_v4.PINNED`) through a pinned
  passives index. Their records digests reproduce: typed-hit/4
  `664076cae151f765262f75be76e490f16e855a5fb2c9fd19deff9045863a60d8`, typed-hit/5
  `a12ee642954391e3d1932de870c99282c693598003c0b365123397f7faecfba1`. `expect()` recomputes only the pinned stat set; the PoB
  scenario sets (run on the full lexicon) carry the new rows.
* New group (`check_typed_v4.py`, "lexicon scenarios"): one scenario per tree stat the lexicon reads and `PINNED` lacks, on an
  attack and a spell (3294 scenarios, 1647 stats). The engine's hit must equal the recomputation over the pinned stats of the
  node, and every row and refusal of the node must be applied, unapplied (with the reason) or refused. Records digest
  `4bfd2fc749c7a2c7ed3a28d2e1e3c6bcbd23d45e53a8e623bd1f243680d709a2` (88 applied rows, all of pinned stats on the same nodes;
  4952 unapplied; 378 refused).
* `check_defences.py` runs on the full lexicon: 48 of 48 (records `462c994a1447808c76e77ae7f50f16a69c3a829fce3c3932de17ed534532e8e2`)
  and 39 of 39 (`d6f2bea7a405eaa4e23c000016e8ac276935a2cd0dbbc8c7435e29a50597fda1`) reproduce.
* typed-hit/4 over the 39 PoB hit scenarios: 21 exact, 16 allowed (same causes), 2 skipped; /5: 23 exact, 14 allowed, 2 skipped.

### PoB scenario set for lexicon stats

`docs/evidence/P07/lexicon-2e216b1/` (PoB 0.26.0, 31 scenarios, 195 targeted stats; README there has the commands and the cause of each allowed
scenario). `check_defences.py`: 26 ok, 5 mismatch (all five are rows listed as ignored or refused: MORE rows not summed, keystone and doubling
FLAG rows). `check_typed_v5.py --pob-hits`: 10 ok, 8 mismatch, 7 refused, 6 unmapped. Two mismatches (a dagger and a bow scenario) are the
weapon-class rows left unapplied: with them applied both equal PoB. The others are gear refusals, passive gain-as and keystone FLAG rows.
`--targets targets.json` prints per targeted stat whether its rows were applied, unapplied (with the reason) or refused. In the hit, 0
of the 195 are applied (154 unapplied, 22 refused, 19 not run); in the defences, 28 are applied (existing defence stats), 148 unapplied and 19 refused.

### Gear and supports (measured; gear switched in typed-hit/6, see `typed-hit-6.md`)

`check_client_stats.py` (build 27491293): gear keeps the hand table and its local tables. Of the 97 hand-table stats, 58 are on
item mods: the lexicon reproduces 57 exactly and 1 differs only by the `Hit` tag. The 25 stats of the local tables (weapon and
armour local blocks) are refused by the lexicon as item-local. The v2 support table (`hit_supports._STATS`, 26 stats): the
lexicon reproduces 2 exactly; 23 have no description text (support text is not in the three description files read) and 1
has a negative variant without a negate handler.

### Open subjects for the next vocabulary round

Subjects the vocabulary lacks (rows named `text:<subject>`, unapplied), the top 30 by node count on the tree and by mod count
on items (`check_client_stats.py --open-subjects 30`; the stats column is the number of stat ids with that subject; a
`kind:` prefix is a sentence shape other than increased, more or "+X to"):

Tree, by nodes:

```
    583 nodes    1 stats  any_attribute
    117 nodes    6 stats  stun_buildup
     90 nodes    2 stats  freeze_buildup
     83 nodes    2 stats  block_chance
     80 nodes    1 stats  fishing_range
     53 nodes    1 stats  chance:to_birth_an_additional_item
     50 nodes    4 stats  percent:armour_also_applies_to_elemental_damage
     49 nodes    2 stats  slowing_potency_of_debuffs_on_you
     48 nodes    1 stats  chance_to_shock
     47 nodes    1 stats  flammability_magnitude
     46 nodes    1 stats  fishing_line_strength
     44 nodes    7 stats  effect
     43 nodes    4 stats  chance_to_inflict_ailments
     41 nodes    1 stats  elemental_ailment_threshold
     40 nodes    2 stats  magnitude_of_poison_you_inflict
     35 nodes    4 stats  amount_of_life_leeched
     35 nodes    1 stats  presence_area_of_effect
     28 nodes    1 stats  knockback_distance
     28 nodes    1 stats  mana_recovery_from_flasks
     27 nodes    1 stats  life_recovery_from_flasks
     27 nodes    1 stats  magnitude_of_jagged_ground_you_create
     25 nodes    2 stats  poison_duration
     24 nodes    2 stats  movement_speed_penalty_from_using_skills
     24 nodes    1 stats  totem_damage
     23 nodes    1 stats  chance_to_contain_strongboxes
     23 nodes    2 stats  percent:damage_is_taken_from_mana_before_life
     23 nodes    1 stats  recover:maximum_energy_shield_to_your_stun_threshold
     22 nodes    2 stats  magnitude_of_ailments_you_inflict
     22 nodes    3 stats  recover:rage_on_melee_hit
     22 nodes    1 stats  warcry_cooldown_recovery_rate
```

Items (item-domain mods), by mods:

```
     80 mods    1 stats  global_evasion_rating_and_energy_shield
     58 mods    1 stats  light_radius
     49 mods    3 stats  rarity_of_items_found
     39 mods   19 stats  recover:maximum_life
     38 mods    1 stats  percent:damage_taken_recouped_as_life_mana_and_energy_shield
     31 mods    1 stats  level_of_all_spell_skills
     30 mods    3 stats  recover:damage_as_extra_fire_damage
     28 mods    1 stats  level_of_all_cold_spell_skills
     27 mods    7 stats  damage_taken
     27 mods    1 stats  level_of_all_fire_spell_skills
     27 mods    1 stats  level_of_all_physical_spell_skills
     27 mods    3 stats  recover:damage_as_extra_cold_damage
     26 mods    1 stats  level_of_all_chaos_spell_skills
     26 mods    1 stats  level_of_all_lightning_spell_skills
     26 mods    3 stats  recover:damage_as_extra_lightning_damage
     25 mods    3 stats  chance:to_fire_an_additional_projectile
     25 mods    2 stats  recover:damage_as_extra_chaos_damage
     24 mods    8 stats  attack_and_cast_speed
     23 mods    1 stats  flask_life_recovery_rate
     21 mods    1 stats  level_of_all_minion_skills
     20 mods    3 stats  energy_shield_recharge_rate
     20 mods    1 stats  level_of_all_melee_skills
     18 mods    2 stats  curse_magnitudes
     18 mods    1 stats  presence_area_of_effect
     17 mods   15 stats  recover:life
     16 mods    1 stats  level_of_all_projectile_skills
     16 mods    4 stats  mana_reservation_efficiency_of_skills
     16 mods    2 stats  percent:damage_is_taken_from_mana_before_life
     15 mods    6 stats  block_chance
     15 mods    1 stats  flask_mana_recovery_rate
```


## Passive tree (#303)

`catalog.passives/4` is `/3` plus a `tree` section (`python -m pob2opt.catalog.passives ... --tree`; the snapshot also records the files and bundles read for it). `/2` and `/3` load as before with `index.tree = None`, and their digests do not change (build 27491293: `/2` `ae8a3f68...`, `/3` `efe2941b...`).

* Source: `Metadata/PassiveSkillGraph.psg`, the file of the `PassiveSkillTrees` row `Default`, read through `scripts/client_files.mjs` (`bin:` argument, base64 in `raw["binary"]`). Version 3 layout: a small header, the root ids (u64), then groups. Only ids and links are read; the group header (`f32 f32 u32 u32 u8`), the two `u32` after each node id and the `i32` after each link are skipped (see the `parse_graph` docstring). The reader (`catalog.passive_tree.parse_graph`) refuses a file it does not consume exactly or whose links and roots leave the graph.
* On-tree set: the graph nodes minus those of an ascendancy the client marks unused (`Ascendancy.Disabled`, or a name starting `[DNT-UNUSED]`). Build 27491293: the table has 10948 rows, the graph 5615, 10 unused ascendancies hold 170 of them, so 5445 are on the tree.
* Class starts: the graph roots. `PassiveSkills.Characters` of a root names its characters (Ranger and Huntress share one root). Ascendancy starts: rows with `IsAscendancyStartingNode`. `tree.ascendancies` lists the nodes of each ascendancy and the character it belongs to (the `Ascendancy` table's `Character` link). Edges are the graph links, undirected (self links dropped); `tree` holds them sorted.
* A node with no link at all (quest rewards, anoint-only rows, extra jewel sockets; 42) is detached: on the tree, granted, never walked to.

Opt-in checks, `tree=` on `passives.node_modifiers`, `modifiers.collect` and `client_score.ClientScorer` (`from_client(passives="v4", tree=...)`). The default `""` checks nothing and reads every row as before.

| `tree=` | Refuses | Rule suffix |
|---|---|---|
| `"on-tree"` | an allocated row not in the on-tree set (`passive node N is not on the passive tree`) | `+tree` |
| `"connected"` | also a linked node that no allocated path joins to the character's start (`... is not connected to the <character> start`); needs a client class name | `+tree-connected` |

The walk starts at the character's root, which is free (listing it is allowed). With `ascendancy` given, the start of that ascendancy is free too; without it a node of an ascendancy needs its start allocated. Other roots are never walked through. Ascendancy nodes must belong to the character (Ranger and Huntress share a root but not ascendancies), come from one ascendancy, and from the declared one when `ascendancy` is given; each breach is a reason. The snapshot loader refuses repeated unused ascendancies and a character without a start. `node_modifiers` and `collect` raise `ValueError` with every reason; `ClientScorer` returns a refused score (`passives: ...`). The checks need a `/4` index (`ValueError` otherwise). The damage and defence replays do not check: the scorer does, before replaying.

PoB comparison (oracle only, `scripts/check_passive_tree_pob.py`): evidence in `docs/evidence/P09/passive-tree/README.md`.
