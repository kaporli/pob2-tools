# Stats without a combat number (#377)

`scripts/stat_status.json` holds the classified stats. `coverage_map.py` gives their unread units the status and counts them in
`discovered` (modeled, non_scoring, server_side over all units). `modeled` and its denominator do not change.

- `non_scoring`: no effect on damage, defence, recovery, resources, speed, area or uptime. Evidence per stat: the description entry
  (file:line, no text), the dump table that maps it, or the reader functions in the executable (RVAs).
- `server_side`: a gameplay effect whose rule was searched in descriptions, tables and executable and is not there. No entry. No
  stat was searched exhaustively enough to claim absence. Name searches of the dump for `headhunter`, `insanity` and `Demigod`
  found buff names, art and texts, no rule to record either way.

`open.json` lists the unclassified stats of the four families. `combat`: to be modeled, assign by family. It holds the stats
with a description entry and the stats whose id states a quantity the client loads; the latter is judged by name, their readers
were not read one by one. `undecided`: item crafting and legality, tree allocation, looks without proof, targeting and
animation flags, and names that say nothing. The readers of `should_use_additive_aiming_animation` (0x1cfc390) and
`precise_cursor_targeting_uses_contact_point_height_offset` (0x1c24190) compute an animation blend and an aim height; neither
shows that no hit is affected, so they stay missing.

`closure.json` is the downstream walk of every classified stat over the stat index (`scripts/stat_status_walk.py`): derived
stats over any number of steps, the functions that read the stat or a derived one, and the declared converter stats. Every
derived stat and function has a verdict (display, inventory, loot, art, sound). `apply` fails when a classified stat feeds a stat a scorer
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
- `dummy_stat_display_nothing` and `display_passive_attribute_text` stay missing: mods whose only stat is the dummy include
  combat rules, and the second is the +5 attribute of a passive node.

Reproduce (the scan needs a Python with pefile and capstone):

```
python scripts/stat_status_build.py --list > ids.txt
<venv python> scripts/stat_status_scan.py --stats-file ids.txt --json scan.json
python scripts/stat_status_build.py --scan scan.json    # also rewrites closure.json, needs the stat index
```

`open.json` also needs the scan of every stat of the four families and `--collection <coverage_map cache>/collection.json`.
