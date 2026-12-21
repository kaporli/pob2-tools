# Client dump, real run (#337)

Build 27491293 (Steam `appmanifest_2694490`), `python scripts/client_dump.py build`, 91 s. Manifest:
[manifest-27491293.json](manifest-27491293.json). Method: [client-dump.md](../../specs/client-dump.md).

## Counts

- Schema tables for PoE 2: 1393. Parsed 1094 (543,346 rows, 94 tables empty). Failed 299:
  - 297 `absent`: the table file is not in this client (for example `Labyrinths`, `IncursionRooms`);
  - 2 `failed`: `MapPins` (row width 226/258) and `EndgameMapContentVisualIdentity` (40/43), schema drift.
- Columns that could not be read: 76 in 46 tables, all `array of unknown element type` (schema type `array`
  with no element type). Their cells are null. Listed per table under `failed_columns` in the manifest.
- Table files in `Data/Balance` with no schema entry: 9 (`unschemaed_tables`).
- Text files exported: 127,509 (`ao` 86,423, `ot` 10,397, `epk` 9,901, `trl` 6,500, `act` 2,224, `et` 1,938,
  `dgr` 1,438, `env` 1,068, `gt` 933, `csd` 849, `it` 309, and 20 smaller formats). 4 `.txt` files under `art/`
  were binary and skipped. The client has no `.otc` or `.ais` files.
- Stat descriptions: 849 `.csd` files, 23,046 entries, 376,129 variants (all languages).
- Formats not exported: 38 extensions, 4.9 M of 5.0 M indexed paths (mostly extensionless, `dds`, `ogg`,
  `header`, `smd`). 13 of them look like text but are rendering assets (`mat` 251,631, `pet` 42,464, `arm`,
  `tmd`, `fxgraph`, ...) and are left out. Full list with counts: `skipped_formats`.
- Size on disk: tables 126 MB, text 374 MB, descriptions 72 MB, `index.sqlite` 465 MB (3.2 M numeric cells,
  9.8 M text lines).

## The four values that were missed

One search each. Only locations are listed here, values stay in the local dump.

| Search | Result |
| --- | --- |
| `search 6075 --table MonsterVarieties --column Special_Mods` | `MonsterVarieties.Special_Mods` row 23 (`Metadata/Monsters/RagingSpirit/RagingSpiritPlayerSummoned`) -> `Mods[6075]` (`MonsterSummonedSkullFastAttack1`) |
| `search AttackCrit` | column `MonsterVarieties.AttackCrit` (f32, 3465 rows) with its most common values; `show MonsterVarieties --row RagingSpiritPlayerSummoned --column AttackCrit` gives the row value |
| `search Recoup --table KeywordPopups --column Definition` | `KeywordPopups.Definition` row 198 (`Id Recoup`), which holds the 8 second window. The phrase `over 8 seconds` finds it directly |
| `search SoulCoreStats` | table `SoulCoreStats`, 539 rows, columns `SoulCore, StatCategory, Stats, StatsValues, BondedStats, BondedStatsValues`, first rows with stat ids resolved |

`diff` was exercised on synthetic builds in `tests/unit/test_client_dump.py`. Only one real build is installed, so
`diff 27491293 27491293` reports no change.
