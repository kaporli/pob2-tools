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
`base_deal_no_damage`, where the engine gives no hit (`catalog/no_damage.py`). Its walk stops at `deal_no_damage`. Units a scoring path
claims keep their status.

## Rules per unit (#385)

`dummy_stat_display_nothing` says "display nothing", so each modifier that carries only it is decided by its own rows (the `units`
section of `stat_status.json`).

- Grants a skill (`ModGrantedSkills`): non_scoring. The grant is its own unit, still missing.
- In use (`RogueExileModBonuses`, `Incursion2MutatedUniqueModsClient`, or a row number in `UniqueSoulEntrapment._col5`, an untyped
  column whose rows are all `UniqueDomhan` modifiers) and of mod type `DummyStatDisplayNothing`: server_side.
  Searched: the modifier ids in the executable strings and the dumped text files. None found.
- The rest: missing. Its mod type names a rule, `RogueExileModBonuses` gives it another stat, or no table shows the row in
  use.

`display_passive_attribute_text` is `modeled_declared` on passive nodes: the scorer takes the attribute from `Build.choices`.
On modifiers it stays missing.

`open.json` lists the unclassified stats of the four families. `combat`: to be modeled, assign by family. It holds the stats
with a description entry and the stats whose id states a quantity the client loads; the latter is judged by name, their readers
were not read one by one. `undecided`: item crafting and legality, tree allocation, looks without proof, targeting and
animation flags, and names that say nothing. The readers of `should_use_additive_aiming_animation` (0x1cfc390) and
`precise_cursor_targeting_uses_contact_point_height_offset` (0x1c24190) compute an animation blend and an aim height; neither
shows that no hit is affected, so they stay missing.

`scripts/stat_status_walk.py` walks every classified stat downstream in the stat index: derived stats over any number of
steps, the functions that read the stat or a derived one, and the declared converter stats. The full walk, with index numbers
and function addresses, stays beside the index (`stat-closure.json`); `closure.json` holds ids only. Every
derived stat and function has a verdict (display, inventory, loot, art, sound, no hit). `apply` fails when a classified stat feeds a stat a scorer
claims or one that is still open. A function that reads a classified stat beside a converter stat is not a registration input:
that link exists only where declared (`CONVERTERS` in `stat_status_build.py`).

Table evidence counts only from tables that map art (or lay out the character panel). Executable evidence is a listed reader
that was read; `scripts/stat_status_build.py` checks it loads the index, and against the stat index (#374) when that database is
present.

Choices:

- A name alone is not evidence. No description, table mapping or studied reader: the stat stays missing.
- A stat that feeds a converter stays open: light radius, item rarity and item quantity have converter stats that turn them into
  accuracy, damage, area, ignite magnitude or life. The `open` section of `stat_status.json` records these with the converter
  functions, and `display_statset_hide_usage_stats`, `display_generic_ongoing_trigger_hide_energy_stats` and `extra_gore`,
  whose evidence was too thin.

Reproduce (the scan needs a Python with pefile and capstone):

```
python scripts/stat_status_build.py --list > ids.txt
<venv python> scripts/stat_status_scan.py --stats-file ids.txt --json scan.json
python scripts/stat_status_build.py --scan scan.json    # also rewrites closure.json, needs the stat index
```

`open.json` also needs the scan of every stat of the four families and `--collection <coverage_map cache>/collection.json`.
