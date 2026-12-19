# Passive node modifiers (#237)

`pob2opt/catalog/passives.py` turns client passive rows into modifier rows that
gear (#238) and the hit model (#239) can share. It reads `PassiveSkills`
(`PassiveSkillGraphId`, `Stats` refs, `Stat1Value..Stat7Value`) and `Stats`.
Values must be exact integers (bool refused). Nothing is wired into `combat/*`.

## API

* `project_passives(tables)`: `{graph_id: {graph_id, id, name, stats: [[stat_id, value]]}}`.
  A duplicate graph id or a bad reference is refused.
* `node_modifiers(index, allocated)`: `{"rows": [...], "refusals": [...]}` for a set of
  graph ids, in id order. An unknown or repeated id raises. A refused stat is
  reported, not raised, and does not hide the modeled stats of the same node.
* `classify(stat_id)`: refusal reason, or `""` when modeled.
* `pob_row(mod, flag_bits)`: translate one PoB mod to the row shape, or raise
  `ValueError` with the refusal reason.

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

`_DEFENCE_STATS` and `_WEAPON_STATS` extend the table; `all_templates()` lists all three. A scope picks the
table: `"all"` (default) or `"hit"`, the typed-hit/4 table, where the new stats are refused with their old
reasons. `collect` uses `"hit"`, so typed-hit/4 and /5 results do not change.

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

## Parity check

## Snapshot

`python -m pob2opt.catalog.passives --install $game --tools $tools` prints the
build and the content hash of a `catalog.passives/1` snapshot (`schema`,
`sources` as in `catalog.typed_damage`, `nodes` sorted by graph id).
`load(snapshot, digest)` returns `{graph_id: node}`. It refuses a wrong schema or hash
with `invalid or stale passives snapshot`, and malformed or duplicate entries (node
object, int graph id, `[str, int]` stats) with `ValueError`.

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
hand tables and PoB but not yet wired into `node_modifiers`. See `ascendancy.md`.
