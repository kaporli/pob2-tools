# Stats without a combat number (#377)

`scripts/stat_status.json` holds the classified stats. `coverage_map.py` gives their unread units the status and counts them in
`discovered` (modeled, non_scoring, server_side over all units). `modeled` and its denominator do not change.

- `non_scoring`: no effect on damage, defence, recovery, resources, speed, area or uptime. Evidence per stat: the description entry
  (file:line, no text), the dump table that maps it, or the reader functions in the executable (RVAs).
- `server_side`: a gameplay effect whose rule was searched and is not in the client. The entry records the dump search terms and
  hits and the stat index result, with the functions read, or, when nothing reads the stat, the index status, the count of
  run-time getter calls the index cannot attribute and the description entries, none with a text. A stat with a rule text can be
  modeled from the text and is not server_side. A stat id that holds the name of a popup, buff or skill is searched by that name
  too: the build fails until the stat is either listed with why that text states no rule, or left missing. Name searches of the dump for `headhunter`, `insanity` and `Demigod` found buff
  names, art and texts, no rule to record either way.

A yes or no flag without a number that the engine applies itself is `non_scoring` too (`HONOURED` in `stat_status.py`):
`base_deal_no_damage`, where the engine always gives no hit (`catalog/no_damage.py`). Its walk stops at `deal_no_damage`. Units a scoring
path claims keep their status. `display_statset_no_hit_damage` stays missing: the default score gives such a stat set a hit, only the
`open_skills` and deployables opt-ins refuse it.

## Rules per unit (#385)

`dummy_stat_display_nothing` says "display nothing", so each modifier that carries only it is decided by its own rows (the `units`
section of `stat_status.json`).

- Grants a skill (`ModGrantedSkills`): non_scoring. The grant is its own unit, still missing.
- In use (`RogueExileModBonuses`, `Incursion2MutatedUniqueModsClient`, or a row number in `UniqueSoulEntrapment._col5`, an untyped
  column whose rows are all `UniqueDomhan` modifiers) and of mod type `DummyStatDisplayNothing`: server_side.
  Searched: the modifier ids in the executable strings and the dumped text files. None found.
- The rest of the placeholder: missing. Its mod type names a rule, `RogueExileModBonuses` gives it another stat, or no table shows the row in
  use.

More rules, each with the unit it rests on (`needs_unit`: the build of the map fails when that unit is gone):

- `dummy_display_conquerors_*`: the line names the skill the modifier grants. The grant is its own unit.
- `display_skill_poisons_without_hit`: the panel table shows the poison rows for it. `display_fake_attack_hit_poison` or
  `display_fake_attack_hit_gas_poison` on the same skill states the rule and stays missing.
- `local_jewel_display_radius_change`: `local_jewel_effect_base_radius` on the same modifier holds the radius.
- `display_additional_socketable_mods_for_idols`: `local_non_fox_idols_gain_additional_socketable_mods` on the same modifier.

`connected_notables_grant_armour_display` is on one node and totals what its twelve connected nodes carry; the build compares the values.

`display_passive_attribute_text` is `modeled_declared` on passive nodes: the scorer takes the attribute from `Build.choices`.
On modifiers it stays missing. All 305 units are small passives that give 5 to the attribute the player picks: a combat number, so its
family is attributes and requirements.

## Start point and controls (#361)

- `targeting`: five stats that set where a projectile starts and which way it points. A score takes the targets met and their distance as declared inputs,
  and the readers give no count, hit, chance or time. This is a choice: a layout model that derives the targets from the start point would read them.
  `has_modular_projectiles_enabled` stays missing, one of its readers is a virtual function whose use is not known.
- `controls`: four stats for a queued key press, the aiming stance and the weapon set of an action.

## The family "light, visuals and other utility"

Its words (`display`, `dummy`, `visual`) also match stats that state a combat rule. `NOT_LIGHT` in `coverage_map.py` gives those the
family that owns them, status unchanged. What stays there and is missing:

- `dummy_stat_display_nothing` on modifiers whose rule is not settled (above), and the light radius and rarity feeders (converters).
- `display_reforged_currency_hash_*`: 0x2b4c6f0 names a currency from it and 0x2b4c9c0 uses the named modifier in the item's
  level requirement.
