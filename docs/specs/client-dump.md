# Client data dump and search index (#337)

`scripts/client_dump.py` exports everything readable from the installed Path of Exile 2 client into a local
folder, indexes it, and compares two builds. It reads the Steam install with the same pinned tools and DAT schema
as [chayula-client.md](chayula-client.md) (`pathofexile-dat@16.1.1`, schema SHA-256
`b7b9b258...006c`). No client launch, network or engine change.

The dump is client data and stays outside the repo: `%LOCALAPPDATA%\pob2-client-dump\<steam build>\`. Only
`manifest.json` (names, row counts, hashes, failures) is committed, under `docs/evidence/client-dump/`.

## Commands

```
python scripts/client_dump.py build [--install DIR] [--tools DIR] [--root DIR] [--force]
python scripts/client_dump.py search <term> [--build B] [--tol X] [--table T [--column C]] [--scope tables|files] [--prefix] [--limit N] [--json]
python scripts/client_dump.py show <table> [--row N|IdText] [--column C ...] [--build B]
python scripts/client_dump.py diff <buildA> <buildB> [--limit N] [--json]
```

Defaults: install `C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2`, tools
`%LOCALAPPDATA%/pob2-chayula-audit/client-v1`, root `%LOCALAPPDATA%/pob2-client-dump`. Run `build` again after every
patch.

## Build

Reads the Steam build id (`appmanifest_2694490.acf`, must be fully installed), exports into `<build>.partial/`,
parses the stat descriptions, builds the index, writes the manifest, then renames to `<build>/`.

- Idempotent: a finished dump of the same build is left alone (`--force` rebuilds it).
- Refuses to mix builds: a dump folder whose recorded `_.index.bin` hash differs from the installed one, a folder
  without a manifest, and an install that changes during the export all stop with an error.
- Takes about 90 s, one node process (heap capped at 4 GB).

## Layout of a dump

| Path | Content |
| --- | --- |
| `tables/<Name>.jsonl` | Line 1 `{columns, rowCount}` (name, type, array, ref per column). Then one JSON array per row, one cell per column. |
| `text/<ext>.jsonl` | One `{p, h, t}` per text file: bundle path, SHA-256 of the raw bytes, UTF-8 text (UTF-16 BOM files converted). |
| `descriptions.jsonl` | Every `.csd` parsed into entries, all languages. |
| `index.sqlite` | The search index. |
| `manifest.json` | Public manifest (see below). |
| `files.json` | SHA-256 of every file read (tables, text), used by `diff`. |

Cells: numbers, strings, booleans, null; arrays as lists; intervals as two element lists; `f32` rounded to 7
significant digits. Foreign keys and enum rows are `{"r": row, "id": text}`: `r` is the target row number
(0-based, the DAT row index) and `id` is the target row's `Id` column (or the enumerator name) when it has one,
else only `r`. Schema columns without a name are called `_col<N>` (N is the 0-based column position).

Tables come from the `schema.json` entries valid for PoE 2. A table fails when its file is not in the client
(`absent`: the schema also lists tables this build does not ship), or when the schema row width does not match the
file (`failed`). A column fails when its element type is unknown (schema type `array` with no element): its cells are
null and it is listed in `failed_columns`. A table with zero rows is parsed and has `rows: 0`.

Text formats exported (content is sniffed, files that turn out to be binary are counted in
`binary_in_text_formats`): `ot otc it ais act ao aoc csd et epk trl dgr env gt gft tsi rs tmo tst mtd ecf cht ddt clt
toy dlp dct ui geal hideout atlas txt xml h` (`TEXT_EXTENSIONS` in the script). Every other extension in the bundle
index is counted in `skipped_formats` with `looks: binary|text` from two sampled files. Rendering assets such as
`mat`, `pet` and `fxgraph` look like text and are skipped on purpose. `KeywordPopups` and `ClientStrings` are
ordinary tables.

## Manifest

`manifest.json`: `build`, `index_bin_sha256`, tool versions, `dat_schema_sha256`, `counts`, `tables` (status, rows,
column count, SHA-256 of the exported table, `failed_columns` or `reason`), `text` (files and an aggregate hash per
extension), `descriptions`, `binary_in_text_formats`, `unschemaed_tables`, `skipped_formats`, `bundles` (SHA-256 of
every bundle read). No client content.

## Stat description entries

`descriptions.jsonl`, one JSON object per line:

- `{file, line, stats: [ids], no_description, variants: [{lang, line, conds, flags, text, handlers}]}` for
  `description` and `no_description` blocks. `conds` has one condition per stat (`#`, `1|#`, `10`, `!0`), `flags`
  are bare words before the text (`table_only`, `gem_quality`), `handlers` are `[name, args...]` after the text.
  `lang` is `English` until a `lang "X"` line. Lines are 1-based in the file.
- `{file, line, include}` for `include` lines.
- `unparsed` keeps any line the parser did not understand.

## Index

`index.sqlite` (SQLite with FTS5, present in the Python 3.10 and 3.12 builds used here):

- `nums(v, t, c, r, k)`: every non-zero numeric cell (`k=0`) and every foreign key row number (`k=1`), one row per
  array element. `t`, `c`, `r` are table, column and row numbers (see `tbls`, `cols`). `rowids(t, r, id)` is the `Id`
  column.
- `cellfts`: every non-empty string cell, plus the resolved `Id` of every foreign key (`k=1`).
- `linefts`: every non-blank line of every text file. Contentless: the line text is read back from `text/` with the
  byte offset in `files`. Tokens are `[A-Za-z0-9_]` words, so `base_maximum_life` is one token and
  `Metadata/Monsters/X` is the phrase `metadata monsters x`.

## Search

`search <term>` reports, in this order:

1. a table with that exact name: row count, columns, first rows;
2. columns with that name: type and the most common non-zero values;
3. numeric hits (term is a number): exact, or within `--tol`. Includes foreign keys pointing at that row number,
   shown as `-> Target[row] (Id ...)`;
4. string hits in tables (token or phrase, case-insensitive), including cells whose foreign key points at that Id;
5. line hits in text files as `file:line: text`.

Each table hit is `Table.Column row N (Id ...)`. Numbers inside text lines match as tokens only (`0.35` is the
phrase `0 35`), there is no tolerance there. `--prefix` makes the last word a prefix. `--table` and `--column`
restrict to table cells. Counts are totals, `--limit` caps what is printed.

## Diff

`diff A B` compares manifest hashes first, then only the changed tables and files. Per table: columns added or
removed, rows added, removed and changed (keyed by `Id` when every row has a unique one in both builds, else by row
number), with old and new values per changed column. Foreign keys compare by target `Id`, so a row shift in the target
table is not a change. Per text file: added, removed, changed, with line counts and a sample. Both builds must be
dumped under the same root.

## Citing

Specs cite a dump location as `Table.Column[row or Id]` for tables and `path:line` for text files, with the Steam
build, for example `MonsterVarieties.Special_Mods[Metadata/Monsters/RagingSpirit/RagingSpiritPlayerSummoned]`
(build 27491293). `search` prints exactly these.
