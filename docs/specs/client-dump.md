# Client data dump and search index (#337)

`scripts/client_dump.py` exports everything readable from the installed Path of Exile 2 client into a local
folder, indexes it, and compares two builds. It reads the Steam install with the same pinned tools and DAT schema
as [chayula-client.md](chayula-client.md) (`pathofexile-dat@16.1.1`, schema SHA-256
`b7b9b258...006c`). No client launch, network or engine change.

The dump is client data and stays outside the repo: `%LOCALAPPDATA%\pob2-client-dump\<steam build>\`. Only
`manifest.json` (names, row counts, hashes, failures) is committed, under `docs/evidence/client-dump/`.

## Commands

```
python scripts/client_dump.py build [--install DIR] [--tools DIR] [--root DIR] [--force] [--extra-text EXT,EXT]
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
- Takes about 2.5 minutes, one node process (heap capped at 4 GB).

## Layout of a dump

| Path | Content |
| --- | --- |
| `tables/<Name>.jsonl` | Line 1 `{columns, rowCount}` (name, type, array, ref per column). Then one JSON array per row, one cell per column. |
| `text/<ext>.jsonl` | One `{p, h, t}` per text file: bundle path, SHA-256 of the raw bytes, UTF-8 text (UTF-16 BOM files converted). |
| `descriptions.jsonl` | Every `.csd` parsed into entries, all languages. |
| `index.sqlite` | The search index. |
| `manifest.json` | Public manifest (see below). |
| `files.json` | SHA-256 of every file read (tables, text, raw), used by `diff`. |
| `raw/`, `parsed/` | Raw binary data files and their parsed form (see Binary formats). |

Cells: numbers, strings, booleans, null; arrays as lists; intervals as two element lists; `f32` rounded to 7
significant digits. Foreign keys and enum rows are `{"r": row, "id": text}`: `r` is the target row number
(0-based, the DAT row index) and `id` is the target row's `Id` column (or the enumerator name) when it has one,
else only `r`. Schema columns without a name are called `_col<N>` (N is the 0-based column position).

Tables come from the `schema.json` entries valid for PoE 2. A table is `absent` when its file is not in the client
(the schema also lists tables this build does not ship). Before a table is called absent, the whole bundle index is
searched by name in every directory and extension (`absent_tables` in the manifest lists any hit; there are none for
build 27491293). A table with zero rows is parsed and has `rows: 0`.

### Inference for what the schema cannot describe

Everything here is flagged `inferred` in the table header and in the manifest, with the evidence. Cells are
exported and indexed like any other.

- **Untyped arrays** (schema type `array` with no element type). Each cell is a count and an offset into the variable
  data. The element width is the one for which the arrays pack exactly: the gap from an array to the next block
  start (any other array or string of the table) equals `count * width`, over at least half of the arrays. If no
  width packs, the widest that still fits is used and the evidence says so. The type then comes from the values:
  width 1 bool or u8; 2 i16; 4 i32, or f32 when the integers are large and every float reading is plausible;
  8 string (every element is an offset of readable UTF-16 text), row key (0xfefefefe nulls), f64 or i64; 16
  foreign row key (target table unknown) or `raw16` hex. A column whose rows are all empty has no data to infer from:
  it is exported as empty lists, type `unknown`, and counted in `empty_columns`.
- **Width mismatch** (file rows wider than the schema). Each insertion point of the extra bytes is scored by how
  many sampled cells of the shifted columns look wrong (string offsets without readable text, row keys out of
  range, bools above 1, NaN floats, array bounds). The extra bytes are exported as `_extra<position>_<n>` cells
  (`i32` when the extra width is a multiple of 4, else `u8`), flagged raw. `tied_positions` lists the positions that
  score equally; the last one is used (the end of the row). A schema wider than the file stays `failed`.

## Binary formats

The bundle index lists paths; sampled paths of every skipped extension are resolved against the file records
(`skipped_formats`: `sampled`, `sample_resolved`). `index_stats` has the number of paths and of file records.
Textures (`dds`) are listed in the index but their data is not in `_.index.bin` (0 of 10 sampled resolve); the
streamed texture index files `_.index.high.bin` and `_.index.low.bin` are in a different format and are only hashed
(`other_indexes`).

- `raw/<bundle path>`: raw bytes of `psg`, `dat`, `pjd`, `slg`, `bin`, `mtp`, and of `Data/Balance` tables with no
  schema entry.
- `parsed/psg.jsonl`: one object per passive skill graph: `{file, version, variant, header_pad, roots, groups:
  [{pad, nodes: [{id, pad, links}]}], link_pads}`. Pad bytes are kept as hex. A graph that does not fit is listed in
  `binary_exports.parsed.psg.failed`.
- `datcl64` files are the same tables as `datc64` with UTF-32 strings. `datcl64_check` compares every table: row
  count and width, identical fixed bytes where there are no strings, and the first 50 strings of each string column
  decoded as UTF-32. They are not exported again.
- Localised copies (`Data/Balance/<Language>/*.datc64`) are not exported.
- `remaining_binary` lists every other binary format with its file count and whether it is raw only (no parser) or
  not exported. `extensionless_top_dirs` shows where the 3.9 million extensionless paths are (shader caches).

Text formats exported (content is sniffed, files that turn out to be binary are counted in
`binary_in_text_formats`): `ot otc it ais act ao aoc csd et epk trl dgr env gt gft tsi rs tmo tst mtd ecf cht ddt clt
toy dlp dct ui geal hideout atlas txt xml h atl ffx fgp filter hlsl inc json tgr tmd` (`TEXT_EXTENSIONS` in the script). Every other extension in the bundle
index is counted in `skipped_formats` with `looks: binary|text` from two sampled files. Rendering assets such as
`mat`, `pet`, `fxgraph` and `arm` look like text and are skipped by default (about 3 GB); `build --extra-text mat,pet`
exports them. Changing the extension set rebuilds the dump. `KeywordPopups` and `ClientStrings` are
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