- `display_skill_deals_secondary_damage`: it feeds the panel's average damage of a hit.
- `totem_art_variation_from_ancestral_commander_unique`: too many derived stats to read.
- Names of a look without a text, a table or a reader: `local_coating_art_variation`, `*_divine_visual_effect*`,
  `banished_knight_armour_break_art_variation`, `companion_tangmazu_thurible_visual_effect`, `support_crazed_minions_*_visual`,
  `poison_vine_arrow_visual_max_poison`, `sandstorm_swipe_display`, `skill_display_projectile_total_is_limit`,
  `quality_display_gathering_storm_is_gem`.
- Labels that name something the client text does not explain on that stat: `display_golden_radiance`,
  `display_local_soul_captain_oran`, `dummy_display_is_obliterated`, `dummy_display_stat_bejewelled_base`.

Looked at in the other families and left missing:

- `skill_specific_stat_description_mode`: a selector of a skill's text, but the texts it selects state rules no other stat carries.
- `display_minion_monster_type`: a table maps one of its values to a monster, and `catalog/minion_stats.py` reads that.
- `disable_quadruped_head_control`, `disable_quadruped_head_movement_when_turning`: the readers turn a head; whether a
  projectile starts from it was not settled.
- `melee_defer_damage_prediction`, `has_modular_projectiles_enabled` (it also picks a start position), `used_by_*` (they pick a
  minion type), `skill_override_pvp_scaling_time_ms`, `pvp_skill_dot_attack_time_override_ms`, `local_is_survival_jewel`,
  `reforged_*_hash`, `base_actor_scale_+%`: a possible use in combat or in item rules, or no reader that settles it.
- `show_curse_hexblastable`: its reader calls the visual part of a curse, not read to the end.
- `active_skill_show_assassins_mark_crush_range`, `active_skill_show_freeze_range_from_freezing_mark`,
  `active_skill_show_overload_range_from_voltaic_mark`: a marker over enemies, but their text states the mark's rule.

`open.json` lists the unclassified stats of the four families. `combat`: to be modeled, assign by family. It holds the stats
with a description entry and the stats whose id states a quantity the client loads; the latter is judged by name, their readers
were not read one by one. `undecided`: item crafting and legality, tree allocation, looks without proof, targeting and
animation flags, and names that say nothing. The readers of `should_use_additive_aiming_animation` (0x1cfc390) and
`precise_cursor_targeting_uses_contact_point_height_offset` (0x1c24190) compute an animation blend and an aim height; neither
shows that no hit is affected, so they stay missing.

`scripts/stat_status_walk.py` walks every classified stat downstream in the stat index: derived stats over any number of
steps, the functions that read the stat or a derived one, and the declared converter stats. The full walk, with index numbers
and function addresses, stays beside the index (`stat-closure.json`); `closure.json` holds ids only. Every
derived stat and function has a verdict (display, inventory, loot, art, sound, no hit, town, experience). The walk stops at
`actor_scale_+%`: the classified stats reach it only in a town, hideout or heist hub. `apply` fails when a classified stat feeds a stat a scorer
claims or one that is still open. A function that reads a classified stat beside a converter stat is not a registration input:
that link exists only where declared (`CONVERTERS` in `stat_status_build.py`).

Table evidence counts only from tables that map art (or lay out the character panel). Executable evidence is a listed reader
that was read; `scripts/stat_status_build.py` checks it loads the index, and against the stat index (#374) when that database is
present. For a stat outside `READERS` the build takes the readers from the index and the check is the
verdict each function needs in `stat_status_walk.py`: a function nobody read fails the walk. The entry holds their number and what
they do, so the repository gets no new list of ids with addresses. Limits: a verdict holds for a function, not for a stat in
it, so a new entry needs its own look. A reader that changes in a later client build is not detected: read them again then.

Choices:

- A name alone is not evidence. No description, table mapping or studied reader: the stat stays missing.
- A stat that feeds a converter stays open: light radius, item rarity and item quantity have converter stats that turn them into
  accuracy, damage, area, ignite magnitude or life. The `open` section of `stat_status.json` records these with the converter
  functions, and `display_generic_ongoing_trigger_hide_energy_stats` and `extra_gore`, whose evidence was too thin.

Reproduce (the scan needs a Python with pefile and capstone):

```
python scripts/stat_status_build.py --list > ids.txt
<venv python> scripts/stat_status_scan.py --stats-file ids.txt --json scan.json
python scripts/stat_status_build.py --scan scan.json    # also rewrites closure.json, needs the stat index
```

`open.json` also needs the scan of every stat of the four families and `--collection <coverage_map cache>/collection.json`.
