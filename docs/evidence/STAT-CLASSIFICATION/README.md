# Stats without a combat number (#377)

`scripts/stat_status.json` holds the classified stats. `coverage_map.py` gives their unread units the status and counts them in
`discovered` (modeled, non_scoring, server_side over all units). `modeled` and its denominator do not change.

- `non_scoring`: no effect on damage, defence, recovery, resources, speed, area or uptime. Evidence per stat: the description entry
  (file:line, no text), the dump table that maps it, or the reader functions in the executable (RVAs).
- `server_side`: a gameplay effect whose rule was searched in descriptions, tables and executable and is not there. No entry yet:
  the effects without a model all state their rule in the description, or the client shows nothing to say what the effect is.

`open.json` lists the unclassified stats of the four families: `described` (a description entry exists, mostly combat or item
rules to assign), `read_by_client_without_text` (the client reads it, the readers are not studied), `no_text_no_reader` (unknown).

Choices:

- A name alone is not evidence. No description, table mapping or studied reader: the stat stays missing.
- Light radius is non_scoring although the client has converter stats that turn it into accuracy, damage, area or ignite
  magnitude. The converters stay missing. Modeling one makes it read `light_radius_+%`, and the map then fails until the entry is
  removed. The same holds for rarity and quantity.
- `dummy_stat_display_nothing` and `display_passive_attribute_text` stay missing: mods whose only stat is the dummy include
  combat rules, and the second is the +5 attribute of a passive node.

Reproduce (the scan needs a Python with pefile and capstone):

```
python scripts/stat_status_build.py --list > ids.txt
<venv python> scripts/stat_status_scan.py --stats-file ids.txt --json scan.json
python scripts/stat_status_build.py --scan scan.json
```

`open.json` also needs the scan of every stat of the four families and `--collection <coverage_map cache>/collection.json`.
